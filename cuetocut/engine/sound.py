"""Prepare effects, ambience and music for the narration mix."""

import hashlib
import math
import random
import sys
import wave
from array import array
from pathlib import Path

# Hashes identify the packaged, mono conversions, not the publishers' masters.
ASSETS = {
    "music-calm.ogg":"3da6bfac76851ba4491c3671fa194a4124a7258210364194383f7c806a344205",
    "music-reveal.ogg":"e2fd844e76dfce026d3bae4c2c611db3c0fdfffd34da891b43b8659e917f4e96",
    "shore.ogg":"ab10ca29a25fbdc8abd4c6b0d8b8e07e693c053de659f12a93c838a7b623463e",
}

SHORE_CREDIT = {
    "license_proof": "creator_source_page", "license_checked_on":"2026-12-12",
    "asset_sha256":ASSETS["shore.ogg"],
    "title": "Water lapping at shore on McClintock Bay",
    "artist": "SoundsLikeYukon",
    "license": "CC0 1.0",
    "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
    "source": "https://freesound.org/people/SoundsLikeYukon/sounds/758708/",
    "changes": "Kıyı kaydından otuz saniye seçildi, mono döngü hazırlandı ve anlatımın altına miksaj yapıldı.",
}

RECORDED = {
    "calm": ("Overworld (BGM)", "Another Page Studio", "https://opengameart.org/content/overworld-bgm"),
    "reveal": ("Quantum Stone", "Chris Murphy", "https://opengameart.org/content/quantum-stone"),
}


MUSIC = (*RECORDED, "pulse", "drift")
EFFECTS = ("none", "water", "shore", "wind", "bell", "steps", "rain", "room", "clock_start",
           "clock", "workshop", "wood", "latch", "sweep", "impact", "metal")


def music_credits(story):
    used = {shot.get("music") for shot in story["shots"]}
    return [
        {"title": title, "artist": artist, "source": source, "role": "sound", "license": "CC0 1.0",
         "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
         "license_proof": "creator_source_page", "license_checked_on": "2026-12-12",
         "asset_sha256":ASSETS[f"music-{cue}.ogg"],
         "changes": "Mono dönüştürüldü, seviyesi ayarlandı ve anlatımın altında kullanıldı."}
        for cue, (title, artist, source) in RECORDED.items() if cue in used
    ]


def read_mono(name, rate):
    from .media import command

    path = Path(__file__).with_name("assets") / name
    if name not in ASSETS or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != ASSETS[name]:
        raise ValueError("Paketli ses doğrulanamadı. Windows uygulamasını yeniden kur.")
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


def score(cue, rate):
    """Two original looping parts. Notes ring into the next bar, including at the loop boundary."""
    if cue == "pulse":
        beat = round(rate * .375)
        notes = [45, 57, 64, 60, 48, 55, 62, 64, 41, 53, 60, 64, 43, 55, 62, 59]
        length, rise = .68, .018
    elif cue == "drift":
        beat = round(rate * 1.125)
        notes = [50, 57, 64, 66, 47, 59, 62, 69, 43, 55, 59, 66, 45, 57, 64, 59]
        length, rise = 3.4, .34
    else:
        raise ValueError("Müzik seçimi tanınmadı.")
    mix = array("h", [0]) * (len(notes)*beat)
    for k, note in enumerate(notes):
        step = math.tau * 440 * 2**((note-69)/12) / rate
        amplitude = 5200 if k%4 == 0 else 3200
        for i in range(round(length*rate)):
            t = i/rate
            gain = min(1,t/rise,(length-t)/.06)*math.exp(-3*t/length)
            sample = math.sin(i*step) + .17*math.sin(i*step*2.002)
            pos = (k*beat+i) % len(mix)
            mix[pos] += round(sample*gain*amplitude)
    return mix


