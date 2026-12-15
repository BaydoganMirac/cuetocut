"""Match-cut alignment for a single visible subject against a uniform background."""

import hashlib
import json
import tempfile
from pathlib import Path
from statistics import median

from .media import command, digest, ff, probe
from .providers import NUMBER, array, generate, obj, unit_box


def portrait_reference(provider, image, shot, cache):
    """Isolate the recurring character so the next drawing can change setting and prop position."""
    signature = json.dumps([provider, digest(image), shot["visual"]], ensure_ascii=False)
    key = hashlib.sha256(signature.encode()).hexdigest()
    target = cache / f"portrait-{key}.png"
    if target.is_file():
        return target
    prompt = """Locate the illustrated character needed in the NEXT shot on this existing picture.
Frame the face, hair and a little clothing for a character-design reference. Exclude handheld props,
other people and background objects as much as possible. Give [left,top,right,bottom] fractions in
the original image with top-left origin. Return [] if the character cannot be identified or is too
small. This is a crop of the supplied image. Next shot description: """
    if provider == "ollama":
        prompt = "Integer boxes on a 0–1000 normalized grid are also accepted. " + prompt
    reply = generate(provider, prompt + shot["visual"], obj(bounds=array(NUMBER)), [image])
    bounds = unit_box(provider, reply.get("bounds"))
    if (
        not isinstance(bounds, list)
        or len(bounds) != 4
        or not all(type(value) in (int, float) and 0 <= value <= 1 for value in bounds)
    ):
        return None
    stream = probe(image)["streams"][0]
    width, height = stream["width"], stream["height"]
    left, top, right, bottom = (
        round(v * n) for v, n in zip(bounds, (width, height, width, height), strict=True)
    )
    if min(right - left, bottom - top) < 24:
        return None
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        cropped = Path(folder) / "character.png"
        ff(
            "-i",
            image,
            "-vf",
            f"crop={right - left}:{bottom - top}:{left}:{top},"
            "scale=384:384:force_original_aspect_ratio=decrease:force_divisible_by=16",
            "-frames:v",
            1,
            cropped,
        )
        cropped.replace(target)
    return target


def remove_printed_border(image, bounds, cache):
    """Trim a verified, narrow printed margin from a generated illustration without stretching its subjects."""
    if (
        not isinstance(bounds, list)
        or len(bounds) != 4
        or not all(type(v) in (int, float) and 0 <= v <= 1 for v in bounds)
    ):
        return None
    left, top, right, bottom = bounds
    if not (0.8 <= right - left <= 1 and 0.8 <= bottom - top <= 1):
        return None
    # Reviewers often trace the literal artwork edge, including the entire width of
    # a picture above its printed footer. The scale/crop below preserves proportions.
    single_strip = (
        (left <= 0.005 and right >= 0.995 and (top <= 0.005 or bottom >= 0.995))
        or (top <= 0.005 and bottom >= 0.995 and (left <= 0.005 or right >= 0.995))
    )
    if (not single_strip and abs((right - left) - (bottom - top)) > 0.025) or min(right - left, bottom - top) > 0.99:
        return None
    key = hashlib.sha256(json.dumps([digest(image), bounds]).encode()).hexdigest()
    target = cache / f"trimmed-{key}.png"
    if not target.is_file():
        with tempfile.TemporaryDirectory(dir=cache) as scratch:
            result = Path(scratch) / "frame.png"
            ff(
                "-i",
                image,
                "-vf",
                f"crop=iw*{right - left}:ih*{bottom - top}:iw*{left}:ih*{top},"
                "scale=480:832:force_original_aspect_ratio=increase,crop=480:832,setsar=1",
                "-frames:v",
                1,
                result,
            )
            result.replace(target)
    return target


