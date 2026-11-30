"""Konudan yerel modellerle masal videosu üret."""

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from flux import DIFFUSION, ENCODER, VAE, SceneImages
from render import FORMATS, ROOT, load_scenes, render
from wan import LocalComfy


WRITER = "qwen3.5:4b"
SCENE_COUNT = 6
ART_DIRECTION = (
    "Hand-painted gouache picture book illustration, matte paper texture, gently rounded shapes, "
    "clear facial expressions and readable silhouettes, sage green and warm terracotta accents, "
    "soft natural light. Keep space near the top and bottom for titles and captions. "
    "No lettering, typography, borders, logos or watermark."
)
REQUIRED_MODELS = {
    "diffusion_models": (DIFFUSION, "wan2.2_ti2v_5B_fp16.safetensors"),
    "text_encoders": (ENCODER, "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
    "vae": (VAE, "wan2.2_vae.safetensors"),
}
SHOT_FIELDS = {
    "narration": {"type": "string"},
    "image_prompt": {"type": "string"},
    "motion_prompt": {"type": "string"},
    "motion_value": {"type": "integer", "minimum": 0, "maximum": 3},
}
STORY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "character", "shots"],
    "properties": {
        "title": {"type": "string"},
        "character": {"type": "string"},
        "shots": {"type": "array", "minItems": SCENE_COUNT, "maxItems": SCENE_COUNT, "items": {
            "type": "object", "additionalProperties": False, "required": list(SHOT_FIELDS),
            "properties": {
                **SHOT_FIELDS,
                "seconds": {"type": "number", "minimum": 1, "maximum": 60},
                "reference_shot": {"type": "integer", "minimum": 1, "maximum": SCENE_COUNT - 1},
            },
        }},
    },
}


@contextmanager
def project_lock(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "proje.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError(f"Bu bölüm klasöründe başka bir üretim çalışıyor: {folder}") from error
        yield


def save_json(path: Path, data: dict) -> None:
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        staged = Path(directory) / path.name
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(staged, path)


def ollama(route: str, port: int, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(f"http://127.0.0.1:{port}{route}", data=body, headers={"Content-Type": "application/json"})
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=300) as response:
            return json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"Ollama HTTP {error.code}. {detail}") from error
    except URLError as error:
        raise RuntimeError(f"Ollama 127.0.0.1:{port} adresinde çalışmıyor. {error.reason}") from error


def validate_story(story: dict) -> None:
    if not isinstance(story, dict):
        raise ValueError("Senaryo bir JSON nesnesi olmalı.")
    for field, limit in (("title", 66), ("character", 650)):
        value = story.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"Senaryonun {field} alanı boş veya {limit} karakteri aşıyor.")
    shots = story.get("shots")
    if not isinstance(shots, list) or len(shots) != SCENE_COUNT:
        raise ValueError(f"Senaryoda tam {SCENE_COUNT} sahne olmalı.")
    for index, shot in enumerate(shots, 1):
        if not isinstance(shot, dict):
            raise ValueError(f"Sahne {index} bir JSON nesnesi olmalı.")
        for field, limit in (("narration", 170), ("image_prompt", 630), ("motion_prompt", 380)):
            value = shot.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                raise ValueError(f"Sahne {index}, {field} alanı boş veya {limit} karakteri aşıyor.")
        if type(shot.get("motion_value")) is not int or not 0 <= shot["motion_value"] <= 3:
            raise ValueError(f"Sahne {index} için motion_value 0–3 arası tam sayı olmalı.")
        if "seconds" in shot and (type(shot["seconds"]) not in (int, float) or not 1 <= shot["seconds"] <= 60):
            raise ValueError(f"Sahne {index} için seconds 1–60 arası bir sayı olmalı.")
        if "reference_shot" in shot and (type(shot["reference_shot"]) is not int or not 1 <= shot["reference_shot"] < index):
            raise ValueError(f"Sahne {index} için reference_shot daha önceki bir sahnenin numarası olmalı.")


