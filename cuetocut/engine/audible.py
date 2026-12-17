"""Review critical words on the actual mixed track without using captions as ASR input."""

import re
import subprocess
from pathlib import Path

from . import brief, claims, transcription
from .media import digest, media_scratch
from .quality import read_srt
from .voice import Pronunciations


def terms(text, rules, dictionary):
    known = [rules.get("family"), rules.get("model")]
    if known[0]:
        # Retain a named brand directly before a product family.
        brand = re.search(r"\b([A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,})\s+" + re.escape(known[0]) + r"\b", text)
        if brand and brand[1] not in {"Yeni", "Model", "The", "New"}:
            known.append(brand[1])
    spans = []
    if dictionary.pattern:
        spans.extend(m.span() for m in dictionary.pattern.finditer(text))
    for word in filter(None, known):
        spans.extend(m.span() for m in re.finditer(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text, re.I))
    for match in claims.NUMBER.finditer(text):
        unit = claims.UNIT.match(text, match.end()) or re.compile(
            r"\s*(?:Nm|devirde|santimetreküplük)\b", re.I).match(text, match.end())
        spans.append((match.start(), unit.end() if unit else match.end()))
    for match in claims.SPOKEN.finditer(text):
        unit = claims.UNIT.match(text,match.end())
        if unit:
            spans.append((match.start(),unit.end()))
    previous = -1
    for a,b in sorted(set(spans),key=lambda item:(item[0],-item[1])):
        if a >= previous:
            yield a,b
            previous = b


def canonical(text):
    return " ".join(re.findall(r"\w+", text.replace("İ","i").casefold()))


def numbers(text, language):
    text = re.sub(r"\bdevirde\b", "devir", text, flags=re.I)
    text = re.sub(r"\bsantimetreküplük\b", "santimetreküp", text, flags=re.I)
    return set(claims.values(text, language))


def matches(term, heard, dictionary):
    expected = numbers(term, dictionary.language)
    if expected:
        return expected <= numbers(heard, dictionary.language)
    words = " " + canonical(heard) + " "
    return any(" " + canonical(form) + " " in words for form in (term, dictionary.reading(term)) if canonical(form))


def windows(scenes, captions, dictionary, rules):
    for scene in scenes:
        text = " ".join(scene["narration"].split())
        lines = [c for c in captions if scene["start"]-.002 <= c["start"] < scene["end"]-.002]
        aligned = " ".join(" ".join(c["text"].split()) for c in lines) == text
        for a,b in terms(text, {**brief.collect(text), **rules}, dictionary):
            left, right = scene["start"], scene["end"]
            if aligned:
                i = 0
                for line in lines:
                    j = i + len(" ".join(line["text"].split()))
                    if i <= a < j:
                        left = max(left, line["start"])
                    if i < b <= j:
                        right = min(right, line["end"])
                    i = j + 1
            yield scene, text[a:b], left, right


def review(folder, scenes, language, pronunciation, rules, notify, *, cloud_voice=False):
    dictionary = Pronunciations(pronunciation, language)
    targets = list(windows(scenes, read_srt(folder / "captions.srt"), dictionary, rules))
    if not targets:
        return {"count":0, "status":"no_terms", "pending":[]}
    notify("Son ses kaydındaki isim ve ölçüler denetleniyor", 94)
    status, cues = "compared", []
    try:
        if cloud_voice:
            from .media import ff
            from .remote import transcribe
            for left, right in sorted({(a,b) for _,_,a,b in targets}):
                audio = ff("-ss", str(left), "-i", folder / "video.mp4", "-t", str(right-left),
                           "-vn", "-ac", "1", "-ar", "16000", "-f", "flac", "pipe:1")
                cues.append(dict(start=left, end=right, text=transcribe(audio, language)))
        else:
            model = transcription.model_path()
            if not transcription.model_installed(model) or digest(model) != transcription.MODEL_SHA:
                status = "model_missing"
            else:
                with media_scratch(folder) as temp:
                    cues = transcription.recognize((folder / "video.mp4").resolve(), Path(temp), model, language)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        status = "unavailable"
    pending = []
    for scene, term, left, right in targets:
        # Require evidence from this time range. Numbers in a neighbouring scene cannot clear it.
        heard = " ".join(c["text"] for c in cues
                         if (not cloud_voice or (c["start"],c["end"]) == (left,right))
                         and scene["start"] <= (c["start"]+c["end"])/2 < scene["end"]
                         and min(c["end"], right) - max(c["start"], left) >= min(.15, (right-left)/2))
        if status != "compared" or not matches(term,heard,dictionary):
            pending.append({"scene":scene["number"], "at_ms":round(left*1000), "term":term[:90]})
    return {"count":len(targets), "status":status, "pending":pending[:64]}
