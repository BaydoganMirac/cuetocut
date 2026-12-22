import hashlib
import json
import os
import subprocess
import tempfile
from functools import cached_property
from pathlib import Path

from .. import config, storage
from . import art_direction
from .flux import DIFFUSION, ENCODER, VAE, SceneImages, image_graph as image_graph
from .metrics import measure
from .render import FPS as FPS, action_timing as action_timing, render_video as render_video
from .render import spoken_lines as spoken_lines, write_captions as write_captions
from .wan import LocalComfy as LocalComfy, TAKE_SECONDS as TAKE_SECONDS, wan_workflow

REQUIRED_MODELS = {
    "diffusion_models": (DIFFUSION, "wan2.2_ti2v_5B_fp16.safetensors"),
    "text_encoders": (ENCODER, "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
    "vae": (VAE, "wan2.2_vae.safetensors"),
}

STYLE_PROMPTS = {
    "gouache": "Opaque hand-painted gouache picture book illustration. Broad matte brush marks, simplified painted shadows and broken pigment contours on paper. Muted ochre and sage",
    "cinema": "cinematic natural light, optical depth, film still",
    "documentary": "documentary photography, faithful colors and proportions",
    "ink": "expressive black ink brushwork on white paper",
    "clay": "A frame from a hand-sculpted clay stop-motion miniature. Shape every subject and prop in plasticine, with rounded modeled edges, finger marks and a practical tabletop set",
    "technical": "precise explanatory cutaway illustration, clean geometry, no lettering",
    "collage": "A handmade cut-paper collage. Build the subject and scenery from separate overlapping pieces of colored paper, with cut silhouettes, torn fibers and tiny shadows between layers",
    "pastel": "A soft stick-pastel drawing on textured paper. Broad powdery strokes build the subject, broken chalk contours and softly rubbed shadows leave the paper grain visible",
    "retro": "A vintage screen print. Flat ink shapes and coarse halftone dots build the subject and shadows in a small palette on warm uncoated stock",
    "noir": "black and white film, directional shadows and silver highlights",
}
STYLE_PROMPTS.update({k: v.direction for k, v in art_direction.LOOKS.items()})
MATERIAL_STYLES = {"clay", "collage", "pastel", "retro", *art_direction.LOOKS}


def media_scratch(parent, *, reserve=45):
    if os.name == "nt":
        name = str(parent).removeprefix("\\\\?\\")
        # Windows can open a qualified filename yet reject it as a child process's working directory.
        if len(name) + reserve > 260 or name.startswith("UNC\\"):
            parent = Path(tempfile.gettempdir())
            storage.require_space(path=parent)
        else:
            parent = Path(name)
    return tempfile.TemporaryDirectory(prefix="ctc-", dir=parent)


def command(args, cwd=None, timeout=180):
    process = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, timeout=timeout)
    if process.returncode:
        raise RuntimeError(
            process.stderr.decode("utf-8", "replace")[-1200:] or "Medya aracı çalıştırılamadı."
        )
    return process.stdout


def ff(*args, cwd=None):
    with measure("ffmpeg"):
        return command(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y", *args], cwd)


def probe(path):
    return json.loads(
        command(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                "mov,matroska,webm,wav,mp3,ogg,image2,png_pipe,jpeg_pipe,webp_pipe",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                path,
            ],
            timeout=25,
        )
    )


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def extract_frames(video, times, targets, width, batch_size=9):
    """Keep per-frame input seeking, sharing process startup across a bounded set of samples."""
    samples = list(zip(times, targets, strict=True))
    for start in range(0, len(samples), batch_size):
        group = samples[start:start + batch_size]
        args = ["-abort_on", "empty_output+empty_output_stream"]
        for stamp, _ in group:
            # Seeking to zero can skip the only packet in a standalone JPEG.
            if stamp > 0:
                args.extend(["-ss", str(stamp)])
            args.extend(["-threads", "1", "-i", video])
        for i, (_, target) in enumerate(group):
            args.extend(["-map", f"{i}:v:0", "-threads", "1", "-frames:v", "1",
                         "-vf", f"scale={width}:-2", "-q:v", "3", target])
        ff(*args)


