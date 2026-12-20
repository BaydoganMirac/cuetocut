"""Keep captions readable in time and in the encoded picture."""

import math
import re
import subprocess
import unicodedata
from pathlib import Path


READING_SPEED = 20
CAPTION_CONTRAST = 4.5
# Inset percentages match the platform guides in the review player.
CAPTION_INSETS = {"instagram": (6, 14, 6, 35), "tiktok": (8, 12, 18, 32)}
LINEAR_RGB = tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                   for v in (channel / 255 for channel in range(256)))


def character_count(text):
    return len(unicodedata.normalize("NFC", " ".join(text.split())))


class CaptionTimingError(ValueError):
    category = "captions"

    def __init__(self, scene, second):
        minutes, seconds = divmod(int(second), 60)
        super().__init__(f"Sahne {scene}, {minutes:02}:{seconds:02} civarında altyazıyı okumak için yeterli süre yok.")


class CaptionPlacementError(ValueError):
    pass


def fit_caption_cues(cues, scene_end, scene, fps):
    """Use quiet time or delay the next caption by at most a quarter second."""
    fitted = []
    previous_end = 0
    earliest_problem = None
    for start, end, text in cues:
        required = max(1, math.ceil(character_count(text) * fps / READING_SPEED))
        begin = max(start, previous_end)
        finish = max(end, begin + required)
        if not fitted or start >= previous_end:
            earliest_problem = start
        if begin - start > fps // 4 or finish > min(scene_end, end + fps):
            raise CaptionTimingError(scene, earliest_problem / fps)
        fitted.append((begin, finish, text))
        previous_end = finish
    return fitted


def fast_caption_starts(entries):
    return [cue["start"] for cue in entries
            if character_count(cue["text"]) * 1000 > READING_SPEED * round((cue["end"] - cue["start"]) * 1000)]


def caption_mask(script):
    lines = []
    for line in script.splitlines():
        if line.startswith("Dialogue:"):
            fields = line.split(",", 4)
            # A decorative layer must not count as letter or background samples.
            if len(fields) >= 4 and fields[3] == "Bant":
                continue
            if len(fields) < 4 or fields[3] != "Altyazı":
                continue
            line = re.sub(r"\{\\1c&H[0-9A-F]{6}&\}", "", line)
        if line.startswith("Style: Altyazı,"):
            fields = line.split(",")
            fields[3:7] = ["&H00FFFFFF", "&H00FFFFFF", "&H00000000", "&H00000000"]
            line = ",".join(fields)
        lines.append(line)
    return "\n".join(lines) + "\n"


def measured_contrast(pair, width=720, height=1280, *, platform="instagram"):
    row_bytes = width * 3
    if len(pair) != row_bytes * 2 * height:
        raise ValueError("Altyazı karesi okunamadı.")
    letters, background = [], []
    left, top, right, bottom = CAPTION_INSETS[platform]
    first_column = math.ceil(width * left / 100) * 3
    last_column = math.floor(width * (100 - right) / 100) * 3
    first_row = math.ceil(height * top / 100)
    last_row = math.floor(height * (100 - bottom) / 100)
    for row, start in enumerate(range(0, len(pair), row_bytes * 2)):
        for pixel in range(start, start + row_bytes, 3):
            mask = pixel + row_bytes
            green = pair[mask + 1]
            if green >= 225 and pair[mask] >= 225 and pair[mask + 2] >= 225:
                samples = letters
            elif green <= 30 and pair[mask] <= 30 and pair[mask + 2] <= 30:
                samples = background
            else:
                continue
            if not (first_column <= pixel - start < last_column and first_row <= row < last_row):
                raise CaptionPlacementError
            r, g, b = pair[pixel:pixel + 3]
            samples.append(0.2126 * LINEAR_RGB[r] + 0.7152 * LINEAR_RGB[g] + 0.0722 * LINEAR_RGB[b])
    if not letters or not background:
        raise ValueError("Altyazı metni veya zemini ölçülemedi.")
    # Interior pixels and quantiles keep edge antialiasing and codec ringing out of the measurement.
    ink = sorted(letters)[len(letters) // 10]
    plate = sorted(background)[len(background) * 9 // 10]
    return (ink + 0.05) / (plate + 0.05)


def caption_contrast(video, script, cues, *, name="Altyazı kontrastı", platform="instagram"):
    from .media import FPS, command, media_scratch

    count = min(len(cues), 8)
    indices = [round(i * (len(cues) - 1) / max(1, count - 1)) for i in range(count)]
    if not indices:
        return {"name": name, "passed": False, "detail": "Ölçülecek altyazı bulunamadı."}
    lowest = math.inf
    moment = 0.0
    with media_scratch(script.parent) as folder:
        work = Path(folder)
        (work / "mask.ass").write_text(caption_mask(script.read_text(encoding="utf-8-sig")), encoding="utf-8")
        for i in indices:
            start, end = cues[i][:2]
            frame = (start + end - 1) // 2
            timestamp = frame / FPS
            target = max(0, (frame - .25) / FPS)
            seek = ["-ss", f"{target:.6f}"] if target else []
            filters = (f"[0:v]scale=720:1280,setpts=PTS-STARTPTS[video];[1:v]setpts=PTS+{frame},ass=mask.ass,"
                       "setpts=PTS-STARTPTS[mask];[video][mask]hstack[out]")
            try:
                pair = command([
                    "ffmpeg", "-nostdin", "-v", "error", "-filter_complex_threads", "1",
                    *seek, "-i", video.resolve(), "-f", "lavfi", "-i", f"color=0x00ff00:s=720x1280:r={FPS}",
                    "-filter_complex", filters, "-map", "[out]", "-frames:v", "1", "-threads", "1",
                    "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ], cwd=work, timeout=15)
                contrast = measured_contrast(pair, platform=platform)
            except CaptionPlacementError:
                return {"name": name, "passed": False,
                        "measurement": {"at_ms": round(timestamp * 1000), "ratio": None, "outside_safe_area": True},
                        "detail": f"{timestamp:.2f}. saniyedeki altyazı güvenli alanın dışına taşıyor."}
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                return {"name": name, "passed": False,
                        "measurement": {"at_ms": round(timestamp * 1000), "ratio": None},
                        "detail": f"{timestamp:.2f}. saniyedeki altyazı ölçülemedi."}
            if contrast < lowest:
                lowest, moment = contrast, timestamp
    return {"name": name, "passed": lowest >= CAPTION_CONTRAST,
            "measurement": {"at_ms": round(moment * 1000), "ratio": lowest},
            "detail": f"{count} örnek güvenli alanda. En düşük kontrast {moment:.2f}. saniyede {lowest:.2f}:1."}
