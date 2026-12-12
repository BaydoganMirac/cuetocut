"""Local transcription for user-supplied narration, with measured caption timestamps."""

import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from urllib.request import urlopen

from .. import config, storage
from .media import command, digest, ff, probe
from .quality import read_srt

MODEL_SHA = "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe"
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin"
MODEL_BYTES = 147_951_465


def model_path():
    return Path(
        os.environ.get("STUDIO_WHISPER_MODEL", config.DATA / "models" / "ggml-base.bin")
    ).resolve()


def model_installed(path):
    try:
        info = path.stat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size == MODEL_BYTES


def install_model():
    path = model_path()
    if model_installed(path) and digest(path) == MODEL_SHA:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    storage.require_space(MODEL_BYTES, path=path.parent)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        download = Path(temp) / "download.bin"
        checksum = hashlib.sha256()
        remaining = MODEL_BYTES
        with urlopen(MODEL_URL, timeout=90) as response, download.open("xb") as output:
            while remaining:
                block = response.read(min(1024**2, remaining))
                if not block:
                    raise ValueError("Anlatım modeli indirmesi yarım kaldı. Tekrar dene.")
                output.write(block)
                checksum.update(block)
                remaining -= len(block)
            if response.read(1) or checksum.hexdigest() != MODEL_SHA:
                raise ValueError("Anlatım modeli doğrulanamadı. Tekrar dene.")
        download.replace(path)
    return path


def recognize(path, work, model, language):
    """Decode only the audio stream, with no written script supplied to the recognizer."""
    cli = shutil.which("whisper-cli")
    if cli:
        ff("-i", path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "voice.wav", cwd=work)
        command(
            [
                cli,
                "-m",
                model,
                "-l",
                language,
                "-ng",
                "-t",
                "4",
                "-ml",
                "32",
                "-sow",
                "-osrt",
                "-of",
                "heard",
                "-f",
                "voice.wav",
            ],
            cwd=work,
            timeout=300,
        )
    else:
        try:
            os.link(model, work / "model.bin")
        except OSError:
            storage.require_space(model.stat().st_size, path=work)
            shutil.copyfile(model, work / "model.bin")
        ff(
            "-i",
            path,
            "-vn",
            "-af",
            f"whisper=model=model.bin:language={language}:queue=12:use_gpu=false:destination=heard.srt:format=srt:max_len=32",
            "-f",
            "null",
            "-",
            cwd=work,
        )
    subtitle = work / "heard.srt"
    if not subtitle.is_file() or not subtitle.stat().st_size:
        raise ValueError("Ses kaydında anlaşılır konuşma bulunamadı.")
    return read_srt(subtitle)


def transcript(path, cache, language):
    length = float(probe(path)["format"]["duration"])
    if not 2 <= length <= 180:
        raise ValueError("Anlatım kaydı 2–180 saniye olmalı.")
    result = cache / (digest(path) + "-" + language + "-transcript.json")
    try:
        cached = json.loads(result.read_text(encoding="utf-8"))
        groups = cached["groups"]
        if (cached["duration"] == length and isinstance(groups, list)
                and 3 <= len(groups) <= 6 and all(isinstance(group, list) and group for group in groups)):
            return cached
    except (OSError, ValueError, KeyError, TypeError):
        pass
    model = model_path()
    if not model.is_file() or ("STUDIO_WHISPER_MODEL" not in os.environ and not model_installed(model)):
        raise RuntimeError("Windows’ta Taslak dosyaları bölümünden Anlatım kaydını hazırla seçeneğini kullan.")
    with tempfile.TemporaryDirectory(dir=cache) as t:
        work = Path(t)
        cues = recognize(path, work, model, language)
        if len(cues) < 3:
            raise ValueError("Ses kaydından en az üç ayrı konuşma parçası çıkarılmalı.")
        count = min(6, len(cues))
        groups = [
            cues[round(i * len(cues) / count) : round((i + 1) * len(cues) / count)] for i in range(count)
        ]
        data = {"duration": length, "groups": groups}
        pending = work / "transcript.json"
        pending.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        pending.replace(result)
        return data


def align_script(recorded, script):
    """Keep measured speech times while using a supplied transcript for spelling."""
    cues = [cue for group in recorded["groups"] for cue in group]
    heard = [word for cue in cues for word in cue["text"].split()]
    written = script.split()
    norm = lambda word: re.sub(r"[^\w]", "", word.casefold())
    a = list(map(norm, heard))
    b = list(map(norm, written))
    similarity = difflib.SequenceMatcher(None, " ".join(a), " ".join(b), autojunk=False).ratio()
    if similarity < 0.48 or not written:
        raise ValueError(
            "Yüklenen senaryo ile ses kaydı yeterince uyuşmuyor. Aynı metnin okunduğunu kontrol edin."
        )
    boundaries = [0] * (len(a) + 1)
    for _, start, end, left, right in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if end == start:
            boundaries[start] = right
        else:
            for i in range(start, end + 1):
                boundaries[i] = left + round((i - start) * (right - left) / (end - start))
    boundaries[0] = 0
    boundaries[-1] = len(written)
    groups = []
    offset = 0
    for group in recorded["groups"]:
        aligned = []
        for cue in group:
            end = offset + len(cue["text"].split())
            text = " ".join(written[boundaries[offset] : boundaries[end]])
            if text:
                aligned.append({**cue, "text": text})
            offset = end
        if aligned:
            groups.append(aligned)
    if len(groups) < 3:
        raise ValueError("Ses ve senaryo üç sahneye ayrıştırılamadı.")
    return {**recorded, "groups": groups}