def extract_frame(video, dest, t=0, width=720):
    # Seeking to zero can skip the only packet in a standalone JPEG.
    seek = ["-ss", str(t)] if t > 0 else []
    ff(
        "-abort_on", "empty_output", *seek, "-i", video, "-frames:v", "1",
        "-vf", f"scale={width}:-2", "-q:v", "3", dest,
    )


def reference_frame(source, moment, cache):
    path = source["path"]
    if not source["video"]:
        return path
    edge = "end" if moment == "end" else "start"
    reference = cache / f"reference-{digest(path)[:24]}-{edge}.jpg"
    if not reference.is_file():
        seconds = float(probe(path)["format"]["duration"])
        stamp = max(0, seconds - 0.12) if edge == "end" else min(0.25, seconds / 2)
        partial = reference.with_suffix(".tmp.jpg")
        extract_frame(path, partial, stamp, 480)
        partial.replace(reference)
    return reference


def frame_fingerprint(path):
    lines = ff("-abort_on", "empty_output", "-i", path, "-map", "0:v:0", "-frames:v", 1,
               "-c:v", "rawvideo", "-pix_fmt", "rgb24", "-f", "framehash", "-").splitlines()
    dimensions = next(line for line in lines if line.startswith(b"#dimensions"))
    return dimensions, lines[-1].rsplit(b",", 1)[-1].strip()


def full_exit_framing(shot):
    """Describe the starting silhouette needed for a rigid prop to leave horizontally."""
    move = shot.get('cutout') or {}
    if move.get('render_as') == 'cast_shadow':
        return ''
    start, end, width = (move.get(key) for key in ('start_x', 'end_x', 'width'))
    if not all(isinstance(v, (int, float)) for v in (start, end, width)) or not 0 < width <= 1:
        return ''
    half = width / 2
    if start - half < 0 or start + half > 1:
        return ''
    if end - half >= 1:
        trailing = 'left'
    elif end + half <= 0:
        trailing = 'right'
    else:
        return ''
    return (f'The moving subject starts fully inside the picture, about {width:.0%} of frame width, '
            f'centred roughly {start:.0%} across from the left. Keep visible background beyond its '
            f'{trailing} trailing edge. That entire outline must travel through the picture during the exit.')


