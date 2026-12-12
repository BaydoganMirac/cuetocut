"""Film a rigid illustrated subject traveling through a separately drawn environment."""

import hashlib
import json
import math
import re
import tempfile
from pathlib import Path
from statistics import median

from .action import drawing_edit, inspect_starting_frame
from .media import FPS, command, digest, ff, probe
from .providers import NUMBER, ROTATION, array, generate, obj, unit_box

PATH_LIMITS = {
    "start_x": (-1, 2),
    "start_y": (-1, 2),
    "end_x": (-1, 2),
    "end_y": (-1, 2),
    "width": (0.12, 0.65),
    "arc": (-0.18, 0.18),
    "tilt": (-18, 18),
}


def travel_parameters(raw):
    if not raw or not raw.get("plate", "").strip():
        return None
    result = {"plate": raw["plate"].strip()}
    if raw.get("appearance", "").strip():
        result["appearance"] = raw["appearance"].strip()
    if raw.get("occluder", "").strip():
        result["occluder"] = raw["occluder"].strip()
    if raw.get("render_as") == "cast_shadow":
        result["render_as"] = "cast_shadow"
    for key, (low, high) in PATH_LIMITS.items():
        if key == "width" and result.get("render_as") == "cast_shadow":
            high = 1.4
        value = raw.get(key)
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Katman hareketinin konumu veya boyutu geçersiz.")
        result[key] = round(max(low, min(high, value)), 4)
    if raw.get("rotation") == "roll":
        # Rolling contact follows a straight track. A banking arc is a different motion.
        result.update(rotation="roll", arc=0, tilt=0)
    return result


def saved_layers(scene, folder):
    record = scene.get("layers", {})
    if not record:
        return {}
    if set(record) not in ({"subject", "plate"}, {"subject", "plate", "occlusion"}):
        raise ValueError("Sahnenin görsel katmanları eksik.")
    result = {}
    for role, name in record.items():
        if not isinstance(name, str) or not re.fullmatch(r"layer-[0-9a-f]{64}\.png", name):
            raise ValueError("Sahne katmanının adı geçersiz.")
        path = folder / name
        if not path.is_file():
            raise ValueError("Sahnenin görsel katmanı bulunamadı.")
        result[role] = path
    return result


def isolate(image, color, cache):
    """Use the key's chroma dominance to keep textured edges and transparent interior openings."""
    output = cache / f"subject-{color}-{digest(image)[:32]}.png"
    if output.is_file():
        return output
    size = 512
    raw = command(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            image,
            "-vf",
            f"scale={size}:{size}",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
    )
    if len(raw) != size * size * 3:
        raise ValueError("Özne görseli okunamadı.")
    rgba = bytearray()
    left, top, right, bottom = size, size, 0, 0
    opaque = border = 0
    for i in range(size * size):
        r, g, b = raw[i * 3 : i * 3 + 3]
        dominance = min(r, b) - g if color == "magenta" else g - max(r, b)
        alpha = max(0, min(255, round((86 - dominance) * 255 / 58)))
        if alpha:
            # Remove the key-colored fringe from semi-transparent edges.
            if alpha < 255:
                if color == "green":
                    g = min(g, max(r, b))
                else:
                    r, b = min(r, max(g, b - dominance)), min(b, max(g, r - dominance))
            x, y = i % size, i // size
            left, top, right, bottom = min(left, x), min(top, y), max(right, x), max(bottom, y)
            if alpha > 127:
                opaque += 1
                border += x in (0, size - 1) or y in (0, size - 1)
        rgba.extend((r, g, b, alpha))
    if not size * size * 0.025 <= opaque <= size * size * 0.82 or border > size * 0.15:
        return None
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        raw_file = Path(temp) / "subject.rgba"
        raw_file.write_bytes(rgba)
        cut = Path(temp) / "subject.png"
        ff(
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgba",
            "-video_size",
            f"{size}x{size}",
            "-i",
            raw_file,
            "-vf",
            f"crop={right - left + 1}:{bottom - top + 1}:{left}:{top}",
            "-frames:v",
            "1",
            cut,
        )
        cut.replace(output)
    return output


