"""Small, dependency-free part of the optional Windows voice pack."""
import array
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import wave
import zipfile
from pathlib import Path

NARRATOR = "voxcpm2"
SESSION = "CUETOCUT_VOX_SESSION"
FULL = "CUETOCUT_VOX_FULL"
PROFILE_ERROR = "Bu işin ses örneği eksik veya değişmiş. Kendi sesim bölümünden aynı kaydı yükle."
PACK_ERROR = "VoxCPM2 dosyaları eksik veya değişmiş. Kendi sesim bölümünden ses paketini hazırla."
REV = "7ea3060b0878d56dc14325b24daadd18de7a943c"
HF = "https://huggingface.co/ggml-org/VoxCPM2-GGUF/resolve/" + REV + "/"
MODEL = "VoxCPM2-Q8_0.gguf"
PROJECTOR = "mmproj-VoxCPM2-BF16.gguf"
MATCHER = "voxceleb_resnet34_LM.onnx"
FILES = {
    MODEL: (HF + MODEL, 1565764064, "b09cd3afab454f23922632fd474aa0d5d667e128e8bf36e81e77ec7e71fac64b"),
    PROJECTOR: (HF + PROJECTOR, 2007741504, "2d0be367461d11e12a8544487491936a8f1d61d70d5313bb25dd50a4693be2ee"),
    MATCHER: ("https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/"
              "f0c48c298fd835726c27956a5d617bad7115627e/" + MATCHER, 26530309,
              "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"),
}
RUNTIME = "llama-b13555-vulkan"
ARCHIVE = ("https://github.com/ggml-org/llama.cpp/releases/download/b13555/llama-b13555-bin-win-vulkan-x64.zip",
           31114028, "8d482a9db274f16121dc71e534a23fcc28285ea3899476c185bcbdb5afca5480")
EXE = "llama-tts.exe"
EXE_HASH = "8a5591766445ea7dc3386ebe58cf9eb2cee4b317ec48a3104d7d0a78502e5e92"


CHATTERBOX = "chatterbox-v3"
CHATTERBOX_FILES = (
    ("weights/t3_mtl23ls_v3.safetensors", 2143989928, "5abca8321ede76f8e61f1cc0d19aea6c946b28871017ce8726f8a69203f05953"),
    ("weights/s3gen.pt", 1057165844, "9b9ff07e60b20c136e2b1b3d7563a24604e8d2c4c267888d1ee929dd0151d2a3"),
    ("weights/ve.pt", 5698626, "4b16d836bc598509860f6fa068165a8bb5e9ac84f05582dfcf278a5a372879f1"),
    ("weights/grapheme_mtl_merged_expanded_v1.json", 69989, "69632f47220a788a52ce2661d096453c5655e9bf25289d89a8d832c46ee07dbf"),
    ("weights/Cangjie5_TC.json", 1920163, "7073fd9de919443ae88e0bd2449917a65fe54898a4413ed1edcc4b67f28bce8c"),
    ("packages/chatterbox/mtl_tts.py", 11721, "936759044e54cffe8c68b91b32e01da0bc032a1e084f769f0403080d86ad153c"),
)


def is_chatterbox(root):
    return bool(root) and Path(root).name.casefold() == CHATTERBOX


def engine_name(root):
    return "Chatterbox V3" if is_chatterbox(root) else "VoxCPM2"


def runtime(root):
    return Path(root).parent / "vox-full" if is_chatterbox(root) else Path(root)


