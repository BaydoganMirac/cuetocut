"""Local ComfyUI client and the Wan 2.2 5B video graph."""

import json
import mimetypes
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


TAKE_FRAMES = 81
TAKE_FPS = 24
TAKE_SECONDS = TAKE_FRAMES / TAKE_FPS


class LocalComfy:
    def __init__(self, port: int, *, timeout: float = 60):
        self.base_url = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}))
        self.timeout = timeout

    def request(self, route: str, body: bytes | None = None, content_type: str = "application/json") -> bytes:
        request = Request(self.base_url + route, data=body, headers={"Content-Type": content_type})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.read()
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"ComfyUI {route}: HTTP {error.code}. {detail[:1200]}") from error
        except URLError as error:
            raise RuntimeError(f"{self.base_url} adresinde ComfyUI'ye ulaşılamadı. {error.reason}") from error

    def upload_image(self, image: Path) -> str:
        job_id = uuid4().hex
        boundary = f"----CueToCut{job_id}"
        filename = f"cuetocut_{job_id}{image.suffix.lower()}"
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        header = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n"
        )
        multipart = header.encode() + image.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        uploaded = json.loads(self.request("/upload/image", multipart, f"multipart/form-data; boundary={boundary}"))
        return "/".join(filter(None, (uploaded.get("subfolder"), uploaded["name"])))

    def run(self, prompt: dict, output_node: str, destination: Path) -> None:
        job_id = uuid4().hex
        submission = json.dumps({"prompt": prompt, "client_id": job_id}).encode()
        prompt_id = json.loads(self.request("/prompt", submission))["prompt_id"]
        output = self.wait_for_output(prompt_id, output_node, destination.suffix)
        query = urlencode({key: output.get(key, "") for key in ("filename", "subfolder", "type")})
        destination.write_bytes(self.request(f"/view?{query}"))

    def animate(self, image: Path, motion: str, seed: int, destination: Path, dimensions: tuple[int, int]) -> None:
        image_name = self.upload_image(image)
        prompt = wan_workflow(image_name, motion, seed, f"cuetocut/{uuid4().hex}", dimensions)
        self.run(prompt, "12", destination)

    def wait_for_output(self, prompt_id: str, output_node: str, suffix: str) -> dict:
        deadline = time.monotonic() + 25 * 60
        while time.monotonic() < deadline:
            history = json.loads(self.request(f"/history/{prompt_id}"))
            record = history.get(prompt_id)
            if record is None:
                time.sleep(2)
                continue

            status = record.get("status", {})
            if status.get("status_str") == "error":
                message = next(
                    (detail.get("exception_message") for kind, detail in status.get("messages", []) if kind == "execution_error"),
                    "ComfyUI konsolundaki hata ayrıntılarına bak.",
                )
                raise RuntimeError(f"ComfyUI render hatası. İş: {prompt_id}. {message}")

            save_output = record.get("outputs", {}).get(output_node, {})
            for files in save_output.values():
                if isinstance(files, list):
                    for item in files:
                        if isinstance(item, dict) and str(item.get("filename", "")).lower().endswith(suffix):
                            return item
            raise RuntimeError(f"ComfyUI işi bitti ancak {suffix} dosyası çıkmadı. İş: {prompt_id}.")
        raise RuntimeError(f"ComfyUI 25 dakika içinde sonuç vermedi. İş: {prompt_id}. Kuyruğu kontrol et.")


def wan_workflow(image_name: str, motion: str, seed: int, output_prefix: str,
                 dimensions: tuple[int, int] = (832, 480)) -> dict:
    nodes = {}

    def add(node_id: str, node_type: str, **inputs):
        nodes[node_id] = {"class_type": node_type, "inputs": inputs}
        return [node_id, 0]

    model = add("1", "UNETLoader", unet_name="wan2.2_ti2v_5B_fp16.safetensors", weight_dtype="default")
    model = add("2", "ModelSamplingSD3", model=model, shift=8)
    clip = add("3", "CLIPLoader", clip_name="umt5_xxl_fp8_e4m3fn_scaled.safetensors", type="wan", device="default")
    vae = add("4", "VAELoader", vae_name="wan2.2_vae.safetensors")
    image = add("5", "LoadImage", image=image_name)
    positive = add("6", "CLIPTextEncode", clip=clip, text=motion)
    negative = add("7", "CLIPTextEncode", clip=clip, text="flicker, distorted face, extra limbs, text, watermark")
    width, height = dimensions
    latent = add("8", "Wan22ImageToVideoLatent", vae=vae, start_image=image, width=width, height=height,
                 length=TAKE_FRAMES, batch_size=1)
    samples = add("9", "KSampler", model=model, positive=positive, negative=negative, latent_image=latent,
                  seed=seed, steps=20, cfg=5, sampler_name="uni_pc", scheduler="simple", denoise=1.0)
    if os.environ.get("CUETOCUT_TILED_VIDEO") == "1":
        # Decode overlapping spatial and temporal windows instead of allocating the full clip at once.
        frames = add("10", "VAEDecodeTiled", vae=vae, samples=samples, tile_size=256, overlap=64,
                     temporal_size=16, temporal_overlap=4)
    else:
        frames = add("10", "VAEDecode", vae=vae, samples=samples)
    video = add("11", "CreateVideo", images=frames, fps=TAKE_FPS)
    add("12", "SaveVideo", video=video, filename_prefix=output_prefix, format="mp4", **{"format.codec": "h264"})
    return nodes