def write_story(topic: str, port: int) -> dict:
    instructions = """
Write one coherent picture-book story for Turkish-speaking children aged 4–7. Follow the supplied topic as
creative direction. Use one memorable original protagonist, one small problem, two meaningful attempts,
and a satisfying visual ending. No narrator introduction, moral lecture or title read aloud.

Return exactly six chronologically connected shots in the JSON schema. Write the title in Turkish, at most
55 characters. The narration for each shot is natural Turkish with one or two short sentences, around 8–16
words total per shot, at most 140 characters. Put dialogue into the narrator's voice. Use original fictional
characters. Keep the tone gentle and the vocabulary concrete. Write what a child would hear at bedtime.
Show attempts through actions. Never narrate outline labels such as "İlk deneme" or "İkinci deneme".

In character, write an English portrait specification for one character, including body shape, two signature
colors, and one clear identifying detail. Show the same protagonist in each shot. Write all image and motion
prompts in English. Each image_prompt describes a distinct single picture with a location, visible action and
camera framing. Vary wide, medium and close-up framing. Always show the character and use the same physical
details. Each motion_prompt describes a single gentle visible action, with stable identity and composition.
No scene changes within a clip. No written text inside images. Use motion_value 3 for story beats that gain
the most from visible movement, and 0 for an essentially still image. Give the highest score to one decisive
action. Keep the identifying detail on the same body part throughout. Carry a visible landscape detail
between adjacent shots, even in close-up. Make the result of each action visible in the next shot.
If specifying seconds, use a short minimum (usually 3–4 seconds); the recording will extend it as needed.
Optionally set reference_shot to an earlier shot number (starting at 1) to keep the same prop and location.
Return only JSON.
""".strip()
    messages = [{"role": "system", "content": instructions}, {"role": "user", "content": topic}]
    for attempt in range(2):
        response = ollama("/api/chat", port, {
            "model": WRITER, "messages": messages, "format": STORY_SCHEMA,
            "stream": False, "think": False, "keep_alive": 0,
            "options": {"num_ctx": 6144, "num_predict": 2700, "temperature": 0.45},
        })
        content = response.get("message", {}).get("content", "")
        try:
            story = json.loads(content)
            validate_story(story)
            return story
        except (ValueError, TypeError) as error:
            if attempt:
                raise RuntimeError(f"Ollama iki denemede geçerli bir senaryo üretmedi. {error}") from error
            messages.extend([
                {"role": "assistant", "content": content},
                {"role": "user", "content": f"Regenerate the complete JSON. Fix this validation error: {error}"},
            ])
    raise AssertionError("unreachable")


def load_project(out: Path, topic: str | None, ollama_port: int) -> dict:
    path = out / "plan.json"
    if path.is_file():
        project = json.loads(path.read_text(encoding="utf-8-sig"))
        if topic is not None and project["topic"] != topic:
            raise ValueError("Bu klasörde başka konu var. Yeni konu için farklı bir --cikti yolu kullan.")
        validate_story(project["story"])
        print(f"Var olan senaryo kullanılıyor · {project['story']['title']}", flush=True)
        return project

    if topic is None:
        raise ValueError("Yeni bölüm için --konu ver veya plan.json bulunan bir --cikti klasörü seç.")
    print("Ollama Türkçe hikâyeyi ve altı sahneyi yazıyor", flush=True)
    story = write_story(topic, ollama_port)
    project = {"topic": topic, "story": story, "profile": "dikey", "motion_count": 3}
    save_json(path, project)
    return project


def check_comfy(comfy: LocalComfy, needs_motion: bool) -> None:
    missing = []
    for folder, names in REQUIRED_MODELS.items():
        installed = json.loads(comfy.request(f"/models/{folder}"))
        required = names if needs_motion else names[:1]
        missing += [f"models/{folder}/{name}" for name in required if name not in installed]
    if missing:
        raise RuntimeError("ComfyUI model dosyaları eksik.\n  " + "\n  ".join(missing))