def ambient_score(path, scenes):
    """Original stereo bed. Change chords at the actual cuts, resolve after the last action."""
    import numpy as np

    rate = 32000
    bed = np.zeros((round(scenes[-1]["end"]*rate), 2), dtype=np.float32)
    chords = ((38,53,57,60,64), (34,53,57,62,65), (36,52,55,62,64), (33,52,55,60,64))
    for i, scene in enumerate(scenes):
        start, end = (round(scene[k]*rate) for k in ("start","end"))
        tail = min(len(bed), end+rate)
        t = np.arange(tail-start)/rate
        fade = np.minimum(1,t/.48)*np.minimum(1,(len(t)/rate-t)/.96)
        layer = bed[start:tail]
        for j, key in enumerate(chords[i%4]):
            w = math.tau*440*2**((key-69)/12)*t
            for channel, detune in enumerate((.9983,1.0017)):
                phase = w*detune + .05*np.sin(2.9*t+key)
                layer[:,channel] += fade*(np.sin(phase)+.14*np.sin(2*phase+.8))/(j+1)
        beat = scene.get("edit", {}).get("beat", .62*(end-start)/rate)
        for offset, note in ((.08,(74,77,76,69)[i%4]), (beat,74 if i==len(scenes)-1 else 69)):
            p = np.maximum(0,t-offset)
            phase = math.tau*440*2**((note-69)/12)*p
            bell = (.56*np.sin(phase)+.12*np.sin(phase*2.001))*np.minimum(1,p/.02)*np.exp(-p/1.12)
            layer += (bell*np.minimum(1,(len(t)/rate-t)/.4))[:,None]
    for delay in (.143,.276,.411):
        n = round(rate*delay)
        bed[n:] += .1*bed[:-n,::-1]
    bed[-rate:] *= np.linspace(1,0,min(len(bed),rate))[:,None]
    with wave.open(str(path), "wb") as out:
        out.setparams((2,2,rate,0,"NONE","NONE"))
        out.writeframes((bed*680).clip(-32767,32767).astype("<i2").tobytes())
    return [(i, dict(kind="music",start=s["start"],end=s["end"])) for i,s in enumerate(scenes)]


def write_music(path, story, scenes):
    cues = [shot.get("music", "none") for shot in story["shots"]]
    if all(cue == "none" for cue in cues):
        return []
    if story.get("finish") == "studio-v1" and all(cue == "drift" for cue in cues):
        return ambient_score(path, scenes)
    rate = 32000
    tracks = {cue: read_mono(f"music-{cue}.ogg", rate) if cue in RECORDED else score(cue,rate)
              for cue in set(cues) if cue != "none"}
    if "pulse" in tracks and any(scene.get("assembly") for scene in scenes):
        from .mechanical_audio import groove
        tracks["pulse"] = groove(round(scenes[-1]["end"] * rate), rate)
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


def accent(cue, t, noise, level):
    if t < 0:
        return 0
    if cue == "sweep":
        if t >= .38:
            return 0
        return math.sin(math.pi*t/.38)**2 * (2.8*level + .09*noise)
    if t >= .28:
        return 0
    if cue=="impact":
        # A short transient and a damped low resonance with a falling pitch.
        return min(1,t/.002) * (.64*math.sin(math.tau*(116*t-95*t*t))*math.exp(-24*t)
                                +.25*noise*math.exp(-145*t))
    if cue=="metal":
        return min(1,t/.001) * (.46*math.sin(math.tau*938*t)*math.exp(-21*t)
                                +.23*math.sin(math.tau*2260*t)*math.exp(-36*t)
                                +.18*noise*math.exp(-224*t))
    if cue == "wood":
        return min(1,t/.002) * (math.sin(math.tau*313*t) * .6*math.exp(-33*t)
                                + math.sin(math.tau*538*t) * .25*math.exp(-57*t)
                                + noise*.32*math.exp(-170*t))
    # A small spring latch has two transients, followed by a short metallic decay.
    phase = t if t < .072 else t-.072
    pitch = 1510 if t < .072 else 2160
    return min(1,phase/.001) * (noise*.47*math.exp(-210*phase)
                               + math.sin(math.tau*pitch*phase)*.51*math.exp(-80*phase))


def write_effects(path, story, scenes):
    rate = 16000
    sound = array("h")
    cues = [shot.get("sound", "none") for shot in story["shots"]]
    if any(cue not in EFFECTS for cue in cues):
        raise ValueError("Efekt seçimi tanınmadı.")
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
        if timing.get("assembly") and not timing.get("reused_source"):
            from .mechanical_audio import effect
            stem = effect(timing["assembly"], cue, count / rate, rate, comeback=timing.get("comeback"))
            if stem is not None:
                sound.extend(stem)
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
            sound_at = timing.get("effect_onset")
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
            elif cue == "workshop":
                # A continuous low motor and a quieter belt harmonic, not a recording of a product.
                elapsed = len(sound) / rate
                hum = math.sin(math.tau*98*elapsed) + .3*math.sin(math.tau*197*elapsed)
                sample = .08*hum + .43*level
                if i and cues[i-1] == cue:
                    env = min(1, (count-n-1)/rate/.25)
                if i+1 < len(cues) and cues[i+1] == cue:
                    env = 1 if i and cues[i-1] == cue else min(1,t/.12)
            elif cue in {"wood","latch","sweep","impact","metal"}:
                sample = accent(cue, t if cue == "sweep" else t-sound_at, noise, level)
                env = min(1,(count-n-1)/rate/.015)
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
