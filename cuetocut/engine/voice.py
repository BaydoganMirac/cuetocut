import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from .ema_assets import (EMA_FILES, EMA_MODELS_ENV, HYBRID_VOICES, POCKET_REVISION, POCKET_SPEAKERS,
                         cached_ema_files, installed_ema_files)
from .media import ff
from . import voxcpm
from .vox_assets import NARRATOR as VOX

TURKISH_VOICE_CREDIT = {
    "title": "Pocket TTS Turkish",
    "artist": "Wite Tech",
    "license": "CC BY 4.0",
    "source": "https://huggingface.co/wite-tech/pocket-tts-turkish",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
    "changes": "Model kullanılarak Türkçe anlatım sentezlendi.",
}
EMA_VOICE_CREDIT = {
    "title": "EMA Lightning", "artist": "Canberk Aslan", "license": "Apache 2.0",
    "source": "https://huggingface.co/canberkkkkkk/ema-lightning",
    "license_url": "https://www.apache.org/licenses/LICENSE-2.0",
    "changes": "Türkçe anlatım yapay zekâ ile sentezlendi.",
}
TURKISH_VOICES = {"ema": EMA_VOICE_CREDIT, "pocket": TURKISH_VOICE_CREDIT}
TURKISH_VOICES.update({key: dict(TURKISH_VOICE_CREDIT, title="Pocket TTS Turkish · " + HYBRID_VOICES[key].split(" · ")[1])
                       for key in POCKET_SPEAKERS})
CLOUD_VOICE_CREDIT = {
    "title": "Gemini TTS · Kore", "artist": "Google", "license": "Gemini API terms",
    "source": "https://ai.google.dev/gemini-api/docs/speech-generation",
    "license_url": "https://ai.google.dev/gemini-api/terms",
    "changes": "Anlatım yapay zekâ ile sentezlendi.",
}
ENGLISH_VOICE_NEEDED = "İngilizce anlatım için Windows konuşma ayarlarından bir İngilizce ses ekle."

MEASUREMENT = re.compile(
    r"(?<![\w.,])(?P<amount>[+−-]?\d+(?:[.,]\d+)*)[ \t\u00a0\u202f]*"
    r"(?P<unit>N(?:[ \t\u00a0\u202f]*[·⋅])?[ \t\u00a0\u202f]*m|rpm|RPM|hp|"
    r"kW(?:[ \t\u00a0\u202f]*[·⋅])?[ \t\u00a0\u202f]*h|kW|km/h|°[CF])(?![\w/])"
)
TURKISH_MEASUREMENTS = {
    "Nm": "{amount} newton metre", "rpm": "dakikada {amount} devir", "hp": "{amount} beygir gücü",
    "kWh": "{amount} kilovat saat", "kW": "{amount} kilovat", "km/h": "saatte {amount} kilometre",
    "°C": "{amount} santigrat derece", "°F": "{amount} derece Fahrenhayt",
}
ENGLISH_MEASUREMENTS = {
    "Nm": ("newton meter", "newton meters"), "rpm": ("revolution per minute", "revolutions per minute"),
    "hp": ("horsepower", "horsepower"), "kWh": ("kilowatt hour", "kilowatt hours"),
    "kW": ("kilowatt", "kilowatts"), "km/h": ("kilometer per hour", "kilometers per hour"),
    "°C": ("degree Celsius", "degrees Celsius"), "°F": ("degree Fahrenheit", "degrees Fahrenheit"),
}


def spoken_measurements(text, language):
    def reading(match):
        amount, unit = match.group("amount", "unit")
        unit = re.sub(r"[\s·⋅]", "", unit)
        if unit == "RPM":
            unit = "rpm"
        if language == "tr":
            return TURKISH_MEASUREMENTS[unit].format(amount=amount)
        count = 0 if re.fullmatch(r"[+−-]?0*1(?:\.0+)?", amount) else 1
        return f"{amount} {ENGLISH_MEASUREMENTS[unit][count]}"

    return MEASUREMENT.sub(reading, text) if language in ("tr", "en") else text