def make_episode(project: dict, out: Path, comfy: LocalComfy) -> Path:
    story = project["story"]
    shots = story["shots"]
    images = SceneImages(comfy, out / "gorseller")
    size = FORMATS[project["profile"]][1]
    seed = int(hashlib.sha256(project["topic"].encode()).hexdigest()[:8], 16)
    print(f"FLUX karakter referansını ve {SCENE_COUNT} sahneyi çiziyor", flush=True)
    character = story["character"].strip()
    reference = images.draw("karakter", (
        f"Full-body single character design. {character} One standing pose, three-quarter view, "
        f"simple warm cream background with clear silhouette. {ART_DIRECTION}"
    ), seed, (512, 512))
    ranked = sorted(range(SCENE_COUNT), key=lambda index: -shots[index]["motion_value"])
    animated = set(ranked[:project["motion_count"]])
    scenes = []
    for index, shot in enumerate(shots):
        scene_reference = reference
        if "reference_shot" in shot:
            scene_reference = out / scenes[shot["reference_shot"] - 1]["image"]
        image = images.draw(f"sahne-{index + 1:02}", (
            "Create a distinct story scene using the same character as in the reference image. "
            "Preserve the face, silhouette, exact colors and signature detail. "
            f"{character} {shot['image_prompt']} {ART_DIRECTION}"
        ), seed + index + 1, size, reference=scene_reference)
        narration = shot["narration"].strip()
        seconds = shot.get("seconds", max(5.0, len(narration.split()) / 2.4))
        scene = {"image": image.relative_to(out).as_posix(), "seconds": seconds, "narration": narration}
        if index in animated:
            scene.update(motion=shot["motion_prompt"].strip() + " Gentle motion. Preserve the character identity and composition.",
                         seed=seed + 100 + index)
        scenes.append(scene)
    episode = out / "bolum.json"
    save_json(episode, {"title": story["title"], "character_reference": reference.relative_to(out).as_posix(), "scenes": scenes})
    return episode


def run(args) -> None:
    out = args.cikti.resolve()
    if args.demo:
        profile = args.profil or "yatay"
        with project_lock(out):
            scenes = load_scenes(ROOT / "ornek" / "bolum.json")
            render(scenes, out, True, None, args.ses, profile=profile,
                   title="Misket ve Kayıp Tohum", burn_captions=True)
        return

    topic = args.konu.strip() if args.konu is not None else None
    if topic is not None and not 1 <= len(topic) <= 1000:
        raise ValueError("Konu 1–1000 karakter arası olmalı.")
    with project_lock(out):
        project = load_project(out, topic, args.ollama_port)
        if args.profil is not None:
            project["profile"] = args.profil
        if args.hareketli_sahne is not None:
            project["motion_count"] = args.hareketli_sahne
        if project["profile"] not in FORMATS or project["motion_count"] not in range(SCENE_COUNT + 1):
            raise ValueError("plan.json içindeki profil veya hareketli sahne sayısı geçersiz.")
        save_json(out / "plan.json", project)
        if args.sadece_plan:
            print(f"Senaryo: {out / 'plan.json'}")
            return

        if not args.sadece_gorsel:
            if not shutil.which("ffmpeg"):
                raise RuntimeError("FFmpeg PATH üzerinde bulunamadı.")
            if not args.sessiz and importlib.util.find_spec("pocket_tts_turkish") is None:
                raise RuntimeError("pocket-tts-turkish kur veya ilk render için --sessiz kullan.")

        comfy = LocalComfy(args.comfy_port)
        check_comfy(comfy, needs_motion=project["motion_count"] > 0 and not args.sadece_gorsel)
        episode = make_episode(project, out, comfy)
        if args.sadece_gorsel:
            print(f"Sahne dosyası: {episode}")
            return
        render(load_scenes(episode), out, args.sessiz, comfy, args.ses, profile=project["profile"],
               title=project["story"]["title"], burn_captions=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--konu", help="Örnek: Yağmur damlasıyla arkadaş olan küçük bir tilki")
    parser.add_argument("--cikti", type=Path, default=Path("cikti-studyo"))
    parser.add_argument("--profil", choices=tuple(FORMATS), help="Yeni bölüm varsayılanı: dikey.")
    parser.add_argument("--hareketli-sahne", type=int, choices=range(SCENE_COUNT + 1), help="Varsayılan: 3.")
    parser.add_argument("--comfy-port", type=int, default=8188)
    parser.add_argument("--ollama-port", type=int, default=11434)
    parser.add_argument("--ses", default="female_2")
    parser.add_argument("--sessiz", action="store_true", help="Ses modeli olmadan altyazılı çıktı üret.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--sadece-plan", action="store_true", help="Yalnızca Ollama ile senaryo oluştur.")
    modes.add_argument("--sadece-gorsel", action="store_true", help="Senaryo ve çizimlerden sonra dur.")
    modes.add_argument("--demo", action="store_true", help="Hazır çizimlerle FFmpeg önizlemesi üret.")
    args = parser.parse_args()
    try:
        run(args)
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
        print(f"Üretim durdu: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
