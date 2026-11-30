"""Bounded, read-only probes for the services used by the production worker."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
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


def services():
    def probe(entry):
        name, check = entry
        try:
            return check()
        except (OSError, ValueError, KeyError, TypeError):
            return {"name": name, "ready": False, "detail": "Servise ulaşılamıyor"}

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(probe, [("Ollama", check_ollama), ("ComfyUI", check_comfy)]))
