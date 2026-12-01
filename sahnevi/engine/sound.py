"""Mix quiet effects and field ambience below the narration."""

import math
import random
import sys
import wave
from array import array
from pathlib import Path

from .media import command

SHORE_CREDIT = {
    "title": "Water lapping at shore on McClintock Bay",
    "artist": "SoundsLikeYukon",
    "license": "CC0 1.0",
    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
    "source": "https://freesound.org/people/SoundsLikeYukon/sounds/758708/",
    "changes": "Kıyı kaydından otuz saniye seçildi, mono döngü hazırlandı ve anlatımın altına miksaj yapıldı.",
}


def clock_cycle(rate):
    """A pair of short mechanical impacts one half-second apart."""
    cycle = array("h", [0]) * rate
    rng = random.Random(429)
    for offset, frequency in ((0, 1860), (rate // 2, 1390)):
        previous_noise = 0.0
        for n in range(round(.055 * rate)):
            t = n / rate
            noise = rng.uniform(-1, 1)
            click = (noise - previous_noise) * math.exp(-360 * t)
            previous_noise = noise
            ring = math.sin(2 * math.pi * frequency * t) * math.exp(-145 * t)
            sample = (.38 * click + .62 * ring) * min(1, n / 5)
            cycle[offset + n] = round(4300 * sample)
    return cycle


def write_effects(path, story, scenes):
    rate = 16000
    sound = array("h")
    shoreline = array("h")
    cues = [shot.get("sound", "none") for shot in story["shots"]]
    clock_cues = {"clock_start", "clock"}
    ticks = clock_cycle(rate) if clock_cues.intersection(cues) else None
    clock_start = None
    if "shore" in cues:
        track = Path(__file__).with_name("assets") / "shore.ogg"
        shoreline.frombytes(command(["ffmpeg", "-v", "error", "-i", track, "-ac", 1, "-ar", rate, "-f", "s16le", "-"]))
        if sys.byteorder != "little":
            shoreline.byteswap()
        if not shoreline:
            raise ValueError("Kıyı sesi kaydı boş.")
    for i, (cue, timing) in enumerate(zip(cues, scenes, strict=True)):
        count = round(timing["end"] * rate) - len(sound)
        if cue in clock_cues:
            start = len(sound)
            if clock_start is None or cue == "clock_start":
                onset = 0
                if cue == "clock_start":
                    onset = (timing.get("action") or {}).get("target_seconds")
                    if onset is None:
                        onset = timing.get("clock_onset")
                    if onset is None:
                        onset = min(1.4, count / rate * .4)
                clock_start = start + min(count, max(0, round(onset * rate)))
            sound.extend(ticks[(n - clock_start) % rate] if n >= clock_start else 0
                         for n in range(start, start + count))
            continue
        clock_start = None
        if cue == "none":
            sound.extend(array("h", [0]) * count)
            continue
        if cue == "shore":
            start = len(sound)
            fade_in = i == 0 or cues[i - 1] != cue
            fade_out = i + 1 == len(cues) or cues[i + 1] != cue
            for n in range(count):
                gain = min(1, n / (rate * .12) if fade_in else 1,
                           (count - n - 1) / (rate * .25) if fade_out else 1)
                sound.append(round(shoreline[(start + n) % len(shoreline)] * gain))
            continue
        rng = random.Random(1207 + i)
        level = 0.0
        sound_at = (timing.get("action") or {}).get("target_seconds")
        if sound_at is None:
            sound_at = min(1.4, count / rate * 0.4)
        for n in range(count):
            t = n / rate
            env = min(1, t / 0.12, max(0, (count - n) / rate / 0.25))
            noise = rng.uniform(-1, 1)
            level = 0.965 * level + 0.035 * noise
            if cue in {"wind", "room", "rain"}:
                sample = {
                    "wind": 1.3 * level * (0.65 + 0.35 * math.sin(t * 1.7)),
                    "room": 0.3 * level,
                    "rain": 0.24 * noise + 0.4 * level,
                }[cue]
            elif cue == "steps":
                phase = max(0, t - 0.3) % 0.72
                sample = (
                    math.exp(-phase * 28) * (0.3 * noise + math.sin(2 * math.pi * 95 * phase))
                    if 0.3 < t < 2.7
                    else 0
                )
            else:
                phase = t - sound_at
                freq = 840 if cue == "bell" else 520
                fall = 4 if cue == "bell" else 16
                sample = (
                    0
                    if phase < 0
                    else math.exp(-phase * fall) * math.sin(2 * math.pi * (freq * phase + 110 * phase**2))
                )
            sound.append(int(max(-1, min(1, sample)) * 2080 * env))
    extents = []
    offset = 0
    for cue, timing in zip(cues, scenes, strict=True):
        end = round(timing["end"] * rate)
        first = next((i for i in range(offset, end) if sound[i]), None) if cue != "none" else None
        extent = None
        if first is not None:
            last = next(i for i in range(end - 1, first - 1, -1) if sound[i])
            extent = {"kind": "effects", "start": first / rate, "end": (last + 1) / rate}
        extents.append(extent)
        offset = end
    if sys.byteorder != "little":
        sound.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(sound.tobytes())
    return extents
