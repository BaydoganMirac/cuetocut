"""One local, immutable reference per video. Only delivery is under editorial control."""
import hashlib
import json
import os
import subprocess
import tempfile
import wave
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from . import performance, vox_assets as pack
from .voice_match import SilentSpeech

CREDIT = {
    "title": "VoxCPM2 · Sentetik anlatım", "artist": "OpenBMB", "license": "Apache 2.0",
    "source": "https://huggingface.co/ggml-org/VoxCPM2-GGUF",
    "license_url": "https://www.apache.org/licenses/LICENSE-2.0",
    "changes": "Anlatım izinli ses örneğinden bilgisayarda yapay zekâ ile üretildi.",
}
CHATTERBOX_CREDIT = dict(CREDIT, title="Chatterbox Multilingual V3 · Sentetik anlatım", artist="Resemble AI",
                         source="https://huggingface.co/ResembleAI/chatterbox", license="MIT",
                         license_url="https://opensource.org/license/mit")


def credits(performances):
    """Locked audio can come from another engine."""
    engines = {row.get("engine") for row in performances}
    if pack.CHATTERBOX in engines:
        yield CHATTERBOX_CREDIT
    if "voxcpm2-full" in engines:
        yield dict(CREDIT, source="https://huggingface.co/openbmb/VoxCPM2")
    if not engines or engines - {pack.CHATTERBOX, "voxcpm2-full"}:
        yield CREDIT


TONES = {
    "neutral": "Natural everyday conversation, relaxed and clear",
    "curious": "Curious, surprised by a small discovery, a gentle questioning lift",
    "excited": "Breathless anticipation, then a spontaneous outburst of delighted surprise",
    "warm": "Warm and reassuring, speaking gently to a friend",
    "tense": "Quiet tension and anticipation, a careful pause before the reveal",
    "serious": "Calm and firm, clear emphasis on the important warning",
    "sad": "Soft and intimate, deep longing, fragile breaths and poignant pauses",
    "joyful": "A smile in the voice, delighted recognition and genuine relief",
    "awed": "Quiet awe, a moment of disbelief and wonder",
}
CADENCES = {
    "resolve": "Bring the thought to a clear natural finish in this language, gently stress the answer",
    "reflect": "Let the last thought settle, with an unhurried soft release",
    "impact": "Land the final word cleanly and decisively",
    "open": "Leave the feeling unresolved but finish the spoken phrase clearly",
    "loop": "Keep the rhythm flowing naturally into the opening",
}


def direction(tone, cadence=None):
    if tone not in TONES or (cadence is not None and cadence not in CADENCES):
        raise ValueError("Sahnenin ses tonu veya bitişi geçersiz.")
    return TONES[tone] if cadence is None else f"{TONES[tone]}. {CADENCES[cadence]}"


SEED = 747
_current = ContextVar("voxcpm_session", default=None)


def direct(prompt, shot_schema):
    shot_schema["properties"]["delivery"] = {"type": "string", "enum": list(TONES)}
    shot_schema["required"].append("delivery")
    if os.environ.get(pack.FULL):
        prompt += """
For Turkish narration read the entire text aloud mentally. Speak directly to one person.
Prefer concrete verbs, short linked clauses and idiomatic word order. Land the key noun
or verb close to the visible change. Leave a breath between the question and its answer.
Avoid literal translations, presenter clichés, repeated questions and strings of suffixes.
Never introduce a number that the evidence does not support."""
        prompt += """
Write the entire spoken script as a single conversation in the target language before
assigning it to shots. Let each idea lead directly into the next one. Use idiomatic speech,
short clauses and natural punctuation. Do not restart the topic or greet the viewer at a cut.
Read numbers aloud in words unless the creator supplied exact text. Keep acting notes out of speech."""
    return prompt + """
Direct one consistent narrator across the whole film. Choose delivery for EACH shot based on
the spoken meaning, visible event and its place in the story. Let emotion build and resolve.
Keep the same tone when the beat continues. Use excitement only for a genuine peak, serious
for caution, sad for loss, curious for a real question. Respect the creator's requested mood.
Read the sentences as one conversation. Let the delivery follow a real turn in meaning.
Use a transition beat into a strong emotion, and ease back after the peak. Keep one normal
speaking pace across adjacent shots unless the words call for an intentional pause.
Only set the delivery field. Never add performance directions to narration or captions."""


@contextmanager
def session(settings, protect):
    if not settings:
        yield
        return
    data = json.loads(settings)
    if root := os.environ.get(pack.FULL):
        if not pack.service_ready(root, verify=True):
            raise ValueError(f"Tam {pack.engine_name(root)} servisi eksik veya değişmiş. Kendi sesim bölümünde klasörü doğrula.")
        files = {pack.MATCHER: pack.runtime(root) / pack.MATCHER}
    else:
        files = pack.paths(Path(data["folder"]), Path(data["config"]))
        if not pack.ready(files, full=True):
            raise ValueError(pack.PACK_ERROR)
    try:
        sample = protect(Path(data["profile"]).read_bytes(), False)
    except (OSError, ValueError):
        raise ValueError(pack.PROFILE_ERROR) from None
    if hashlib.sha256(sample).hexdigest() != data["pin"]:
        raise ValueError(pack.PROFILE_ERROR)
    speaker = Speaker(files, sample)
    token = _current.set(speaker)
    try:
        yield speaker
    finally:
        _current.reset(token)


def current():
    value = _current.get()
    if value is None:
        raise ValueError(pack.PROFILE_ERROR)
    return value


