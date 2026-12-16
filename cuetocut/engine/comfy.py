"""Track scratch copies and prompt ownership in the shared ComfyUI service."""

import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from uuid import uuid4

from .. import config
from .media import LocalComfy, digest
from .metrics import measure


class StudioComfy(LocalComfy):
    def __init__(self, work, job_id):
        super().__init__(config.COMFY_PORT)
        self.base_url = config.COMFY_URL
        self.job_id = job_id
        self.receipt = work / ("comfy-" + job_id + ".jsonl")

    def record(self, **entry):
        with self.receipt.open("a", encoding="utf-8") as out:
            out.write(json.dumps(entry) + "\n")

    def request(self, route, body=None, content_type="application/json"):
        if os.environ.get("CUETOCUT_EXISTING_ONLY") == "1":
            raise RuntimeError("Bu işte yalnızca kaynak görüntü ve yerel çizim kullanılabilir.")
        if route != "/prompt":
            return super().request(route, body, content_type)
        payload = json.loads(body)
        for node in payload["prompt"].values():
            inputs = node["inputs"]
            if "filename_prefix" in inputs:
                inputs["filename_prefix"] = f"cuetocut/{self.job_id}/{uuid4().hex}"
        self.record(client=payload["client_id"])
        response = super().request(route, json.dumps(payload).encode(), content_type)
        self.record(prompt=json.loads(response)["prompt_id"])
        return response

    def upload_image(self, image):
        name = super().upload_image(image)
        self.record(kind="input", name=name, sha=digest(image))
        return name

    def wait_for_output(self, prompt_id, output_node, suffix):
        with measure("comfy_wait"):
            item = super().wait_for_output(prompt_id, output_node, suffix)
        self.last_output = item
        return item

    def run(self, prompt, output_node, destination):
        super().run(prompt, output_node, destination)
        item = self.last_output
        if item.get("type") == "output":
            name = "/".join((item.get("subfolder", ""), item["filename"]))
            self.record(kind="output", name=name, sha=digest(destination))
        if os.environ.get("CUETOCUT_DEVICE_RUNTIME") == "1":
            # The visual reviewer loads a separate model immediately after the file arrives.
            yield_idle_gpu(wait=True)


def cleanup_client():
    client = LocalComfy(config.COMFY_PORT, timeout=2)
    client.base_url = config.COMFY_URL
    return client


def yield_idle_gpu(*, strict=False, wait=False):
    client = cleanup_client()
    try:
        queue = json.loads(client.request("/queue"))
        if not isinstance(queue, dict) or not all(isinstance(queue.get(key), list) for key in ("queue_running", "queue_pending")):
            raise ValueError("ComfyUI kuyruk yanıtı okunamadı.")
        if not queue["queue_running"] and not queue["queue_pending"]:
            client.request("/free", b'{"unload_models":true,"free_memory":true}')
            if wait:
                # /free acknowledges the request before the worker actually releases the model.
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    time.sleep(0.4)
                    stats = json.loads(client.request("/system_stats"))
                    devices = stats.get("devices", []) if isinstance(stats, dict) else []
                    if not any(isinstance(d, dict) and isinstance(d.get("torch_vram_total"), (int, float))
                               and d["torch_vram_total"] > 512 * 1024**2 for d in devices):
                        break
    except (OSError, RuntimeError, ValueError):
        if strict:
            raise


class CleanupPending(RuntimeError):
    pass


def cancel_prompts(entries):
    prompts = {entry["prompt"] for entry in entries if isinstance(entry.get("prompt"), str)}
    clients = {entry["client"] for entry in entries if isinstance(entry.get("client"), str)}
    if not (prompts or clients):
        return
    client = cleanup_client()

    def owned_queue():
        queue = json.loads(client.request("/queue"))
        if not isinstance(queue, dict):
            raise ValueError("ComfyUI kuyruk yanıtı okunamadı.")
        groups = []
        for key in ("queue_running", "queue_pending"):
            items = queue.get(key)
            if not isinstance(items, list):
                raise ValueError("ComfyUI kuyruk yanıtı okunamadı.")
            owned = set()
            for item in items:
                if (not isinstance(item, list) or len(item) < 4 or not isinstance(item[1], str)
                        or not isinstance(item[3], dict)):
                    raise ValueError("ComfyUI kuyruk kaydı okunamadı.")
                marker = item[3].get("client_id")
                if item[1] in prompts or (isinstance(marker, str) and marker in clients):
                    owned.add(item[1])
            groups.append(owned)
        return groups

    running, pending = owned_queue()
    if pending:
        client.request("/queue", json.dumps({"delete": sorted(pending)}).encode())
        running, pending = owned_queue()
    for prompt in sorted(running):
        try:
            client.request(f"/api/jobs/{quote(prompt, safe='')}/cancel", b"{}")
        except RuntimeError as error:
            # Older ComfyUI versions cannot guarantee a targeted cancellation.
            cause = error.__cause__
            if not isinstance(cause, HTTPError) or cause.code not in (404, 405):
                raise
    for _ in range(4):
        if not (running or pending):
            return
        time.sleep(.5)
        running, pending = owned_queue()
    if running or pending:
        raise CleanupPending("Önceki görsel işlemin durması bekleniyor.")


def release(job, interrupt=False):
    if not job["project_id"]:
        return
    receipt = (
        config.project_dir(job["workspace"], job["project_id"])
        / "work"
        / ("comfy-" + job["id"] + ".jsonl")
    )
    if not receipt.is_file():
        return
    entries = []
    for line in receipt.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
            if isinstance(entry, dict):
                entries.append(entry)
        except ValueError:
            continue
    if interrupt:
        cancel_prompts(entries)
    for e in entries:
        kind = e.get("kind")
        if kind not in ("input", "output"):
            continue
        configured = os.environ.get("STUDIO_COMFY_" + kind.upper() + "_DIR")
        if not configured and urlsplit(config.COMFY_URL).hostname not in (
            "localhost",
            "127.0.0.1",
            "::1",
        ):
            continue
        root = Path(configured or config.ROOT / ("comfy-" + kind)).resolve()
        name = e["name"].replace("\\", "/")
        pattern = (
            r"cuetocut_[0-9a-f]{32}\.(png|jpg|jpeg|webp)"
            if kind == "input"
            else "cuetocut/" + re.escape(job["id"]) + r"/[\w.-]+"
        )
        if not re.fullmatch(pattern, name):
            continue
        file = (root / name).resolve()
        if file.is_relative_to(root) and file.is_file() and digest(file) == e["sha"]:
            file.unlink()
    receipt.unlink(missing_ok=True)
