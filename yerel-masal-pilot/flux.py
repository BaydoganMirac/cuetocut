"""FLUX.2 Klein 4B text-to-image and character-reference graphs."""

import hashlib
import json
import os
import struct
import tempfile
from pathlib import Path

from wan import LocalComfy


DIFFUSION = "flux-2-klein-4b-fp8.safetensors"
ENCODER = "qwen_3_4b.safetensors"
VAE = "flux2-vae.safetensors"


def image_graph(prompt: str, seed: int, size: tuple[int, int], reference: str | None,
                style_reference: str | None = None, portrait_reference: str | None = None) -> dict:
    nodes = {}

    def add(node_id: str, node_type: str, **inputs):
        nodes[node_id] = {"class_type": node_type, "inputs": inputs}
        return [node_id, 0]

    width, height = size
    model = add("1", "UNETLoader", unet_name=DIFFUSION, weight_dtype="default")
    clip = add("2", "CLIPLoader", clip_name=ENCODER, type="flux2", device="default")
    vae = add("3", "VAELoader", vae_name=VAE)
    conditioning = add("4", "CLIPTextEncode", clip=clip, text=prompt)
    if reference:
        image = add("5", "LoadImage", image=reference)
        latent = add("6", "VAEEncode", pixels=image, vae=vae)
        conditioning = add("7", "ReferenceLatent", conditioning=conditioning, latent=latent)
    if style_reference:
        sample = add("16", "LoadImage", image=style_reference)
        surface = add("17", "VAEEncode", pixels=sample, vae=vae)
        conditioning = add("18", "ReferenceLatent", conditioning=conditioning, latent=surface)
    if portrait_reference:
        portrait = add("19", "LoadImage", image=portrait_reference)
        identity = add("20", "VAEEncode", pixels=portrait, vae=vae)
        conditioning = add("21", "ReferenceLatent", conditioning=conditioning, latent=identity)

    guider = add("8", "BasicGuider", model=model, conditioning=conditioning)
    sampler = add("9", "KSamplerSelect", sampler_name="euler")
    sigmas = add("10", "Flux2Scheduler", steps=4, width=width, height=height)
    noise = add("11", "RandomNoise", noise_seed=seed)
    latent = add("12", "EmptyFlux2LatentImage", width=width, height=height, batch_size=1)
    sampled = add("13", "SamplerCustomAdvanced", noise=noise, guider=guider, sampler=sampler, sigmas=sigmas,
                  latent_image=latent)
    pixels = add("14", "VAEDecode", vae=vae, samples=sampled)
    add("15", "SaveImage", filename_prefix="yerel_masal/flux", images=pixels)
    return nodes


def is_png_size(path: Path, size: tuple[int, int]) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        header = stream.read(24)
    return len(header) == 24 and header[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and struct.unpack(">II", header[16:]) == size


class SceneImages:
    def __init__(self, comfy: LocalComfy, folder: Path):
        self.comfy = comfy
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self.uploads: dict[bytes, str] = {}

    def draw(self, name: str, prompt: str, seed: int, size: tuple[int, int], *, reference: Path | None = None,
             style_reference: Path | None = None, portrait_reference: Path | None = None) -> Path:
        graph = image_graph(prompt, seed, size, "reference.png" if reference else None,
                            "style.png" if style_reference else None, "portrait.png" if portrait_reference else None)
        digest = hashlib.sha256(json.dumps(graph, sort_keys=True).encode())
        references = []
        for node, file in (("5", reference), ("16", style_reference), ("19", portrait_reference)):
            if file:
                data = file.read_bytes()
                digest.update(data)
                references.append((node, file, hashlib.sha256(data).digest()))
        target = self.folder / f"{name}-{digest.hexdigest()[:12]}.png"
        if is_png_size(target, size):
            print(f"  {name} mevcut, yeniden çizilmiyor", flush=True)
            return target

        for node, file, content_hash in references:
            if content_hash not in self.uploads:
                self.uploads[content_hash] = self.comfy.upload_image(file)
            graph[node]["inputs"]["image"] = self.uploads[content_hash]
        print(f"  {name} çiziliyor", flush=True)
        with tempfile.TemporaryDirectory(dir=self.folder) as directory:
            staged = Path(directory) / "goruntu.png"
            self.comfy.run(graph, "15", staged)
            if not is_png_size(staged, size):
                raise RuntimeError(f"ComfyUI {name} için {size[0]}×{size[1]} PNG döndürmedi.")
            os.replace(staged, target)
        return target