class Speaker:
    def __init__(self, files, sample):
        self.files = files
        self.sample = sample
        self.pin = hashlib.sha256(sample).hexdigest()
        self.net = None
        self.reference = None
        self.observed = {}
        self.selections = {}

    def cache_key(self, tone, cadence=None):
        return f"vox-v1-{pack.RUNTIME}-{pack.REV}-{SEED}|{self.pin}|{direction(tone, cadence)}"

    def inspect(self, audio):
        import cv2
        key = hashlib.sha256(audio).digest()
        if key in self.observed:
            return self.observed[key]
        try:
            if self.net is None:
                self.net = cv2.dnn.readNetFromONNX(str(self.files[pack.MATCHER]))
            if self.reference is None:
                self.reference = performance.measure(self.net, self.sample)
            take = performance.measure(self.net, audio)
            self.observed[key] = take
            return take
        except SilentSpeech:
            raise
        except (cv2.error, OSError, ValueError, subprocess.SubprocessError):
            raise ValueError("Ses tutarlılığı ölçülemedi. Ses örneğini ve ses paketini denetle.") from None

    def similarity(self, raw):
        take = self.inspect(raw.read_bytes())
        return float(self.reference.vector @ take.vector)

    def report(self, files, previous):
        rows = []
        prior = self.inspect(previous.read_bytes()) if previous else None
        for path in files:
            take = self.inspect(path.read_bytes())
            row = performance.compare(take, self.reference, prior)
            if row["similarity"] < (.32 if take.seconds < 1.6 else .45):
                raise ValueError("Son kurgudaki bir ses kaydı seçilen anlatıcıyla eşleşmedi.")
            row.update(self.selections.get(path.name, {}))
            rows.append(row)
            prior = take
        return rows

    def perform(self, text, tone, raw, cadence, previous):
        """Pick a local take without carrying audio or speaker features into the writing prompt."""
        direction(tone, cadence)
        script = clean_script(text)
        prior = self.inspect(previous.read_bytes()) if previous else None
        best = None
        with tempfile.TemporaryDirectory(prefix="cuetocut-speech-") as tmp:
            scratch = Path(tmp)
            (scratch / "speaker.wav").write_bytes(self.sample)
            for attempt, instruction in enumerate(performance.readings(tone, cadence), 1):
                wav, _ = self.record(scratch, script, instruction)
                if wav is None:
                    continue
                data = wav.read_bytes()
                try:
                    take = self.inspect(data)
                except SilentSpeech:
                    continue
                result = performance.evaluate(take, self.reference, prior)
                if result is None:
                    continue
                rank, retry = result
                if best is None or rank > best[0]:
                    best = rank, data, take, attempt
                if not retry:
                    break
        if best is None:
            raise ValueError("VoxCPM2 aynı anlatıcıyla tutarlı bir geçiş üretemedi. "
                             "Farklı bir sese geçilmedi. Temiz bir ses örneğiyle yeniden dene.")
        _, data, take, choice = best
        raw.write_bytes(data)
        return dict(gain_db=round(performance.gain(take, prior), 2), reading=choice, attempts=attempt)

    def record(self, scratch, script, instruction):
        (scratch / "line.txt").write_text(f"({instruction}){script}", encoding="utf-8")
        wav = scratch / "take.wav"
        wav.unlink(missing_ok=True)
        self._run(scratch)
        try:
            with wave.open(str(wav), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
        except (wave.Error, EOFError, OSError):
            return None, 0
        limit = max(5, len(script.split()) * 1.5)
        if not any(c.isspace() for c in script):
            limit = max(limit, len(script) * .4)
        return (wav if .25 <= duration <= min(45, limit) else None), duration

    def synthesize(self, text, tone, raw, cadence=None):
        direction(tone, cadence)
        script = clean_script(text)
        with tempfile.TemporaryDirectory(prefix="cuetocut-speech-") as tmp:
            scratch = Path(tmp)
            (scratch / "speaker.wav").write_bytes(self.sample)
            for delivery in (tone, "neutral"):
                wav, duration = self.record(scratch, script, direction(delivery, cadence))
                if wav is None:
                    continue
                # Screening, not identity authentication. Short utterances have noisier embeddings.
                score = self.similarity(wav)
                if score >= (.45 if duration >= 1.6 else .32):
                    raw.write_bytes(wav.read_bytes())
                    return delivery, score
                if tone == "neutral":
                    break
        raise ValueError("VoxCPM2 okuması ses örneğiyle yeterince tutarlı değil. "
                         "Müziksiz, temiz bir örnekle yeniden dene. Anlatıcı değiştirilmedi.")

    def _run(self, scratch):
        args = [str(self.files[pack.EXE]), "--offline", "-m", str(self.files[pack.MODEL]),
                "-mm", str(self.files[pack.PROJECTOR]), "--device", "Vulkan0", "-ngl", "20",
                "-t", "4", "-c", "1024", "-b", "512", "-ub", "256", "-s", str(SEED), "--temp", "1.0",
                "--tts-speaker-file", "speaker.wav", "-f", "line.txt", "--output", "take.wav"]
        # Do not pass editor keys, cloud credentials or model overrides to the standalone process.
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
            "PROGRAMDATA", "SYSTEMDRIVE", "VULKAN_SDK"}}
        env.update(HF_HUB_OFFLINE="1", GGML_VK_VISIBLE_DEVICES="0")
        try:
            subprocess.run(args, cwd=scratch, env=env, check=True, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=360,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            raise ValueError("VoxCPM2 çalışmadı. Vulkan sürücüsünü, boş ekran kartı belleğini ve ses paketini denetle.") from None


def clean_script(text):
    script = " ".join(text.translate(str.maketrans("()（）", ",,,,")).split()).strip(", ")
    if not script:
        raise ValueError("VoxCPM2 için okunacak metin gerekli.")
    return script