def keep_measurements_together(text):
    return MEASUREMENT.sub(lambda match: re.sub(r"\s", "\u00a0", match[0]), text)


class Pronunciations:
    def __init__(self, entries, language):
        terms = sorted(((entry["written"], entry["spoken"]) for entry in entries if entry["language"] == language),
                       key=lambda term: len(term[0]), reverse=True)
        patterns = [r"(" + r"\s+".join(re.escape(word) for word in written.split()) + r")" for written, _ in terms]
        self.pattern = re.compile(r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)", re.IGNORECASE) if patterns else None
        self.replacements = tuple(spoken for _, spoken in terms)
        self.language = language

    def reading(self, text):
        if self.pattern:
            text = self.pattern.sub(lambda match: self.replacements[match.lastindex - 1], text)
        return spoken_measurements(text, self.language)

    def keep_together(self, text):
        if self.pattern:
            text = self.pattern.sub(lambda match: re.sub(r"\s", "\u00a0", match[0]), text)
        return keep_measurements_together(text)

    def splits_term(self, text, position):
        return self.pattern is not None and any(m.start() < position < m.end() for m in self.pattern.finditer(text))


def windows_speech(payload, timeout):
    adapter = Path(__file__).with_name("voice.ps1").read_text(encoding="utf-8")
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", adapter],
            input=json.dumps(payload, ensure_ascii=False).encode(), capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(ENGLISH_VOICE_NEEDED) from error
    if result.returncode:
        raise RuntimeError(ENGLISH_VOICE_NEEDED)
    return result.stdout.decode("utf-8-sig").strip()


@lru_cache(maxsize=1)
def windows_english_voice():
    installed = windows_speech({"probe": True}, timeout=7)
    if not installed:
        raise RuntimeError(ENGLISH_VOICE_NEEDED)
    return installed


def turkish_narrator(previous_story=None):
    choice = (previous_story.get("narrator", "pocket") if previous_story is not None
              else os.environ.get("STUDIO_TR_VOICE", "ema"))
    if choice != VOX and choice not in TURKISH_VOICES:
        raise ValueError("Türkçe anlatıcı seçimi tanınmadı.")
    return choice


@lru_cache(maxsize=1)
def ema_voice():
    # Every new EMA instance starts a scheduler thread. Reuse it across edits in the same worker.
    from ema_lightning import EMA

    if not os.environ.get(EMA_MODELS_ENV):
        return EMA(device="cpu")
    files = installed_ema_files() or cached_ema_files(EMA_FILES)
    if not files:
        raise RuntimeError("Türkçe ses modeli doğrulanamadı. Windows’ta Üretim hazırlığı ekranından tekrar indir.")
    # EMA 1.1.2's public constructor always queries the Hub. Use its pinned local loader for verified weights.
    from ema_lightning.api import Frontend, load_acoustic, load_decoder
    from torch import device

    cpu = device("cpu")
    acoustic = load_acoustic(str(files["ema.pt"]), cpu)
    decoder = load_decoder(str(files["decoder.pt"]), cpu)
    return EMA._from_parts(acoustic, decoder, Frontend(acoustic.vocab), cpu)


_speech_worker = ContextVar("speech_worker", default=None)


@contextmanager
def speech_batch():
    """One lazy CPU worker for all uncached lines, never retained across production phases."""
    if os.name != "nt" or os.environ.get("CUETOCUT_DEVICE_RUNTIME") != "1":
        yield
        return
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=1) as worker:
        worker.loaded_voices = set()
        token = _speech_worker.set(worker)
        try:
            yield
        finally:
            _speech_worker.reset(token)


def finish_speech():
    # Assembly continues with visual inspection before the batch scope exits.
    if worker := _speech_worker.get():
        worker.shutdown(wait=True)
        _speech_worker.set(None)


def record_ema(text, raw):
    speech = ema_voice().say(text, seed=0, path=str(raw))
    return [(word.text, float(word.start)) for word in speech.words]


