"""Opt-in local channel assets. Cloud text never selects a path, a model or an executable."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from uuid import UUID
import wave

CURRENT = ContextVar("channel_studio", default=None)
FULL_3D = ContextVar("hybrid_blender", default=False)
MODELS = {
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
SPEAKERS = ("am_puck", "am_fenrir", "af_heart", "bf_emma", "af_conversational")
VOICE_EDITION = "kokoro-v1.0-directed-3"
COMEDY = """
Write for a rider telling one true story to a friend, in the requested language. Start in a specific
recognizable predicament: the listener should care what happens before hearing a technical term.
Give a component a desire or a grievance, or let a rider's confident prediction backfire. Make the
middle reveal change how the audience feels. Land the real mechanism first. Then pay off an earlier
detail with one unexpected, very short line the same friend might actually say. It must only work
for this topic. Vary the joke. No reusable catchphrases, filler suspense, generic hype, stage
directions, fake dialogue tags, emojis, or lists of definitions. Alternate short reactions with
longer causal sentences. Write contractions, questions, and intentional sentence breaks for the
voice. A safety-critical point must stay precise and sober. Never joke at the expense of a victim
or turn a stunt into advice. The logo is added in post. Never include it in speech or draw it.
For playful explainers, let the narrator rationalize a small mistake. Keep the first setup and
the confession conversational. Give the object a comeback through a visible action or a short
sound, and let the final words answer it. Vary the device. Do not recycle the same plot.
Keep English around 2.25 spoken words per second including the ending. Include a natural breath
before the payoff. Use compact English titles, no more than five words when possible.
"""
SCREEN = """
The channel requested humor and an emotional turn. Check the words the viewer actually hears.
For a playful non-sensitive subject, choose unnatural if it sounds like a manual with a detachable
joke. Choose empty_ending for a generic punchline. Name the weak scene and a concrete rewrite
direction. A valid joke pays off a detail and keeps the causal answer intact. For safety-critical
stories, recognize relief or concern instead of requiring comedy. Do not require hype or stunts.
"""


def local_root():
    return Path(os.environ["LOCALAPPDATA"]) / "CueToCut"


def profile(channel, root):
    try:
        key = str(UUID(str(channel)))
    except ValueError:
        return None
    folder = root / "channel-studio" / key
    path = folder / "profile.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if (
        not isinstance(data, dict)
        or set(data) - {"english_voice", "playful", "wordmark_sha256", "wordmark_rule_sha256"}
        or type(data.get("playful", False)) is not bool
        or data.get("english_voice") not in (None, *SPEAKERS)
    ):
        raise ValueError("Bu kanalın yerel stüdyo tercihlerini denetle.")
    if "wordmark_rule_sha256" in data and (
        "wordmark_sha256" not in data or not isinstance(data["wordmark_rule_sha256"], str)
        or not re.fullmatch("[0-9a-f]{64}", data["wordmark_rule_sha256"])
    ):
        raise ValueError("Kanalın logo kuralı doğrulanamadı. Yerel logo profilini denetle.")
    if "wordmark_sha256" in data:
        mark = folder / "wordmark.png"
        if not mark.is_file() or not 32 <= mark.stat().st_size <= 4 * 1024**2:
            raise ValueError("Kanalın özgün logosu bulunamadı. Logoyu kanal sahibinden iste.")
        image = mark.read_bytes()
        if (
            not image.startswith(b"\x89PNG\r\n\x1a\n")
            or image[12:16] != b"IHDR"
            or not all(0 < int.from_bytes(image[n : n + 4], "big") <= 4096 for n in (16, 20))
            or image[25] != 6
            or hashlib.sha256(image).hexdigest() != data["wordmark_sha256"]
        ):
            raise ValueError("Kanal logosu doğrulanamadı. Özgün şeffaf PNG dosyasını kullan.")
        data["logo"] = image
    return data


@contextmanager
def session(job, root=None):
    from .scene_route import needs_blender

    data = None
    hybrid = job.get("mode") == "hybrid" and job.get("provider") == "codex"
    if hybrid and (root is not None or os.environ.get("LOCALAPPDATA")):
        data = profile(job.get("channel"), root or local_root())
    quality = FULL_3D.set(bool(hybrid and needs_blender(job.get("topic") or "")))
    token = CURRENT.set(data)
    try:
        yield
    finally:
        CURRENT.reset(token)
        FULL_3D.reset(quality)


def speaker():
    return (CURRENT.get() or {}).get("english_voice")


def playful():
    return bool((CURRENT.get() or {}).get("playful"))


def revision():
    """Invalidate unfinished takes when the local direction, voice or artwork changes."""
    data = CURRENT.get() or {}
    if not data:
        return None
    return hashlib.sha256(
        json.dumps([COMEDY if playful() else "", speaker(), VOICE_EDITION, data.get("wordmark_sha256"),
                    data.get("wordmark_rule_sha256")]).encode()
    ).hexdigest()


def artwork_rule(rule):
    """Only the locally bound, unchanged artwork requirement is a finishing check."""
    data = CURRENT.get() or {}
    note = rule.get("note")
    return bool(
        data.get("logo") and rule.get("is_boundary") is True and isinstance(note, str)
        and hashlib.sha256(" ".join(note.split()).encode()).hexdigest() == data.get("wordmark_rule_sha256")
    )


def stage_logo(work):
    asset = (CURRENT.get() or {}).get("logo")
    if asset is None:
        return False
    (work / "wordmark.png").write_bytes(asset)
    return True


def placement(width):
    # Center artwork around 6.7% frame height, above the title and caption safe areas.
    w = round(width * 7 / 60) * 2
    x = round(width * 0.0574)
    y = round(width * 0.12)
    return w, round(width * 0.086), x, y


def overlay(width):
    w, h, x, y = placement(width)
    return (
        f"[logo]scale={w}:{h}:force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:flags=lanczos:out_color_matrix=bt709,format=yuva420p[art];"
        f"[0:v][art]overlay=x={x}:y={y}-h/2:format=yuv420:repeatlast=1[branded]"
    )


class VoiceSetupError(ValueError):
    """Changing a script cannot repair a local voice installation."""


def runtime_import_path(entry):
    # The Windows launcher can give Python an extended drive path. language_tags
    # opens 'json/index.json' with a forward slash, invalid after the extended prefix.
    if isinstance(entry, str) and re.match(r"^\\\\\?\\[A-Za-z]:\\", entry):
        normal = entry[4:]
        if os.path.basename(normal).lower() == "site-packages":
            try:
                if os.path.samefile(normal, entry):
                    return normal
            except OSError:
                pass
    return entry


@lru_cache(maxsize=1)
def synthesizer():
    try:
        original = sys.path
        try:
            if os.name == "nt":
                sys.path = [runtime_import_path(entry) for entry in original]
            from kokoro_onnx import Kokoro
        finally:
            sys.path = original

        folder = local_root() / "models" / "kokoro-v1.0"
        for name, expected in MODELS.items():
            with (folder / name).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise VoiceSetupError("Kanal anlatıcısının model dosyası doğrulanamadı.")
        return Kokoro(*(str(folder / name) for name in MODELS))
    except ImportError as error:
        raise VoiceSetupError("Kanalın İngilizce ses modülü yüklenemedi. Kokoro kurulumunu denetle.") from error
    except OSError as error:
        raise VoiceSetupError(f"Kanalın ses modeli veya telaffuz sözlüğü okunamadı (dosya hatası {error.errno}).") from error


def performance(text):
    """Return spoken tempo, trailing hold in seconds and a small inflection in semitones."""
    line = text.strip()
    if line.endswith(("…", "...")):
        return 0.91, 0.39, -0.45
    if line.endswith("?"):
        return 0.98, 0.31, 0.75
    if line.endswith("!"):
        return 1.08, 0.19, 1.0
    if len(line.split()) <= 5:
        return 0.95, 0.22, -0.60
    return 1.0, 0.10, 0.0


def narrate(text, raw):
    import numpy as np

    speed, rest, semitones = performance(text)
    pitch = 2 ** (semitones / 12)
    actor = speaker()
    synth = synthesizer()
    if actor == "af_conversational":
        # Preserve the native pitch and intra-sentence pauses of this local voice blend.
        actor = .79 * synth.get_voice_style("af_heart") + .21 * synth.get_voice_style("af_bella")
        speed = .94 if len(text.split()) <= 5 else .97 if "…" in text or "..." in text else .997
        pitch = 1.0
        rest = .40 if text.rstrip().endswith(("…", "...")) else .31 if len(text.split()) <= 5 else .18
    samples, rate = synth.create(
        text, voice=actor, speed=speed / pitch, lang="en-gb" if speaker().startswith("b") else "en-us"
    )
    if not np.isfinite(samples).all():
        raise ValueError("İngilizce anlatımda geçersiz örnek.")
    signal = np.flatnonzero(np.abs(samples) > 0.006)
    if not len(signal):
        raise ValueError("Kanal anlatıcısı sessiz kayıt verdi.")
    samples = samples[max(0, signal[0] - round(rate * 0.035)) : signal[-1] + round(rate * 0.060)]
    with wave.open(str(raw), "wb") as out:
        out.setparams((1, 2, round(rate * pitch), 0, "NONE", "NONE"))
        out.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return rest
