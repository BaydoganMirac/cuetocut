"""Fixed-origin, stateless editorial requests. No shell commands or model-generated programs."""
import base64
import io
import json
import os
import wave
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

KEYS = {"claude": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}
LABELS = {"codex":"Codex", "claude":"Claude", "gemini":"Gemini"}
MODELS = {"claude":"claude-sonnet-5-5", "gemini":"gemini-4-hydrogen"}
SPEECH_MODEL = "gemini-3.8-flash-tts"
ENDPOINTS = {"claude":"https://api.anthropic.com/v1/messages",
             "gemini":"https://generativelanguage.googleapis.com/v1beta/interactions"}
MIME = {".jpg":"image/jpeg", ".jpeg":"image/jpeg", ".png":"image/png", ".webp":"image/webp"}
# Only populated by the dedicated production process. Children must not inherit credentials.
_worker_keys = {}


def required_keys(mode, provider):
    return {name for name in KEYS if name == provider or (mode == "cloud" and name == "gemini")}


def clear_worker_keys():
    _worker_keys.clear()


def take_worker_keys():
    clear_worker_keys()
    for name in KEYS:
        if value := os.environ.pop("CUETOCUT_KEY_" + name.upper(), ""):
            _worker_keys[name] = value


def check_worker_keys(mode, provider):
    for name in required_keys(mode,provider):
        if not _worker_keys.get(name):
            raise ValueError(f"{LABELS[name]} için üretim yönteminden API anahtarı ekle.")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post(provider, payload, key=None):
    key = key or _worker_keys.get(provider)
    label = LABELS[provider]
    if not key:
        raise ValueError(f"{label} API anahtarı gerekli. Üretim yöntemini açıp bağlantıyı kontrol et.")
    headers = ({"x-api-key":key, "anthropic-version":"2026-10-21"} if provider == "claude"
               else {"x-goog-api-key":key, "Api-Revision":"2026-05-20"})
    data = json.dumps(payload,ensure_ascii=False, allow_nan=False).encode()
    if len(data) > 24_000_000:
        raise ValueError("İnceleme dosyaları tek istek için çok büyük.")
    request = Request(ENDPOINTS[provider], data=data, headers={"Content-Type":"application/json",**headers})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=150) as response:
            raw = response.read(16_000_001)
        if len(raw) > 16_000_000:
            raise ValueError
        reply = json.loads(raw)
        if not isinstance(reply,dict):
            raise ValueError
        return reply
    except HTTPError as exc:
        exc.close()
        detail = {401:"API anahtarını kontrol et.",403:"Hesabın bu modele erişemiyor.",
                  429:"Kullanım sınırına ulaşıldı."}.get(exc.code,"İstek tamamlanamadı.")
        raise ValueError(f"{label} · HTTP {exc.code} · {detail}") from None
    except (HTTPException, OSError, URLError, ValueError):
        raise ValueError(f"{label} bağlantısını veya yanıtını doğrulayamadık.") from None


def gemini_output(payload, kind, key=None):
    reply = post("gemini", {**payload, "store":False}, key)
    try:
        if reply.get("status") != "completed":
            raise ValueError
        [part] = [item for step in reply["steps"] if step["type"] == "model_output"
                  for item in step["content"] if item["type"] == kind]
        return part
    except (KeyError, TypeError, ValueError):
        raise ValueError("Gemini eksiksiz bir yanıt döndürmedi.") from None


def claude_schema(spec):
    # Constrained decoding does not support all bounds. Check the original schema locally.
    filtered = {k:v for k,v in spec.items() if k not in
                ("minItems","maxItems","minLength","maxLength","minimum","maximum")}
    if "properties" in filtered:
        filtered["properties"] = {k:claude_schema(v) for k,v in filtered["properties"].items()}
    if "items" in filtered:
        filtered["items"] = claude_schema(filtered["items"])
    return filtered


def structured(provider, prompt, schema, images=(), key=None):
    parts = []
    total = 0
    for path in map(Path,images):
        mime = MIME.get(path.suffix.lower())
        total += path.stat().st_size
        if not mime or total > 17_000_000:
            raise ValueError("Görüntü denetimi için dosya biçimini ve boyutunu kontrol et.")
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        if provider == "claude":
            parts.append(dict(type="image",source=dict(type="base64",media_type=mime,data=data)))
        else:
            parts.append(dict(type="image", mime_type=mime, data=data))
    parts.append(dict(type="text",text=prompt))
    try:
        if provider == "claude":
            payload = dict(model=MODELS[provider], max_tokens=8192, messages=[dict(role="user",content=parts)],
                           output_config=dict(format=dict(type="json_schema",schema=claude_schema(schema))))
            reply = post(provider,payload,key)
            if reply.get("stop_reason") != "end_turn":
                raise ValueError("Claude yanıtı tamamlanmadı. Erişimi ve kullanım sınırını kontrol et.")
            blocks = [item["text"] for item in reply["content"] if item["type"] == "text"]
            if len(blocks) != 1:
                raise KeyError
            text = blocks[0]
        elif provider == "gemini":
            payload = dict(model=MODELS[provider],input=parts,
                           response_format=dict(type="text",mime_type="application/json",schema=schema))
            text = gemini_output(payload,"text",key)["text"]
        else:
            raise ValueError("Desteklenmeyen yapay zekâ bağlantısı.")
        return json.loads(text)
    except (TypeError, KeyError, json.JSONDecodeError):
        raise ValueError("Yapay zekâ yanıtı istenen biçimle eşleşmiyor.") from None


def transcribe(audio, language):
    parts = [dict(type="audio", mime_type="audio/flac",data=base64.b64encode(audio).decode("ascii")),
             dict(type="text",text=f"Transcribe verbatim in {language}. Only the words heard. No explanation.")]
    text = gemini_output(dict(model=MODELS["gemini"],input=parts),"text").get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Ses kaydı doğrulanamadı.")
    return text


def speak(text, language, target):
    style = "Speak naturally in Turkish" if language == "tr" else "Speak naturally in English"
    line = dict(type="text",text=text,annotations=[dict(type="speech_metadata",style=style)])
    result = gemini_output(dict(model=SPEECH_MODEL,input=[dict(type="user_input",content=[line])],
                           response_format=dict(type="audio"),
                           generation_config=dict(speech_config=[dict(voice="Kore")])), "audio")
    try:
        data = base64.b64decode(result["data"],validate=True)
        with wave.open(io.BytesIO(data),"rb") as source:
            frames = source.getnframes()
            if (source.getsampwidth()!=2 or source.getnchannels()!=1 or not 8000 <= source.getframerate() <= 96000
                    or not 0 < frames <= 60*source.getframerate() or len(source.readframes(frames)) != 2*frames):
                raise ValueError
    except (KeyError, EOFError, ValueError, TypeError, wave.Error):
        raise ValueError("Gemini seslendirme kaydı eksik veya okunamıyor.") from None
    target.write_bytes(data)