@lru_cache(maxsize=1)
def pocket_voice():
    from pocket_tts_turkish import TurkishTTS
    try:
        return TurkishTTS.from_pretrained(device="cpu", revision=POCKET_REVISION, token=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError("Pocket ses modeli açılamadı. İlk kullanım için bağlantıyı ve boş alanı "
                           "denetle veya Üretim yöntemi ekranından EMA’yı seç.") from exc


def record_pocket(text, raw, narrator):
    from pocket_tts_turkish import save_wav
    model = pocket_voice()
    audio = model.generate(text, voice=POCKET_SPEAKERS[narrator], emotion="sakin", seed=113)
    save_wav(str(raw), audio, model.sample_rate)


def caption_starts(wav, groups, pronunciations=None):
    """Return spoken starts for the printed cards only when all words align to the same recording."""
    receipt = wav.with_suffix(".words.json")
    if len(groups) < 2 or not receipt.is_file():
        return None
    if wav.name.startswith("full-"):
        from .whole_voice import terms
        try:
            words = json.loads(receipt.read_bytes())
            starts, offset = [], 0
            for group in groups:
                tokens = terms(pronunciations.reading(group) if pronunciations else group)
                if not tokens or [w for w, _ in words[offset:offset + len(tokens)]] != tokens:
                    return None
                starts.append(words[offset][1])
                offset += len(tokens)
            if offset == len(words) and all(math.isfinite(t) and t >= 0 for t in starts):
                return starts
        except (OSError, ValueError, TypeError, IndexError):
            pass
        return None
    try:
        from normalizer_tr import Normalizer, NormalizationError
    except ImportError:
        return None

    def token(text):
        text = text.replace("İ", "i").replace("I", "ı").lower()
        return "".join(c for c in text if c.isalnum())

    normalizer = Normalizer()
    try:
        words = json.loads(receipt.read_text(encoding="utf-8"))
        spoken = [(token(w), t) for w, t in words if token(w)]
        offset = 0
        starts = []
        for group in groups:
            text = pronunciations.reading(group) if pronunciations else spoken_measurements(group, "tr")
            reading = normalizer.normalize(text, ambiguity_policy="fallback").normalized_text
            terms = [word for piece in reading.split() if (word := token(piece))]
            segment = spoken[offset:offset + len(terms)]
            if not terms or [word for word, _ in segment] != terms:
                return None
            stamp = segment[0][1]
            if not isinstance(stamp, (int, float)) or not math.isfinite(stamp) or stamp < 0:
                return None
            starts.append(stamp)
            offset += len(terms)
        return starts if offset == len(spoken) else None
    except (OSError, ValueError, TypeError, AttributeError, NormalizationError):
        return None


class Voice:
    def __init__(self, language, cache, narrator=None, pronunciations=()):
        from . import channel_studio
        self.channel_voice = channel_studio.speaker() if language == "en" and narrator not in ("gemini", VOX) else None
        self.language = language
        self.pronunciations = Pronunciations(pronunciations, language)
        self.narrator = (narrator or turkish_narrator()) if language == "tr" or narrator in ("gemini", VOX) else None
        self.speaker = voxcpm.current() if self.narrator == VOX else None
        self.passages = {}
        self.cache = cache / "voice"
        self.cache.mkdir(exist_ok=True)
        self.tts = None
        self.english_voice = None
        self.protected_scene = None
        self.continuity = False
        self.previous = None
        self.locked_link = None

    def voice_link(self):
        return self.locked_link or (self.previous.stem if self.previous else "start")

    def speak(self, text, pace=1.0, *, delivery="neutral", cadence=None):
        text = self.pronunciations.reading(text)
        voice_id = "ema-lightning-1.1.2-s0" if self.narrator == "ema" else "sakin-v2"
        if self.narrator in POCKET_SPEAKERS:
            voice_id = f"pocket-{POCKET_REVISION}-{POCKET_SPEAKERS[self.narrator]}-sakin-113"
        if self.speaker:
            voice_id = self.speaker.cache_key(delivery, cadence)
            if self.continuity:
                voice_id += f"|{voxcpm.performance.EDITION}|{self.voice_link()}"
        elif self.narrator == "gemini":
            from .remote import SPEECH_MODEL
            voice_id = SPEECH_MODEL + "|Kore"
        elif self.channel_voice:
            from .channel_studio import VOICE_EDITION
            voice_id = f"{VOICE_EDITION}|{self.channel_voice}"
        elif self.language == "en" and os.name == "nt":
            self.english_voice = windows_english_voice()
            voice_id = f"windows-english-v1|{self.english_voice}"
        key = hashlib.sha256((self.language + f"|{voice_id}|{pace:.2f}|" + text).encode()).hexdigest()
        output = self.cache / (key + ".wav")
        if not output.exists():
            if self.protected_scene:
                raise RuntimeError(f"Sahne {self.protected_scene} için eski ses kaydı bulunamadı. "
                                   "Özgün ses önbelleğini geri yükle. Yeni ses oluşturulmadı.")
            with tempfile.TemporaryDirectory(dir=self.cache) as staging:
                options = {"delivery": delivery} if self.speaker else {}
                if cadence and self.speaker:
                    options["cadence"] = cadence
                self._synthesize(text, pace, Path(staging), output, **options)
        if self.speaker:
            self.previous = output
            self.locked_link = None
        return output

    def _synthesize(self, text, pace, staging, output, delivery="neutral", cadence=None):
        raw = staging / "raw.wav"
        rest = .12
        marks = None
        gain = ""
        if self.speaker:
            from .metrics import measure
            with measure("voxcpm2"):
                if self.continuity:
                    selected = self.speaker.perform(text, delivery, raw, cadence, self.previous)
                    self.speaker.selections[output.name] = selected
                    gain = f"volume={selected['gain_db']:.2f}dB,"
                else:
                    self.speaker.synthesize(text, delivery, raw, cadence=cadence)
        elif self.narrator == "gemini":
            from .remote import speak
            from .metrics import measure
            with measure("cloud_voice"):
                speak(text, self.language, raw)
        elif self.narrator == "ema" or self.narrator in POCKET_SPEAKERS:
            func = record_ema if self.narrator == "ema" else record_pocket
            args = (text, raw) if self.narrator == "ema" else (text, raw, self.narrator)
            worker = _speech_worker.get()
            if worker:
                from .providers import before_inference
                # A warm worker already owns the model. Requiring a second cold-load
                # allocation between sentences would stall a memory-constrained device.
                if before_inference and func not in worker.loaded_voices:
                    before_inference(speech=True)
                words = worker.submit(func, *args).result()
                worker.loaded_voices.add(func)
            else:
                words = func(*args)
            if words:
                marks = [(word, at / float(f"{pace:.2f}")) for word, at in words]
        elif self.language == "tr":
            from pocket_tts_turkish import TurkishTTS, save_wav

            if self.tts is None:
                self.tts = TurkishTTS.from_pretrained()
            audio = self.tts.generate(text, voice="female_2", emotion="sakin")
            save_wav(str(raw), audio, self.tts.sample_rate)
        elif self.channel_voice:
            from . import channel_studio
            rest = channel_studio.narrate(text, raw)
        elif os.name == "nt":
            windows_speech({"text": text, "path": str(raw.resolve()), "voice": self.english_voice}, timeout=60)
        else:
            exe = shutil.which("espeak-ng") or shutil.which("espeak")
            if not exe:
                raise ValueError("İngilizce ses için espeak-ng kurulmalı.")
            subprocess.run(
                [exe, "-v", "en", "-s", "155", "-w", str(raw), "--stdin"],
                input=text.encode(),
                check=True,
                timeout=60,
            )
        tmp = staging / "ready.wav"
        ff(
            "-i",
            raw,
            "-af",
            f"{gain}atempo={pace:.2f},apad=pad_dur={rest:.2f}",
            "-ar",
            "48000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            tmp,
        )
        if marks:
            staged = staging / "words.json"
            staged.write_text(json.dumps(marks, ensure_ascii=False), encoding="utf-8")
            staged.replace(output.with_suffix(".words.json"))
        os.replace(tmp, output)