def isolate_reference(provider, image, description, cache):
    """Keep the visible pixels of a complete recurring prop from an earlier shot."""
    try:
        import cv2
    except ImportError:
        cv2 = None
    signature = json.dumps([5, bool(cv2), provider, digest(image), description])
    key = hashlib.sha256(signature.encode()).hexdigest()[:32]
    output = cache / f"reference-subject-{key}.png"
    receipt = cache / f"reference-subject-{key}.json"
    if output.is_file():
        return output
    if receipt.is_file():
        return None
    prompt = """Find this ONE recurring illustrated prop, including all attached parts, in the actual
image. Return [left,top,right,bottom] fractions, top-left origin. Enclose its entire visible outline
with a small margin. Exclude its cast shadow and nearby objects. Return [] if the prop is absent,
cut off, occluded, or too small to isolate. """
    if cv2 is None:
        prompt += "The margin must be a single plain color. Return [] for a textured background. "
    if provider == "ollama":
        prompt += "Integer coordinates on the 0–1000 normalized grid are also accepted. "
    prompt += "Prop: "
    answer = generate(provider, prompt + description, obj(bounds=array(NUMBER)), [image])
    bounds = unit_box(provider, answer.get("bounds"))
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        work = Path(temp)
        if (
            isinstance(bounds, list)
            and len(bounds) == 4
            and all(type(v) in (int, float) and 0 <= v <= 1 for v in bounds)
        ):
            stream = probe(image)["streams"][0]
            width, height = stream["width"], stream["height"]
            left, top, right, bottom = (
                round(x * d) for x, d in zip(bounds, (width, height, width, height), strict=True)
            )
            w, h = right - left, bottom - top
            if min(w, h) >= 28:
                crop = f"format=rgb24,crop={w}:{h}:{left}:{top}"
                if max(w, h) > 640:
                    ratio = 640 / max(w, h)
                    w, h = max(1, round(w * ratio)), max(1, round(h * ratio))
                    crop += f",scale={w}:{h}"
                rgb = command(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-i",
                        image,
                        "-vf",
                        crop,
                        "-frames:v",
                        1,
                        "-f",
                        "rawvideo",
                        "-pix_fmt",
                        "rgb24",
                        "-",
                    ]
                )
                cut = matte_plain_background(rgb, w, h, work)
                if not cut and cv2 is not None:
                    cut = matte_textured_background(cv2, image, bounds, width, height, work)
                if cut:
                    cut.replace(output)
                    return output
        note = work / "not-isolated.json"
        note.write_text(json.dumps({"bounds": bounds}), encoding="utf-8")
        note.replace(receipt)
    return None


