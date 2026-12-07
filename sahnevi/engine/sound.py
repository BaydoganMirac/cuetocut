"""Prepare effects, ambience and music for the narration mix."""

import math
import random
import sys
import wave
from array import array
from pathlib import Path

SHORE_CREDIT = {
    "title": "Water lapping at shore on McClintock Bay",
    "artist": "SoundsLikeYukon",
    "license": "CC0 1.0",
    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
    "source": "https://freesound.org/people/SoundsLikeYukon/sounds/758708/",
    "changes": "Kıyı kaydından otuz saniye seçildi, mono döngü hazırlandı ve anlatımın altına miksaj yapıldı.",
}

MUSIC = {
    "calm": ("Overworld (BGM)", "Another Page Studio", "https://opengameart.org/content/overworld-bgm"),
    "reveal": ("Quantum Stone", "Chris Murphy", "https://opengameart.org/content/quantum-stone"),
}


def music_credits(story):
    used = {shot.get("music") for shot in story["shots"]}
    return [
        {"title": title, "artist": artist, "source": source, "role": "sound", "license": "CC0 1.0",
         "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
         "license_proof": "creator_source_page", "license_checked_on": "2026-12-07",
         "changes": "Mono dönüştürüldü, seviyesi ayarlandı ve anlatımın altında kullanıldı."}
        for cue, (title, artist, source) in MUSIC.items() if cue in used
    ]


def read_mono(name, rate):
    from .media import command

    path = Path(__file__).with_name("assets") / name
    samples = array("h", command(["ffmpeg", "-v", "error", "-i", path, "-ac", 1, "-ar", rate, "-f", "s16le", "-"]))
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        raise ValueError(f"Ses kaydı boş: {name}")
    return samples


def write_mono(path, samples, rate):
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(samples.tobytes())


def write_music(path, story, scenes):
    cues = [shot.get("music", "none") for shot in story["shots"]]
    if all(cue == "none" for cue in cues):
        return []
    rate = 32000
    tracks = {cue: read_mono(f"music-{cue}.ogg", rate) for cue in MUSIC if cue in cues}
    music = array("h")
    extents = []
    track_start = 0
    for i, (cue, timing) in enumerate(zip(cues, scenes, strict=True)):
        start, end = len(music), round(timing["end"] * rate)
        if cue == "none":
            music.extend(array("h", [0]) * (end - start))
            continue
        track = tracks[cue]
        fade_in = i == 0 or cues[i - 1] != cue
        fade_out = i + 1 == len(cues) or cues[i + 1] != cue
        if fade_in:
            track_start = start
        fade = rate * .3
        for n in range(start, end):
            gain = min(1, (n - start) / fade if fade_in else 1, (end - n - 1) / fade if fade_out else 1)
            music.append(round(track[(n - track_start) % len(track)] * gain * .18))
        extents.append((i, {"kind": "music", "start": start / rate, "end": end / rate}))
    write_mono(path, music, rate)
    return extents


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
    cues = [shot.get("sound", "none") for shot in story["shots"]]
    clock_cues = {"clock_start", "clock"}
    ticks = clock_cycle(rate) if clock_cues.intersection(cues) else None
    clock_start = None
    shoreline = read_mono("shore.ogg", rate) if "shore" in cues else None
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
    write_mono(path, sound, rate)
    return extents
