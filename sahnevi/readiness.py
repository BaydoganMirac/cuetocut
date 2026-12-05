"""Bounded, read-only probes for the services used by the production worker."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

from . import config


def read_json(url):
    with build_opener(ProxyHandler({})).open(url, timeout=2.5) as response:
        return json.loads(response.read(2_000_000))


def check_ollama():
    model = os.environ.get("STUDIO_OLLAMA_MODEL", "qwen3.5:4b")
    models = read_json(config.OLLAMA_URL + "/api/tags")["models"]
    ready = any(m.get("name") == model for m in models)
    return {"name": "Ollama", "reachable": True, "ready": ready, "model": model,
            "detail": model if ready else model + " yüklenmeli"}


def check_comfy():
    from .engine.media import REQUIRED_MODELS

    missing = []
    for folder, names in REQUIRED_MODELS.items():
        available = read_json(config.COMFY_URL + "/models/" + folder)
        missing.extend(f"models/{folder}/{name}" for name in names if name not in available)
    return {
        "name": "ComfyUI",
        "reachable": True,
        "ready": not missing,
        "missing": missing,
        "detail": ", ".join(missing) if missing else "FLUX ve Wan modelleri hazır",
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
                                     ("ComfyUI", config.COMFY_URL, check_comfy)]))