def subject_center(path, ending=False):
    width, height = 48, 80
    seek = ["-sseof", "-0.09"] if ending else ["-ss", "0.04"]
    pixels = command(
        [
            "ffmpeg",
            "-v",
            "error",
            *seek,
            "-i",
            path,
            "-frames:v",
            "1",
            "-vf",
            f"scale={width}:{height}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
    )
    if len(pixels) != width * height * 3:
        return None
    points = [pixels[i : i + 3] for i in range(0, len(pixels), 3)]
    border = points[:width] + points[-width:] + points[::width] + points[width - 1 :: width]
    background = [median(p[ch] for p in border) for ch in range(3)]

    def distance(p):
        return max(abs(a - b) for a, b in zip(p, background))

    if median(distance(p) for p in border) > 20:
        return None
    subject = [(i % width, i // width) for i, p in enumerate(points) if distance(p) > 54]
    if not 0.004 * len(points) <= len(subject) <= 0.32 * len(points):
        return None
    return (
        sum(x for x, _ in subject) / len(subject) / width,
        sum(y for _, y in subject) / len(subject) / height,
    )


def match_offset(previous, current):
    old = subject_center(previous, ending=True)
    new = subject_center(current)
    if old is None or new is None:
        return None
    return tuple(max(-0.32, min(0.32, a - b)) for a, b in zip(old, new))


def compact_region(tile, top):
    """Measure one connected, solid foreground shape, away from titles and subtitles."""
    points = []
    previous = None
    for y in range(top, 84):
        row = tile[y]
        left, right = row[0:3], row[-3:]
        if max(abs(a - b) for a, b in zip(left, right)) > 30:
            return None
        background = [(a + b) / 2 for a, b in zip(left, right)]
        active = [
            x for x in range(1, 63) if max(abs(row[x * 3 + c] - background[c]) for c in range(3)) > 80
        ]
        if not active:
            continue
        lo, hi = active[0], active[-1]
        if lo < 2 or hi > 61 or y in (top, 83) or hi - lo + 1 != len(active):
            return None
        if previous and (y != previous[0] + 1 or hi < previous[1] - 1 or lo > previous[2] + 1):
            return None
        previous = (y, lo, hi)
        points.extend((x, y, row[x * 3 : x * 3 + 3]) for x in active)
    if not 18 <= len(points) <= 780:
        return None
    color = [median(p[2][c] for p in points) for c in range(3)]
    x = sum(p[0] + 0.5 for p in points) / len(points) / 64
    y = sum(p[1] + 0.5 for p in points) / len(points) / 112
    return (round(x, 3), round(y, 3)), len(points), color


def sheet_regions(sheet, tops):
    """Read rows of three equal-sized frames. Each row has its own title exclusion."""
    stride = 3 * 64 * 3
    raw = command(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            sheet,
            "-frames:v",
            "1",
            "-vf",
            f"scale=192:{112 * len(tops)}",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    if len(raw) != len(tops) * 112 * stride:
        return []
    rows = []
    for i, top in enumerate(tops):
        regions = []
        for col in range(3):
            start = i * 112 * stride + col * 64 * 3
            tile = [raw[start + y * stride : start + y * stride + 64 * 3] for y in range(112)]
            regions.append(compact_region(tile, top))
        rows.append(regions)
    return rows


def consistent_regions(regions):
    sizes = [r[1] for r in regions]
    colors = [r[2] for r in regions]
    return bool(
        sizes
        and max(sizes) <= min(sizes) * 1.4
        and all(max(band) - min(band) < 30 for band in zip(*colors))
    )


def crown_positions(sheet, rows, selected, columns=3):
    """Measure the broad gold edge in the encoded cylinder detail. Never infer it from the script."""
    if not selected:
        return {}
    width, height = 180, 320
    stride = width * columns * 3
    raw = command(["ffmpeg", "-v", "error", "-i", sheet, "-frames:v", "1",
                   "-vf", f"scale={columns*width}:{rows*height}", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
    if len(raw) != rows * height * stride:
        return {}
    positions = {}
    for row in selected:
        for col in range(columns):
            detected = []
            for y in range(101, 169):
                start = (row * height + y) * stride + (col * width + 91) * 3
                edge = raw[start:start+35*3]
                gold = sum(r > 185 and g > 150 and g - b > 34 and r - b > 66
                           for r, g, b in zip(edge[::3], edge[1::3], edge[2::3]))
                if gold >= 28:
                    detected.append(y)
            if detected and detected[-1] - detected[0] <= 4:
                positions[columns*row+col+1] = (round(435/720, 3), round((median(detected)+.5)/height, 3))
    return positions


def crown_evidence(points):
    """Describe one clear stroke only when the edge is tracked through the entire grid."""
    if set(points) != set(range(1, 10)):
        return ""
    heights = [points[i][1] for i in range(1, 10)]
    change = heights[-1] - heights[0]
    if abs(change) < .06 or any((b - a) * change < -.001 for a, b in zip(heights, heights[1:])):
        return ""
    direction = "down (aşağı)" if change > 0 else "up (yukarı)"
    return (f"\nIn these nine frames the gold top of the piston in the right detail moves {direction} "
            f"relative to the frame. Measured distances from the top in samples 1 to 9: {heights}. "
            "Check against the cylinder walls. The left view shows the same mechanism. "
            "Check the gas, valve or spark independently if required by the spoken line.")


def detail_positions(grid, number, *, cylinder=False):
    """Express the measured positions in the same 1–9 numbering used by the reviewer."""
    if cylinder:
        return crown_positions(grid, 3, range(3))
    tiles = sheet_regions(grid, [19 if number == 1 else 12] * 3)
    regions = [r for row in tiles for r in row]
    visible = [r for r in regions if r is not None]
    if len(visible) < 3 or not consistent_regions(visible):
        return {}
    return {i: r[0] for i, r in enumerate(regions, 1) if r is not None}


def motion_positions(sheet, scenes, cylinders=()):
    """Measure the actual three samples in each shot of a final review sheet."""
    if not any(scene.get("animated") for scene in scenes):
        return {}
    measured = {}
    crowns = crown_positions(sheet, len(scenes), cylinders)
    rows = sheet_regions(sheet, [19 if i == 0 else 12 for i in range(len(scenes))])
    for index, (scene, regions) in enumerate(zip(scenes, rows)):
        if index in cylinders:
            points = [crowns.get(3*index+j) for j in (1,2,3)]
            if scene.get("animated") and None not in points:
                shift = points[-1][1] - points[0][1]
                direction = ["down" if shift > 0 else "up"] if abs(shift) >= .06 else []
                measured[scene["number"]] = {"centres": points, "screen_directions": direction,
                                             "region": "gold piston crown in right-hand detail"}
            continue
        if not scene.get("animated") or None in regions:
            continue
        if consistent_regions(regions):
            points = [r[0] for r in regions]
            trends = []
            for axis, negative, positive in ((0, "left", "right"), (1, "up", "down")):
                a, b, c = (p[axis] for p in points)
                if c - a >= 0.06 and a - 0.02 <= b <= c + 0.02:
                    trends.append(positive)
                elif a - c >= 0.06 and c - 0.02 <= b <= a + 0.02:
                    trends.append(negative)
            measured[scene["number"]] = {"centres": points, "screen_directions": trends}
    return measured