class Graphics:
    def __init__(self, cache, project, story, job_id):
        self.cache = cache
        self.project = project
        self.story = story
        from .comfy import StudioComfy

        self.comfy = StudioComfy(cache, job_id)
        self.images = SceneImages(self.comfy, cache / "images")
        self.seed = int(hashlib.sha256(project["id"].encode()).hexdigest()[:8], 16)
        self.style = STYLE_PROMPTS[story["style"]]
        self.reference = None

    def draw(self, i, shot, reference=None):
        direction = f"{self.style}. Keep all action in the central frame. No lettering, caption, border or watermark."
        material_first = self.project["genre"] == "fiction" and self.story["style"] in MATERIAL_STYLES
        character = self.project["genre"] == "fiction" and shot.get("show_character", True)
        sample = self.style_card if self.project.get("device_draft") else None
        medium = (" Use the art sample solely for pigment, marks and surface. Draw only the described subjects and setting."
                  if sample else "")
        if self.reference is None and character and not reference:
            casting = (self.style + ". " + self.story["subject"] + ". Full-bleed wordless character design."
                       if material_first else self.story["subject"] + " Character design. " + direction)
            self.reference = self.images.draw(
                "reference", casting + medium, self.seed, (512, 512), style_reference=sample,
            )
        identity = (" Consistent character: " + self.story["subject"] + ".") if character else ""
        if shot.get("reference_moment") == "portrait" and reference:
            # The recurring story subject can be a prop already described in the composition.
            # Repeating it as a second character can put a duplicate in the picture.
            identity = " Use the portrait for the character's face, hair and clothing."
            direction = f"{self.style}. Full-bleed wordless illustration filling the frame edge to edge."
        prompt = f"{shot['visual']}.{identity} {direction}"
        if material_first:
            prompt = f"{self.style}. {shot['visual']}.{identity} Full-bleed wordless scene, action in the central frame."
        if shot.get("camera_plan"):
            prompt += " " + shot["camera_plan"]["instruction"] + " Keep the character design and screen direction."
        if layout := full_exit_framing(shot):
            prompt += ' ' + layout
        return self.images.draw(
            f"shot-{i}",
            prompt + medium,
            self.seed + i + 10000 * shot.get("drawing_take", 0),
            (480, 832),
            reference=reference or (self.reference if character else None),
            style_reference=sample,
        )

    def animate(self, i, image, motion, take=0):
        cache = self.cache / "clips"
        cache.mkdir(exist_ok=True)
        seed = self.seed + i + 100 + 1000 * take
        if take and self.project.get("device_draft") and self.project["genre"] == "fiction":
            motion = (
                "A single continuous shot from the supplied starting frame. Keep the people, props and setting "
                "visually consistent throughout. Keep any off-screen object outside the frame. Follow the specified "
                "camera movement as one shot. " + motion
            )
        workflow = wan_workflow("", motion, seed, "", (480, 832))
        key = hashlib.sha256((digest(image) + json.dumps(workflow, sort_keys=True)).encode()).hexdigest()
        target = cache / (key + ".mp4")
        if not target.exists():
            temp = cache / (key + ".partial.mp4")
            self.comfy.animate(image, motion, seed, temp, (480, 832))
            probe(temp)
            os.replace(temp, target)
        return target

    def repair_drawing(self, number, image, instruction, portrait=None, continuity_frame=None):
        if portrait or continuity_frame:
            scene_direction = ("Keep its camera, gesture, props and setting." if portrait
                               else "Preserve its intended action and setting.")
            reference_role = ("is the prior casting portrait. Keep that person's age and facial structure. "
                              if portrait else "is the earlier shot. Match the relevant prop or character's visible design. ")
            edit = (
                f"Edit the scene in image 1. {scene_direction} "
                + ("Use the medium and surface texture of image 2 throughout. Image 3 " if self.style_card else "Image 2 ")
                + reference_role + instruction
            )
            return self.images.draw(f"shot-{number}-edit", edit, self.seed + number, (480, 832),
                                    reference=image, style_reference=self.style_card, portrait_reference=portrait or continuity_frame)
        return self.images.draw(f"shot-{number}-edit", instruction, self.seed + number, (480, 832), reference=image)

    @cached_property
    def style_card(self):
        style = self.story["style"]
        if self.project["genre"] != "fiction" or style not in {"gouache", "ink", *MATERIAL_STYLES}:
            return None
        sample = config.FRONTEND / "assets" / "styles" / (style + ".webp")
        if not sample.is_file():
            return None
        target = self.cache / ("style-" + digest(sample)[:24] + ".png")
        if not target.is_file():
            with tempfile.TemporaryDirectory(dir=self.cache) as tmp:
                picture = Path(tmp) / "card.png"
                ff("-i", sample, "-vf", "scale=384:-2", "-frames:v", 1, picture)
                picture.replace(target)
        return target

    def repaint(self, number, image, shot, portrait=None, instruction=""):
        prompt = (
            "Repaint image 1 using the medium, surface texture, shading and marks of image 2. "
            "Image 1 supplies the entire composition. Keep every visible subject, pose, prop, "
            "object count, silhouette, camera angle and scene color from image 1. "
            f"The intended scene is: {shot['visual']} "
            f"Image 2 supplies only the way the picture is made: {self.style}. "
            "Show only the scene from image 1 edge to edge, without lettering."
        )
        if instruction:
            prompt = instruction + " Edit image 1. Image 2 supplies only the art medium."
        if portrait:
            prompt += " Image 3 is the same character's earlier portrait. Preserve their age and facial structure."
        return self.images.draw(f"shot-{number}-style", prompt, self.seed + number, (480, 832),
                                reference=image, style_reference=self.style_card, portrait_reference=portrait)
