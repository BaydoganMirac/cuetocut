"""Bounded, read-only probes for the services used by the production worker."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import ProxyHandler, build_opener

from . import config

COMFY_CPU_DETAIL = "ComfyUI işlemci modunda. Video üretimi için ComfyUI’ı ekran kartıyla yeniden aç."


def read_json(url, *, limit=2_000_000, timeout=2.5, opener=None):
    if opener is None:
        opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as response:
            return json.loads(response.read(limit))
    except HTTPError as error:
        error.close()
        raise


def check_ollama():
    model = os.environ.get("STUDIO_OLLAMA_MODEL", "qwen3.5:4b")
    models = read_json(config.OLLAMA_URL + "/api/tags")["models"]
    ready = any(m.get("name") == model for m in models)
    return {"name": "Ollama", "reachable": True, "ready": ready, "model": model,
            "detail": model if ready else model + " yüklenmeli"}


def comfy_device():
    try:
        primary = read_json(config.COMFY_URL + "/system_stats", limit=200_000)["devices"][0]
        kind = primary["type"]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None
    if kind == "cpu":
        return {"type": kind}
    if kind not in ("cuda", "hip", "xpu", "mps", "privateuseone", "dml"):
        return None
    device = {"type": kind}
    if isinstance(name := primary.get("name"), str) and name.strip():
        device["name"] = " ".join(name.split())[:140]
    total, free = primary.get("vram_total"), primary.get("vram_free")
    if type(total) is int and type(free) is int and total > 0 and 0 <= free <= total:
        device.update(vram_total=total, vram_free=free)
    return device


def workflow_nodes(required):
    endpoint = config.COMFY_URL + "/object_info"
    deadline = monotonic() + 2.5
    opener = build_opener(ProxyHandler({}))

    def fetch(url, limit):
        time_left = deadline - monotonic()
        if time_left <= 0:
            raise TimeoutError("ComfyUI workflow check timed out")
        data = read_json(url, limit=limit, timeout=time_left, opener=opener)
        if not isinstance(data, dict):
            raise ValueError("Invalid ComfyUI node information")
        return data

    nodes = {}
    for name in sorted(required):
        try:
            data = fetch(f"{endpoint}/{quote(name, safe='')}", 2_000_000)
        except HTTPError as error:
            if error.code not in (404, 405):
                raise
            return fetch(endpoint, 12_000_000)
        if data.keys() - {name}:
            raise ValueError("ComfyUI returned information for another node")
        if name in data:
            nodes[name] = data[name] if name == "CLIPLoader" else None
    return nodes


def check_comfy(*, check_device=False):
    status = {"name": "ComfyUI", "reachable": True}
    if check_device and (device := comfy_device()):
        status["device"] = device
        if device["type"] == "cpu":
            return {**status, "ready": False, "problem": "cpu_mode", "detail": COMFY_CPU_DETAIL}
    from .engine.media import REQUIRED_MODELS, image_graph, wan_workflow

    image = image_graph("", 0, (480, 832), "reference.png")
    motion = wan_workflow("reference.png", "", 0, "readiness", (480, 832))
    workflow = [*image.values(), *motion.values()]
    required = {node["class_type"] for node in workflow}
    try:
        nodes = workflow_nodes(required)
    except (HTTPError, TimeoutError, ValueError):
        return {**status, "ready": False, "problem": "workflow_check",
                "detail": "ComfyUI iş akışı bilgisi alınamadı. ComfyUI’ı güncelle, aç ve tekrar denetle."}
    if check_device and "device" not in status:
        return {**status, "ready": False, "problem": "device_unverified",
                "detail": "ComfyUI’ın kullandığı ekran kartı doğrulanamadı. ComfyUI’ı ekran kartıyla aç ve yeniden denetle."}

    unsupported = sorted(required.difference(nodes))
    if "CLIPLoader" not in unsupported:
        try:
            types = nodes["CLIPLoader"]["input"]["required"]["type"][0]
        except (KeyError, IndexError, TypeError):
            types = []
        needed = {node["inputs"]["type"] for node in workflow if node["class_type"] == "CLIPLoader"}
        if not isinstance(types, list) or any(model not in types for model in needed):
            unsupported.append("CLIPLoader")
    if unsupported:
        return {**status, "ready": False, "problem": "workflow_incompatible",
                "detail": "ComfyUI sürümü bu görsel ve hareket akışını desteklemiyor. Güncelle, aç ve tekrar denetle.\n" +
                          "Eksik destek: " + ", ".join(unsupported)}

    missing = []
    for folder, names in REQUIRED_MODELS.items():
        available = read_json(config.COMFY_URL + "/models/" + folder)
        missing.extend(f"models/{folder}/{name}" for name in names if name not in available)
    return {
        **status,
        "ready": not missing,
        "missing": missing,
        "detail": ", ".join(missing) if missing else "FLUX ve Wan modelleri ve iş akışları hazır",
    }


def local_endpoint(url):
    try:
        return urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")
    except ValueError:
        return False


def services(*, local_only=False):
    def probe(entry):
        name, url, check = entry
        if local_only and not local_endpoint(url):
            return {"name": name, "ready": False, "local": False, "detail": "Yerel adres kullanılmalı"}
        try:
            return check()
        except (OSError, ValueError, KeyError, TypeError):
            return {"name": name, "ready": False, "detail": "Servise ulaşılamıyor"}

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(probe, [("Ollama", config.OLLAMA_URL, check_ollama),
                                     ("ComfyUI", config.COMFY_URL, lambda: check_comfy(check_device=local_only and os.name == "nt"))]))