def matte_textured_background(cv2, image, bounds, width, height, work):
    """Accept a single silhouette only if two different background margins find essentially the same cut."""
    import numpy as np

    # The whole scene supplies samples of ground and cast shadows outside the selected rectangle.
    ratio = min(1, 768 / max(width, height))
    width, height = round(width * ratio), round(height * ratio)
    if min(width, height) < 8:
        return None
    raw = command(["ffmpeg", "-v", "error", "-i", image, "-vf", f"scale={width}:{height}",
                   "-frames:v", 1, "-pix_fmt", "bgr24", "-f", "rawvideo", "-"])
    bgr = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)
    left, top, right, bottom = (round(v*d) for v, d in zip(bounds, (width, height, width, height), strict=True))
    span = max(right - left, bottom - top)
    masks = []
    for fraction in (0.09, 0.16):
        pad = max(4, round(span * fraction))
        x, y = max(1, left - pad), max(1, top - pad)
        x1, y1 = min(width - 1, right + pad), min(height - 1, bottom + pad)
        box = (x, y, x1 - x, y1 - y)
        if min(box[2:]) < 8:
            return None
        mask = np.zeros((height, width), np.uint8)
        cv2.grabCut(bgr, mask, box, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_RECT)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask & 1, connectivity=8)
        if count <= 1:
            return None
        largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        sx, sy, w, h, area = stats[largest]
        if (area < box[2] * box[3] * 0.035 or area < 0.97 * stats[1:, cv2.CC_STAT_AREA].sum()
                or sx <= x or sy <= y or sx + w >= x1 or sy + h >= y1):
            return None
        masks.append(labels == largest)
    if np.count_nonzero(masks[0] & masks[1]) < 0.96 * np.count_nonzero(masks[0] | masks[1]):
        return None
    rgba = cv2.cvtColor(bgr, cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = masks[1].astype(np.uint8) * 255
    crop = rgba[sy:sy+h, sx:sx+w]
    success, png = cv2.imencode(".png", crop)
    if not success:
        raise ValueError("Ayrılan nesne kaydedilemedi.")
    target = work / "subject.png"
    target.write_bytes(png.tobytes())
    return target


def matte_plain_background(rgb, width, height, work):
    """Extract original RGB pixels only when the surrounding color forms a clean matte."""
    if len(rgb) != width * height * 3:
        return None
    colors = memoryview(rgb)
    border = [
        *range(width),
        *range((height - 1) * width, height * width),
        *range(0, width * height, width),
        *range(width - 1, width * height, width),
    ]
    background = [median(colors[3 * i + c] for i in border) for c in range(3)]

    def distance(i):
        return max(abs(colors[3 * i + c] - background[c]) for c in range(3))

    noise = sorted(distance(i) for i in border)[int(0.96 * (len(border) - 1))]
    if noise > 32:
        return None
    threshold = max(12, noise + 4)
    rgba = bytearray()
    opaque = 0
    for i in range(width * height):
        alpha = round(max(0, min(1, (distance(i) - threshold) / 15)) * 255)
        rgba.extend(colors[3 * i : 3 * i + 3])
        rgba.append(alpha)
        opaque += alpha >= 128
    if not 0.03 < opaque / (width * height) < 0.82:
        return None
    # Paper grain sometimes survives the matte as isolated specks. Keep attached thin lines
    # and contiguous details, removing only flecks too small to be part of a usable drawing.
    alpha = rgba[3::4]
    minimum = max(5, round(opaque * 0.0008))
    for start, value in enumerate(alpha):
        if not value:
            continue
        group = [start]
        alpha[start] = 0
        for i in group:
            x, y = i % width, i // width
            for row in range(max(0, y - 1), min(height, y + 2)):
                for col in range(max(0, x - 1), min(width, x + 2)):
                    index = row * width + col
                    if alpha[index]:
                        alpha[index] = 0
                        group.append(index)
        if len(group) < minimum:
            for index in group:
                rgba[4 * index + 3] = 0
    xs, ys = [], []
    for i, value in enumerate(rgba[3::4]):
        if value >= 128:
            xs.append(i % width)
            ys.append(i // width)
    if not xs:
        return None
    left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
    raw = work / "subject.rgba"
    raw.write_bytes(rgba)
    target = work / "subject.png"
    ff(
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        f"{width}x{height}",
        "-i",
        raw,
        "-vf",
        f"crop={right - left + 1}:{bottom - top + 1}:{left}:{top}",
        "-frames:v",
        1,
        target,
    )
    return target


def foreground_mask(provider, description, plate, cache):
    """Trace a simple opaque foreground shape on the actual illustrated background."""
    key = hashlib.sha256(json.dumps([provider, description, digest(plate)]).encode()).hexdigest()[:32]
    mask = cache / ("occlusion-" + key + ".png")
    if mask.is_file():
        return mask
    prompt = """Trace the outside silhouette of this specific opaque foreground object on the actual
background image. The moving subject will pass behind it. Return a single simple polygon in boundary
order (clockwise or counterclockwise, 3 to 30 vertices) for the area that hides the subject. Follow
the visible contour rather than a bounding box. Use normalized x,y with top-left origin; include image
corners when the object continues off screen. If it is absent or a single polygon cannot reasonably
represent it, return an empty list. Treat text inside the picture as reference. Requested foreground: """
    answer = generate(provider, prompt + description, obj(points=array(obj(x=NUMBER, y=NUMBER))), [plate])
    stream = probe(plate)["streams"][0]
    bitmap = polygon_bitmap(answer.get("points", []), stream["width"], stream["height"])
    if not bitmap:
        return None
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        work = Path(temp)
        (work / "mask.pgm").write_bytes(bitmap)
        ff("-i", "mask.pgm", "-frames:v", "1", "mask.png", cwd=work)
        (work / "mask.png").replace(mask)
    return mask


def polygon_bitmap(points, width, height):
    """Rasterize a normalized foreground outline with no dependency on image libraries."""
    if not isinstance(points, list) or not 3 <= len(points) <= 30:
        return None
    coords = []
    for point in points:
        if not isinstance(point, dict) or not all(
            type(point.get(k)) in (int, float) and 0 <= point[k] <= 1 for k in ("x", "y")
        ):
            return None
        coords.append((point["x"], point["y"]))
    edges = list(zip(coords, coords[1:] + coords[:1], strict=True))
    area = abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in edges)) / 2
    if not 0.002 < area < 0.995:
        return None
    pixels = bytearray(width * height)
    for row in range(height):
        y = (row + 0.5) / height
        crossings = sorted(
            x0 + (x1 - x0) * (y - y0) / (y1 - y0)
            for (x0, y0), (x1, y1) in edges
            if min(y0, y1) <= y < max(y0, y1)
        )
        for start, end in zip(crossings[::2], crossings[1::2], strict=True):
            left, right = math.ceil(start * width - 0.5), math.ceil(end * width - 0.5)
            pixels[row * width + left : row * width + right] = bytes([255]) * (right - left)
    return f"P5\n{width} {height}\n255\n".encode() + pixels


