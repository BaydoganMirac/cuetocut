"""Direct approved, procedural 3D shots. Model output never becomes Blender code."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from .media import FPS, digest, ff, media_scratch, probe
from .piston import STROKES

ACTIONS = {
    "mesh_gears": "Two meshing spur gears rotate in opposite directions. The smaller turns twice as fast.",
    "pendulum": "A single suspended bob swings under gravity from rest and returns to its starting side.",
    "slider_crank": "An offset crank pin and jointed rod drive a slider back and forth in a straight guide.",
}
SCRIPT = Path(__file__).with_name("blender_scene.py")


def executable():
    custom = os.environ.get("CUETOCUT_BLENDER")
    if custom:
        return custom if Path(custom).is_file() else None
    found = shutil.which("blender")
    if found:
        return found
    root = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Blender Foundation"
    paths = sorted(root.glob("Blender */blender.exe"), reverse=True) if os.name == "nt" else [
        Path("/Applications/Blender.app/Contents/MacOS/Blender")]
    return next((str(p) for p in paths if p.is_file()), None)


def direct(project, story, shot, index):
    if (project.get("genre") != "factual" or story["style"] != "technical"
            or shot.get("kind") != "diagram"
            or any(shot.get(k) for k in ("asset_number", "original_constraints", "required_media"))
            or not project.get("motion", 1) or not shot.get("references") or not shot.get("motion_value", 1)):
        return None
    action = shot.get("spatial_view") or shot.get("piston_view")
    if action not in (*STROKES, *ACTIONS) or not executable():
        return None
    # Aim at the moving interface for contact and energy transfer, show the linkage for travel.
    focus = "assembly"
    text = " ".join(shot.get(k, "") for k in ("motion", "narration")) or shot.get("visual", "")
    if re.search(r"\b(spark|ignit|kıvılcım|ateşle|contact|temas|teeth|dişler|pivot|mafsal)", text, re.I):
        focus = "contact"
    elif re.search(r"\b(compress|sıkış|pressure|basınç|speed|hız|accelerat|ivme)", text, re.I):
        focus = "travel"
    elif index and index == len(story["shots"]) - 1:
        focus = "reveal"
    side = 1 if index % 2 == 0 else -1
    if shot.get("motion_take"):
        # A disputed movement gets a different scale and angle, keeping the same physical action.
        focus = "assembly" if focus == "contact" else "contact"
        side = -side
    return {"action": action, "focus": focus, "side": side}


def render(cache, plan):
    from .blender_scene import validate
    validate(plan)
    binary = executable()
    if not binary:
        raise ValueError("3B çekim için Blender bulunamadı. Blender kurulumunu kontrol et.")
    frames = 4 * FPS
    payload = json.dumps([plan, frames], sort_keys=True)
    key = hashlib.sha256(SCRIPT.read_bytes() + payload.encode()).hexdigest()[:24]
    path = cache / f"blender-{key}.mp4"
    if path.is_file():
        return path
    with media_scratch(cache) as work:
        work = Path(work)
        args = [binary, "--background", "--factory-startup", "--disable-autoexec",
                "--python-exit-code", "1", "--python", str(SCRIPT.resolve()), "--", payload]
        try:
            with (work / "render.log").open("wb") as log:
                result = subprocess.run(args, cwd=work, stdout=log, stderr=subprocess.STDOUT,
                                        timeout=540, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Blender çekimi dokuz dakikada tamamlayamadı.") from exc
        if result.returncode:
            tail = (work / "render.log").read_text(encoding="utf-8", errors="replace")[-600:]
            raise RuntimeError("Blender 3B çekimi oluşturamadı. " + tail)
        ff("-framerate", str(FPS), "-start_number", "1", "-i", "%04d.jpg", "-an",
           "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", "take.mp4", cwd=work)
        take = work / "take.mp4"
        stream = probe(take)["streams"][0]
        if (stream["width"], stream["height"], int(stream["nb_frames"])) != (720, 1280, frames):
            raise ValueError("Blender çekiminde kare eksik veya boyut hatalı.")
        shutil.move(take, path)
    return path


def compare_order(source_frames, cut_frames):
    """Match the actual cut to the inspected take, allowing for captions and time stretching."""
    if len(source_frames) < 9 or len(cut_frames) < 9:
        return []
    matches = []
    for n in range(1, 10):
        frame = cut_frames[round((len(cut_frames)-1)*n/10)]
        distances = []
        for reference in source_frames:
            # Ignore the four rows with the largest differences (overlaid text).
            cost = [sum(abs(a-b) for a,b in zip(frame[i:i+18],reference[i:i+18])) for i in range(0,576,18)]
            distances.append(sum(sorted(cost)[:-4]))
        nearest = min(range(len(distances)), key=distances.__getitem__)
        alternatives = [d for j,d in enumerate(distances) if abs(j-nearest) > len(distances)*.16]
        if distances[nearest] < min(504*12, .72*min(alternatives)):
            matches.append([10*n, round(100*nearest/(len(distances)-1))])
    if (len(matches) >= 5 and matches[-1][1]-matches[0][1] >= 45
            and all(a[1] < b[1] for a,b in zip(matches,matches[1:]))):
        return matches
    return []


def cut_evidence(video, scenes, media, shots):
    from .action import inspected_take

    def thumbnails(path, *interval):
        raw = ff(*interval, "-threads", "1", "-i", path, "-vf", "scale=18:32:flags=area,format=gray",
                 "-frames:v", 30 * FPS, "-an",
                 "-f", "rawvideo", "pipe:1")
        return [raw[i:i+576] for i in range(0,len(raw),576)]

    result = {}
    for scene, source, shot in zip(scenes, media, shots, strict=True):
        action = source.get("action") or {}
        if (source.get("source_method") not in {"blender", "schematic", "diagram", "generated_video", "cleaned_video"}
                or action.get("state") != "visible" or not action.get("detail", "").strip()
                or not scene.get("animated") or scene.get("flat_reframing")
                or scene.get("narration") != shot["narration"]):
            continue
        stamp = inspected_take(digest(source["path"]), shot.get("action_cue", "").strip(),
                               shot["narration"], shot["motion"])
        if stamp != action.get("inspected_take"):
            continue
        cut = thumbnails(video, "-ss", str(scene["start"]), "-t", str(scene["end"]-scene["start"]))
        positions = compare_order(thumbnails(source["path"]), cut)
        if positions:
            result[scene["number"]] = dict(matched_percent=positions, observed_on_source=action["detail"])
    return result
