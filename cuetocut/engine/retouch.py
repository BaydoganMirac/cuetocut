"""Revise movement in a stationary area of illustrated water without shifting the rest of the shot."""

import hashlib
import json
import logging
import math
import tempfile
from fractions import Fraction
from pathlib import Path

from .cutout import polygon_bitmap
from .media import digest, extract_frame, ff, probe
from .providers import NUMBER, array, generate, obj, unit_box


def clean_background(provider, clip, opening, shot, finding, cache):
    """Restore a small stationary part of a generated take from its own clean first frame."""
    evidence = cache / finding["evidence_file"]
    inputs = [1, provider, digest(clip), digest(opening), shot["motion"], shot["narration"], finding["detail"]]
    key = hashlib.sha256(json.dumps(inputs).encode()).hexdigest()
    target = cache / ("background-repair-" + key + ".mp4")
    if target.is_file():
        return target
    receipt = target.with_suffix(".json")
    with tempfile.TemporaryDirectory(dir=cache) as temporary:
        work = Path(temporary)
        if receipt.is_file():
            answer = json.loads(receipt.read_bytes())
        else:
            answer = generate(provider, """Can the visual defect in these nine chronological frames be fixed
by restoring one small area of the clean first frame throughout the shot? Image 2 is the full starting
drawing. Return [] if the camera moves, the main action needs repairing, the defect is present at the
start, or any intended moving subject, reflection, shadow or lighting passes over the repair. Otherwise
locate the complete stray mark in image 2 coordinates, using the sheet to see its full travel. Give
[left,top,right,bottom] in 0..1 fractions of ONE frame, top left origin. Include a little undamaged
stationary texture around all sides for blending. The region must remain stationary for the whole take.
Shot direction, narration and actual defect: """ + json.dumps(inputs[-3:], ensure_ascii=False),
                              obj(bounds=array(NUMBER)), [evidence, opening])
            staged = work / "selection.json"
            staged.write_text(json.dumps(answer), encoding="utf-8")
            staged.replace(receipt)
        bounds = unit_box(provider, answer.get("bounds"))
        if not isinstance(bounds, list) or len(bounds) != 4 or not all(
                type(n) in (float, int) and 0 <= n <= 1 for n in bounds):
            return None
        left, top, right, bottom = bounds
        if right <= left or bottom <= top or (right-left)*(bottom-top) > .12:
            return None
        stream = next(s for s in probe(clip)["streams"] if s["codec_type"] == "video")
        width, height = stream["width"], stream["height"]
        x, y = 2*math.floor(left*width/2), 2*math.floor(top*height/2)
        w, h = min(width, 2*math.ceil(right*width/2))-x, min(height, 2*math.ceil(bottom*height/2))-y
        if min(w, h) < 12:
            return None
        # Use the clip's decoded opening so the patch shares its color space and fine texture.
        edge = min(6, w//5, h//5)
        alpha = f"255*clip(min(min(X,W-1-X),min(Y,H-1-Y))/{edge},0,1)"
        filters = (f"[0:v]split[film][sample];[sample]trim=end_frame=1,crop={w}:{h}:{x}:{y},"
                   f"format=yuva444p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='{alpha}'[patch];"
                   f"[film][patch]overlay={x}:{y}:eof_action=repeat,format=yuv420p")
        fixed = work / "clean.mp4"
        ff("-i", clip, "-filter_complex_threads", 1, "-filter_complex", filters, "-an",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", 15, "-movflags", "+faststart", fixed)
        output = probe(fixed)["streams"][0]
        if output.get("nb_frames") != stream.get("nb_frames") or output["avg_frame_rate"] != stream["avg_frame_rate"]:
            return None
        fixed.replace(target)
    return target


def requested_background(notes, scene):
    relevant = [note for note in notes if scene["number"] in note["scenes"]]
    if not relevant or any(note["channel"] != "visual" for note in relevant):
        return ""
    # A point can locate a detail to edit throughout a shot. Respect an explicitly shorter interval.
    for note in relevant:
        if note["start"] != note["end"] and (
            note["start"] > scene["start"] + 0.05 or note["end"] < scene["end"] - 0.05
        ):
            return ""
    return "\n".join(note["text"] for note in relevant)


def background_take(provider, gfx, source, request, old_shot, published=None, scene=None):
    published_cut = published and published.is_file() and scene
    identity = [6, provider, digest(source), request, old_shot.get("motion")]
    if published_cut:
        identity += [digest(published), scene["start"], scene["end"]]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    cache = gfx.cache / "clips"
    cache.mkdir(exist_ok=True)
    target = cache / ("background-" + key + ".mp4")
    receipt = target.with_suffix(".json")
    if target.is_file():
        return target
    points = json.loads(receipt.read_text(encoding="utf-8")) if receipt.is_file() else None
    if points == []:
        return None
    stream = next((s for s in probe(source)["streams"] if s["codec_type"] == "video"), {})
    if not str(stream.get("nb_frames", "")).isdigit() or stream.get("avg_frame_rate") != stream.get("r_frame_rate"):
        return None
    rate = Fraction(stream["avg_frame_rate"])
    count = int(stream["nb_frames"])
    if rate <= 0 or not 1.2 <= count / rate <= 8 or count < 2:
        return None
    width, height = stream["width"], stream["height"]
    if not 0.5 <= width / height <= 0.63:
        return None
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        work = Path(tmp)
        if points is None:
            pictures = []
            span = float((count - 1) / rate)
            for i, fraction in enumerate((0, 0.25, 0.5, 0.75, 1)):
                extract_frame(source, work / f"key-{i}.jpg", max(0, span * fraction - 0.0005), width=224)
            ff("-i", work / "key-%d.jpg", "-vf", "tile=5x1", "-frames:v", 1, work / "frames.jpg")
            pictures.append(work / "frames.jpg")
            prompt = """The first sheet has five chronological raw frames from an illustrated film. Read the
user's feedback and the existing shot. Return a single polygon ONLY for a request to add gentle, spreading
ripples to a visible stationary surface of water throughout this shot. Identify a sufficiently wide and
unobstructed area for the crests. Give 3 to 20 boundary points in order. Coordinates MUST be normalized
fractions from 0 to 1 in ONE raw frame: x=0.5,y=0.5 is the center. The top left is 0,0 and bottom right
is 1,1. Keep a margin around all people, props, lights, shoreline, reflections that need to stay
fixed, and their entire paths across all five frames. Do not select spray, storm waves, streams, moving
cameras or a requested change to another subject. If the change should only occur during a short interval,
starts on a timed cue, cannot fit in a fixed contiguous region or is uncertain, return an empty list."""
            if published_cut:
                for i, fraction in enumerate((0.2, 0.55, 0.85)):
                    stamp = scene["start"] + fraction * (scene["end"] - scene["start"])
                    extract_frame(published, work / f"edit-{i}.jpg", stamp, width=224)
                ff("-i", work / "edit-%d.jpg", "-vf", "tile=3x1", "-frames:v", 1, work / "published.jpg")
                pictures.append(work / "published.jpg")
                prompt += """
The second sheet shows three frames from the subtitled edit. Locate the actual captions and the
published crop. Leave room between the moving water and the caption band. Base polygon coordinates
on the raw shot in the FIRST sheet. Return [] if too little visible open water remains."""
            coordinate = {"type": "number", "minimum": 0, "maximum": 1}
            decision = generate(provider, prompt + "\n" + json.dumps([request, old_shot], ensure_ascii=False),
                                obj(points=array(obj(x=coordinate, y=coordinate))), pictures)
            points = decision["points"]
            staged = work / "area.json"
            staged.write_text(json.dumps(points), encoding="utf-8")
            staged.replace(receipt)
        bitmap = polygon_bitmap(points, width, height)
        if not bitmap:
            return None
        try:
            render_ripples(source, points, bitmap, count, rate, width, height, work)
            (work / "surface.mp4").replace(target)
        except (OSError, RuntimeError, ValueError) as exc:
            logging.getLogger(__name__).warning("Su hareketi üretilemedi: %s", exc)
            return None
    return target


def render_ripples(source, points, bitmap, count, rate, width, height, work):
    """Displace the original pigment and relight moving wave crests inside the selected water."""
    left = 2 * math.floor(min(p["x"] for p in points) * width / 2)
    top = 2 * math.floor(min(p["y"] for p in points) * height / 2)
    right = min(width, 2 * math.ceil(max(p["x"] for p in points) * width / 2))
    bottom = min(height, 2 * math.ceil(max(p["y"] for p in points) * height / 2))
    crop = f"crop={right-left}:{bottom-top}:{left}:{top}"
    # Project a radial wave on a receding surface. Brightness follows its narrow
    # crests; uneven brush-like segments keep the original painted water visible.
    position = "st(0,(X/W-0.51)*1.6);st(1,(Y/H-0.58)*2.6);st(2,hypot(ld(0),ld(1)));"
    phase = "st(3,atan2(ld(1),ld(0)));st(4,2*PI*(2.25*ld(2)-0.28*T)+0.50*sin(4*ld(1)+7*ld(0)));"
    crest = "st(5,exp(-5*(1-cos(ld(4)))));"
    taper = ("st(6,exp(-1.05*ld(2)*ld(2))*(0.14+0.86*sin(ld(3))*sin(ld(3)))*"
             "(0.62+0.38*(0.5+0.5*sin(11*ld(0)+3.5*ld(1)+1.2*cos(ld(4)/3)))));")
    shade = ("clip(lum(X+1.1*ld(6)*cos(ld(3))*sin(ld(4)),Y+1.8*ld(6)*sin(ld(4)))"
             "+98*ld(5)*ld(6)-13*exp(-4*(1-cos(ld(4)-0.95)))*ld(6),16,235)")
    light = position + phase + crest + taper + shade
    (work / "area.pgm").write_bytes(bitmap)
    filters = (
        f"[0:v]split[whole][area];[area]{crop},geq=lum='{light}':cb='cb(X,Y)':cr='cr(X,Y)'[waves];"
        f"[1:v]{crop},split[m][edge];[edge]gblur=sigma=3[soft];[m][soft]blend=all_mode=darken,format=gray[mask];"
        f"[waves][mask]alphamerge[patch];[whole][patch]overlay={left}:{top}:format=auto"
    )
    output = work / "surface.mp4"
    ff("-i", source, "-loop", 1, "-framerate", str(rate), "-i", work / "area.pgm", "-filter_complex", filters,
       "-frames:v", count, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", 15, "-movflags", "+faststart", output)
    if int(probe(output)["streams"][0]["nb_frames"]) != count:
        raise ValueError("Su düzenlemesi kaynak klibin kare sayısını değiştirdi.")