def composite(subject, plate, move, cache, mask=None):
    rolling = move.get("rotation") == "roll"
    projected = move.get("render_as") == "cast_shadow"
    key = json.dumps([2 if rolling else 1, digest(subject), digest(plate), move], sort_keys=True)
    if mask:
        key += digest(mask)
    output = cache / ("travel-" + hashlib.sha256(key.encode()).hexdigest()[:32] + ".mp4")
    if output.exists():
        return output
    frames = 108
    phase = f"(PI*t/{(frames - 1) / FPS:.8f})"
    ease = f"(0.5-0.5*cos{phase})"
    x = f"{move['start_x']}+({move['end_x']}-{move['start_x']})*{ease}"
    y = f"{move['start_y']}+({move['end_y']}-{move['start_y']})*{ease}+({move['arc']})*sin{phase}"
    plate_stream = probe(plate)["streams"][0] if rolling or projected else None
    width = round((plate_stream["width"] if projected else 480) * move["width"])
    height = plate_stream["height"] if projected else 382
    angle = f"{move['tilt']}*PI/180*sin{phase}"
    if rolling:
        dx = (move["end_x"] - move["start_x"]) * plate_stream["width"]
        dy = (move["end_y"] - move["start_y"]) * plate_stream["height"]
        distance = math.copysign(math.hypot(dx, dy), dx) if dx else 0
        # The keyed sprite is trimmed to its silhouette. iw is its scaled diameter in pixels.
        angle = f"2*({distance:.8f})/iw*{ease}"
    # Keep the original texture visible under a moving off-screen caster.
    shade = ",colorchannelmixer=rr=0:gg=0:bb=0:aa=0.45,gblur=sigma=2.6:planes=8" if projected else ""
    filters = (
        f"[1:v]format=rgba,scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"rotate='{angle}':ow=hypot(iw\\,ih):oh=ow:c=none{shade}[obj];"
    )
    background = "[0:v]"
    mask_input = []
    if mask:
        mask_input = ["-loop", "1", "-framerate", str(FPS), "-i", mask]
        filters += "[0:v]split[back][front];"
        background = "[back]"
    if rolling and not projected:
        # The narrow contact shadow stays on the surface as the markings on the prop rotate.
        slope = math.atan(dy / dx) if dx else 0
        radius = width * 0.49
        sx = -radius * math.sin(slope)
        sy = radius * math.cos(slope)
        sw = max(12, 2 * round(width * 0.42))
        sh = max(6, 2 * round(width * 0.07))
        filters += (
            f"color=black:s={sw}x{sh}:r={FPS},format=rgba,"
            "geq=r=0:g=0:b=0:a='100*exp(-3*pow((X-W/2)/(W/2),2)-4*pow((Y-H/2)/(H/2),2))',"
            f"rotate={slope:.6f}:ow=hypot(iw\\,ih):oh=ow:c=none[shadow];"
            f"{background}[shadow]overlay=x='W*({x})+({sx:.3f})-w/2':"
            f"y='H*({y})+({sy:.3f})-h/2':format=auto[ground];"
        )
        background = "[ground]"
    filters += f"{background}[obj]overlay=x='W*({x})-w/2':y='H*({y})-h/2':format=auto"
    if mask:
        filters += "[moving];[front][2:v]alphamerge[foreground];[moving][foreground]overlay"
    filters += ",format=yuv420p"
    with tempfile.TemporaryDirectory(dir=cache) as temp:
        clip = Path(temp) / "motion.mp4"
        ff(
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-i",
            plate,
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-i",
            subject,
            *mask_input,
            "-filter_complex_threads",
            "1",
            "-filter_complex",
            filters,
            "-frames:v",
            str(frames),
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "17",
            "-movflags",
            "+faststart",
            clip,
        )
        clip.replace(output)
    return output


