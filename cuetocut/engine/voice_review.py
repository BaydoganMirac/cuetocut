"""Spoken-script checks and measurements from the isolated narration, before mixing."""

import array
import json
import math
import re
import wave

from . import claims
from .quality import QualityFailure


def check_load(shots, language):
    issues = []
    for number, shot in enumerate(shots, 1):
        for line in claims.sentences(shot["narration"]):
            # A before/after comparison in the same unit is a single idea.
            units = {unit for _, unit in claims.values(line, language) if unit}
            longest = max(len(part.split()) for part in re.split(r"[,;:…—]", line))
            if len(units) < 3 and longest <= 26:
                continue
            reason = (f"Aynı cümlede {len(units)} farklı ölçü birimi var." if len(units) >= 3
                      else f"Durak olmadan {longest} sözcük okunuyor.")
            issues.append(dict(scene=number, category="spoken_load", severity="blocking",
                               detail=f"{reason} Yalnızca bu sahnenin anlatımını kısa cümlelere ayır. "
                                      f"Sayıları, birimleri ve eylem anını koru. {line[:140]}"))
            break
    if issues:
        raise QualityFailure(json.dumps(issues, ensure_ascii=False), category="spoken_load")


def energy(wav, bins_per_second=50):
    """Mean square in uniform bins of the mono signed 16-bit narration track."""
    levels = []
    with wave.open(str(wav), "rb") as inp:
        if inp.getnchannels() != 1 or inp.getsampwidth() != 2:
            return []
        step = max(1, round(inp.getframerate() / bins_per_second))
        while buf := inp.readframes(step):
            samples = array.array("h", buf)
            levels.append(sum(s*s for s in samples) / len(samples))
    return levels


def measure(wav, text, pronunciations, cue_seconds=None):
    """Level and gaps describe a recording, not whether words were pronounced correctly."""
    try:
        levels = energy(wav)
    except (OSError, EOFError, wave.Error):
        return {"status":"unavailable"}
    threshold = max(180**2, max(levels, default=0) * .0025)
    voiced = [i for i, value in enumerate(levels) if value >= threshold]
    if not voiced:
        return {"status":"quiet"}
    start, end = voiced[0], voiced[-1] + 1
    gaps = [(a+1,b) for a,b in zip(voiced,voiced[1:]) if b-a-1 >= 10]
    longest = max(b-a for a,b in zip([start]+[g[1] for g in gaps], [g[0] for g in gaps]+[end]))
    # Use EMA's expanded words (including numerals) when the matching timestamp file exists.
    words = len(pronunciations.reading(text).split())
    source = "script"
    try:
        marks = json.loads(wav.with_suffix(".words.json").read_text(encoding="utf-8"))
        starts = [t for word,t in marks if isinstance(word,str) and any(c.isalnum() for c in word)]
        if (starts and all(type(t) in (int,float) and 0 <= t < len(levels)/50 for t in starts)
                and sorted(starts) == starts):
            words = len(starts)
            source = "whisper" if wav.name.startswith("full-") else "ema"
    except (OSError, ValueError, TypeError):
        pass
    matches = list(pronunciations.pattern.finditer(text)) if pronunciations.pattern else []
    report = dict(status="measured", words=words, word_source=source, words_per_second=round(words*50/(end-start),2),
                  voice_start_ms=start*20, voice_end_ms=end*20, longest_run_ms=longest*20,
                  pauses_ms=[(b-a)*20 for a,b in gaps], dictionary_hits=len(matches))
    if cue_seconds is not None:
        # A 240 ms window near the timed action gives an editor a reproducible listening point.
        i = round(cue_seconds * 50)
        segment = levels[i:i+12] if 0 <= i < end else []
        if segment and sum(segment):
            mean = sum(levels[start:end]) / (end-start)
            report.update(cue_ms=i*20, cue_relative_db=round(10*math.log10(sum(segment)/len(segment)/mean),1))
    return report


def scene(cues, files, pronunciations, fps, origin, cue):
    rows = []
    for start, end, text in cues:
        offset = (start-origin)/fps
        focus = cue-offset if cue is not None and offset <= cue < (end-origin)/fps else None
        report = measure(files[start], text, pronunciations, focus)
        rows.append(dict(start_ms=round(start*1000/fps), end_ms=round(end*1000/fps), **report))
    return rows