def service_ready(root, *, verify=False):
    """The optional service lives outside the desktop bundle and the GGUF pack."""
    root = Path(root)
    shared = runtime(root)
    python = shared / ("env/Scripts/python.exe" if os.name == "nt" else "env/bin/python")
    try:
        if not (root.is_absolute() and python.is_file() and (root / "tmp").is_dir()):
            return False
        models = CHATTERBOX_FILES if is_chatterbox(root) else (
            ("VoxCPM2/model.safetensors", 4580080592, "f7f964cfa9da23653baec6e6f7750719977ad944ed9f95fe52fe3a620506891d"),
            ("VoxCPM2/audiovae.pth", 376951122, "94b5d51e107e0507d4acc976cfdadb64edd6fd06d1f751dadbf2fd1594274bf1"),
        )
        checks = (
            ("faster-whisper-small/model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
            (MATCHER, *FILES[MATCHER][1:]),
        )
        for directory, files in ((root, models), (shared, checks)):
            for name, size, expected in files:
                item = directory / name
                if item.stat().st_size != size or (verify and digest(item) != expected):
                    return False
        tokenizers = [shared / "faster-whisper-small"]
        if not is_chatterbox(root):
            tokenizers.append(root / "VoxCPM2")
        return all((folder / name).is_file() for name in ("tokenizer.json", "config.json")
                   for folder in tokenizers)
    except OSError:
        return False


def paths(folder, config):
    """An optional local pointer reuses an existing verified GGUF snapshot without copying it."""
    roots = {"models": folder, "tools": folder / RUNTIME, "match": folder}
    if config.is_file() and not (folder / RUNTIME / EXE).is_file():
        try:
            values = json.loads(config.read_text(encoding="utf-8"))
            roots = {key: Path(values[key]) for key in roots}
            if not all(path.is_absolute() for path in roots.values()):
                raise ValueError
        except (OSError, KeyError, TypeError, ValueError):
            raise ValueError(PACK_ERROR) from None
    return {MODEL: roots["models"] / MODEL, PROJECTOR: roots["models"] / PROJECTOR,
            MATCHER: roots["match"] / MATCHER, EXE: roots["tools"] / EXE}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ready(files, *, full=False):
    try:
        for name, (_, size, sha) in FILES.items():
            item = files[name]
            if item.stat().st_size != size or (full and digest(item) != sha):
                return False
        return (files[EXE].with_name("ggml-vulkan.dll").is_file()
                and files[EXE].with_name("mtmd.dll").is_file() and digest(files[EXE]) == EXE_HASH)
    except OSError:
        return False


def install(folder, progress, stopped, download, reserve):
    """Caller holds the model download lock. Stage on the destination volume."""
    folder.mkdir(parents=True, exist_ok=True)
    missing = [(name, spec) for name, spec in FILES.items()
               if not (folder/name).is_file() or digest(folder/name) != spec[2]]
    runtime = folder / RUNTIME
    need_tools = (not all((runtime / name).is_file() for name in (EXE, "ggml-vulkan.dll", "mtmd.dll"))
                  or digest(runtime / EXE) != EXE_HASH)
    total = sum(spec[1] for _, spec in missing) + (ARCHIVE[1] if need_tools else 0)
    if shutil.disk_usage(folder).free < reserve + total + (100 * 1024**2 if need_tools else 0):
        raise ValueError("Ses paketi için üretim diskinde yaklaşık 3,7 GB ek boş alan gerekiyor.")
    done = 0

    def transfer(target, spec):
        nonlocal done
        download(target, *spec, lambda count, size, checking: progress(done + count, total, checking), stopped)
        done += spec[1]

    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        stage = Path(scratch)
        for name, spec in missing:
            transfer(stage / name, spec)
            (stage / name).replace(folder / name)
        if need_tools:
            archive = stage / "runtime.zip"
            transfer(archive, ARCHIVE)
            with zipfile.ZipFile(archive) as z:
                for item in z.infolist():
                    name = Path(item.filename).name
                    if not item.is_dir() and (name == EXE or name.endswith(".dll") or name.startswith("LICENSE")):
                        with z.open(item) as src, (stage / name).open("xb") as dest:
                            shutil.copyfileobj(src, dest)
            if digest(stage / EXE) != EXE_HASH:
                raise ValueError(PACK_ERROR)
            runtime.mkdir(exist_ok=True)
            for item in stage.iterdir():
                if item != archive and item.name != EXE:
                    item.replace(runtime / item.name)
            (stage / EXE).replace(runtime / EXE)


def reference(source, ffmpeg):
    """Decode just one bounded audio stream. Reject silence, badly clipped or overlong input."""
    if not source.is_file() or source.stat().st_size > 64 * 1024**2:
        raise ValueError("En fazla 64 MB büyüklüğünde bir ses kaydı seç.")
    args = [str(ffmpeg), "-nostdin", "-v", "error", "-protocol_whitelist", "file",
            "-format_whitelist", "wav,mp3,mov,ogg,flac,matroska,webm", "-i", str(source.resolve()),
            "-map", "0:a:0", "-vn", "-t", "30.1", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"]
    try:
        raw = subprocess.run(args, capture_output=True, check=True, timeout=25,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Ses okunamadı. FFmpeg kurulumunu ve seçtiğin ses dosyasını kontrol et.") from None
    samples = array.array("h", raw)
    if not 5 * 16000 <= len(samples) <= 30 * 16000:
        raise ValueError("5–30 saniye uzunluğunda, yalnızca senin konuştuğun bir kayıt seç.")
    active = sum(sum(x*x for x in samples[i:i+320]) > 320 * 180**2 for i in range(0, len(samples), 320))
    if active < 150 or active * 320 < .25 * len(samples):
        raise ValueError("Ses çok kısık veya kayıtta çok fazla sessizlik var. Mikrofona yaklaşarak tekrar kaydet.")
    if sum(abs(x) >= 32760 for x in samples) > len(samples) * .01:
        raise ValueError("Mikrofon sesi bozulmuş. Seviyeyi azaltıp tekrar kaydet.")
    result = io.BytesIO()
    with wave.open(result, "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", ""))
        audio.writeframes(raw)
    return result.getvalue()