def reviewed_subject(gfx, provider, master, direction, color, cache):
    shot = {"visual": direction, "motion": "", "narration": ""}
    check = inspect_starting_frame(provider, master, shot, cache)
    if check["state"] == "compatible":
        return master
    if check["state"] != "contradicted":
        return None
    instruction = drawing_edit(provider, master, shot, check["detail"], cache)
    if not instruction:
        return None
    edit = f"{instruction} Keep the unchanged features, material and flat {color} key background."
    edited = gfx.images.draw("isolated-subject-edit", edit, gfx.seed, (512, 512), reference=master)
    if inspect_starting_frame(provider, edited, shot, cache)["state"] == "compatible":
        return edited
    # An edit can preserve the precise flaw that triggered it. Redraw before this prop is cast.
    prompt = (f"{gfx.style}. {direction} Center the object on a flat, solid {color} key background. "
              "Fill most of the square, leaving a clear border around the whole object. No shadows or lettering.")
    rebuilt = gfx.images.draw("isolated-subject-redraw", prompt, gfx.seed + 1, (512, 512))
    return rebuilt if inspect_starting_frame(provider, rebuilt, shot, cache)["state"] == "compatible" else None


def render_layers(gfx, number, move, reference, subject, plate, *, provider=None, mask=None, opening=None):
    cache = gfx.cache / "layers"
    cache.mkdir(exist_ok=True)
    identity = move.get("appearance") or gfx.story["subject"]
    if not subject and reference and provider:
        subject = isolate_reference(provider, reference, identity, cache)
    if not subject:
        color = (
            "green"
            if re.search(r"pink|purple|magenta|violet|lavender|fuchsia", identity, re.IGNORECASE)
            else "magenta"
        )
        pose = ("Show its circular face straight on with its full rim and surface markings visible."
                if move.get("rotation") == "roll" else "Show the entire outline from the front or side.")
        if move.get("render_as") == "cast_shadow":
            pose += " Draw the solid opaque object that casts the shadow. Only its outline will be projected."
        prompt = (
            f"{gfx.style}. One single isolated object: {identity}. {pose} "
            f"Surround it with a uniform vivid chroma-key {color} "
            "backdrop extending to every edge. Keep a reflection or shadow inside the moving layer only "
            "when explicitly described as part of it. Leave out surrounding scenery, ground, lettering "
            "and colored borders. Keep the complete moving layer inside the square."
        )
        master = gfx.images.draw("isolated-subject", prompt, gfx.seed, (512, 512), reference=reference)
        if provider:
            master = reviewed_subject(gfx, provider, master, f"{identity}. {pose}", color, cache)
            if not master:
                return None
        subject = isolate(master, color, cache)
        if not subject:
            return None
    if not plate:
        plate_direction = ("Fixed, fully lit scene including the described stationary subjects."
                           if move.get("render_as") == "cast_shadow" else
                           "Paint the described stationary environment and props. Keep the moving subject "
                           "and its moving reflection out of this background.")
        plate_prompt = f"{gfx.style}. {move['plate']}. {plate_direction} No lettering or watermarks."
        if opening:
            plate_prompt = (f"Edit the supplied opening drawing. Remove this moving subject including its moving "
                            f"reflection or attached shadow: {identity}. Reconstruct only what it hid. Keep the exact "
                            f"camera, ground plane and stationary props in their existing positions, including their "
                            f"markings and reflections. Preserve the painted medium. Intended empty scene: {move['plate']}.")
        plate = gfx.images.draw(f"plate-{number}", plate_prompt, gfx.seed + number, (480, 832), reference=opening)
    layers = {"subject": subject, "plate": plate}
    if move.get("occluder"):
        mask = mask or foreground_mask(provider, move["occluder"], plate, cache)
        if not mask:
            return None
        layers["occlusion"] = mask
    return composite(subject, plate, move, cache, mask), layers


class CutoutAssets:
    """Keep each subject design and retain the original plates through revisions and restores."""

    def __init__(self, previous, folder, provider=None):
        self.provider = provider
        self.previous = []
        self.subjects = {}
        self.plates = {}
        self.masks = {}
        if previous:
            story = previous["story"]
            for index, (shot, scene) in enumerate(zip(story["shots"], previous["scenes"], strict=True)):
                parts = saved_layers(scene, folder)
                self.previous.append(parts)
                if parts:
                    move = shot["cutout"]
                    self.subjects[move.get("appearance") or story["subject"]] = parts["subject"]
                    self.plates[index, move["plate"]] = parts["plate"]
                    if parts.get("occlusion"):
                        self.masks[index, move["plate"], move.get("occluder")] = parts["occlusion"]

    def film(self, gfx, index, move, reference, *, subject=None, opening=None):
        identity = move.get("appearance") or gfx.story["subject"]
        subject = subject or self.subjects.get(identity)
        if opening and not subject:
            return None
        if move.get('render_as') == 'cast_shadow':
            opening = None  # This layer represents light on the existing receiver, not a visible prop.
        take = render_layers(
            gfx,
            index + 1,
            move,
            reference,
            subject,
            None if opening else self.plates.get((index, move["plate"])),
            provider=self.provider,
            mask=None if opening else self.masks.get((index, move["plate"], move.get("occluder"))),
            opening=opening,
        )
        if take:
            self.subjects[identity] = take[1]["subject"]
        return take


