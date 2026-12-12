"""Film a single water impact in a locked drawing using the original surface texture."""

import hashlib
import json
import math
import re
import tempfile
from pathlib import Path

from .media import FPS, digest, ff, probe
from .providers import NUMBER, array, generate, obj, unit_box


def drop_take(provider, opening, shot, cache, prepare=None):
    motion = shot.get("motion", "")
    if not (re.search(r"\b(?:raindrop|droplet|drop)s?\b", motion, re.I)
            and re.search(r"\b(?:puddle|water|pool|ripples?|rings?)\b", motion, re.I)):
        return None
    spec = [shot["visual"], motion, shot["narration"]]
    key = hashlib.sha256(json.dumps([2, provider, digest(opening), spec]).encode()).hexdigest()
    receipt = cache / ("drop-" + key + ".json")
    target = cache / ("drop-painted-v2-" + key + ".mp4")
    if target.is_file():
        return target, opening
    with tempfile.TemporaryDirectory(dir=cache) as temporary:
        work = Path(temporary)
        if receipt.is_file():
            placement = json.loads(receipt.read_bytes())
        else:
            placement = generate(provider, """Inspect this actual drawing and the intended film action. Can the
entire shot be filmed with a fixed camera, one small falling water drop and one ring spreading on visible
still water, while everything else holds still? If another subject or the camera must move, return oval=[],
start_y=0 and preparation="". If this IS the required action but the drawing lacks a usable water surface
or has frozen rain streaks/drops in the intended area, return oval=[], start_y=0 and a single image-edit
instruction in English. Reconstruct a patch of calm, unbroken water at the intended position, remove
painted-in falling drops and retain the setting, subject and camera. Otherwise return preparation=""
and locate the intended impact on the pictured water. Return the
bounds [left,top,right,bottom] of the widest natural ellipse the ripple can reach at that spot. Its
centre is the impact point. Keep the complete ellipse on the same patch of water, clear of subjects,
raised edges and dry ground. start_y is the height where the falling drop first appears, directly above
the centre with an unobstructed path. All coordinates are fractions of this single picture, origin
top left. Do not adjust the shot or invent space just to fit. Directions: """ + json.dumps(spec, ensure_ascii=False),
                                 obj(oval=array(NUMBER), start_y=NUMBER, preparation={"type": "string"}), [opening])
            staged = work / "placement.json"
            staged.write_text(json.dumps(placement), encoding="utf-8")
            staged.replace(receipt)
        bounds = unit_box(provider, placement.get("oval"))
        if bounds == [] and prepare and (instruction := placement.get("preparation", "").strip()):
            edited = prepare(opening, instruction)
            if edited:
                return drop_take(provider, edited, shot, cache)
            return None
        if not isinstance(bounds, list) or len(bounds) != 4 or not all(
                type(v) in (float, int) and 0 <= v <= 1 for v in bounds):
            return None
        left, top, right, bottom = bounds
        start = placement.get("start_y")
        if provider == "ollama" and type(start) is int and 1 < start <= 1000:
            start /= 1000
        if type(start) not in (int, float) or not 0 <= start < (top + bottom) / 2:
            return None
        stream = probe(opening)["streams"][0]
        width, height = stream["width"], stream["height"]
        radius_x = (right - left) * width / 2
        radius_y = (bottom - top) * height / 2
        travel = ((top + bottom) / 2 - start) * height
        if not (width * .045 <= radius_x <= width * .45 and 6 <= radius_y <= radius_x and travel >= 9):
            return None
        # Work in source pixels so the pigment, linework and perspective of the rest of the frame stay fixed.
        x0 = max(0, 2 * math.floor((left * width - 4) / 2))
        y0 = max(0, 2 * math.floor((min(start, top) * height - 6) / 2))
        x1 = min(width, 2 * math.ceil((right * width + 4) / 2))
        y1 = min(height, 2 * math.ceil((bottom * height + 4) / 2))
        cx = (left + right) * width / 2 - x0
        cy = (top + bottom) * height / 2 - y0
        # A rising then falling pair of slopes refracts and shades a single advancing wave front.
        position = f"st(0,(X-{cx:.3f})/{radius_x:.3f});st(1,(Y-{cy:.3f})/{radius_y:.3f});"
        wave = ("st(2,clip((T-0.55)/1.70,0,1));st(3,hypot(ld(0),ld(1)));"
                "st(4,(ld(3)-sqrt(ld(2)))*19);"
                "st(5,if(between(T,0.55,2.25),exp(-ld(4)*ld(4))*(1-ld(2)),0));")
        drop_y = f"({cy:.3f}-{travel:.3f}*(1-pow(clip(T/0.55,0,1),2)))"
        drop = (f"st(6,if(lt(T,0.55),exp(-pow((X-{cx:.3f})/2.8,2)-pow((Y-{drop_y})/4.3,2)),0));")
        light = ("clip(lum(X+ld(5)*ld(0)*2.3,Y+ld(5)*ld(1)*2.0)"
                 "+ld(5)*(27+15*ld(1)-46*ld(4))+ld(6)*(42-65*ld(0)),16,235)")
        filters = (f"[0:v]format=yuv420p,split[base][water];[water]crop={x1-x0}:{y1-y0}:{x0}:{y0},"
                   f"geq=lum='{position}{wave}{drop}{light}':cb='cb(X,Y)':cr='cr(X,Y)',format=yuv420p[patch];"
                   f"[base][patch]overlay={x0}:{y0},format=yuv420p")
        clip = work / "surface.mp4"
        ff("-loop", 1, "-framerate", FPS, "-i", opening, "-filter_complex_threads", 1,
           "-filter_complex", filters, "-frames:v", 3 * FPS, "-an", "-c:v", "libx264",
           "-preset", "veryfast", "-crf", 16, "-movflags", "+faststart", clip)
        clip.replace(target)
    return target, opening