def redirect(provider, brief, shot, source, finding, cache, evidence=None):
    """Try one coordinate-only repair against the real backdrop before asking for another drawing."""
    evidence = evidence or cache / finding["evidence_file"]
    parts = source["layers"]
    move = shot["cutout"]
    spec = [brief, shot["narration"], shot["motion"], move, finding["detail"]]
    receiver = finding.get("shadow_target") or {}
    if move.get("render_as") == "cast_shadow" and receiver.get("confirmed"):
        spec.append({"confirmed_receiver": receiver["target"], "bounds_on_plate": receiver["bounds"]})
    key = hashlib.sha256(
        json.dumps([3, provider, digest(source["path"]), digest(evidence), spec], sort_keys=True).encode()
    ).hexdigest()
    receipt = cache / f"redirect-{key}.json"
    if receipt.exists():
        answer = json.loads(receipt.read_text(encoding="utf-8"))
    else:
        prompt = """Direct a correction to the movement of a single rigid cutout. The first picture shows nine
chronological frames of the rejected clip. The second is its actual empty background. Measure the landmark
on that background, ignoring planned coordinates when they disagree with the real image. You may change
the object's path, size and rotation only. Preserve design, transparency, shot intention, spoken words,
user requirements and the landmark. The subject's centre travels from start_x/start_y to end_x/end_y
in frame fractions, top left origin. Centres can lie outside the frame (-1 to 2). For a full exit,
move the trailing edge completely past the boundary; at x=1 half the subject is still visible.
Width is a fraction of screen width, arc is an extra
vertical offset halfway along the path (negative means upwards), tilt is peak rotation in degrees.
Use rotation=roll for a circular object seen face-on rolling on a straight surface. Its markings turn
with the distance travelled. Use rotation=bank for flight, sliding or holding the current orientation.
Leave room for its full silhouette, particularly its lower edge when passing over something. Return
possible=false if a path change cannot solve the finding, the user requires different art or the subject
must deform. Brief, spoken line, intended movement, rejected path, and observed finding: """
        if move.get("render_as") == "cast_shadow":
            prompt += """ The moving silhouette casts a shadow onto the photographed background. When
the ending must cover a receiver, place the projected shadow over it and choose a width that covers
the requested area. Any confirmed receiver bounds are [left, top, right, bottom] in image fractions."""
        answer = generate(
            provider,
            prompt + json.dumps(spec, ensure_ascii=False),
            obj(possible={"type": "boolean"}, rotation=ROTATION, **dict.fromkeys(PATH_LIMITS, NUMBER)),
            [evidence, parts["plate"]],
        )
        temporary = receipt.with_suffix(".tmp")
        temporary.write_text(json.dumps(answer), encoding="utf-8")
        temporary.replace(receipt)
    if answer.get("possible") is not True:
        return None
    changes = {k: answer.get(k) for k in PATH_LIMITS}
    if "rotation" in answer:
        changes["rotation"] = answer["rotation"]
    corrected = travel_parameters({**move, **changes})
    if corrected == move:
        return None
    path = composite(parts["subject"], parts["plate"], corrected, cache / "layers", parts.get("occlusion"))
    return path, corrected


def suggest_final_repair(provider, brief, story, media, issues, grids, cache):
    """Preserve a good drawing when the sole remaining issue can be addressed by reblocking one shot."""
    if len(issues) != 1:
        return
    finding = issues[0]
    number = finding["scene"]
    if number not in grids or finding["category"] not in {"visual", "continuity"}:
        return
    shot, source = story["shots"][number - 1], media[number - 1]
    if not source.get("layers") or shot.get("reviewed_path"):
        return
    repair = redirect(provider, brief, shot, source, finding, cache, evidence=grids[number])
    if repair:
        finding["adjusted_path"] = {k: repair[1][k] for k in PATH_LIMITS}
        if shot["cutout"].get("rotation") != repair[1].get("rotation"):
            finding["adjusted_path"]["rotation"] = repair[1].get("rotation", "bank")
