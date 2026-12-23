"""Windows client. Only the versioned cloud API is required."""

import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import suppress
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from unicodedata import normalize
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
from websockets.sync.client import connect

# The development launcher can run this script directly from the client directory.
if not __package__ and not getattr(sys, "frozen", False) and Path(__file__).resolve().parent.name == "client":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cuetocut.engine import art_direction, director, hyperframes, remote, remotion, source_api, storytelling, vox_assets
from cuetocut.engine.duration import DURATION_CHOICES, DURATION_LIMITS, duration_index
from cuetocut.engine.scene_route import supports_sources, hybrid_topic, wants_3d, mixed_3d, needs_blender, wants_three
from cuetocut.engine.ema_assets import (EMA_FILES, EMA_MODELS_ENV, EMA_REPO, EMA_REVISION, HYBRID_VOICES,
                                       POCKET_SPEAKERS, managed_ema_file)

if __package__:
    from . import archives
    from .comfy_models import (MODELS, PACKAGES, PACKAGE_NAMES, package_selection, Model, ModelSetupError, clean_model_partials, download_size, install_models, missing_models,
                               model_download_lock, model_partials, models_directory)
    from .ffmpeg_tools import WINDOWS_VIDEO_TOOLS, VideoToolsError, install_video_tools, installed_video_tools
    from .local_storage import (PRODUCTION_DISCONNECTED, DeviceBusy, clean_staging, device_path, device_slot, disk_key,
                                estimated_archive_space, file_change_stamp, file_digest, file_identity, job_titles, physical_memory, production_available,
                                production_location, protect, select_production_location, storage_report,
                                windows_idle_seconds, write_local)
    from .python_runtime import DOWNLOAD_BYTES as PYTHON_DOWNLOAD_BYTES, PythonRuntimeError, install_python, installed_python
    from .setup_download import DownloadError, check_stopped, download_checked
    from .storage_move import MOVE_RECORD, mapped_path, move_production, resume_production_move
else:
    import archives
    from comfy_models import (MODELS, PACKAGES, PACKAGE_NAMES, package_selection, Model, ModelSetupError, clean_model_partials, download_size, install_models, missing_models,
                              model_download_lock, model_partials, models_directory)
    from ffmpeg_tools import WINDOWS_VIDEO_TOOLS, VideoToolsError, install_video_tools, installed_video_tools
    from local_storage import (PRODUCTION_DISCONNECTED, DeviceBusy, clean_staging, device_path, device_slot, disk_key,
                               estimated_archive_space, file_change_stamp, file_digest, file_identity, job_titles, physical_memory, production_available,
                               production_location, protect, select_production_location, storage_report,
                               windows_idle_seconds, write_local)
    from python_runtime import DOWNLOAD_BYTES as PYTHON_DOWNLOAD_BYTES, PythonRuntimeError, install_python, installed_python
    from setup_download import DownloadError, check_stopped, download_checked
    from storage_move import MOVE_RECORD, mapped_path, move_production, resume_production_move


BLOCK = 512 * 1024
DEVICE_API = 1
PLAYBACK_API = 1
VERSION_FILES = archives.VERSION_FILES
JOB_LIMIT = 3450
# Finishing has its own bounded window. It cannot be used for another production attempt.
FINISH_SECONDS = 900
VIDEO_VERIFICATION_FAILED = "Video doğrulanamadı"
VIDEO_VERIFICATION_DETAIL = "Video kalite kaydıyla eşleşmedi veya okunamadı. Üretim dosyaları bu bilgisayarda saklandı."
PUBLICATION_VERIFICATION_DETAIL = "Bir yayın dosyası eksik veya kalite kaydıyla eşleşmedi. Üretim dosyaları bu bilgisayarda saklandı."
LOCAL_SYNC_PROBLEM = "sync-problem.txt"
VISUAL_CLEANUP_PENDING = "comfy-cleanup.json"
VISUAL_CLEANUP_RETRY_SECONDS = 30
FREE_MEMORY_RESERVE = 1024**3
IDLE_WORK_MINUTES = 5
WORK_MODE_RECORDS = {"automatic": b"automatic\n", "idle": b"idle\n", "playback": b"playback-only\n"}
STUDIO_METHODS = {"local": ("local", None), **{
    f"{mode}:{provider}": (mode, provider)
    for mode in ("hybrid", "cloud") for provider in remote.LABELS
}}
PAUSED_WORK_MODE_PREFIX = b"paused\n"
DEVICE_STATUS_RETRY_SECONDS = 10
SETUP_PROBE_RETRY_SECONDS = 300
PREPARATION_STOPPED = "Hazırlık durduruldu. Hazır olduğunda yeniden başlatabilirsin."
# Cloud compares devices that have requested work within the last 12 seconds.
IDLE_JOB_POLL_SECONDS = 6
LOCAL_START_RETRY_SECONDS = 30
LOCAL_START_REJECTED = frozenset({401, 403, 409, 422})
PLAYBACK_RETRY_MIN_SECONDS = 2
PLAYBACK_RETRY_MAX_SECONDS = 20
GRAPHICS_MEMORY_HEADER = "X-CueToCut-Graphics-Free-MiB"
COMFYUI_PORTS = (8188, 8000)
WINDOWS_INSTALLATION = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CueToCut"
WINDOWS_STARTUP = r"Software\Microsoft\Windows\CurrentVersion\Run"
WINDOWS_PYTHON = r"Software\Python\PythonCore"
STARTUP_OPTION = "--sign-in"
PAIRING_CODE = re.compile(r"[A-HJ-NP-Z2-9]{12}")
WINDOWS_VERSION = r"[0-9]{1,4}(?:\.[0-9]{1,4}){2}"
RELEASES_PAGE = "https://github.com/BaydoganMirac/cuetocut/releases"
CHANGELOG_PAGE = "https://github.com/BaydoganMirac/cuetocut/blob/main/CHANGELOG.md"
JOB_HEADERS = {"X-CueToCut-Idea-Availability": "1", "X-CueToCut-Extended-Studio": "1",
               "X-CueToCut-Related-Ideas": "1", "X-CueToCut-Script-Input": "1", "X-CueToCut-Draft-Media": "1",
               "X-CueToCut-Continue-Job": "1", "X-CueToCut-Idea-Performance": "1", "X-CueToCut-Idea-TikTok": "1",
               "X-CueToCut-Scene-Locks": "1",
               "X-CueToCut-Post-Example-Guidance": "1", "X-CueToCut-Pronunciations": "1",
               "X-CueToCut-Channel-Boundaries": "1", "Content-Type": "application/json"}
PRODUCTION_LANGUAGE_HEADER = "X-CueToCut-Production-Languages"
EDIT_HEADER = "X-CueToCut-Existing-Media"
RECORDED_VOICE_HEADER = "X-CueToCut-Recorded-Voice-Ready"
LOCAL_MEDIA = {".jpg": "image", ".jpeg": "image", ".png": "image", ".webp": "image", ".mp4": "video",
               ".wav": "audio", ".mp3": "audio", ".m4a": "audio"}
MEDIA_FILE_TYPES = [("Görsel, ses veya video", " ".join("*" + suffix for suffix in LOCAL_MEDIA))]
DRAFT_MEDIA_PLANNED = "Dosyaları değiştirmek için Cloud’da Planı kaldır düğmesini seç. Ardından bu listeyi yenile."
VISUAL_SOURCES = {
    "google_images": ("Google Görseller", "Serper hesabındaki anahtarla fotoğraf adaylarını ara.", "https://serper.dev/"),
    "youtube": ("YouTube", "YouTube Data API anahtarıyla video adaylarını ve lisans bilgilerini ara.",
                "https://developers.google.com/youtube/data/getting-started"),
}
LOCAL_GENRES = {"fiction": "Öykü", "factual": "Bilgilendirici"}


def suggested_genre(topic):
    """Suggest research for explicit questions, keeping fiction requests in story mode."""
    text = topic.translate(str.maketrans("İIıŞşÇçÜüÖöĞğ", "iiissccuuoogg")).lower()
    if re.search(r"\b(?:masal\w*|kurgu\w*|oyku\w*|hayali|fiction\w*|fairy tale|short story)\b", text):
        return "fiction"
    if wants_3d(topic) or wants_three(topic) or storytelling.list_size(topic):
        return "factual"
    return "factual" if re.search(r"\b(?:nedir|nasil|neden|ne zaman|kac|gercek(?:ler)?|teknik|ozellikleri(?:ni)?|karsilastir\w*|tarihcesi\w*|bilgiler\w*|belgesel|how|why|what is|facts?|specifications?|specs|explainer|documentary)\b", text) else "fiction"


LOCAL_STYLES = {"auto": "Stüdyo seçsin", "gouache": "Guaj illüstrasyon", "cinema": "Sinematik gerçekçilik",
                "documentary": "Belgesel", "ink": "Mürekkep çizim", "clay": "Kil animasyonu", "technical": "Teknik şema",
                "collage": "Editoryal kolaj", "pastel": "Yumuşak pastel", "retro": "Retro baskı", "noir": "Siyah beyaz",
                **{k: v.title for k, v in art_direction.LOOKS.items()}}
SETUP_NAMES = {"engine": "Üretim bileşenleri", "ffmpeg": "Video araçları", "disk": "Depolama", "memory": "Boş bellek",
               "writer": "Konu ve senaryo", "graphics": "Görsel ve hareket", "voice": "Türkçe anlatım", "voice_en": "İngilizce anlatım"}
SETUP_GUIDANCE = {
    "python": "Windows’ta Python’u kur.",
    "engine": "Windows’ta üretim bileşenlerini kur.",
    "ffmpeg": "Windows’ta video araçlarını kur.",
    "disk": "Üretim diskinde yer aç.",
    "ollama": "Windows’ta Ollama’yı kur ve aç.",
    "pull-writer": "Windows’ta yazım modelini indir.",
    "comfy": "Windows’ta ComfyUI’ı aç.",
    "comfy-gpu": "ComfyUI’ı ekran kartıyla aç.",
    "comfy-update": "Windows’ta ComfyUI’ı güncelle.",
    "comfy-models": "Windows’ta görsel ve hareket modellerini indir.",
    "pull-voice": "Windows’ta Türkçe ses modelini indir.",
    "windows-speech": "Windows konuşma ayarlarından İngilizce ses ekle.",
    "guide": "Windows’ta Üretim hazırlığından kurulum kılavuzunu aç.",
}
PROBE_PROBLEMS = {
    "python_missing": (f"Python’u kur ile yaklaşık {PYTHON_DOWNLOAD_BYTES / 10**6:.0f} MB indirilir. "
                       "Daha önce kurduysan Yeniden denetle’yi seç."),
    "engine_missing": "Python hazır. Video ve ses için gereken üretim bileşenlerini kur.",
    "package_incomplete": "Bu pakette üretim bileşenleri bulunamadı. Güncel CueToCut paketini indir.",
    "probe_timeout": "Hazırlık denetimi zamanında yanıt vermedi. Üretim araçlarının çalıştığını kontrol et.",
    "probe_exit": "Hazırlık denetimi tamamlanamadı. Üretim bileşenlerini yeniden kurup tekrar denetle.",
    "probe_start": "Hazırlık denetimi başlatılamadı. Python kurulumunu kontrol et.",
    "probe_response": "Hazırlık sonucu okunamadı. Güncel CueToCut ile yeniden denetle.",
}


def presentation_edit(job):
    comments = job.get("comments")
    return bool(job.get("kind") == "revise" and comments and
                all(comment.get("channel") in ("captions", "sound") for comment in comments))


def setup_route(report, existing, choice="auto"):
    """Report known model sizes separately from tools, temporary storage and project files."""
    report = report or {}
    checks = report.get("checks", {})
    graphics = checks.get("graphics", {})
    package, missing_files = package_selection(graphics, choice)
    if not existing and graphics.get("action") == "comfy-models" and graphics.get("recommended"):
        if package == "edit":
            checks = {**checks, "graphics": {**graphics, "action": None, "missing": [],
                      "detail": graphics["recommendation"] + " İstersen yukarıdan bir paket seç."}}
        else:
            detail = (f"{PACKAGE_NAMES[package]} · {len(missing_files)} dosya eksik." if missing_files
                      else f"{PACKAGE_NAMES[package]} paketi kurulu. Tüm üretim için diğer paketi de hazırla.")
            device = graphics["detail"].partition("\n")[2]
            checks = {**checks, "graphics": {**graphics, "missing": missing_files, "ready": not missing_files,
                      "action": "comfy-models" if missing_files else None, "detail": detail + "\n" + device}}
    if existing:
        checks = {key: value for key, value in checks.items() if key != "graphics"}
    languages = report.get("edit_languages" if existing else "production_languages") or ()
    recording = report.get("edit_recording" if existing else "recorded_voice_ready")
    blocked = any(not checks[key]["ready"] for key in ("disk", "memory") if key in checks)
    ready = bool(languages or recording) and not blocked
    voices = [name for code, name in (("tr", "Türkçe"), ("en", "İngilizce")) if code in languages]
    if recording:
        voices.append("ses kaydı")
    state = "Hazır · " + ", ".join(voices) if ready else ("Hazırlık gerekiyor" if report else "Denetleniyor…")
    if blocked:
        state = report["message"]
    writer = checks.get("writer", {})
    graphics = checks.get("graphics", {})
    standard_writer = writer.get("model", "qwen3.5:4b") == "qwen3.5:4b"
    voice_bytes = sum(size for size, _ in EMA_FILES.values())
    base = ((writer.get("model_bytes") or 4_000_000_000) if standard_writer else 0) + voice_bytes
    total = base + (0 if existing else sum(model.size for model in PACKAGES.get(package, ())))
    unknown = not standard_writer or not writer or (not writer.get("ready") and not writer.get("model"))
    missing = 0 if writer.get("ready") else base - voice_bytes
    if not checks.get("voice", {}).get("ready"):
        missing += voice_bytes
    if not existing and package != "edit" and not graphics.get("ready"):
        names = graphics.get("missing", ())
        known = {"models/" + model.path: model.size for model in MODELS}
        if names and set(names) <= known.keys():
            missing += sum(known[path] for path in set(names))
        else:
            unknown = True
    size = f"Türkçe model paketi ≈ {total / 1e9:.2f} GB" if standard_writer else "Özel yazım modeli"
    if unknown:
        size += " · Kalan indirme denetimden sonra belli olur"
    elif missing:
        size += f" · Eksik modeller ≈ {missing / 1e9:.2f} GB"
    else:
        size += " · Modeller kurulu"
    return {"ready": ready, "message": state, "checks": checks, "size": size}


def channel_style(channel):
    value = channel.get("default_style")
    if value == "full3d":
        return "technical"
    return value if isinstance(value, str) and value in LOCAL_STYLES else "auto"


def pending_setup_check(checks):
    disk = checks.get("disk", {})
    if disk.get("ready") is False and disk.get("action") == "disk":
        return "disk"
    return next((key for key in SETUP_NAMES if key in checks and not checks[key]["ready"]), None)


def preparation_message(checks, fallback):
    action = checks.get(pending_setup_check(checks), {}).get("action")
    guidance = SETUP_GUIDANCE.get(action)
    if not guidance:
        return fallback
    ideas_ready = action != "disk" and checks.get("writer", {}).get("ready")
    return ("Fikirler için hazır. " if ideas_ready else "") + guidance


def preparation_selection(checks, selected, previous_checks, ready):
    if selected in checks and (not checks[selected]["ready"] or previous_checks.get(selected, {}).get("ready")):
        return selected
    if not ready and (pending := pending_setup_check(checks)):
        return pending
    return selected if selected in checks else next((key for key in SETUP_NAMES if key in checks), None)


def preparation_app_shortcut(names):
    if os.name != "nt":
        return None
    for folder in ("APPDATA", "PROGRAMDATA"):
        base = Path(os.environ.get(folder, ""))
        if not base.is_absolute():
            continue
        programs = base / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for name in names:
            for shortcut in (programs / f"{name}.lnk", programs / name / f"{name}.lnk"):
                if shortcut.is_file():
                    return shortcut
    return None


def registered_python_paths():
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, WINDOWS_PYTHON, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                versions = []
                for index in range(winreg.QueryInfoKey(key)[0]):
                    tag = winreg.EnumKey(key, index)
                    if match := re.fullmatch(r"(\d+)\.(\d+)(?:-64)?", tag):
                        version = tuple(map(int, match.groups()))
                        if version >= (3, 12):
                            versions.append((version, tag))
                for _, tag in sorted(versions, reverse=True):
                    try:
                        with winreg.OpenKey(key, tag + r"\InstallPath") as install:
                            try:
                                yield winreg.QueryValueEx(install, "ExecutablePath")[0]
                            except FileNotFoundError:
                                folder = winreg.QueryValueEx(install, "")[0]
                                if isinstance(folder, str) and folder:
                                    yield str(Path(folder) / "python.exe")
                    except OSError:
                        continue
        except OSError:
            continue


def find_windows_python():
    check = ("import sys, sysconfig; "
             "sys.exit(not (sys.version_info >= (3, 12) and sysconfig.get_platform() == 'win-amd64'))")
    seen = set()
    for candidate in chain((shutil.which("python"),), registered_python_paths()):
        if not isinstance(candidate, str) or not candidate:
            continue
        path = Path(candidate)
        key = os.path.normcase(candidate)
        if key in seen or not path.is_absolute() or any(part.casefold() == "windowsapps" for part in path.parts):
            continue
        seen.add(key)
        try:
            if not path.is_file():
                continue
            result = subprocess.run([str(path), "-I", "-S", "-c", check], timeout=5, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode == 0:
                return str(path)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    return None


def app_version():
    if getattr(sys, "frozen", False):
        try:
            value = (Path(sys._MEIPASS) / "CueToCut.version").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            return "unknown"
        if re.fullmatch(WINDOWS_VERSION, value):
            return value
        return "unknown"
    return "development"


def support_report(readiness, *, paired, connected, producing):
    # Only fixed identifiers and locally measured values are exported.
    # Readiness descriptions and runtime output may contain local paths.
    readiness = readiness or {}
    checks = readiness.get("checks", {})
    windows = sys.getwindowsversion() if os.name == "nt" else None
    report = {
        "report_version": 1,
        "cuetocut_version": app_version(),
        "windows_build": windows.build if windows else None,
        "application_bits": 64 if sys.maxsize > 2**32 else 32,
        "connection": "connected" if connected else "offline" if paired else "unpaired",
        "production_active": producing,
        "readiness": {
            name: {True: "ready", False: "needs_attention"}.get(checks.get(name, {}).get("ready"), "unchecked")
            for name in SETUP_NAMES
        },
        "probe_problem": next((name for name in PROBE_PROBLEMS if readiness.get("problem") == name), None),
    }
    graphics = checks.get("graphics", {})
    graphics_problem = graphics.get("problem")
    if graphics_problem in ("workflow_check", "workflow_incompatible", "cpu_mode", "device_unverified"):
        report["graphics_problem"] = graphics_problem
    missing = graphics.get("missing")
    if isinstance(missing, list) and missing:
        try:
            report["missing_visual_models"] = [model.path.rsplit("/", 1)[-1] for model in missing_models(missing)]
        except (ModelSetupError, TypeError):
            pass
    return report


class CloudError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class CloudCompatibilityError(CloudError):
    pass


@dataclass(frozen=True)
class WindowsRelease:
    version: str
    page: str
    notes: str
    download: str
    filename: str
    size: int | None
    sha256: str | None


def latest_windows_release(*, portable, before=None):
    connection = http.client.HTTPSConnection("api.github.com", timeout=6)
    try:
        connection.request("GET", "/repos/BaydoganMirac/cuetocut/releases?per_page=20",
                           headers={"Accept": "application/vnd.github.text+json", "User-Agent": "CueToCut-Windows"})
        response = connection.getresponse()
        if response.status != 200:
            raise CloudError("Güncelleme denetlenemedi. Biraz sonra tekrar dene.")
        raw = response.read(600_001)
        releases = json.loads(raw) if len(raw) <= 600_000 else None
        if not isinstance(releases, list):
            raise ValueError("Invalid release list")
    except (OSError, ValueError, http.client.HTTPException):
        raise CloudError("Güncelleme denetlenemedi. İnternet bağlantını kontrol edip tekrar dene.") from None
    finally:
        connection.close()

    cutoff = tuple(map(int, before.split("."))) if before is not None else None
    candidates = []
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not True:
            continue
        tag = release.get("tag_name")
        match = re.fullmatch(rf"v({WINDOWS_VERSION})-preview", tag) if isinstance(tag, str) else None
        assets = release.get("assets")
        if not match or not isinstance(assets, list):
            continue
        version = match[1]
        if cutoff is not None and tuple(map(int, version.split("."))) >= cutoff:
            continue
        package = f"CueToCut-Portable-{version}-x64.zip" if portable else f"CueToCut-Setup-{version}-x64.exe"
        uploaded = {asset["name"]: asset for asset in assets if isinstance(asset, dict) and asset.get("state") == "uploaded"
                    and isinstance(asset.get("name"), str) and type(asset.get("size")) is int and asset["size"] > 0}
        if package not in uploaded or package + ".sha256" not in uploaded:
            continue
        asset = uploaded[package]
        digest = asset.get("digest")
        checksum = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", digest) if isinstance(digest, str) else None
        if not checksum:
            continue
        notes = release.get("body_text")
        candidates.append(WindowsRelease(
            version, f"{RELEASES_PAGE}/tag/{tag}", notes.strip() if isinstance(notes, str) else "",
            f"{RELEASES_PAGE}/download/{tag}/{package}", package,
            asset["size"], checksum[1].lower(),
        ))
    if not candidates:
        raise CloudError("Şu anda uygun bir Windows önizlemesi bulunamadı. Sürüm sayfasını aç veya daha sonra tekrar dene.")
    return max(candidates, key=lambda candidate: tuple(map(int, candidate.version.split("."))))


def verify_windows_package(path, release):
    if release.size is None or release.sha256 is None:
        raise CloudError("Bu paket için doğrulama bilgisi bulunamadı.")
    try:
        with path.open("rb") as stream:
            if os.fstat(stream.fileno()).st_size != release.size:
                raise CloudError("Dosyanın boyutu yayımlanan paketle eşleşmiyor. İndirmeyi kontrol et veya dosyayı yeniden indir.")
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        raise CloudError("Dosya okunamadı. İndirilen paketi yeniden seç.") from None
    if digest != release.sha256:
        raise CloudError("Dosyanın içeriği yayımlanan paketle eşleşmiyor. Paketi yeniden indir.")


def windows_publisher_check(path):
    """Report Windows' trust result independently of the release digest. Never execute the selected file."""
    if path.suffix.lower() != ".exe":
        return "ZIP’in içindeki uygulamanın imzası denetlenmedi.", False
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run(
            [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
             "$ErrorActionPreference='Stop'; (Get-AuthenticodeSignature -LiteralPath $env:CUETOCUT_SETUP_CHECK).Status.ToString()"],
            env={**os.environ, "PSModulePath":str(shell.parent / "Modules"),
                 "CUETOCUT_SETUP_CHECK":str(path.resolve())}, capture_output=True,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), check=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        raise CloudError("Windows imzayı denetleyemedi. Dosyanın özelliklerinden dijital imzayı kontrol et.") from None
    status = result.stdout.strip()
    if status == b"Valid":
        return "Windows dosyanın imzasını geçerli buldu.", True
    if status == b"NotSigned":
        return "Bu önizleme imzasız. Windows yayıncıyı doğrulayamıyor.", False
    raise CloudError("Windows bu dosyanın imzasını doğrulamadı. Kurulumu durdur ve sürüm kaynağını kontrol et.")


def download_windows_package(folder, release, progress, stopped):
    if release.size is None or release.sha256 is None:
        raise CloudError("Bu paket için doğrulama bilgisi bulunamadı. Sürüm sayfasını aç.")
    destination = folder / release.filename
    try:
        if destination.exists():
            raise FileExistsError(destination)
        if shutil.disk_usage(folder).free < release.size:
            raise CloudError("Bu diskte paket için yeterli boş alan yok. Başka bir klasör seç.")
        with tempfile.TemporaryDirectory(prefix=".cuetocut-", dir=folder) as temporary:
            staging = Path(temporary) / "package.part"
            download_checked(staging, release.download, release.size, release.sha256, progress, stopped)
            if os.name == "nt":
                try:
                    Path(str(staging) + ":Zone.Identifier").write_bytes(
                        f"[ZoneTransfer]\r\nZoneId=3\r\nHostUrl={release.download}\r\n".encode("ascii")
                    )
                except OSError:
                    raise CloudError("Windows güvenlik bilgisini bu klasöre yazamadı. Başka bir klasör seç veya sürüm sayfasını aç.") from None
            check_stopped(stopped)
            if os.name == "nt":
                staging.rename(destination)
            else:
                os.link(staging, destination)
    except FileExistsError:
        raise CloudError("Bu klasörde aynı adlı bir paket var. Dosyayı doğrula veya başka bir klasör seç.") from None
    except DownloadError as error:
        raise CloudError(str(error)) from None
    except (OSError, http.client.HTTPException):
        raise CloudError("Paket kaydedilemedi. İnternet bağlantısını ve seçtiğin klasörü kontrol et.") from None
    return destination


def comfy_desktop_port():
    appdata = os.environ.get("APPDATA")
    if os.name != "nt" or not appdata:
        return None

    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL

    # Comfy Desktop records the process it launched under its selected port.
    directory = Path(appdata) / "Comfy Desktop" / "port-locks"
    selected = None
    for lock in directory.glob("port-*.json"):
        match = re.fullmatch(r"port-([1-9][0-9]{0,4})\.json", lock.name)
        if not match or (port := int(match[1])) > 65535 or lock.is_symlink() or not lock.is_file():
            continue
        try:
            with lock.open("rb") as stream:
                payload = stream.read(4097)
            pid = json.loads(payload)["pid"] if len(payload) <= 4096 else None
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if type(pid) is not int or not 0 < pid <= 0xFFFFFFFF:
            continue
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            continue
        try:
            running = kernel.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            kernel.CloseHandle(handle)
        if running:
            if selected is not None:
                return None
            selected = port
    return selected


def discover_local_comfy():
    # Standalone ComfyUI and older Comfy Desktop use different defaults.
    desktop_port = comfy_desktop_port()
    ports = dict.fromkeys((desktop_port, *COMFYUI_PORTS)) if desktop_port else COMFYUI_PORTS
    for port in ports:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            connection.request("GET", "/system_stats")
            response = connection.getresponse()
            if response.status != 200:
                continue
            payload = response.read(200_001)
            stats = json.loads(payload) if len(payload) <= 200_000 else None
            if isinstance(stats, dict) and isinstance(stats.get("devices"), list):
                system = stats.get("system")
                if isinstance(system, dict) and isinstance(version := system.get("comfyui_version"), str) and version.strip():
                    return f"http://127.0.0.1:{port}"
        except (OSError, ValueError, http.client.HTTPException):
            continue
        finally:
            connection.close()
    return None


def cloud_origin(value):
    try:
        part = urlsplit(value.strip().rstrip("/"))
        port = part.port
    except ValueError:
        raise CloudError("Cloud adresini kontrol et.") from None
    loopback = part.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        not part.hostname or part.username or part.password or part.path or part.query or part.fragment
        or (part.scheme != "https" and not (part.scheme == "http" and loopback))
        or any(char.isspace() for char in part.netloc) or port == 0
    ):
        raise CloudError("Cloud panelinin HTTPS adresini gir.")
    return f"{part.scheme}://{part.netloc.lower()}"


def visual_cleanup_endpoint(value):
    if not isinstance(value, str):
        return None
    try:
        address = urlsplit(value)
        if address.hostname in ("127.0.0.1", "localhost", "::1") and not (address.query or address.fragment):
            return cloud_origin(f"{address.scheme}://{address.netloc}") + address.path.rstrip("/")
    except (CloudError, ValueError):
        pass
    return None


class Client:
    def __init__(self, origin, token=None):
        self.origin = cloud_origin(origin)
        self.token = token

    def request(self, method, path, body=None, headers=None):
        parsed = urlsplit(self.origin)
        connector = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        timeout = 8 if path.startswith(("/api/v1/jobs/", "/api/v1/local-jobs/")) else 15
        connection = connector(parsed.hostname, parsed.port, timeout=timeout)
        request_headers = dict(headers or {})
        if self.token and path != "/healthz":
            request_headers["Authorization"] = "Bearer " + self.token
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            endpoint = path.partition("?")[0]
            snapshot = method == "GET" and endpoint.startswith("/api/v1/archive-projects/")
            limit = 2_000_000 if endpoint in ("/api/v1/jobs/claim", "/api/v1/channels", "/api/v1/drafts") else 16_384
            if snapshot:
                # A project contains the records for all its versions, not just a status reply.
                limit = archives.RECORD_LIMIT
            raw = response.read(limit + 1)
            if snapshot and len(raw) > limit:
                raise CloudError("Proje kayıtları arşiv için çok büyük.", response.status)
            payload = json.loads(raw) if len(raw) <= limit else {}
            if response.status < 200 or response.status >= 300:
                detail = payload.get("detail") if isinstance(payload, dict) else None
                message = detail if isinstance(detail, str) else "Cloud bu isteği tamamlayamadı."
                raise CloudError(message, response.status)
            if not isinstance(payload, dict):
                raise ValueError("Invalid cloud response")
            return payload
        except (OSError, http.client.HTTPException) as error:
            raise CloudError("Cloud’a ulaşılamadı. Adresi ve internet bağlantını kontrol et.") from error
        except ValueError as error:
            raise CloudError("Cloud yanıtı okunamadı. Panel adresini kontrol et.") from error
        finally:
            connection.close()

    def check_compatibility(self):
        try:
            health = self.request("GET", "/healthz")
        except CloudError as error:
            if error.status not in (404, 405):
                raise
            raise CloudCompatibilityError("Bağlantı ayarlarında CueToCut Cloud panelinin adresini kontrol et.") from error
        api = health.get("device_api")
        if type(api) is not int or api < DEVICE_API:
            raise CloudCompatibilityError("CueToCut Cloud adresini kontrol et. Kendi sunucunu kullanıyorsan Cloud’u güncelle.")
        playback = health.get("device_playback")
        if api > DEVICE_API or (type(playback) is int and playback > PLAYBACK_API):
            raise CloudCompatibilityError("Bu Cloud daha yeni bir CueToCut gerektiriyor. Sürüm ve güncelleme bölümünü aç.")
        if type(playback) is not int or playback < PLAYBACK_API:
            raise CloudCompatibilityError("Bu Cloud sürümü bilgisayardan video izlemeyi henüz desteklemiyor. Güncel Cloud panelini kullan.")
        return health

    def pair(self, code, name, *, previous_token=None, attempt_path=None):
        code = clean_pairing_code(code)
        if not PAIRING_CODE.fullmatch(code):
            raise CloudError("Cloud panelindeki 12 karakterlik eşleme kodunu gir.")
        health = self.check_compatibility()
        payload = {"code": code, "name": name}
        if previous_token and health.get("device_renewal") is True:
            payload["previous_token"] = previous_token
        if health.get("device_pair_retry") is True:
            payload["attempt"] = (prepare_pair_attempt(attempt_path, self.origin, code, previous_token)
                                  if attempt_path else secrets.token_urlsafe(32))
        body = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        for remaining in (1, 0):
            try:
                return self.request("POST", "/api/v1/pair", body, headers)
            except CloudError as error:
                if "attempt" not in payload or error.status not in (None, 502, 503, 504):
                    if attempt_path and error.status in (401, 409, 422):
                        with suppress(OSError):
                            attempt_path.unlink(missing_ok=True)
                    raise
                if not remaining:
                    raise CloudError("Bağlantı onayı alınamadı. İnternet geri geldiğinde aynı kodla tekrar dene.", error.status) from error


def legacy_publication_digest(entry, artifacts):
    if not artifacts:
        return None
    for asset, (size, _) in artifacts.items():
        indexed = entry.get(asset)
        if not isinstance(indexed, dict) or indexed.get("size") != size or "sha256" in indexed:
            return None
    # Older clients wrote the last checked publication file's digest into the video entry.
    last = next(asset for asset in reversed(VERSION_FILES) if asset in artifacts)
    return artifacts[last][1]


def indexed_file_entry(path, stream):
    info = os.fstat(stream.fileno())
    entry = {"path": str(path), "size": info.st_size, "modified": info.st_mtime_ns, "identity": list(file_identity(info))}
    if (stamp := file_change_stamp(stream)) is not None:
        entry["change_stamp"] = stamp
    return entry


def current_clip_digest(path, stream):
    info = os.fstat(stream.fileno())
    identity = file_identity(info)
    stamp = file_change_stamp(stream)
    named = path.stat()
    if file_identity(named) != identity:
        raise OSError("File changed before verification")
    if stamp is not None:
        digest = file_digest(path, identity, named.st_ctime_ns, stamp)
    else:
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    current = path.stat()
    if (file_identity(os.fstat(stream.fileno())) != identity or file_identity(current) != identity
            or current.st_ctime_ns != named.st_ctime_ns or file_change_stamp(stream) != stamp):
        raise OSError("File changed during verification")
    return digest


def indexed_file_matches(stream, entry):
    info = os.fstat(stream.fileno())
    if info.st_size != entry["size"]:
        return False
    stamp = entry.get("change_stamp")
    expected = entry.get("sha256") or entry.get("import_sha256") or entry.get("video_sha256")
    if (info.st_mtime_ns == entry["modified"]
            and ("identity" not in entry or file_identity(info) == tuple(entry["identity"]))
            and (stamp is None or file_change_stamp(stream) == stamp)
            and (expected is None or stamp is not None)):
        return True
    return expected is not None and current_clip_digest(Path(entry["path"]), stream) == expected


def indexed_digest_matches(path, stream, entry, expected_digest):
    return current_clip_digest(path, stream) == expected_digest and indexed_file_matches(stream, entry)


def inspect_mp4(file, expected_digest=None, *, mismatch=VIDEO_VERIFICATION_DETAIL):
    file = Path(file).resolve()
    if file.suffix.lower() != ".mp4":
        raise CloudError("Bilgisayarından geçerli bir MP4 seç.")
    try:
        with file.open("rb") as clip:
            entry = indexed_file_entry(file, clip)
            if not 16 <= entry["size"] <= 2 * 1024**3 or clip.read(8)[4:8] != b"ftyp":
                raise CloudError("Bilgisayarından geçerli bir MP4 seç.")
            if expected_digest is None:
                digest = current_clip_digest(file, clip)
                if not indexed_file_matches(clip, entry):
                    raise OSError("File changed during import")
            else:
                if not indexed_digest_matches(file, clip, entry, expected_digest):
                    raise CloudError(mismatch)
                digest = expected_digest
    except OSError as error:
        raise CloudError("Dosya okunamadı. Bilgisayarından yeniden seç.") from error
    return file, entry, digest


class LocalPlayback:
    @staticmethod
    def library_key(origin, token):
        return hashlib.sha256(f"{origin}:{token}".encode()).hexdigest()

    def __init__(self, client, library_file=None, *, library_key=None):
        self.client = client
        if library_key is not None and not re.fullmatch(r"[0-9a-f]{64}", library_key):
            raise CloudError("Yerel klip listesi bağlantısı okunamadı.")
        key = library_key or self.library_key(client.origin, client.token)
        self.path = library_file or connection_path().with_name(f"video-{key}.json")
        try:
            self.files = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.files = {}
        if not isinstance(self.files, dict):
            raise CloudError("Klip listesi okunamadı.")
        self.online = threading.Event()
        self.compatibility_problem = None
        self.pairing_required = False
        self.library_lock = threading.Lock()
        self.registration_lock = threading.Lock()
        self.pending_path = self.path.with_suffix(".pending.json")
        self.pending_clips = read_json(self.pending_path) or {}
        self.registration_files = {}
        self._registration_problem = ""

    @property
    def registration_problem(self):
        return next(iter(self.registration_files.values()), self._registration_problem)

    def register(self, file, title, *, defer=False):
        version, synced = self.register_clip(file, title, defer=defer)
        return self.clip_url(version) if synced else None

    def clip_url(self, version):
        return self.client.origin + "/#version-" + version

    def register_clip(self, file, title, *, defer=False):
        if self.compatibility_problem:
            raise CloudCompatibilityError(self.compatibility_problem)
        if self.pairing_required:
            raise CloudError("Klip eklemek için bu bilgisayarı Cloud’a yeniden bağla.", 401)
        if not 1 <= len(title) <= 120 or not title.isprintable():
            raise CloudError("Klip adı 1–120 karakter arasında olmalı.")
        with self.registration_lock:
            version, _ = self.index(file, import_title=title)
            self.save_pending_clips({**self.pending_clips, version: title})
            if defer:
                return version, False
            try:
                self.send_clip_registration(version)
            except CloudError as error:
                if version in self.registration_files:
                    return version, False
                self._registration_problem = str(error)
                if error.status is None or error.status in (408, 429) or error.status >= 500:
                    return version, False
                raise
        return version, True

    def locate_clip(self, version, file):
        previous = self.files.get(version)
        expected = previous.get("import_sha256") if isinstance(previous, dict) else None
        if not expected:
            raise CloudError("Bu klibi doğrulamak için dosyayı önceki konumuna geri koy.")
        path, entry, _ = inspect_mp4(file, expected, mismatch="Bu MP4 kayıtlı kliple eşleşmiyor. Aynı dosyayı seç.")
        entry["import_sha256"] = expected
        with self.registration_lock, self.library_lock:
            if self.files.get(version) != previous:
                raise CloudError("Klibin dosya konumu değişti. Güncel kaydı kontrol edip tekrar dene.")
            if "import_title" in previous:
                entry["import_title"] = previous["import_title"]
            files = {**self.files, version: entry}
            write_local(self.path, json.dumps(files).encode())
            self.files = files
            if version in self.registration_files:
                self.registration_files = {key: value for key, value in self.registration_files.items() if key != version}
        return path

    def can_locate_clip(self, version):
        entry = self.files.get(version)
        return isinstance(entry, dict) and bool(entry.get("import_sha256"))

    def imported_title(self, version):
        entry = self.files.get(version)
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            return None
        if not entry.get("import_sha256") and version not in self.pending_clips:
            return None
        return self.pending_clips.get(version) or entry.get("import_title") or Path(entry["path"]).stem

    def imported_clip(self, version):
        entry = self.files.get(version)
        try:
            path = Path(entry["path"])
            with path.open("rb") as clip:
                if indexed_file_matches(clip, entry):
                    return path
        except (KeyError, OSError, TypeError, ValueError):
            pass
        raise CloudError("Klibin dosyası taşınmış veya değişmiş. Klip dosyasını bul ile aynı MP4’ü seç.")

    def save_pending_clips(self, clips):
        if clips:
            write_local(self.pending_path, json.dumps(clips, ensure_ascii=False).encode())
        else:
            self.pending_path.unlink(missing_ok=True)
        self.pending_clips = clips

    def send_clip_registration(self, version):
        title = self.pending_clips[version]
        entry = self.files.get(version)
        try:
            with Path(entry["path"]).open("rb") as clip:
                unchanged = indexed_file_matches(clip, entry)
        except (KeyError, OSError, TypeError, ValueError):
            unchanged = False
        if not unchanged:
            hint = "Dosyayı bul ile aynı MP4’ü seç." if isinstance(entry, dict) and entry.get("import_sha256") else (
                "Dosyayı önceki konumuna geri koy.")
            message = f"“{title}” klibinin dosyası taşındı veya değişti. {hint}"
            self.registration_files = {**self.registration_files, version: message}
            raise CloudError(message, 409)
        if version in self.registration_files:
            self.registration_files = {key: value for key, value in self.registration_files.items() if key != version}
        body = json.dumps({"title": title, "size": entry["size"]}).encode()
        try:
            saved = self.client.request("PUT", "/api/v1/playback/" + version, body,
                                        {"Content-Type": "application/json"})
        except CloudError as error:
            if error.status == 404:
                raise CloudError("Cloud adresi bu CueToCut sürümünü desteklemiyor.", 404) from error
            raise
        if saved.get("id") != version:
            raise CloudError("Cloud sürüm kaydını doğrulamadı.")
        self.save_pending_clips({key: value for key, value in self.pending_clips.items() if key != version})
        if not self.pending_clips:
            self._registration_problem = ""

    def serve_clip_registrations(self, stop):
        while not stop.is_set():
            if self.online.is_set() and self.pending_clips:
                problem = ""
                for version in tuple(self.pending_clips):
                    if stop.is_set() or not self.online.is_set():
                        break
                    try:
                        with self.registration_lock:
                            if version in self.pending_clips:
                                self.send_clip_registration(version)
                    except CloudError as error:
                        if version not in self.registration_files:
                            problem = problem or str(error)
                        if error.status != 409:
                            break
                    except OSError:
                        problem = "Bekleyen kliplerin kaydı güncellenemedi. Disk durumunu kontrol et."
                        break
                self._registration_problem = problem
            stop.wait(5)

    def index(self, file, version=None, *, expected_digest=None, expected_artifacts=None, import_title=None):
        file, entry, video_digest = inspect_mp4(file, expected_digest)
        if version is not None:
            for asset, name in VERSION_FILES.items():
                expected = expected_artifacts.get(asset) if expected_artifacts is not None else None
                if expected_artifacts is not None and expected is None:
                    continue
                try:
                    related = file.with_name(name).resolve()
                    if related.parent != file.parent or not related.is_file():
                        raise FileNotFoundError(name)
                    with related.open("rb") as artifact:
                        indexed = indexed_file_entry(related, artifact)
                        if expected is not None:
                            size, artifact_digest = expected
                            if (indexed["size"] != size
                                    or not indexed_digest_matches(related, artifact, indexed, artifact_digest)):
                                raise archives.PublicationVerificationError
                            indexed["sha256"] = artifact_digest
                    entry[asset] = indexed
                except OSError as error:
                    if expected is not None:
                        raise archives.PublicationVerificationError from error
        with self.library_lock:
            if version is None:
                entry["import_sha256"] = video_digest
                legacy_entry = {key: entry[key] for key in ("path", "size", "modified")}
                version = next((key for key, value in self.files.items() if value == legacy_entry or (
                    isinstance(value, dict) and value.get("path") == entry["path"]
                    and value.get("import_sha256") == entry["import_sha256"]
                )), str(uuid4()))
                title = import_title or self.files.get(version, {}).get("import_title")
                if title:
                    entry["import_title"] = title
            else:
                previous = self.files.get(version)
                if isinstance(previous, dict):
                    previous_digest = previous.get("video_sha256", video_digest)
                    if previous_digest != video_digest and not (
                        expected_digest and previous_digest == legacy_publication_digest(previous, expected_artifacts)
                    ):
                        raise CloudError(VIDEO_VERIFICATION_DETAIL)
                    for asset in VERSION_FILES:
                        previous_asset_digest = previous.get(asset, {}).get("sha256")
                        if previous_asset_digest and entry.get(asset, {}).get("sha256") != previous_asset_digest:
                            raise archives.PublicationVerificationError
                entry["video_sha256"] = video_digest
            if self.files.get(version) != entry:
                files = {**self.files, version: entry}
                write_local(self.path, json.dumps(files).encode())
                self.files = files
        return version, entry["size"]

    def media_entry(self, entry, artifact):
        indexed = entry if artifact == "video" else entry[artifact]
        video_digest = entry.get("video_sha256")
        if not video_digest or "sha256" in indexed:
            return indexed
        if artifact == "video" and all("sha256" in entry[asset] for asset in VERSION_FILES if asset in entry):
            return indexed
        saved, _ = archives.read_production_receipt(Path(entry["path"]).with_name("receipt.json"))
        if saved is None or "artifact_sha256" not in saved:
            return indexed
        _, approved_digest, artifacts = archives.production_integrity(saved)
        if approved_digest and approved_digest != video_digest:
            if video_digest != legacy_publication_digest(entry, artifacts):
                raise ValueError(VIDEO_VERIFICATION_DETAIL)
            if artifact == "video":
                return {**indexed, "video_sha256": approved_digest, "change_stamp": None}
        if artifact in artifacts:
            size, digest = artifacts[artifact]
            if indexed["size"] != size:
                raise archives.PublicationVerificationError
            return {**indexed, "sha256": digest, "change_stamp": None}
        return indexed

    def cover_frame(self, entry, artifact, frame_ms):
        if type(frame_ms) is not int or not 0 <= frame_ms < 3_600_000 or artifact not in ("reels_cover", "tiktok_cover"):
            return "missing"
        entry = self.media_entry(entry, "tiktok_video" if artifact == "tiktok_cover" else "video")
        path = Path(entry["path"])
        with path.open("rb") as clip:
            if not indexed_file_matches(clip, entry):
                return "missing"
        directory = configured_video_tools(self.path.parent / "video-tools.json")
        ffmpeg = str(directory / "ffmpeg.exe") if directory else shutil.which("ffmpeg")
        if not ffmpeg:
            return "missing"
        height = 960 if artifact == "reels_cover" else 1280
        filters = f"scale=720:{height}:force_original_aspect_ratio=increase,crop=720:{height},setsar=1"
        try:
            result = subprocess.run(
                [ffmpeg, "-nostdin", "-v", "error", "-ss", f"{frame_ms / 1000:.3f}", "-i", str(path),
                 "-map", "0:v:0", "-frames:v", "1", "-filter_threads", "1", "-vf", filters,
                 "-threads", "1", "-c:v", "mjpeg", "-q:v", "5", "-f", "image2pipe", "pipe:1"],
                capture_output=True, check=True, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            return "missing"
        with path.open("rb") as clip:
            if not indexed_file_matches(clip, entry):
                return "missing"
        if (not 4 <= len(result.stdout) <= BLOCK
                or not result.stdout.startswith(b"\xff\xd8") or not result.stdout.endswith(b"\xff\xd9")):
            return "missing"
        return result.stdout

    def read(self, request):
        try:
            entry = self.files[request["version"]]
            artifact = request.get("artifact", "video")
            if "frame_ms" in request:
                return self.cover_frame(entry, artifact, request["frame_ms"])
            if artifact != "video" and artifact not in VERSION_FILES:
                return "missing"
            entry = self.media_entry(entry, artifact)
            offset, length = request["offset"], request["length"]
            if type(offset) is not int or type(length) is not int or not (
                0 <= offset and 1 <= length <= BLOCK and offset + length <= entry["size"]
            ):
                return "missing"
            with Path(entry["path"]).open("rb") as clip:
                if not indexed_file_matches(clip, entry):
                    return "missing"
                clip.seek(offset)
                data = clip.read(length)
                if len(data) != length or not indexed_file_matches(clip, entry):
                    return "missing"
                return data
        except (KeyError, OSError, TypeError, ValueError):
            return "missing"

    def confirm_pairing_ended(self):
        self.online.clear()
        try:
            self.client.request("GET", "/api/v1/device")
        except CloudError as error:
            self.pairing_required = error.status == 401
        return self.pairing_required

    def serve(self, stop):
        uri = self.client.origin.replace("http", "ws", 1) + "/api/v1/playback"
        retry_seconds = PLAYBACK_RETRY_MIN_SECONDS
        while not stop.is_set():
            connected_at = None
            try:
                self.client.check_compatibility()
                self.compatibility_problem = None
                with connect(uri, additional_headers={"Authorization": "Bearer " + self.client.token,
                                                      "X-CueToCut-Cover-Frames": "1"},
                             open_timeout=8, close_timeout=1, max_size=4096, compression=None) as socket:
                    connected_at = time.monotonic()
                    self.online.set()
                    while not stop.is_set():
                        try:
                            message = socket.recv(timeout=0.5)
                        except TimeoutError:
                            continue
                        socket.send(self.read(json.loads(message)))
            except CloudCompatibilityError as error:
                self.compatibility_problem = str(error)
            except InvalidStatus as error:
                if error.response.status_code in (401, 403) and self.confirm_pairing_ended():
                    return
            except ConnectionClosed as error:
                if error.rcvd and (error.rcvd.code == 4001 or
                                   (error.rcvd.code == 1008 and self.confirm_pairing_ended())):
                    return
            except (CloudError, WebSocketException, OSError, ValueError):
                pass
            finally:
                self.online.clear()
            if connected_at is not None and time.monotonic() - connected_at >= PLAYBACK_RETRY_MAX_SECONDS:
                retry_seconds = PLAYBACK_RETRY_MIN_SECONDS
            if stop.wait(10 if self.compatibility_problem else retry_seconds):
                return
            if not self.compatibility_problem:
                retry_seconds = min(PLAYBACK_RETRY_MAX_SECONDS, retry_seconds * 2)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


STYLE_GROUPS = {
    "Sinema": ("cinema", "documentary", "noir"),
    "Çizim": ("gouache", "ink", "pastel", "watercolor", "comic", "graphite", "pixel"),
    "Teknik": ("technical", "blueprint", "neon"),
    "Hacim": ("clay", "isometric", "papercut"),
    "Baskı": ("collage", "retro"),
}
STYLE_USES = {
    **{k: v.use for k, v in art_direction.LOOKS.items()},
    "cinema":"Karakter ve mekân odaklı öyküler", "documentary":"Ürün, yer ve olay anlatıları",
    "technical":"Mekanizmalar ve ölçüler", "gouache":"Masallar ve doğa öyküleri",
    "ink":"Portreler ve tarih", "clay":"El yapımı hissi taşıyan öyküler", "collage":"Arşiv ve belge anlatıları",
    "pastel":"Sakin ve yumuşak anlatılar", "retro":"Dönem öyküleri", "noir":"Gizem ve gerilim",
}


def style_history(workspace, channel, genre, seconds):
    """Use receipts in this device workspace. Do not open or hash large videos during discovery."""
    from statistics import median

    results = {}
    paths = sorted((workspace / "jobs").glob("*/job.json"), key=lambda p:p.stat().st_mtime_ns, reverse=True)
    for path in paths[:200]:
        try:
            job = read_json(path)["job"]
            if (job.get("channel") != channel or job.get("kind") != "produce"
                    or disk_key(job["id"]) != path.parent.name):
                continue
            folder = workspace / "projects" / disk_key(job["project"]) / "versions" / path.parent.name
            receipt = read_json(folder / "receipt.json")
            summary, digest, _ = archives.production_integrity(receipt)
            sample = summary["style_sample"]
            key = sample["style"]
            checks = summary.get("release_checks")
            if (key not in STYLE_USES or sample["genre"] != genre or sample["target_seconds"] != seconds
                    or type(sample["elapsed_seconds"]) is not int or not 0 < sample["elapsed_seconds"] <= 4500
                    or summary.get("quality_passed") is not True or not checks or any(checks.values())):
                continue
            scene = next((row for row in summary["scenes"] if row["number"] == sample["scene"]),None)
            clip = folder / "video.mp4"
            if (not scene or scene["end_ms"]-scene["start_ms"] < 1000 or clip.stat().st_size < 16
                    or not digest
                    or (read_json(path.parent / "status.json") or {}).get("stage") == VIDEO_VERIFICATION_FAILED):
                continue
            match = results.setdefault(key, dict(path=clip, sha256=digest, scene=sample["scene"],
                                                 start_ms=scene["start_ms"], elapsed=sample["elapsed_seconds"], times=[]))
            if len(match["times"]) < 7:
                match["times"].append(sample["elapsed_seconds"])
        except (AttributeError, KeyError, OSError, ValueError, TypeError):
            continue
    for row in results.values():
        times = row.pop("times")
        row["estimate"] = round(median(times)) if len(times) >= 3 else None
    return results


def verified_style_clip(sample):
    path = sample["path"]
    with path.open("rb") as stream:
        if current_clip_digest(path, stream) != sample["sha256"]:
            raise CloudError("Bu örneğin dosyası değişmiş. Orijinal sürümü geri yükle.")
    return path


def latest_measurements(workspace):
    """Summarize the last run locally. Never include project or stage text in support exports."""
    try:
        path = max((workspace / "jobs").glob("*/metrics.json"), key=lambda p: p.stat().st_mtime_ns, default=None)
        if path is None:
            return []
        data = read_json(path)
        tools, samples = data["tools_ms"], data["samples"]
        state = {"done": "tamamlandı", "stopped": "durdu", "running": "son ara kayıt"}[data["state"]]
        lines = ["", f"Son üretim denemesi · {state} · {data['elapsed_ms'] / 1000:.1f} sn"]
        stages = [s for s in data["stages"] if "elapsed_ms" in s]
        if stages:
            longest = max(stages, key=lambda s: s["elapsed_ms"])
            lines.append(f"En uzun adım · {longest['stage'][:80]} · {longest['elapsed_ms'] / 1000:.1f} sn")
        retries = data.get("attempts", [])[1:]
        if retries:
            seconds = sum(attempt.get("elapsed_ms", 0) for attempt in retries) / 1000
            lines.append(f"Tekrar denemeleri · {len(retries)} kez · {seconds:.1f} sn")
        for key, label in (*remote.LABELS.items(), ("cloud_voice","Gemini seslendirme"),
                           ("ollama", "Yerel dil ve görüntü modeli"), ("load_duration", "Bunun içinde model yükleme"),
                           ("prompt_eval_duration", "Girdi işleme"), ("eval_duration", "Yanıt oluşturma"),
                           ("comfy_wait", "Görsel üretim bekleme"), ("ffmpeg", "Medya işlemleri"),
                           ("file_write", "Çekim ve plan kaydı"), ("archive_write", "Yayın arşivi yazımı")):
            if key in tools:
                lines.append(f"{label} · {tools[key] / 1000:.1f} sn")
        for key, label in (("system_ram_used_mib", "Sistem belleği, en yüksek"),
                           ("max_gpu_used_mib", "Ekran kartı belleği, en yüksek"),
                           ("project_free_mib", "Üretim diskinde en az boş alan"),
                           ("temp_free_mib", "Geçici dosya diskinde en az boş alan")):
            if key in samples:
                lines.append(f"{label} · {samples[key] / 1024:.2f} GiB")
        if samples:
            lines.append("Bellek ölçümleri diğer uygulamaları da kapsar.")
        return lines
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return []


def measure_job_duration(elapsed, limit):
    return {"elapsed_seconds": max(0, min(limit, int(elapsed))), "limit_seconds": limit}


def saved_job_timing(value):
    if not isinstance(value, dict):
        return None
    elapsed, limit = value.get("elapsed_seconds"), value.get("limit_seconds")
    if type(elapsed) is int and type(limit) is int and 0 < limit <= 4500 and 0 <= elapsed <= limit:
        return {"elapsed_seconds": elapsed, "limit_seconds": limit}
    return None


def configured_video_tools(config):
    try:
        value = read_json(config)
        if isinstance(value, str) and os.pathsep not in value:
            directory = Path(value)
            if directory.is_absolute() and contains_video_tools(directory):
                return directory
    except (OSError, ValueError):
        pass
    return None


def contains_video_tools(folder):
    return all((folder / name).is_file() for name in WINDOWS_VIDEO_TOOLS)


def explorer_path(path):
    value = str(path)
    if value.startswith("\\\\?\\UNC\\"):
        return "\\\\" + value[8:]
    return value.removeprefix("\\\\?\\")


def disk_reserve():
    return max(0, int(os.environ.get("STUDIO_DISK_RESERVE_MIB", "1024"))) * 1024**2


def render_allowance(seconds):
    # Planning estimate for simultaneous encoded shots, edit, master, two variants and ZIP.
    # 1 MiB per second per stream. The final ZIP uses a separate check on actual file sizes.
    return seconds * 6 * 2**20


def copy_input(source, project, file_id, reserve=0):
    source = device_path(source)
    suffix = source.suffix.lower()
    kind = LOCAL_MEDIA.get(suffix)
    if kind is None or not source.is_file():
        raise CloudError("Bilgisayarından JPG, PNG, WebP, WAV, MP3, M4A veya MP4 dosyası seç.")
    with source.open("rb") as original:
        size = os.fstat(original.fileno()).st_size
        header = original.read(16)
        signatures = {".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n"}
        if suffix in (".mp4", ".m4a"):
            valid = header[4:8] == b"ftyp"
        elif suffix == ".webp":
            valid = header[:4] == b"RIFF" and header[8:12] == b"WEBP"
        elif suffix == ".wav":
            valid = header[:4] == b"RIFF" and header[8:12] == b"WAVE"
        elif suffix == ".mp3":
            valid = header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 255 and header[1] & 224 == 224)
        else:
            valid = header.startswith(signatures[suffix])
        if not valid or not 16 <= size <= 2 * 1024**3:
            raise CloudError("Dosya açılamadı. 2 GB’a kadar geçerli bir görsel, ses veya video seç.")
        if shutil.disk_usage(project.parent).free < size + reserve:
            raise CloudError("Bu dosyayı projeye eklemek için diskte yer aç.")
        path = project / "inputs" / (file_id + suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        checksum = hashlib.sha256()
        original.seek(0)
        output = path.open("xb")
        try:
            with output:
                remaining = size
                while remaining:
                    chunk = original.read(min(1024**2, remaining))
                    if not chunk:
                        raise CloudError("Dosya kopyalanırken değişti. Dosyayı yeniden seç.")
                    output.write(chunk)
                    checksum.update(chunk)
                    remaining -= len(chunk)
                if original.read(1):
                    raise CloudError("Dosya kopyalanırken değişti. Dosyayı yeniden seç.")
        except (OSError, CloudError):
            path.unlink(missing_ok=True)
            raise
    return {"id": file_id, "kind": kind, "relpath": path.relative_to(project).as_posix(),
            "filename": source.name, "size": size, "fingerprint": checksum.hexdigest()}


def check_media_selection(sources):
    if len(sources) > 6 or sum(LOCAL_MEDIA.get(Path(source).suffix.lower()) == "audio" for source in sources) > 1:
        raise CloudError("En fazla altı dosya seç. Yalnızca bir anlatım kaydı eklenebilir.")


def local_script_error(script, target):
    script = script.strip()
    if not script:
        return None
    if len(script) > 1200:
        return "Hazır senaryo en fazla 1.200 karakter olabilir."
    words = script.split()
    if len(words) < 3:
        return "Hazır senaryo için en az üç kelime yaz."
    if any(len(word) > 270 for word in words):
        return "Hazır senaryodaki çok uzun kelimeyi veya boşluksuz bölümü düzenle."
    # The Cloud preflight uses the same subtitle speed and duration limits.
    caption_rate = 20
    characters = sum(len(normalize("NFC", word)) for word in words)
    minimum = (characters + caption_rate - 1) // caption_rate
    if minimum > DURATION_LIMITS[target][1]:
        message = f"Altyazı için en az {minimum} saniye gerekiyor."
        for seconds, (_, limit) in DURATION_LIMITS.items():
            if seconds > target and minimum <= limit:
                return message + f" Süreyi {seconds} saniyeye çıkar veya metni kısalt."
        return message + " Metni kısalt."
    return None


def draft_media_manifest(project, version):
    return project / ("inputs-" + disk_key(version) + ".json")


def draft_media_metadata(assets):
    return [{"kind": asset["kind"], "name": asset["filename"], "size": asset["size"]} for asset in assets]


def discard_project_media(project, manifest, prefix, assets=None):
    try:
        entries = assets if assets is not None else (read_json(manifest) or [])
        for asset in entries:
            path = (project / asset["relpath"]).resolve()
            if path.parent == (project / "inputs").resolve() and path.name.startswith(prefix):
                path.unlink(missing_ok=True)
        manifest.unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError):
        pass


def stage_project_media(project, manifest, prefix, sources):
    check_media_selection(sources)
    project.parent.mkdir(parents=True, exist_ok=True)
    reserve = disk_reserve()
    assets = []
    try:
        for index, source in enumerate(sources, 1):
            assets.append(copy_input(source, project, f"{prefix}{index}", reserve))
        if assets:
            write_local(manifest, json.dumps(assets, ensure_ascii=False).encode())
    except (OSError, CloudError):
        discard_project_media(project, manifest, prefix, assets)
        raise
    return assets


def stop_child_process(process):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/pid", str(process.pid), "/t", "/f"], capture_output=True,
                           check=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            process.terminate()
        process.wait(timeout=12)
    except (OSError, subprocess.SubprocessError):
        if process.poll() is None:
            process.kill()
        process.wait(timeout=12)


def run_preparation_process(command, stopped, *, timeout, **options):
    if stopped():
        raise CloudError(PREPARATION_STOPPED)
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **options)
    deadline = time.monotonic() + timeout
    try:
        while not stopped():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                code = process.wait(timeout=min(0.25, remaining))
            except subprocess.TimeoutExpired:
                continue
            if stopped():
                break
            if code:
                raise subprocess.CalledProcessError(code, command)
            return
        raise CloudError(PREPARATION_STOPPED)
    finally:
        if process.poll() is None:
            stop_child_process(process)


class JobAgent:
    def __init__(self, local, stop):
        self.local, self.stop = local, stop
        self.paused = threading.Event()
        self.preparing = threading.Event()
        self.engine_active = threading.Event()
        self.visual_cleanup = None
        self.update_wait = threading.Event()
        self.update_idle = threading.Event()
        self.local_queue_lock = threading.Lock()
        self.local_queue_revision = 0
        self.starting_local_job = None
        self.local_start_retry_at = {}
        self.work_mode_file = local.path.parent / "playback-only"
        try:
            record = self.work_mode_file.read_bytes()
        except FileNotFoundError:
            self.work_mode = "automatic"
        except OSError:
            self.work_mode = "playback"
        else:
            if record.startswith(PAUSED_WORK_MODE_PREFIX):
                saved_mode = record.removeprefix(PAUSED_WORK_MODE_PREFIX)
                self.work_mode = next((mode for mode, value in WORK_MODE_RECORDS.items() if value == saved_mode),
                                      "playback")
                self.paused.set()
            else:
                self.work_mode = "idle" if record == WORK_MODE_RECORDS["idle"] else "playback"
        self.scope = str(uuid5(NAMESPACE_URL, local.path.stem))
        self.storage_error = None
        try:
            self.data, self.storage_marker = production_location(local.path.parent)
        except ValueError as error:
            self.data, self.storage_marker = device_path(local.path.parent / "production"), None
            self.storage_error = str(error)
        self.message = "Üretim bileşenleri kurulmalı."
        self.current = None
        self.publication_assets = False
        self.project_export = False
        self.source_records = False
        self.claim_evidence = False
        self.media_index = False
        self.style_samples = False
        self.source_detail = False
        self.speech_check = False
        self.caption_focus = False
        self.source_diagnostics = False
        self.source_counts = False
        self.platform_assets = False
        self.platform_diagnostics = False
        self.quality_checks = False
        self.release_checks = False
        self.caption_contrast = False
        self.caption_safe_area = False
        self.music_track = False
        self.revision_references = False
        self.preference_checks = False
        self.archive_status = False
        self.archive_restore = False
        self.archive_drive_setup = None
        self.archive_space = False
        self.archive_schedule = False
        self.readiness = None
        self.resource_wait = None
        self.setup_progress = None
        self.writer_download_socket = None
        self.tools_root = self.data / "tools" if self.storage_marker else local.path.parent
        self.python_env = local.path.parent / "engine-runtime"
        if self.storage_marker and not self.prepared_python():
            self.python_env = self.tools_root / "engine-runtime"
        self.video_tools_file = local.path.parent / "video-tools.json"
        self.model_directory_file = local.path.parent / "model-directory.json"
        self.visual_sources = local.path.parent / "visual-sources"
        self.packaged = getattr(sys, "frozen", False)
        self.bootstrap_python = os.environ.get("CUETOCUT_ENGINE_PYTHON")
        self.detected_python = None
        self.comfy_endpoint = None
        if self.packaged:
            default = Path(sys._MEIPASS) / "engine"
        else:
            here = Path(__file__).resolve().parent
            default = here.parent if here.name == "client" and (here.parent / "cuetocut").is_dir() else here
            self.bootstrap_python = self.bootstrap_python or sys.executable
        if self.bootstrap_python and "WindowsApps" in Path(self.bootstrap_python).parts:
            self.bootstrap_python = None
        self.root = Path(os.environ.get("CUETOCUT_ENGINE_HOME", default)).resolve()
        self.runner = "client.production_runner" if (self.root / "client" / "production_runner.py").is_file() else "production_runner"
        self.requirements = (
            self.root / "client" / "requirements-engine.txt" if self.runner == "client.production_runner"
            else self.root / "requirements-engine.txt"
        )
        self.recheck = threading.Event()
        self.local_problem = ""
        try:
            self.channels = read_json(self.workspace / "channels.json") or []
        except (CloudError, OSError, ValueError):
            self.channels = []

    def base_python(self):
        if self.bootstrap_python or not self.packaged or os.name != "nt":
            return self.bootstrap_python
        if managed := self.managed_python():
            return str(managed)
        if not self.detected_python or not Path(self.detected_python).is_file():
            self.detected_python = find_windows_python()
        return self.detected_python

    def managed_python(self):
        legacy = installed_python(self.local.path.parent)
        if legacy or not self.storage_marker or self.storage_problem():
            return legacy
        return installed_python(self.tools_root)

    def prepared_python(self):
        if self.storage_marker and self.python_env.parent == self.tools_root and self.storage_problem():
            return None
        virtual = self.python_env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        finished = self.python_env / "setup.ok"
        return str(virtual) if finished.is_file() and virtual.is_file() else None

    def python(self):
        return self.prepared_python() or self.base_python()

    def video_tools_directory(self):
        return configured_video_tools(self.video_tools_file)

    def tool_install_root(self):
        if problem := self.storage_problem():
            raise CloudError(problem)
        return self.tools_root

    def set_video_tools_directory(self, folder):
        root = Path(folder).resolve()
        directory = next((candidate for candidate in (root, root / "bin") if contains_video_tools(candidate)), None)
        if directory is None:
            raise CloudError("FFmpeg ve FFprobe’un birlikte bulunduğu klasörü seç.")
        if os.pathsep in str(directory):
            raise CloudError("Video araçlarını adında noktalı virgül bulunmayan bir klasöre taşı ve tekrar seç.")
        for name in WINDOWS_VIDEO_TOOLS:
            try:
                result = subprocess.run([str(directory / name), "-version"], capture_output=True, check=True, timeout=8,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.SubprocessError) as error:
                raise CloudError("Video araçları çalışmadı. Windows için indirdiğin paketi açıp tekrar seç.") from error
            if not result.stdout.startswith(name.removesuffix(".exe").encode() + b" version "):
                raise CloudError("Video araçları doğrulanamadı. Açtığın FFmpeg paketinin klasörünü seç.")
        write_local(self.video_tools_file, json.dumps(str(directory), ensure_ascii=False).encode())
        self.recheck.set()

    def prepare_video_tools(self, stopped):
        def progress(done, total, checking):
            self.setup_progress = (done, total, checking)

        root = self.tool_install_root()
        profile = self.local.path.parent
        if root != profile and installed_video_tools(profile):
            root = profile
        try:
            directory = install_video_tools(root, progress, stopped)
        except VideoToolsError as error:
            raise CloudError(str(error)) from error
        if stopped():
            raise CloudError("Video araçları seçilmedi. Kurulumu tekrar başlatabilirsin.")
        self.set_video_tools_directory(directory)

    def prepare_python(self, stopped):
        def progress(done, total, checking):
            self.setup_progress = (done, total, checking)

        root = self.tool_install_root()
        profile = self.local.path.parent
        if root != profile and installed_python(profile):
            root = profile
        try:
            install_python(root, progress, stopped)
        except PythonRuntimeError as error:
            raise CloudError(str(error)) from error

    def model_download_directory(self, configured=()):
        remembered = None
        try:
            folder = read_json(self.model_directory_file)
            if isinstance(folder, str) and Path(folder).is_absolute():
                remembered = models_directory(folder)
        except (OSError, ValueError):
            pass
        if configured:
            directories = [Path(directory) for directory in configured]
            return remembered if remembered in directories else directories[0]
        return remembered

    def save_model_download_directory(self, folder):
        directory = models_directory(folder)
        write_local(self.model_directory_file, json.dumps(str(directory), ensure_ascii=False).encode())

    def engine_environment(self, **options):
        environment = {**os.environ, "CUETOCUT_PRODUCTION_DATA": str(self.data), EMA_MODELS_ENV: str(self.ema_models_folder()), **options}
        if blender := self.linked_tool("blender"):
            environment["CUETOCUT_BLENDER"] = str(blender)
        for name, variable in remote.KEYS.items():
            environment.pop(variable, None)
            environment.pop("CUETOCUT_KEY_" + name.upper(), None)
        environment.pop("CUETOCUT_EXTERNAL_EDITOR", None)
        environment.pop(vox_assets.SESSION, None)
        if root := self.full_voice_root():
            environment[vox_assets.FULL] = root
        if environment.get("STUDIO_TR_VOICE") == vox_assets.NARRATOR:
            environment.pop("STUDIO_TR_VOICE")
        if self.comfy_endpoint and "COMFY_PORT" not in environment:
            environment.setdefault("STUDIO_COMFY_URL", self.comfy_endpoint)
        if self.prepared_python():
            for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "PYTHONSAFEPATH", "PYTHONPYCACHEPREFIX"):
                environment.pop(name, None)
            environment["PYTHONNOUSERSITE"] = "1"
        if directory := self.video_tools_directory():
            existing = environment.get("PATH")
            environment["PATH"] = str(directory) + (os.pathsep + existing if existing else "")
        return environment

    def ai_key_path(self, name):
        if name not in remote.KEYS:
            raise CloudError("Geçersiz sağlayıcı.")
        return self.local.path.parent / "ai-keys" / (name + ".dpapi")

    def ai_key(self, name):
        path = self.ai_key_path(name)
        try:
            return protect(path.read_bytes(), False).decode("ascii")
        except FileNotFoundError:
            return os.environ.get(remote.KEYS[name], "").strip()
        except (OSError, UnicodeError):
            raise CloudError(f"{remote.LABELS[name]} anahtarını yeniden kaydet.") from None

    def save_ai_key(self, name, value):
        path = self.ai_key_path(name)
        if not re.fullmatch(r"[A-Za-z0-9_.-]{12,512}",value.strip()):
            raise CloudError("API anahtarı eksik veya biçimi geçersiz.")
        write_local(path, protect(value.strip().encode("ascii"), True))

    def source_path(self, provider):
        if provider not in source_api.KEY_ENV:
            raise ValueError("Unknown source provider")
        return self.visual_sources / f"{provider}.dpapi"

    def source_key(self, provider):
        return protect(self.source_path(provider).read_bytes(), False).decode("ascii")

    def connect_source(self, provider, key):
        path = self.source_path(provider)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,200}", key):
            raise CloudError("Sağlayıcıdan aldığın bağlantı anahtarını gir.")
        try:
            source_api.verify_key(provider, key)
        except source_api.SourceAccessError as error:
            raise CloudError(str(error)) from None
        except (OSError, http.client.HTTPException):
            raise CloudError("Kaynağa ulaşılamadı. İnternet bağlantını kontrol edip tekrar dene.") from None
        write_local(path, protect(key.encode("ascii"), True))

    def graphics_environment(self, **options):
        environment = self.engine_environment(**options)
        if self.graphics_enabled():
            environment[hyperframes.ENV] = str(self.graphics_runtime())
        elif self.linked_tool("graphics"):
            environment.pop(hyperframes.ENV, None)
        if runtime := self.remotion_runtime():
            environment[remotion.ENV] = str(runtime)
        return environment

    def production_environment(self, **options):
        environment = self.graphics_environment(**options)
        for provider, variable in source_api.KEY_ENV.items():
            try:
                environment[variable] = self.source_key(provider)
            except (OSError, UnicodeError):
                pass
        return environment

    def graphics_runtime(self):
        return self.linked_tool("graphics") or self.tools_root / ("graphics-" + hyperframes.VERSION)

    def linked_tool(self, name):
        try:
            path = self.local.path.parent / (name + ".dpapi")
            if path.is_file():
                root = Path(protect(path.read_bytes(), False).decode())
                if root.is_absolute():
                    return root
        except (OSError, ValueError):
            return None

    def set_tool_link(self, name, root):
        path = self.local.path.parent / (name + ".dpapi")
        if root is None:
            path.unlink(missing_ok=True)
        else:
            write_local(path, protect(str(root).encode(), True))

    def select_blender(self, executable):
        if executable is None:
            self.set_tool_link("blender", None)
            return
        path = Path(executable).resolve()
        if path.name.lower() != "blender.exe" or not path.is_file():
            raise CloudError("Blender klasöründeki blender.exe dosyasını seç.")
        try:
            version = subprocess.run([str(path), "--version"], capture_output=True, check=True, timeout=12,
                                     env=hyperframes.environment(), stdin=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            raise CloudError("Blender başlatılamadı. Seçtiğin kurulumu kontrol et.") from None
        if not re.match(rb"Blender \d+\.\d+", version):
            raise CloudError("Seçilen dosya Blender sürümünü bildirmedi.")
        self.set_tool_link("blender", path)

    def remotion_runtime(self):
        return self.linked_tool("remotion")

    def remotion_switch(self, enable, existing=None):
        if not enable:
            self.set_tool_link("remotion", None)
            return
        assets = self.root / "cuetocut/engine/assets/remotion"
        if existing:
            root = Path(existing).resolve()
            if not remotion.installed(root, assets):
                raise CloudError("Seçilen klasör bu sürümle uyumlu bir CueToCut Remotion projesi içermiyor.")
        else:
            root = self.tool_install_root() / ("remotion-" + remotion.VERSION)
            try:
                remotion.install(root, assets)
            except subprocess.TimeoutExpired as error:
                raise CloudError("Remotion kurulumu zaman aşımına uğradı.") from error
        self.set_tool_link("remotion", root)

    def graphics_enabled(self):
        if root := self.linked_tool("graphics"):
            return hyperframes.compatible(root, self.root / "cuetocut/engine/assets/hyperframes")
        root = self.graphics_runtime()
        return (root / ".enabled").is_file() and hyperframes.installed(root)

    def graphics_switch(self, enable, *, three=False, existing=None):
        assets = self.root / "cuetocut/engine/assets/hyperframes"
        if enable and existing:
            root = Path(existing).resolve()
            if not hyperframes.compatible(root, assets):
                raise CloudError("Bu klasörde uyumlu bir CueToCut HyperFrames kurulumu bulunamadı.")
            self.set_tool_link("graphics", root)
            return
        root = self.tool_install_root() / ("graphics-" + hyperframes.VERSION)
        marker = root / ".enabled"
        if not enable:
            marker.unlink(missing_ok=True)
            self.set_tool_link("graphics", None)
            return
        try:
            hyperframes.install(root, assets)
            if three:
                hyperframes.install_three(root)
        except subprocess.TimeoutExpired as error:
            raise CloudError("Grafik kurulumu zaman aşımına uğradı. Bağlantını denetleyip tekrar dene.") from error
        except ValueError as error:
            raise CloudError(str(error)) from error
        marker.touch()
        self.set_tool_link("graphics", None)

    def check_graphics(self, stopped):
        if not (python := self.python()):
            raise CloudError("Deneme çekimi için önce Python’u kur.")
        if problem := self.check_work_resources():
            raise CloudError(problem)
        self.data.mkdir(parents=True, exist_ok=True)
        env = self.graphics_environment()
        for variable in source_api.KEY_ENV.values():
            env.pop(variable, None)
        try:
            with (device_slot(self.data, compute=True), tempfile.TemporaryFile() as report,
                  tempfile.TemporaryDirectory(prefix="ctc-check-") as folder):
                run_preparation_process([python, "-B", "-S", "-m", "cuetocut.engine.graphics_check", folder], stopped,
                                        timeout=600, cwd=self.root, env=env, stdout=report, stderr=subprocess.DEVNULL)
                report.seek(0)
                results = json.load(report)
                if not isinstance(results, dict) or not results or not all(isinstance(v, str) for v in results.values()):
                    raise ValueError("Invalid graphics report")
        except DeviceBusy:
            raise CloudError("Devam eden üretim bittikten sonra yeniden dene.") from None
        except (OSError, ValueError, subprocess.SubprocessError):
            raise CloudError("Deneme çekimi tamamlanamadı. Python bileşenlerini ve geçici diski kontrol et.") from None
        if self.linked_tool("graphics") and not env.get(hyperframes.ENV):
            for name in ("HyperFrames", "HTML", "WebGL 2", "Three.js"):
                results[name] = "Bağlı klasör doğrulanamadı."
        return results

    def prepare_dependencies(self, stopped=None, *, core=False):
        stopped = self.stop.is_set if stopped is None else stopped
        self.tool_install_root()
        if stopped():
            raise CloudError(PREPARATION_STOPPED)
        bootstrap = self.base_python()
        if not bootstrap:
            raise CloudError(PROBE_PROBLEMS["python_missing"])
        requirements = self.requirements.with_name("requirements-core.txt") if core else self.requirements
        if not requirements.is_file():
            raise CloudError("Bu kurulum paketinde üretim bileşenleri eksik. CueToCut’u yeniden kur.")
        log = self.python_env.parent / "setup.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        virtual = self.python_env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        finished = self.python_env / "setup.ok"
        try:
            finished.unlink(missing_ok=True)
            with (tempfile.TemporaryDirectory(prefix="install-", dir=log.parent) as temporary,
                  log.open("wb") as diagnostics):
                environment = {**os.environ, "TEMP": temporary, "TMP": temporary, "TMPDIR": temporary}
                output = {"stdout": diagnostics, "stderr": subprocess.STDOUT, "env": environment}
                run_preparation_process([bootstrap, "-I", "-m", "venv", str(self.python_env)], stopped, timeout=180, **output)
                pip = [str(virtual), "-I", "-m", "pip", "--disable-pip-version-check"]
                run_preparation_process([*pip, "install", "--no-cache-dir", "-r", str(requirements)], stopped,
                                        timeout=1800, **output)
                run_preparation_process([*pip, "check"], stopped, timeout=60, **output)
        except (OSError, subprocess.SubprocessError) as error:
            raise CloudError("Bileşen kurulumu tamamlanamadı. Disk alanını ve interneti kontrol edip yeniden dene.") from error
        write_local(finished, b"ok")
        self.recheck.set()
        if core:
            return "Temel kurulum tamamlandı. Yerleşik Türkçe ses paketlerini daha sonra ekleyebilirsin."

    def ema_models_folder(self):
        return self.data / "models" / "ema-lightning"

    def download_voice(self, stopped=None):
        stopped = self.stop.is_set if stopped is None else stopped
        self.tool_install_root()

        def progress(done, total, checking):
            self.setup_progress = (done, total, checking)

        try:
            check_stopped(stopped)
            folder = self.ema_models_folder()
            staging = folder / ".download"
            if device_path(staging.resolve()) != device_path(staging):
                raise CloudError("Ses modeli klasörü başka bir konuma yönlendiriliyor. Üretim diskini kontrol et.")
            staging.mkdir(parents=True, exist_ok=True)
            folder = folder.resolve(strict=True)
            staging = staging.resolve(strict=True)
            with model_download_lock(folder):
                missing = [Model(name, f"{EMA_REPO}/resolve/{EMA_REVISION}/{name}", size, digest)
                           for name, (size, digest) in EMA_FILES.items()
                           if not managed_ema_file(folder / name, size, digest)]
                if not missing:
                    return
                for model in missing:
                    prepared = staging / model.path
                    if os.path.lexists(prepared) and not managed_ema_file(prepared, model.size, model.sha256):
                        check_stopped(stopped)
                        prepared.unlink()
                install_models(staging, missing, progress, stopped, reserve=disk_reserve())
                for model in missing:
                    check_stopped(stopped)
                    if problem := self.storage_problem():
                        raise CloudError(problem)
                    (staging / model.path).replace(folder / model.path)
        except (DownloadError, ModelSetupError) as error:
            raise CloudError(str(error)) from error
        except OSError as error:
            raise CloudError("Ses modeli kaydedilemedi. Üretim diskini kontrol edip yeniden dene.") from error

    def prepare_draft_audio(self):
        if not self.python():
            raise CloudError("Önce CueToCut’ta Üretim hazırlığı bölümünü tamamla.")
        try:
            result = subprocess.run([self.python(), "-m", self.runner, "--prepare-draft-audio"], cwd=self.root,
                                    env=self.engine_environment(), capture_output=True,
                                    check=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            response = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise CloudError("Anlatım kaydı hazırlığı tamamlanamadı. İnternet bağlantısını ve disk alanını kontrol et.") from error
        if not response.get("ok"):
            raise CloudError(response.get("error") or "Anlatım kaydı hazırlığı tamamlanamadı.")
        self.recheck.set()

    def interrupt_writer_download(self):
        if active := self.writer_download_socket:
            try:
                # Wake a blocked read without touching Ollama or its shared model files.
                active.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def download_writer(self, check, stopped):
        url = urlsplit(check["endpoint"])
        if (url.scheme not in ("http", "https") or url.hostname not in ("127.0.0.1", "::1", "localhost")
                or url.username is not None or url.path or url.query or url.fragment):
            raise CloudError("Yazım modelini indirmek için yerel Ollama adresini kontrol et.")
        if stopped():
            return False
        configured = os.environ.get("OLLAMA_MODELS")
        folder = Path(configured).expanduser() if configured else Path.home() / ".ollama" / "models"
        try:
            volume = next((p for p in (folder, *folder.parents) if p.is_dir()), None)
            if volume is None:
                raise CloudError("Ollama model diski bağlı değil. Model klasörünü kontrol et.")
            if shutil.disk_usage(volume).free < disk_reserve():
                raise CloudError("Ollama model diskinde yeterli boş alan yok. İndirme başlamadı.")
        except OSError as error:
            raise CloudError("Ollama model diskinde boş alan denetlenemedi.") from error
        connector = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        connection = connector(url.hostname, url.port, timeout=25)
        deadline = time.monotonic() + 1800
        checked_layer = None
        try:
            connection.connect()
            self.writer_download_socket = connection.sock
            if stopped():
                return False
            body = json.dumps({"model": check["model"], "stream": True}).encode()
            connection.request("POST", "/api/pull", body, {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                if response.status != 200:
                    raise ValueError("Model download rejected")
                while not stopped() and time.monotonic() < deadline:
                    line = response.readline(16385)
                    if not line or len(line) > 16384:
                        break
                    event = json.loads(line)
                    if event.get("error"):
                        break
                    if event.get("status") == "success":
                        return True
                    done, total = event.get("completed"), event.get("total")
                    if type(done) is int and type(total) is int and 0 <= done <= total and total > 0:
                        layer = (event.get("digest"), total)
                        if layer != checked_layer:
                            if shutil.disk_usage(volume).free < disk_reserve() + total - done:
                                raise CloudError("Ollama model diskinde bu indirme için yeterli boş alan kalmadı.")
                            checked_layer = layer
                        self.setup_progress = (done, total)
            raise ValueError("Model download did not finish")
        except (OSError, http.client.HTTPException, ValueError, AttributeError) as error:
            if stopped():
                return False
            raise CloudError("Yazım modeli indirilemedi. Ollama’yı, interneti ve disk alanını kontrol edip yeniden dene.") from error
        finally:
            self.writer_download_socket = None
            connection.close()
            self.setup_progress = None

    def send(self, method, endpoint, payload, *, ideas_only=False):
        headers = JOB_HEADERS if endpoint == "claim" else {"Content-Type": "application/json"}
        if endpoint == "claim" and self.production_languages is not None:
            headers = {**headers, PRODUCTION_LANGUAGE_HEADER: ",".join(self.production_languages) or "none"}
            if self.edit_capabilities:
                headers[EDIT_HEADER] = ",".join(self.edit_capabilities)
            if self.recorded_voice_ready is not None:
                headers[RECORDED_VOICE_HEADER] = "1" if self.recorded_voice_ready else "0"
        if ideas_only:
            headers = {**headers, "X-CueToCut-Ideas-Only": "1"}
        if method == "PUT":
            payload, headers = self.job_update(payload)
        return self.local.client.request(method, "/api/v1/jobs/" + endpoint,
                                         json.dumps(payload, ensure_ascii=False).encode(), headers)

    def job_update(self, update):
        metadata = {"quality_findings", "recent_stages", "timeout_report", "can_continue", "extension_seconds",
                    "timing", "source_report", "video_sha256"}
        body = {key: value for key, value in update.items() if key not in metadata}
        if video := body.get("video"):
            video = body["video"] = video.copy()
            if not self.publication_assets:
                video.pop("captions_size", None)
                video.pop("publication_copy", None)
            if not self.project_export:
                video.pop("production_size", None)
            if not self.source_records:
                video.pop("source_records", None)
            if not self.source_records or not self.media_index:
                video.pop("media_index", None)
            if not self.source_records or not self.claim_evidence:
                video.pop("claim_evidence", None)
            if not self.platform_assets or not self.publication_assets:
                video.pop("platform_assets", None)
            if not self.platform_diagnostics:
                video.pop("platform_issue", None)
            if not self.caption_focus:
                layout = video.pop("caption_focus", {})
                if any(row["status"] in ("review","unknown") for row in layout.values()):
                    video.pop("release_checks", None)
                    video.pop("style_sample", None)
            if not self.speech_check:
                check = video.pop("speech_check", None)
                if check and check["pending"]:
                    # Older servers also require a complete report before automatic sharing.
                    video.pop("release_checks", None)
                    video.pop("style_sample", None)
            if not self.release_checks:
                video.pop("release_checks", None)
            if not self.style_samples or not self.release_checks or not update.get("video_sha256"):
                video.pop("style_sample", None)
            if not self.source_detail:
                video.pop("source_detail", None)
            if not self.quality_checks:
                video.pop("quality_checks", None)
            reports = video.get("caption_contrast") or {}
            if not self.caption_contrast or (not self.caption_safe_area and
                    any("outside_safe_area" in sample for sample in reports.values())):
                video.pop("caption_contrast", None)
            if not self.preference_checks:
                video.pop("preference_checks", None)
            if not self.music_track and video.get("scenes"):
                video["scenes"] = [
                    {**scene, "tracks": [track for track in scene["tracks"] if track["kind"] != "music"]}
                    if scene.get("tracks") else scene
                    for scene in video["scenes"]
                ]
            if not self.revision_references and video.get("changes"):
                video["changes"] = [
                    {key: value for key, value in change.items() if key != "reference_scene"}
                    for change in video["changes"]
                ]
        headers = {"Content-Type": "application/json"}
        if digest := update.get("video_sha256"):
            headers["X-CueToCut-Video-SHA256"] = digest
        if findings := update.get("quality_findings"):
            headers["X-CueToCut-Quality-Findings"] = ",".join(findings)
        if timeout := update.get("timeout_report"):
            headers["X-CueToCut-Timeout-Report"] = json.dumps(timeout, ensure_ascii=True, separators=(",", ":"))
        elif update.get("state") == "failed" and isinstance(recent := update.get("recent_stages"), list):
            steps = [step.strip() for step in recent if isinstance(step, str) and 0 < len(step.strip()) <= 120][-6:]
            if steps:
                encoded = json.dumps({"recent_stages": steps}, ensure_ascii=True, separators=(",", ":"))
                if len(encoded) <= 5000:
                    headers["X-CueToCut-Failure-Report"] = encoded
        if update.get("can_continue"):
            headers["X-CueToCut-Continue-Job"] = "1"
        if extension := update.get("extension_seconds"):
            headers["X-CueToCut-Extension-Seconds"] = str(extension)
        if timing := update.get("timing"):
            headers["X-CueToCut-Job-Timing"] = json.dumps(timing, separators=(",", ":"))
        if update.get("state") == "failed" and (report := update.get("source_report")):
            if not self.source_counts:
                report = {"scene": report["scene"], "checks": report["checks"]}
            if not self.source_diagnostics:
                report = {**report, "checks": {source: "unavailable" if state in source_api.SOURCE_CONNECTION_STATES else state
                                              for source, state in report["checks"].items()}}
            headers["X-CueToCut-Source-Report"] = json.dumps(report, ensure_ascii=True, separators=(",", ":"))
        return body, headers

    def storage_problem(self):
        if self.storage_error:
            return self.storage_error
        if not production_available(self.data, self.storage_marker):
            return PRODUCTION_DISCONNECTED
        return None

    def storage_volume(self):
        if problem := self.storage_problem():
            raise CloudError(problem)
        return self.data if self.storage_marker or self.data.is_dir() else self.local.path.parent

    @property
    def workspace(self):
        if problem := self.storage_problem():
            raise CloudError(problem)
        return self.data / "workspaces" / disk_key(self.scope)

    def outbox(self, job):
        return self.workspace / "outbox" / (disk_key(job["id"]) + ".json")

    @property
    def cloud_codex(self):
        try:
            return (self.workspace / "cloud-codex").read_bytes() == b"topic-only-v1"
        except (OSError, CloudError):
            return False

    def set_cloud_codex(self, enabled):
        marker = self.workspace / "cloud-codex"
        if enabled:
            write_local(marker, b"topic-only-v1")
        else:
            marker.unlink(missing_ok=True)
        self.recheck.set()

    @property
    def studio_method(self):
        try:
            saved = (self.workspace / "studio-method").read_text(encoding="ascii")
        except FileNotFoundError:
            # Existing paired libraries may already have opted into Codex Hybrid.
            return STUDIO_METHODS["hybrid:codex" if self.cloud_codex else "local"]
        except (OSError, UnicodeError, CloudError):
            return STUDIO_METHODS["local"]
        return STUDIO_METHODS.get(saved, STUDIO_METHODS["local"])

    def set_studio_method(self, mode, provider):
        for key, choice in STUDIO_METHODS.items():
            if choice == (mode, provider):
                write_local(self.workspace / "studio-method", key.encode("ascii"))
                return
        raise CloudError("Geçerli bir üretim yöntemi seç.")

    @property
    def codex_model(self):
        try:
            return director.codex_model((self.workspace / "codex-model").read_text(encoding="ascii"))
        except FileNotFoundError:
            return ""
        except (ValueError, OSError) as exc:
            raise CloudError("Üretim yönteminden Codex modelini yeniden seç.") from exc

    def set_codex_model(self, model):
        write_local(self.workspace / "codex-model", director.codex_model(model).encode("ascii"))
        self.recheck.set()

    @property
    def hybrid_voice(self):
        try:
            voice = (self.workspace / "hybrid-voice").read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return "ema"
        if voice not in HYBRID_VOICES:
            raise CloudError("Üretim yönteminden Türkçe anlatıcıyı yeniden seç.")
        return voice

    def set_hybrid_voice(self, voice):
        if voice not in HYBRID_VOICES:
            raise CloudError("Geçersiz anlatıcı.")
        write_local(self.workspace / "hybrid-voice", voice.encode("ascii"))

    @property
    def voice_profile(self):
        # Lives outside project archives, scoped to this Windows account and paired library.
        return self.local.path.parent / "voices" / self.scope / "sample.dpapi"

    @property
    def vox_config(self):
        return self.local.path.parent / "voxcpm2-runtime.json"

    @property
    def vox_folder(self):
        return self.data / "models" / "voxcpm2"

    @property
    def full_voice_file(self):
        return self.local.path.parent / "voxcpm2-service.dpapi"

    def full_voice_root(self):
        if value := os.environ.get(vox_assets.FULL):
            return value
        if not self.full_voice_file.is_file():
            return ""
        try:
            return protect(self.full_voice_file.read_bytes(), False).decode()
        except (OSError, ValueError):
            raise CloudError("Yerel ses servisi tercihi okunamadı.") from None

    def set_full_voice(self, root):
        if root:
            if not vox_assets.service_ready(root, verify=True):
                raise CloudError(f"{vox_assets.engine_name(root)} doğrulanamadı. Kurulum klasörünü ve paylaşılan çalışma ortamını denetle.")
            write_local(self.full_voice_file, protect(str(root).encode(), True))
        else:
            self.full_voice_file.unlink(missing_ok=True)
        self.recheck.set()

    def vox_ready(self):
        try:
            if root := self.full_voice_root():
                return vox_assets.service_ready(root)
            return vox_assets.ready(vox_assets.paths(self.vox_folder, self.vox_config))
        except ValueError:
            return False

    def prepare_vox(self, progress, stopped):
        self.tool_install_root()
        if root := self.full_voice_root():
            if not vox_assets.service_ready(root, verify=True):
                raise CloudError(f"{vox_assets.engine_name(root)} paketi doğrulanamadı.")
            return
        if self.vox_config.is_file() and self.vox_ready():
            if not vox_assets.ready(vox_assets.paths(self.vox_folder, self.vox_config), full=True):
                raise CloudError(vox_assets.PACK_ERROR)
            return
        self.vox_folder.mkdir(parents=True, exist_ok=True)
        with model_download_lock(self.vox_folder):
            vox_assets.install(self.vox_folder, progress, stopped, download_checked, disk_reserve())
            if not self.vox_ready():
                raise CloudError(vox_assets.PACK_ERROR)

    def import_voice(self, source, *, consent):
        if consent is not True:
            raise CloudError("Kendi sesini kullanmak için izin kutusunu işaretle.")
        tools = self.video_tools_directory()
        sample = vox_assets.reference(Path(source), Path(tools) / "ffmpeg.exe" if tools else "ffmpeg")
        write_local(self.voice_profile, protect(sample, True))

    @property
    def personal_voice(self):
        return self.voice_profile.with_suffix(".enabled").is_file()

    def voice_pin(self):
        try:
            if not self.vox_ready():
                raise CloudError(vox_assets.PACK_ERROR)
            return hashlib.sha256(protect(self.voice_profile.read_bytes(), False)).hexdigest()
        except OSError:
            raise CloudError(vox_assets.PROFILE_ERROR) from None

    def set_personal_voice(self, enabled):
        marker = self.voice_profile.with_suffix(".enabled")
        if enabled:
            self.voice_pin()
            write_local(marker, b"local-and-hybrid")
        else:
            marker.unlink(missing_ok=True)
        self.recheck.set()

    def forget_voice(self):
        self.set_personal_voice(False)
        self.voice_profile.unlink(missing_ok=True)

    def voice_session(self, pin):
        return json.dumps({"profile": str(self.voice_profile), "pin": pin,
                           "config": str(self.vox_config), "folder": str(self.vox_folder)})

    def preview_voice(self):
        if self.engine_active.is_set():
            raise CloudError("Ses denemesi için devam eden üretimin tamamlanmasını bekle.")
        if not self.python():
            raise CloudError("Önce Üretim hazırlığı bölümünden Python bileşenlerini kur.")
        env = self.engine_environment()
        env[vox_assets.SESSION] = self.voice_session(self.voice_pin())
        try:
            result = subprocess.run([self.python(), "-m", self.runner, "--preview-voice"], cwd=self.root,
                                    env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=780,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            raise CloudError("Ses denemesi başlatılamadı. Üretim bileşenlerini kontrol et.") from None
        if result.returncode or not result.stdout.startswith(b"RIFF"):
            error = result.stderr.decode("utf-8", "replace")
            raise CloudError(error[4:] if error.startswith("VOX:") else
                             "Ses denemesi başarısız. Üretim bileşenleri ve FFmpeg kurulumunu denetle.")
        return result.stdout

    def hybrid_languages(self):
        if not self.cloud_codex or not shutil.which("codex.exe" if os.name == "nt" else "codex"):
            return ()
        try:
            storytelling.directions("tr", self.root)
        except ValueError:
            return ()
        checks = (self.readiness or {}).get("checks", {})
        if not all(checks.get(k, {}).get("ready") for k in ("engine", "ffmpeg", "disk")):
            return ()
        return tuple(lang for lang, voice in (("tr","voice"), ("en","voice_en")) if checks.get(voice, {}).get("ready"))

    def claim_hybrid(self):
        languages = self.hybrid_languages()
        if not languages or self.work_hold():
            return None
        headers = {**JOB_HEADERS, PRODUCTION_LANGUAGE_HEADER:",".join(languages),
                   "X-CueToCut-Hybrid":"codex", RECORDED_VOICE_HEADER:"0"}
        for key in ("X-CueToCut-Script-Input", "X-CueToCut-Draft-Media"):
            headers.pop(key, None)
        return self.local.client.request("POST", "/api/v1/jobs/claim", b"{}",headers)["job"]

    def hybrid_request(self, job):
        if not self.cloud_codex or not hybrid_topic(job):
            return None
        if (self.workspace / "projects" / disk_key(job["project"]) / "inputs.json").exists():
            return None
        # Project and job IDs stay on the original queue. Build a minimal, local editor input.
        request = {k:job[k] for k in ("id", "project", "kind", "channel", "language", "topic")}
        options = {k:job["options"][k] for k in ("language", "style", "genre", "target_seconds") if k in job["options"]}
        if options.get("style","auto") == "auto" and needs_blender(job["topic"]) and not mixed_3d(job["topic"]):
            options["style"] = "technical"
        boundaries = [{k:rule[k] for k in ("rule_id","note","is_boundary","kind") if k in rule}
                      for rule in job.get("preferences",()) if rule.get("is_boundary")]
        return dict(request, title=job["topic"][:160], options=options, language=options.get("language", job["language"]),
                    channel_name="", concept="", base=None, comments=[], preferences=boundaries,
                    pronunciations=job.get("pronunciations",[]), provider="codex", mode="hybrid")

    def cancelled_local_job(self, job):
        return self.outbox(job).with_suffix(".cancelled")

    def held_local_job(self, job):
        return self.outbox(job).with_suffix(".held")

    def is_held_local_job(self, job):
        identifier = job.get("id")
        return identifier is not None and identifier == job.get("project") and self.held_local_job(job).is_file()

    def sync_cancelled_local_job(self, job):
        identifier = job.get("id")
        if identifier is None or identifier != job.get("project") or not self.cancelled_local_job(job).is_file():
            return False
        # Older clients could stop after sending a start before saving a local checkpoint.
        self.send("PUT", identifier, {"state": "failed", "stage": "İptal edildi", "progress": 0})
        return True

    def job_paths(self, job):
        key = disk_key(job["id"])
        state = self.workspace / "jobs" / key
        final = self.workspace / "projects" / disk_key(job["project"]) / "versions" / key if job["project"] else None
        return state, final

    def archive_project(self, identifier, target, *, free_space=False, schedule=None):
        if free_space and not self.archive_space:
            raise CloudError("Diskte yer açmak için güncel Cloud paneline bağlan.")
        snapshot = self.local.client.request("GET", f"/api/v1/archive-projects/{UUID(identifier)}")
        confirm = self.confirm_archive_release
        if schedule:
            confirm = lambda receipt: self.confirm_archive_release(receipt, schedule=schedule)
        return archives.archive_project(self.data, self.workspace, snapshot, target,
                                        free_local=confirm if free_space else None, schedule=schedule)

    def confirm_archive_release(self, receipt, *, schedule=None):
        identifier = receipt["project"]
        marker = self.archive_local_marker(identifier)
        if schedule:
            marker.unlink(missing_ok=True)
        else:
            # Until Cloud acknowledges the release, a restart must keep the local copy.
            write_local(marker, receipt["sha256"].encode("ascii"))
        try:
            result = self.send_archive_receipt(receipt, free_local=True, schedule=schedule)
        except CloudError as error:
            if not schedule and (error.status is None or error.status in (408, 429) or error.status >= 500):
                raise CloudError("Cloud onayı alınamadı. Windows bağlanınca yerel kopyayı tekrar Cloud’a bildirecek.",
                                 error.status) from error
            raise
        if result.get("archive_only") is not True:
            raise CloudError("Cloud yer açma işlemini doğrulamadı. Yerel dosyalar korundu.")
        marker.unlink(missing_ok=True)

    def send_archive_receipt(self, receipt, *, free_local=False, schedule=None):
        payload = {key: receipt[key] for key in ("sha256", "size", "versions")}
        headers = JOB_HEADERS
        if isinstance(records_sha256 := receipt.get("records_sha256"), str) and archives.DIGEST.fullmatch(records_sha256):
            headers = {**JOB_HEADERS, "X-CueToCut-Archive-Records-SHA256": records_sha256}
        if free_local:
            payload["free_local"] = True
        if schedule:
            payload["schedule"] = schedule
        return self.local.client.request("PUT", f"/api/v1/archive-projects/{receipt['project']}",
                                         json.dumps(payload).encode(), headers)

    def archive_local_marker(self, identifier):
        return self.workspace / "archives" / (disk_key(identifier) + ".local")

    def sync_archive_local_copies(self):
        for identifier, receipt in archives.project_receipts(self.workspace).items():
            pending = self.archive_local_marker(identifier)
            if not pending.is_file():
                continue
            try:
                with device_slot(self.data):
                    with pending.open(encoding="ascii") as stream:
                        digest = stream.read(65)
                    base = archives.project_location(self.data, self.workspace, identifier)
                    if receipt["sha256"] == digest and not base.exists() and archives.reclaim_path(base, digest).is_dir():
                        if not archives.restore_staged_copy(base, receipt):
                            continue
                    if base.is_dir() and receipt["sha256"] == digest:
                        local = archives.verified_local_receipt(base, receipt)
                        archives.check_versions(base, local["snapshot"], problem="existing")
                        body = json.dumps({"sha256": digest}).encode()
                        result = self.local.client.request("PUT", f"/api/v1/archive-projects/{identifier}/local-copy",
                                                           body, JOB_HEADERS)
                        if result.get("recorded") is not True:
                            return
                    pending.unlink(missing_ok=True)
            except CloudError as error:
                if error.status == 404:
                    continue
                return
            except (archives.ArchiveError, ValueError, KeyError, TypeError):
                continue
            except (DeviceBusy, OSError):
                return
            break

    def sync_archive_status(self):
        attempted = 0
        for identifier, receipt in archives.project_receipts(self.workspace).items():
            if self.stop.is_set():
                return
            versions = receipt.get("versions")
            if receipt.get("schedule") or not isinstance(versions, list) or not 1 <= len(versions) <= 1000:
                continue
            marker = self.workspace / "archives" / (disk_key(identifier) + ".recorded")
            try:
                with marker.open("rb") as stream:
                    if stream.read(65) == receipt["sha256"].encode("ascii"):
                        continue
            except FileNotFoundError:
                pass
            except OSError:
                continue
            try:
                result = self.send_archive_receipt(receipt)
                if result.get("recorded") is True:
                    write_local(marker, receipt["sha256"].encode("ascii"))
            except CloudError as error:
                if error.status not in (404, 422):
                    return
            except OSError:
                return
            attempted += 1
            if attempted >= 5:
                return

    def sync_archive_schedule(self):
        def claim(status):
            body = json.dumps({"target": status}).encode()
            return self.local.client.request("POST", "/api/v1/archive-schedules/next", body, JOB_HEADERS).get("archive")

        task = claim("check")
        if not task or self.stop.is_set():
            return
        executable = archives.archive_helper(self.data)
        target = None
        if task["state"] == "check":
            waiting = "setup"
            if executable:
                try:
                    target = archives.transfer_target(self.workspace, executable)
                except archives.ArchiveError as error:
                    if error.code == "location":
                        waiting = "location"
                except (OSError, ValueError):
                    pass
            task = claim("ready" if target else waiting)
            if not task or self.stop.is_set():
                return
        identifier, run = str(UUID(task["project"])), str(UUID(task["run"]))
        previous_message = self.message
        self.current, self.message = task["title"], "Proje Drive’a arşivleniyor."
        free_space = task["mode"] == "space"
        problem = None
        try:
            if not executable:
                raise archives.ArchiveError("Google Drive bağlantısını hazırla.", code="setup")
            if task["state"] == "cleanup":
                receipt = archives.receipt_for_restore(self.workspace, identifier, task["sha256"])
                if not receipt or receipt.get("schedule") != run:
                    raise archives.ArchiveError("Yer açma kaydı bu bilgisayarda bulunamadı.", code="cleanup")
                target = archives.archive_target(executable, self.workspace, receipt["target"])
                archives.finish_scheduled_cleanup(self.data, self.workspace, receipt, target,
                                                  lambda record: self.confirm_archive_release(record, schedule=run))
            else:
                target = target or archives.transfer_target(self.workspace, executable)
                receipt = self.archive_project(identifier, target, free_space=free_space, schedule=run)
                if not free_space:
                    self.send_archive_receipt(receipt, schedule=run)
        except DeviceBusy:
            return
        except CloudError as error:
            if error.status is None or error.status >= 429:
                return
            problem = "files"
        except archives.ArchiveError as error:
            problem = error.code if error.code in ("setup", "location", "integrity", "files", "cleanup") else "transfer"
        except (OSError, ValueError, KeyError, TypeError):
            problem = "files"
        finally:
            self.current = None
            self.message = previous_message
        if problem or free_space:
            try:
                self.local.client.request("PUT", f"/api/v1/archive-schedules/{identifier}/{run}",
                                          json.dumps({"problem": problem}).encode(), JOB_HEADERS)
            except CloudError as error:
                if error.status != 404:
                    raise

    def restore_archived_project(self, receipt, target=None):
        snapshot = archives.restore_project(self.data, self.workspace, receipt, target)
        if snapshot is None:
            return None
        for version in snapshot["versions"]:
            _, final = self.job_paths({"id": version["id"], "project": snapshot["project"]["id"]})
            try:
                digest = (version.get("details") or {}).get("video_sha256")
                artifacts = None
                proof, _ = archives.read_production_receipt(final / "receipt.json")
                if proof is not None and "artifact_sha256" in proof:
                    _, approved_digest, artifacts = archives.production_integrity(proof)
                    if digest and approved_digest and digest != approved_digest:
                        raise ValueError(VIDEO_VERIFICATION_DETAIL)
                    digest = digest or approved_digest
                self.local.index(final / "video.mp4", version["id"], expected_digest=digest, expected_artifacts=artifacts)
            except (CloudError, OSError, KeyError, TypeError, ValueError) as error:
                raise archives.ArchiveError("Geri yüklenen video veya yayın dosyası doğrulanamadı.", code="integrity") from error
        if receipt.get("full_project") is True:
            write_local(self.archive_local_marker(receipt["project"]), receipt["sha256"].encode("ascii"))
        return snapshot

    def sync_archive_restore(self):
        if self.stop.is_set():
            return
        task = self.local.client.request("GET", "/api/v1/archive-restores/next").get("restore")
        if not task or self.stop.is_set():
            return
        previous_message = self.message
        self.current = task["title"]
        self.message = "Proje arşivden geri yükleniyor."
        problem = None
        try:
            if not task["current"]:
                raise archives.ArchiveError("Yedek güncellemesi gerekiyor.", code="outdated")
            receipt = archives.receipt_for_restore(self.workspace, task["project"], task["sha256"])
            if not receipt and not task.get("relocate"):
                raise archives.ArchiveError("Bu bilgisayarda doğrulama kaydı bulunamadı.", code="receipt")
            if not receipt or not self.restore_archived_project(receipt):
                executable = archives.archive_helper(self.data)
                if not executable:
                    raise archives.ArchiveError("Google Drive bağlantısını denetle.", code="setup")
                if receipt:
                    target = archives.archive_target(executable, self.workspace, receipt["target"])
                    self.restore_archived_project(receipt, target)
                else:
                    target = archives.transfer_target(self.workspace, executable)
                    receipt = {key: task[key] for key in ("project", "title", "sha256", "size", "versions")}
                    receipt["target"] = target.address
                    self.restore_archived_project(receipt, target)
                    archives.save_receipt(self.workspace, receipt)
        except DeviceBusy:
            return
        except archives.ArchiveError as error:
            problem = error.code
        except (CloudError, OSError, ValueError, KeyError, TypeError):
            problem = "transfer"
        finally:
            self.current = None
            self.message = previous_message
        self.local.client.request("PUT", f"/api/v1/archive-restores/{UUID(task['id'])}",
                                  json.dumps({"problem": problem}).encode(), JOB_HEADERS)

    def local_jobs(self, *, include_held=False):
        jobs = []
        outbox = self.workspace / "outbox"
        paths = outbox.glob("*.json")
        if include_held:
            paths = chain(paths, outbox.glob("*.held"))
        for path in paths:
            try:
                job = read_json(path)
                if isinstance(job, dict) and "local_created" in job:
                    jobs.append(job)
            except (OSError, ValueError):
                self.local_problem = "Bir yerel işin kaydı okunamadı. Dosyalar bilgisayarda saklandı."
        ranked = any("queue_rank" in job for job in jobs)
        return sorted(jobs, key=lambda job: (ranked and not self.local_job_started(job), job.get("queue_rank", 0),
                                             job["local_created"], job["id"]))

    def local_job_started(self, job):
        state, final = self.job_paths(job)
        return (job["id"] == self.starting_local_job
                or any((state / name).exists() for name in ("job.json", "status.json", "cloud-start", "cloud-hold"))
                or any((final / name).exists() for name in ("receipt.json", "video.mp4")))

    def can_remove_local_job(self, identifier):
        job = {"id": identifier, "project": identifier}
        return ((self.outbox(job).is_file() or self.held_local_job(job).is_file())
                and not self.local_job_started(job))

    def set_local_job_held(self, identifier, *, held):
        job = {"id": identifier}
        with self.local_queue_lock:
            if not self.can_remove_local_job(identifier):
                raise CloudError("İşin durumu değişti. Yerel işler listesini kontrol et.")
            queued, waiting = self.outbox(job), self.held_local_job(job)
            source, destination = (queued, waiting) if held else (waiting, queued)
            if not source.is_file():
                return
            if destination.exists():
                raise CloudError("Yerel işin iki sıra kaydı var. İşin durumunu yeniden kontrol et.")
            # Older clients only start .json entries, including after a rollback.
            source.rename(destination)
            if not held:
                self.local_start_retry_at.pop(identifier, None)
            self.local_queue_revision += 1

    def prioritize_local_job(self, identifier):
        with self.local_queue_lock:
            if not self.outbox({"id": identifier}).is_file() or not self.can_remove_local_job(identifier):
                raise CloudError("İşin durumu değişti. Yerel işler listesini kontrol et.")
            jobs = self.local_jobs()
            job = next((item for item in jobs if item["id"] == identifier), None)
            if not job:
                raise CloudError("Yerel iş bulunamadı.")
            ranked = {**job, "queue_rank": min(item.get("queue_rank", 0) for item in jobs) - 1}
            write_local(self.outbox(job), json.dumps(ranked, ensure_ascii=False).encode())
            self.local_queue_revision += 1

    def remove_waiting_local_job(self, identifier):
        job = {"id": identifier}
        with self.local_queue_lock:
            if not self.can_remove_local_job(identifier):
                raise CloudError("İşin durumu değişti. Yerel işler listesini kontrol et.")
            queued = self.outbox(job)
            source = queued if queued.is_file() else self.held_local_job(job)
            source.rename(self.cancelled_local_job(job))
            self.local_start_retry_at.pop(identifier, None)

    def local_start_due(self, job):
        identifier = job["id"]
        if self.local.online.is_set():
            return time.monotonic() >= self.local_start_retry_at.get(identifier, 0)
        return job.get("options", {}).get("genre") != "factual" and not self.local_sync_problem(identifier)

    def start_local_job(self, job, *, queue_revision=None):
        with self.local_queue_lock:
            if queue_revision is not None and queue_revision != self.local_queue_revision:
                return False
            if self.starting_local_job is not None or not self.outbox(job).is_file() or not self.local_start_due(job):
                return False
            self.starting_local_job = job["id"]
        try:
            directory, _ = self.job_paths(job)
            update = read_json(directory / "status.json") or {
                "state": "running", "stage": "Yerel üretim başlatılıyor", "progress": 0,
            }
            if not self.sync_local(job, update, starting=True):
                return False
            self.current = job["title"]
            self.run_ready(job, local_job=True)
            return True
        finally:
            with self.local_queue_lock:
                self.starting_local_job = None

    def studio_clip(self, identifier):
        state, final = self.job_paths({"id": identifier, "project": identifier})
        clip = final / "video.mp4"
        if not clip.is_file() or not (final / "receipt.json").is_file():
            return None
        try:
            update = read_json(state / "status.json") or {}
        except (OSError, ValueError):
            update = {}
        return None if isinstance(update, dict) and update.get("stage") == VIDEO_VERIFICATION_FAILED else clip

    def local_sync_problem(self, identifier):
        try:
            return (self.workspace / "jobs" / disk_key(identifier) / LOCAL_SYNC_PROBLEM).read_text(encoding="utf-8")
        except (CloudError, OSError, ValueError):
            return ""

    def save_local_sync_problem(self, identifier, problem):
        try:
            path = self.workspace / "jobs" / disk_key(identifier) / LOCAL_SYNC_PROBLEM
            if not problem:
                path.unlink(missing_ok=True)
            elif self.local_sync_problem(identifier) != problem:
                write_local(path, problem.encode("utf-8"))
        except (CloudError, OSError):
            pass

    def studio_rows(self):
        storage_available = not self.storage_problem()
        pending = {job["id"]: job for job in self.local_jobs(include_held=True)} if storage_available else {}
        rows = []
        for identifier, job in pending.items():
            directory, _ = self.job_paths(job)
            sync_problem = (directory / LOCAL_SYNC_PROBLEM).is_file()
            if self.studio_clip(identifier):
                stage = "Hazır · Eşitleme sorunu" if sync_problem else "Hazır · Eşitleme bekliyor"
            elif sync_problem:
                stage = "Eşitleme sorunu" if self.local_job_started(job) else "Cloud kaydı bekliyor"
            elif (directory / "cloud-hold").is_file():
                stage = "Cloud’da duraklatıldı"
            elif self.is_held_local_job(job):
                stage = "Beklemede"
            elif (job.get("options", {}).get("genre") == "factual" and not self.local.online.is_set()
                  and not (directory / "status.json").exists()):
                stage = "Kaynaklar için bağlantı bekleniyor"
            else:
                try:
                    status = read_json(directory / "status.json") or {}
                    stage = status.get("stage") or ("Başlatılıyor" if self.local_job_started(job) else "Sırada")
                except (OSError, ValueError, AttributeError):
                    stage = "İş kaydı okunamadı"
            rows.append((identifier, job["title"], stage))

        history = []
        for identifier, entry in self.local.files.items():
            if identifier in pending:
                continue
            if title := self.local.imported_title(identifier):
                try:
                    available = Path(entry["path"]).is_file()
                except (OSError, ValueError):
                    available = False
                stage = "Hazır"
                if not available:
                    stage = "Dosya bulunamadı"
                elif identifier in self.local.pending_clips:
                    stage = "Hazır · Eşitleme bekliyor"
                rows.append((identifier, title, stage))
                continue
            if not storage_available:
                continue
            try:
                if not self.studio_clip(identifier):
                    continue
                directory, _ = self.job_paths({"id": identifier, "project": identifier})
                job = (read_json(directory / "job.json") or {})["job"]
                if isinstance(job, dict) and job.get("id") == job.get("project") == identifier:
                    history.append((float(job["local_created"]), identifier, job["title"]))
            except (CloudError, OSError, ValueError, KeyError, TypeError):
                continue
        rows.extend((identifier, title, "Hazır") for _, identifier, title in sorted(history, reverse=True))
        return rows

    def refresh_channels(self):
        channels = self.local.client.request("GET", "/api/v1/channels")["channels"]
        write_local(self.workspace / "channels.json", json.dumps(channels, ensure_ascii=False).encode())
        self.channels = channels

    def channel_files(self, channel):
        record = self.workspace / "channel-files" / (disk_key(channel) + ".json")
        try:
            paths = read_json(record)
            if paths is None:
                return ()
            if not isinstance(paths, list) or any(
                not isinstance(path, str) or not Path(path).is_absolute()
                or Path(path).suffix.lower() not in LOCAL_MEDIA for path in paths
            ):
                raise ValueError("Invalid channel files")
            return tuple(map(Path, paths))
        except (OSError, ValueError) as error:
            raise CloudError("Bu kanalın dosya listesi açılamadı. Diskin bağlı olduğunu kontrol et.") from error

    def update_channel_files(self, channel, *, add=(), remove=()):
        files = self.channel_files(channel)
        added = tuple(device_path(Path(path).absolute()) for path in add)
        try:
            if any(path.suffix.lower() not in LOCAL_MEDIA or not path.is_file() for path in added):
                raise CloudError("Bu kanal için bilgisayarından geçerli bir görsel, klip veya anlatım kaydı seç.")
            remaining = [path for path in files if path not in remove]
            updated = tuple(dict.fromkeys((*remaining, *added)))
            if updated != files:
                record = self.workspace / "channel-files" / (disk_key(channel) + ".json")
                write_local(record, json.dumps(list(map(str, updated)), ensure_ascii=False).encode())
        except OSError as error:
            raise CloudError("Dosya listesi kaydedilemedi. Diskin bağlı olduğunu kontrol et.") from error
        return updated

    @property
    def studio_draft_path(self):
        return self.local.path.with_suffix(".studio-draft.json")

    def has_studio_job(self, identifier):
        job = {"id": identifier, "project": identifier}
        with self.local_queue_lock:
            return (self.outbox(job).is_file() or self.held_local_job(job).is_file()
                    or self.cancelled_local_job(job).is_file() or self.local_job_started(job))

    def load_studio_draft(self):
        draft = read_json(self.studio_draft_path)
        if draft is None:
            return None
        if (not isinstance(draft, dict) or not isinstance(draft.get("id"), str) or
                not isinstance(draft.get("topic"), str) or not isinstance(draft.get("script"), str) or
                draft.get("seconds") not in DURATION_LIMITS or draft.get("genre", "fiction") not in tuple(LOCAL_GENRES) or
                (draft.get("style") is not None and
                 (not isinstance(draft["style"], str) or draft["style"] not in LOCAL_STYLES))):
            raise ValueError("Invalid studio draft")
        UUID(draft["id"])
        if draft.get("channel") is not None and not isinstance(draft["channel"], str):
            raise ValueError("Invalid draft channel")
        for field in ("media", "channel_media"):
            paths = draft.get(field)
            if not isinstance(paths, list) or any(not isinstance(path, str) or not Path(path).is_absolute()
                                                  or Path(path).suffix.lower() not in LOCAL_MEDIA for path in paths):
                raise ValueError("Invalid draft file selection")
        if draft.get("submitting") and self.has_studio_job(draft["id"]):
            with suppress(OSError):
                self.studio_draft_path.unlink(missing_ok=True)
            return None
        return draft

    def save_studio_draft(self, draft):
        write_local(self.studio_draft_path, json.dumps(draft, ensure_ascii=False).encode("utf-8"))

    def create_local_job(self, channel, topic, seconds, source=None, *, script="", visual_style=None, genre="fiction",
                         draft_id=None, codex=False, confirmed_language=None, mode="local", provider=None):
        jid = str(UUID(draft_id)) if draft_id else str(uuid4())
        if draft_id and self.has_studio_job(jid):
            return {"id": jid}
        topic = topic.strip()
        script = script.strip()
        if not isinstance(genre, str) or genre not in LOCAL_GENRES:
            raise CloudError("Video türünü seç.")
        if visual_style is not None and (not isinstance(visual_style, str) or visual_style not in LOCAL_STYLES):
            raise CloudError("Galeriden bir görsel tarz seç.")
        if seconds in DURATION_LIMITS and (problem := local_script_error(script, seconds)):
            raise CloudError(problem)
        if script and not topic:
            topic = " ".join(script.split())[:100].strip()
        if not 3 <= len(topic) <= 2500 or seconds not in DURATION_LIMITS:
            raise CloudError("Konuyu 3–2500 karakterle yaz ve bir süre seç.")
        if self.local.online.is_set():
            try:
                self.refresh_channels()
            except CloudError:
                pass
        profile = next((item for item in self.channels if item["id"] == channel), None)
        if not profile:
            raise CloudError("Cloud’a bağlanıp bir kanal oluştur veya mevcut kanalını yeniden seç.")
        if profile.get("default_style") == "full3d" and visual_style is None:
            if mode != "hybrid" or provider != "codex" or genre != "factual" or script or source:
                raise CloudError("Tam 3D için yalnızca konu yaz. Bilgilendirici ve Hybrid → Codex seç. Blender gerekli.")
            direction = "\nFully 3D Blender."
            if len(topic) + len(direction) > 2500:
                raise CloudError("Tam 3D için konuyu 2482 karaktere kısalt.")
            topic += direction
        job = {"id": jid, "project": jid, "kind": "produce", "title": " ".join(topic.split())[:100].strip(),
               "topic": topic, "channel": channel, "channel_name": profile["name"], "concept": profile["concept"],
               "language": profile["language"], "base": None, "comments": [], "local_created": time.time(),
               "preferences": profile.get("preferences", []),
               "options": {"language": profile["language"], "target_seconds": seconds, "genre": genre,
                           "style": channel_style(profile) if visual_style is None else visual_style}}
        if audience := profile.get("audience"):
            job["audience"] = audience
        if script:
            job["options"]["script"] = script
        if mode == "local" and provider is not None:
            raise CloudError("Yerel üretim için bir dış sağlayıcı seçilemez.")
        if mode != "local":
            if mode not in ("hybrid","cloud") or provider not in remote.LABELS or codex:
                raise CloudError("Üretim modu veya sağlayıcı desteklenmiyor.")
            if script or source or not supports_sources(job):
                raise CloudError("Yalnızca konu gir. Bilgilendirici türünü ve uyumlu bir tarzı seç. " +
                                 ", ".join(LOCAL_STYLES[k] for k in art_direction.SOURCE_STYLES))
            if confirmed_language != profile["language"]:
                raise CloudError("Kanal dilini kontrol edip tekrar başlat.")
            keys = {name:self.ai_key(name) for name in remote.required_keys(mode, provider)}
            for name, value in keys.items():
                if not value:
                    raise CloudError(f"{remote.LABELS[name]} API anahtarı gerekli. Üretim yöntemini açıp bağlantıyı ekle.")
            # Never pass private channel preferences, examples or profile text to the external editor.
            job.update(mode=mode, provider=provider, concept="", channel_name="", preferences=[])
            job.pop("audience", None)
        sources = (source,) if isinstance(source, (str, os.PathLike)) else source or ()
        # Device-only metadata, never in job options sent to the planning provider or Cloud.
        if mode != "cloud" and self.personal_voice and not any(
                LOCAL_MEDIA.get(Path(path).suffix.lower()) == "audio" for path in sources):
            job["voice_pin"] = self.voice_pin()
        # Planning-only consent does not carry over into rendering or review.
        if codex:
            if script or source:
                raise CloudError("Codex planlaması yalnızca konu ile başlar. Hazır metin ve dosyalar için Yerelde üret’i seç.")
            if confirmed_language and confirmed_language != profile["language"]:
                raise CloudError("Kanalın dili değişti. Güncel seçimlerle Codex planını yeniden başlat.")
        if codex or provider:
            options = {"provider":provider, "key":keys[provider]} if provider in remote.KEYS else {}
            if provider == "codex" or codex:
                options["model"] = job["codex_model"] = self.codex_model
            job["scene_guide"] = director.plan(self.root, topic, seconds, genre, profile["language"], job["options"]["style"], **options)
            if provider:
                job["generated_guide"] = True
        if mode == "local" and (pronunciations := [rule for rule in profile.get("pronunciations", ()) if rule["language"] == job["language"]]):
            job["pronunciations"] = pronunciations
        project = self.workspace / "projects" / disk_key(jid)
        manifest = project / "inputs.json"
        assets = []
        try:
            if draft_id and (inputs := project / "inputs").is_dir():
                resolved_project = project.resolve()
                if inputs.resolve().parent != resolved_project or not resolved_project.is_relative_to(self.workspace.resolve()):
                    raise CloudError("Taslak dosyalarının bulunduğu klasörü kontrol et.")
                # A process exit can leave an incomplete copy before the job is queued.
                for path in inputs.iterdir():
                    if re.fullmatch(r"source-[1-6]", path.stem) and path.suffix.lower() in LOCAL_MEDIA and path.is_file():
                        path.unlink()
                manifest.unlink(missing_ok=True)
            if sources:
                assets = stage_project_media(project, manifest, "source-", sources)
            write_local(self.outbox(job), json.dumps(job, ensure_ascii=False).encode())
        except OSError as error:
            if assets:
                discard_project_media(project, manifest, "source-", assets)
            raise CloudError("Yerel proje kaydedilemedi. Disk alanını ve seçilen dosyayı kontrol et.") from error
        self.recheck.set()
        return job

    def media_drafts(self):
        return self.local.client.request("GET", "/api/v1/drafts?repairable=true")["drafts"]

    def repair_draft_file(self, draft, source):
        project = self.workspace / "projects" / disk_key(draft["id"])
        inputs = project / "inputs"
        manifest = draft_media_manifest(project, draft["media_version"])
        try:
            if (project.resolve() != project.parent.resolve() / project.name
                    or inputs.resolve() != project.resolve() / "inputs" or manifest.resolve().parent != project.resolve()):
                raise ValueError("Unexpected project directory")
            assets = read_json(manifest)
            if not assets or draft_media_metadata(assets) != draft["media_items"]:
                raise ValueError("Missing or outdated media manifest")
        except (OSError, KeyError, TypeError, ValueError):
            raise CloudError("Dosyanın ilk kaydı bulunamadı. Projeyi yedekten geri yükle veya yeni bir taslakta dosyaları ekle.") from None

        reserve = disk_reserve()
        candidate = copy_input(source, project, "repair-" + uuid4().hex, reserve)
        staged = project / candidate["relpath"]
        try:
            matches = [asset for asset in assets if asset.get("fingerprint") == candidate["fingerprint"]
                       and asset["kind"] == candidate["kind"] and asset["size"] == candidate["size"]]
            if not matches:
                raise CloudError("Seçilen dosya, üretim için onaylanan dosyalardan biriyle eşleşmedi.")
            for asset in matches:
                target = project / asset["relpath"]
                if target.resolve().parent != inputs.resolve():
                    raise CloudError("Kayıtlı dosyanın konumu geçersiz. Projeyi yedekten geri yükle.")
                try:
                    with target.open("rb") as existing:
                        matches_original = hashlib.file_digest(existing, "sha256").hexdigest() == asset["fingerprint"]
                except FileNotFoundError:
                    matches_original = False
                if not matches_original:
                    os.replace(staged, target)
                    return asset["filename"]
            return None
        finally:
            staged.unlink(missing_ok=True)

    def set_draft_media(self, draft, sources, *, expected_channel=None):
        if draft.get("production_at"):
            raise CloudError(DRAFT_MEDIA_PLANNED, 409)
        version = str(uuid4())
        prefix = disk_key(version) + "-"
        previous = draft.get("media_version")
        project = self.workspace / "projects" / disk_key(draft["id"])
        manifest = draft_media_manifest(project, version)
        assets = stage_project_media(project, manifest, prefix, sources)
        items = draft_media_metadata(assets)
        payload = {"previous": previous, "version": version, "items": items}
        if expected_channel is not None:
            payload["expected_channel"] = expected_channel
        body = json.dumps(payload, ensure_ascii=False).encode()
        path = f"/api/v1/drafts/{draft['id']}/media"
        try:
            try:
                saved = self.local.client.request("PUT", path, body, {"Content-Type": "application/json"})
            except CloudError as error:
                if error.status is not None:
                    raise
                saved = self.local.client.request("PUT", path, body, {"Content-Type": "application/json"})
        except CloudError as error:
            if error.status is not None and 400 <= error.status < 500:
                discard_project_media(project, manifest, prefix, assets)
            raise
        if saved != {"version": version, "items": items}:
            raise CloudError("Cloud dosya kaydını doğrulamadı. Taslak listesini yenile.")
        if previous:
            discard_project_media(project, draft_media_manifest(project, previous), disk_key(previous) + "-")
        return {**draft, "media_version": version, "media_items": items}

    def saved_update(self, job):
        state, final = self.job_paths(job)
        review_only = False
        status = state / "status.json"
        if final and (receipt := final / "receipt.json").is_file():
            try:
                previous = read_json(status) or {}
            except (OSError, ValueError):
                previous = {}
            if isinstance(previous, dict) and previous.get("state") == "failed" and previous.get("stage") == VIDEO_VERIFICATION_FAILED:
                update = previous
            else:
                try:
                    saved, _ = archives.read_production_receipt(receipt)
                    summary, digest, expected_artifacts = archives.production_integrity(saved)
                    _, size = self.local.index(final / "video.mp4", job["id"], expected_digest=digest,
                                               expected_artifacts=expected_artifacts)
                except (CloudError, OSError, KeyError, TypeError, ValueError) as error:
                    update = {"state": "failed", "stage": VIDEO_VERIFICATION_FAILED, "progress": 99,
                              "error": (PUBLICATION_VERIFICATION_DETAIL if isinstance(error, archives.PublicationVerificationError)
                                        else VIDEO_VERIFICATION_DETAIL),
                              "quality_findings": ["technical"]}
                    try:
                        write_local(status, json.dumps(update, ensure_ascii=False).encode())
                    except OSError:
                        pass
                else:
                    update = {"state": "done", "stage": "İncelemeye hazır", "progress": 100,
                              "video": {**summary, "size": size}, "quality_findings": saved.get("quality_findings", [])}
                    if digest:
                        update["video_sha256"] = digest
                    if timing := saved_job_timing(saved.get("timing")):
                        update["timing"] = timing
                    review_only = saved.get("review_only") is True
        else:
            update = read_json(status)
        if not update or update["state"] not in ("done", "failed"):
            return None
        if final:
            try:
                inputs = read_json(state / "job.json")
            except (OSError, ValueError):
                inputs = None
            if not isinstance(inputs, dict):
                inputs = {}
            if "timing" not in update and (timing := saved_job_timing(inputs.get("finished_timing"))):
                update["timing"] = timing
            if update.get("video") and (inputs.get("finish_started") or review_only):
                # Existing Cloud versions cannot auto-submit a Reel without publication copy.
                # The owner still has the full local package to review and share manually.
                for key in ("publication_copy", "platform_assets", "style_sample"):
                    update["video"].pop(key, None)
        return update

    def sync_local(self, job, update, *, starting=False):
        state, _ = self.job_paths(job)
        hold = state / "cloud-hold"
        if not self.local.online.is_set():
            return not hold.exists() and (not starting or not self.local_sync_problem(job["id"]))
        terminal = update["state"] in ("done", "failed")

        def report(problem):
            if terminal:
                self.save_local_sync_problem(job["id"], problem)
            else:
                self.local_problem = problem

        cloud_start = state / "cloud-start"
        new_start = starting and not cloud_start.exists()
        if new_start:
            # A restarted client must account for a start whose Cloud response was lost.
            write_local(cloud_start, b"pending\n")
        update, headers = self.job_update(update)
        body = json.dumps({"channel": job["channel"], "topic": job["topic"], **job["options"],
                           "update": update}, ensure_ascii=False).encode()
        try:
            result = self.local.client.request("PUT", "/api/v1/local-jobs/" + job["id"], body,
                                               headers)
            if result.get("id") != job["id"]:
                raise CloudError("Cloud yerel iş kaydını doğrulamadı.")
        except CloudError as error:
            temporary = error.status is None or error.status >= 500 or error.status in (408, 423, 429)
            if not terminal or not temporary:
                report(str(error))
            if starting and error.status == 423:
                cloud_start.unlink(missing_ok=True)
                return False
            if starting:
                rejected = error.status in LOCAL_START_REJECTED
                if rejected:
                    if new_start:
                        cloud_start.unlink(missing_ok=True)
                    self.save_local_sync_problem(job["id"], str(error))
                if rejected or self.local_sync_problem(job["id"]):
                    self.local_start_retry_at[job["id"]] = time.monotonic() + LOCAL_START_RETRY_SECONDS
                    return False
            return not hold.exists()
        if starting and (result.get("control") in ("pause", "cancel") or result.get("state") == update["state"]):
            self.local_start_retry_at.pop(job["id"], None)
            self.save_local_sync_problem(job["id"], "")
        if result.get("control") == "pause":
            write_local(hold, b"paused")
            report("İş Cloud’da duraklatıldı. Üretim sırasından devam ettirince kayıt yeniden eşitlenir.")
            raise CloudError("İş Cloud’da duraklatıldı.", 409)
        hold.unlink(missing_ok=True)
        if result.get("control") == "cancel":
            report("")
            self.outbox(job).unlink(missing_ok=True)
            raise CloudError("İş Cloud’da iptal edildi. Yerel dosyalar saklandı.", 409)
        if result.get("state") != update["state"]:
            report("Cloud yerel aşamayı doğrulamadı. Kayıt bu bilgisayarda bekliyor.")
            return not hold.exists()
        job["paused_seconds"] = result.get("paused_seconds", 0)
        self.local_problem = ""
        if terminal:
            self.save_local_sync_problem(job["id"], "")
            self.outbox(job).unlink(missing_ok=True)
        return True

    def set_work_mode(self, mode):
        self._save_work_settings(mode, self.paused.is_set())
        self.work_mode = mode

    def set_paused(self, paused):
        if paused:
            self.paused.set()
        self._save_work_settings(self.work_mode, paused)
        if not paused:
            self.paused.clear()

    def _save_work_settings(self, mode, paused):
        if mode not in WORK_MODE_RECORDS:
            raise ValueError("Unknown work mode")
        if mode == "automatic" and not paused:
            self.work_mode_file.unlink(missing_ok=True)
        else:
            # Previous releases open any record other than the idle marker in playback mode.
            prefix = PAUSED_WORK_MODE_PREFIX if paused else b""
            write_local(self.work_mode_file, prefix + WORK_MODE_RECORDS[mode])

    def work_hold(self, job=None):
        if problem := self.storage_problem():
            self.resource_wait = ("disk", problem)
            return problem
        if self.work_mode == "playback":
            return "Bu bilgisayar izleme modunda. İşleri başlatmak için Windows’ta Çalışma ayarlarını aç."
        if self.paused.is_set():
            return "Üretim bu bilgisayarda duraklatıldı. Windows’ta Üretime devam et’i seç."
        if self.preparing.is_set():
            return "Bilgisayar hazırlanıyor. İşler hazırlık tamamlandığında başlayabilir."
        if self.work_mode == "idle":
            idle_seconds = windows_idle_seconds()
            if idle_seconds is None:
                return "Windows oturumunun kullanım durumu okunamadı. Çalışma ayarlarından üretim seçimini değiştirebilirsin."
            if idle_seconds < IDLE_WORK_MINUTES * 60:
                return f"Yeni işler klavye ve fare {IDLE_WORK_MINUTES} dakika kullanılmadığında başlar."
        return self.check_work_resources(job)

    def check_work_resources(self, job=None):
        wait = None
        try:
            reserve = disk_reserve()
            free = shutil.disk_usage(self.storage_volume()).free
            seconds = ((job or {}).get("options") or {}).get("target_seconds", 0)
            if free < reserve:
                wait = ("disk", "Yeni işler için boş disk alanı bekleniyor. Windows’ta Depolama bölümünden yer aç.")
            elif (type(seconds) is int and seconds > 0 and job.get("kind") in ("produce", "revise")
                  and free < reserve + render_allowance(seconds) and not self.saved_update(job)):
                missing = (reserve + render_allowance(seconds) - free + 2**20 - 1) // 2**20
                wait = ("disk", f"{seconds} saniyelik video ve yayın paketi için yaklaşık {missing} MiB daha alan aç.")
            elif shutil.disk_usage(tempfile.gettempdir()).free < reserve:
                wait = ("disk", "Windows geçici dosya diskinde boş alan bekleniyor. Yer açınca sıra devam eder.")
        except CloudError as error:
            wait = ("disk", str(error))
        except (OSError, ValueError):
            wait = ("disk", "Depolama denetlenemedi. Windows’ta çalışma diskinin erişilebilir olduğunu kontrol et.")
        if wait is None and (memory := physical_memory()) is not None and memory[1] < FREE_MEMORY_RESERVE:
            wait = ("memory", "Yeni işler için boş bellek bekleniyor. Kullanmadığın uygulamaları kapatınca sıra devam eder.")
        self.resource_wait = wait
        return wait[1] if wait else None

    def preparation_status(self):
        wait = self.resource_wait
        if wait is None:
            return self.readiness
        key, message = wait
        readiness = self.readiness or {}
        checks = {**readiness.get("checks", {}),
                  key: {"ready": False, "detail": message, "action": "disk" if key == "disk" else None}}
        return {**readiness, "ready": False, "message": message, "checks": checks}

    def cleanup_visual_job(self, definition, environment):
        if not (python := self.python()):
            return
        try:
            subprocess.run([python, "-m", self.runner, "--cleanup", str(definition)],
                           cwd=self.root, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            pass

    def retry_visual_cleanup(self):
        if self.visual_cleanup is None:
            self.visual_cleanup = dict.fromkeys((self.workspace / "jobs").glob(f"*/{VISUAL_CLEANUP_PENDING}"))
        if not self.visual_cleanup:
            return
        marker = next(iter(self.visual_cleanup))
        del self.visual_cleanup[marker]
        try:
            pending = read_json(marker)
        except OSError:
            self.visual_cleanup[marker] = None
            return
        except ValueError:
            return
        endpoint = visual_cleanup_endpoint(pending.get("endpoint")) if isinstance(pending, dict) else None
        if not endpoint:
            return
        definition = marker.with_name("job.json")
        if definition.is_file():
            self.engine_active.set()
            try:
                self.cleanup_visual_job(definition, self.engine_environment(STUDIO_COMFY_URL=endpoint))
            finally:
                self.engine_active.clear()
            if marker.is_file():
                self.visual_cleanup[marker] = None
            else:
                self.recheck.set()

    def serve(self):
        last_check = 0.0
        next_result_check = 0.0
        next_local_sync = 0.0
        next_claim = 0.0
        next_visual_cleanup = 0.0
        claim_options = None
        ready = False
        reported = None
        last_report = 0.0
        next_report = 0.0
        was_online = False
        runtime_message = self.message
        idea_queue = False
        language_queue = edit_queue = hybrid_queue = False
        while not self.stop.is_set():
            if self.update_wait.is_set():
                self.update_idle.set()
                self.stop.wait(0.25)
                continue
            self.update_idle.clear()
            online = self.local.online.is_set()
            reconnected = online and not was_online
            was_online = online
            if reconnected:
                next_report = 0.0
            queue_revision = self.local_queue_revision
            disk_problem = self.storage_problem()
            try:
                pending = [] if disk_problem else self.local_jobs()
            except CloudError as error:
                disk_problem, pending = str(error), []
            if disk_problem:
                self.resource_wait = ("disk", disk_problem)
            if not online:
                reported = None
                idea_queue = False
                language_queue = edit_queue = hybrid_queue = False
                self.publication_assets = False
                self.project_export = False
                self.source_records = False
                self.claim_evidence = False
                self.media_index = False
                self.style_samples = False
                self.source_detail = False
                self.speech_check = False
                self.caption_focus = False
                self.source_diagnostics = False
                self.source_counts = False
                self.platform_assets = False
                self.platform_diagnostics = False
                self.quality_checks = False
                self.release_checks = False
                self.caption_contrast = False
                self.caption_safe_area = False
                self.music_track = False
                self.revision_references = False
                self.preference_checks = False
                self.archive_status = False
                self.archive_restore = False
                self.archive_space = False
                self.archive_schedule = False
                next_result_check = 0.0
                next_local_sync = 0.0
            hold = disk_problem
            if not hold and (online or pending or self.work_mode != "automatic" or self.paused.is_set()):
                hold = self.work_hold()
            waiting_for_setup = (self.readiness or {}).get("problem") in (
                "python_missing", "engine_missing", "package_incomplete", "probe_exit",
            )
            check_interval = SETUP_PROBE_RETRY_SECONDS if waiting_for_setup else 45
            if hold:
                last_check = 0.0
            elif (online or pending) and (self.recheck.is_set() or not last_check
                                          or (reconnected and not waiting_for_setup)
                                          or time.monotonic() - last_check >= check_interval):
                self.recheck.clear()
                ready, runtime_message = self.check_runtime()
                last_check = time.monotonic()
                hold = self.work_hold()
            can_start = not hold and ready
            recorded_voice = self.recorded_voice_ready if not hold else None
            can_write = not hold and self.ideas_ready
            self.message = hold or runtime_message
            languages = self.production_languages
            available = () if hold and languages is not None else languages
            cloud_ready = can_start and (language_queue or languages is None or "tr" in languages)
            graphics_free = (self.readiness or {}).get("graphics_free_mib") if cloud_ready else None
            edits = self.edit_capabilities if not hold else ()
            hybrid = () if hold else self.hybrid_languages()
            blender = bool(hybrid and self.readiness.get("blender_ready"))
            device_status = cloud_ready, self.message, can_write, available, graphics_free, recorded_voice, edits, hybrid, blender
            now = time.monotonic()
            if online and now >= next_report and (device_status != reported or now - last_report >= 45):
                body = json.dumps({"ready": cloud_ready, "message": self.message}, ensure_ascii=False).encode()
                try:
                    headers = {**JOB_HEADERS, "X-CueToCut-Ideas-Ready": "1" if can_write else "0",
                               "X-CueToCut-Publication-Assets": "1", "X-CueToCut-Project-Export": "1",
                               "X-CueToCut-Source-Records": "1", "X-CueToCut-Source-Diagnostics": "1", "X-CueToCut-Platform-Assets": "1",
                               "X-CueToCut-Quality-Checks": "1",
                               "X-CueToCut-Music-Track": "1",
                               "X-CueToCut-Revision-References": "1",
                               "X-CueToCut-Archive-Status": "1", "X-CueToCut-Archive-Restore": "1",
                               "X-CueToCut-Archive-Space": "1", "X-CueToCut-Archive-Transfer": "1",
                               "X-CueToCut-Archive-Schedule": "1",
                               "X-CueToCut-Archive-Drive": "1" if not disk_problem and archives.drive_connected(self.workspace) else "0"}
                    if hybrid:
                        headers["X-CueToCut-Hybrid-Languages"] = ",".join(hybrid)
                        headers["X-CueToCut-Blender"] = "1" if blender else "0"
                        headers["X-CueToCut-Editorial"] = storytelling.EDITORIAL_PROTOCOL
                    if edits:
                        headers[EDIT_HEADER] = ",".join(edits)
                    if available is not None:
                        headers[PRODUCTION_LANGUAGE_HEADER] = ",".join(available) or "none"
                        if recorded_voice is not None:
                            headers[RECORDED_VOICE_HEADER] = "1" if recorded_voice else "0"
                    if type(graphics_free) is int and 0 <= graphics_free <= 1024**2:
                        headers[GRAPHICS_MEMORY_HEADER] = str(graphics_free)
                    status = self.local.client.request("PUT", "/api/v1/device/status", body, headers)
                    idea_queue = status.get("idea_queue") is True
                    language_queue = status.get("production_language_queue") is True
                    edit_queue = status.get("existing_media_queue") is True
                    hybrid_queue = status.get("hybrid_queue") is True
                    self.publication_assets = status.get("publication_assets") is True
                    self.project_export = status.get("project_export") is True
                    self.source_records = status.get("source_records") is True
                    self.claim_evidence = status.get("claim_evidence") is True
                    self.media_index = status.get("media_index") is True
                    self.style_samples = status.get("style_samples") is True
                    self.source_detail = status.get("source_detail") is True
                    self.speech_check = status.get("speech_check") is True
                    self.caption_focus = status.get("caption_focus") is True
                    self.source_diagnostics = status.get("source_diagnostics") is True
                    self.source_counts = status.get("source_counts") is True
                    self.platform_assets = status.get("platform_assets") is True
                    self.platform_diagnostics = status.get("platform_diagnostics") is True
                    self.quality_checks = status.get("quality_checks") is True
                    self.release_checks = status.get("release_checks") is True
                    self.caption_contrast = status.get("caption_contrast") is True
                    self.caption_safe_area = status.get("caption_safe_area") is True
                    self.music_track = status.get("music_track") is True
                    self.revision_references = status.get("revision_references") is True
                    self.preference_checks = status.get("preference_checks") is True
                    self.archive_status = status.get("archive_status") is True
                    self.archive_restore = status.get("archive_restore") is True
                    self.archive_space = status.get("archive_space") is True
                    self.archive_schedule = status.get("archive_schedule") is True
                    self.archive_drive_setup = status.get("archive_drive_setup") is True
                    reported = device_status
                    last_report = time.monotonic()
                except CloudError as error:
                    self.local_problem = str(error)
                    next_report = time.monotonic() + DEVICE_STATUS_RETRY_SECONDS
                if not disk_problem:
                    try:
                        self.refresh_channels()
                    except (CloudError, OSError, KeyError, ValueError):
                        pass
            can_claim = cloud_ready or (language_queue and (can_start or recorded_voice is True)) or (edit_queue and bool(edits))
            ideas_only = not can_claim and can_write and idea_queue
            use_hybrid = hybrid if hybrid_queue else ()
            eligible = ((ideas_only, available, recorded_voice, edits, use_hybrid)
                        if online and (can_claim or ideas_only or use_hybrid) else None)
            if eligible != claim_options:
                claim_options = eligible
                next_claim = 0.0
            if disk_problem:
                self.stop.wait(3)
                continue
            try:
                if self.update_wait.is_set():
                    continue
                if not self.preparing.is_set() and not self.stop.is_set() and time.monotonic() >= next_visual_cleanup:
                    next_visual_cleanup = time.monotonic() + VISUAL_CLEANUP_RETRY_SECONDS
                    self.retry_visual_cleanup()
                first_local = None
                sync_due = online and time.monotonic() >= next_local_sync
                if sync_due:
                    next_local_sync = time.monotonic() + 15
                    if self.archive_status and not self.preparing.is_set():
                        self.sync_archive_status()
                    if self.archive_space and not self.preparing.is_set() and not self.update_wait.is_set():
                        self.sync_archive_local_copies()
                    if self.archive_restore and not self.preparing.is_set() and not self.update_wait.is_set():
                        self.sync_archive_restore()
                    if (self.archive_schedule and not self.paused.is_set() and not self.preparing.is_set()
                            and not self.update_wait.is_set()):
                        self.sync_archive_schedule()
                for job in pending:
                    if self.update_wait.is_set():
                        break
                    try:
                        result = self.saved_update(job)
                    except (CloudError, OSError, ValueError, KeyError, TypeError):
                        self.save_local_sync_problem(job["id"], "Bu işin sonucu okunamadı. Proje dosyaları bu bilgisayarda saklandı.")
                        continue
                    if result:
                        if sync_due:
                            try:
                                self.sync_local(job, result)
                            except CloudError:
                                continue  # The Cloud paused or removed the queued record.
                    elif first_local is None and self.local_start_due(job) and not self.language_wait(job):
                        first_local = job
                if self.update_wait.is_set():
                    continue
                if first_local and (can_start or recorded_voice is True or edits or first_local.get("mode") in ("hybrid","cloud")) and not self.work_hold():
                    if self.start_local_job(first_local, queue_revision=queue_revision):
                        self.stop.wait(1)
                        continue
                    if queue_revision != self.local_queue_revision:
                        continue
                if (not self.update_wait.is_set() and online
                        and (not can_claim or recorded_voice is False or (languages is not None and len(languages) < 2))
                        and time.monotonic() >= next_result_check
                        and ((self.workspace / "jobs").is_dir() or any((self.workspace / "outbox").glob("*.cancelled")))):
                    next_result_check = time.monotonic() + 15
                    if job := self.local.client.request("GET", "/api/v1/jobs/active", headers=JOB_HEADERS)["job"]:
                        if not self.outbox(job).is_file():
                            self.execute(job, result_only=True)
                if claim_options is not None:
                    self.message = ("Codex Hybrid · Cloud işi bekleniyor." if use_hybrid else
                                    "Fikir isteği bekleniyor." if ideas_only else "Üretim işi bekleniyor.")
                    now = time.monotonic()
                    if now >= next_claim and not self.stop.is_set() and not self.update_wait.is_set() and not self.work_hold():
                        next_claim = now + IDLE_JOB_POLL_SECONDS
                        job = self.claim_hybrid() if use_hybrid else None
                        if not job and (can_claim or ideas_only):
                            job = self.send("POST", "claim", {}, ideas_only=ideas_only)["job"]
                            if job and ideas_only and job["kind"] != "ideas":
                                raise CloudError("Cloud bu bilgisayara video üretimi gönderdi. Üretim hazırlığını tamamla.")
                        if job:
                            next_claim = 0.0
                            self.current = job["title"]
                            self.run_ready(job)
            except CloudError as error:
                if can_start or error.status not in (404, 405, 409):
                    self.message = str(error)
            except (OSError, ValueError, KeyError, TypeError) as error:
                self.message = "Üretim kaydı açılamadı. " + type(error).__name__
            finally:
                self.current = None
            if not self.update_wait.is_set():
                self.stop.wait(3)

    def run_ready(self, job, *, local_job=False):
        if self.is_held_local_job(job):
            self.message = "Bu iş Windows’ta bekletiliyor."
            return
        if not local_job and self.sync_cancelled_local_job(job):
            return
        while self.preparing.is_set() and not self.stop.wait(.5):
            pass
        if not self.stop.is_set():
            if hold := self.work_hold(job):
                self.message = hold
                if not local_job and self.resource_wait and self.resource_wait[0] == "disk":
                    self.send("PUT", job["id"], {"state": "running", "stage": hold[:120], "progress": 0})
            elif wait := self.language_wait((None if local_job else self.hybrid_request(job)) or job):
                self.message = wait
                if self.saved_update(job):
                    self.execute(job, result_only=True, local_job=local_job)
                elif not local_job:
                    update = {"state": "running", "stage": wait, "progress": 0}
                    if extension := job.get("extension_seconds"):
                        update["extension_seconds"] = extension
                    self.send("PUT", job["id"], update)
            else:
                self.execute(job, local_job=local_job)

    @property
    def ideas_ready(self):
        return (self.readiness or {}).get("checks", {}).get("writer", {}).get("ready") is True

    @property
    def production_languages(self):
        languages = (self.readiness or {}).get("production_languages")
        return tuple(languages) if languages is not None else None

    @property
    def recorded_voice_ready(self):
        return (self.readiness or {}).get("recorded_voice_ready")

    @property
    def edit_capabilities(self):
        state = self.readiness or {}
        if state.get("production_languages") != [] or state.get("recorded_voice_ready"):
            return ()
        return tuple(state.get("edit_languages", ())) + (("recording",) if state.get("edit_recording") else ())

    def language_wait(self, job):
        if job.get("mode") in ("hybrid", "cloud"):
            if (job.get("provider") == "codex" and needs_blender(job.get("topic",""))
                    and job.get("options",{}).get("style","auto") in art_direction.DIRECTED_STYLES
                    and (self.readiness or {}).get("blender_ready") is False):
                return "Bu çekim için Blender kur ve Üretim hazırlığı ekranında Yeniden denetle’yi seç."
            checks = (self.readiness or {}).get("checks", {})
            voice = "voice" if job.get("language") == "tr" else "voice_en"
            required = ("engine","disk","ffmpeg")
            for key in (required if job["mode"] == "cloud" or job.get("voice_pin") else (*required,voice)):
                if not checks.get(key, {}).get("ready"):
                    return checks.get(key, {}).get("detail") or "Üretim hazırlığını denetle."
            return None
        languages = self.production_languages
        if languages is None or job.get("kind") == "ideas":
            return None
        language = job.get("options", {}).get("language", job.get("language", "tr"))
        if job.get("voice_pin"):
            checks = (self.readiness or {}).get("checks", {})
            # Do not block a local voice job on EMA or Windows speech installation.
            if all(checks.get(k, {}).get("ready") for k in ("engine", "disk", "ffmpeg", "writer")):
                if checks.get("graphics", {}).get("ready") or supports_sources(job) or (job.get("media") or {}).get("items"):
                    return None
        recorded_voice = self.recorded_voice_ready
        if language in languages and recorded_voice is not False:
            return None
        items = (job.get("media") or {}).get("items", [])
        if not items and job.get("project"):
            project = self.workspace / "projects" / disk_key(job["project"])
            try:
                items = read_json(project / "inputs.json") or []
            except (OSError, ValueError):
                items = []
        recorded = any(isinstance(item, dict) and item.get("kind") == "audio" for item in items)
        if edits := self.edit_capabilities:
            source = job.get("kind") == "produce" and any(
                isinstance(item, dict) and item.get("kind") in ("image", "video") for item in items)
            if not (source or presentation_edit(job) or (job.get("local_created") and supports_sources(job))):
                return "Yeni görüntü için görsel üretim hazırlığı bekleniyor."
            if recorded:
                return None if "recording" in edits else "Anlatım kaydı hazırlığı bekleniyor."
            if language in edits:
                return None
        elif recorded:
            return "Anlatım kaydı hazırlığı bekleniyor." if recorded_voice is False else None
        if language in languages:
            return None
        return "İngilizce anlatım hazırlığı bekleniyor." if language == "en" else "Türkçe anlatım hazırlığı bekleniyor."

    def check_runtime(self):
        if problem := self.storage_problem():
            self.readiness = {"ready": False, "message": problem,
                              "checks": {"disk": {"ready": False, "detail": problem, "action": "disk"}}}
            return False, problem
        python = self.python()
        if not python:
            return self.setup_problem("python_missing", "python")
        if not self.requirements.is_file():
            return self.setup_problem("package_incomplete", "guide")
        if Path(python) == self.managed_python():
            return self.setup_problem("engine_missing", "engine")
        if (os.name == "nt" and self.current is None and
                "STUDIO_COMFY_URL" not in os.environ and "COMFY_PORT" not in os.environ):
            self.comfy_endpoint = discover_local_comfy()
        try:
            result = subprocess.run([python, "-m", self.runner, "--check"], cwd=self.root,
                                    capture_output=True, timeout=18, env=self.engine_environment(),
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            return self.setup_problem("probe_timeout")
        except OSError:
            return self.setup_problem("probe_start", "python")
        if result.returncode:
            return self.setup_problem("probe_exit", "engine")
        try:
            data = json.loads(result.stdout)
            ready, message, checks = data["ready"], data["message"], data["checks"]
            languages = data.get("production_languages")
            recorded = data.get("recorded_voice_ready")
            invalid_languages = languages is not None and (
                languages not in ([], ["tr"], ["en"], ["tr", "en"]) or bool(languages) != ready)
            invalid_recording = recorded is not None and (type(recorded) is not bool or languages is None)
            if (data.get("edit_languages", []) not in ([], ["tr"], ["en"], ["tr", "en"])
                    or type(data.get("edit_recording", False)) is not bool):
                raise ValueError("Invalid existing media capability")
            if not isinstance(ready, bool) or not isinstance(message, str) or not isinstance(checks, dict) or any(
                name not in SETUP_NAMES or not isinstance(check["ready"], bool)
                or not isinstance(check["detail"], str)
                or (check.get("action") is not None and not isinstance(check["action"], str))
                for name, check in checks.items()
            ) or invalid_languages or invalid_recording:
                raise ValueError("Invalid readiness response")
        except (KeyError, ValueError, TypeError):
            return self.setup_problem("probe_response")
        if not ready and recorded is not True and not (data.get("edit_languages") or data.get("edit_recording")):
            message = preparation_message(checks, message)
            data["message"] = message
        self.readiness = data
        return ready, message

    def setup_problem(self, problem, action=None):
        message = SETUP_GUIDANCE.get(action, "Windows’ta Üretim hazırlığından Yeniden denetle’yi seç.")
        self.readiness = {"ready": False, "message": message, "problem": problem,
                          "checks": {"engine": {"ready": False, "detail": PROBE_PROBLEMS[problem], "action": action}}}
        return False, message

    def execute(self, job, *, result_only=False, local_job=False):
        if self.is_held_local_job(job) or (not local_job and self.sync_cancelled_local_job(job)):
            return
        state, final = self.job_paths(job)
        definition, status = state / "job.json", state / "status.json"
        extension = job.get("extension_seconds", 0)
        paused_total = float(job.get("paused_seconds", 0))
        checkpoint = final.parent.parent / "work" / f"{disk_key(job['id'])}-plan.json" if final else None
        edit = final.parent.parent / "staging" / final.name / "finish.json" if final else None
        budget = JOB_LIMIT + extension
        limit = budget

        def timing(now):
            return measure_job_duration(max(0, now - started - paused), min(limit, 4500))

        def finish_timing(now):
            if final:
                inputs["finished_timing"] = timing(now)
                write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())

        def report(update):
            if update.get("state") == "running" and (model := (inputs or {}).get("codex_model")):
                update = {**update, "stage": (director.CODEX_MODELS[model] + " · " + update["stage"])[:120]}
            if extension:
                update = {**update, "extension_seconds": extension}
            if local_job:
                self.sync_local(job, update)
            else:
                self.send("PUT", job["id"], update)

        if final and (final / "receipt.json").is_file():
            if result := self.saved_update(job):
                report(result)
                return
        inputs = read_json(definition) if extension else None
        if extension and (inputs or {}).get("extension_seconds") != extension:
            if result_only:
                return
            current = read_json(status) or {}
            resumed = {"state": "running", "stage": "Kayıtlı aşamadan devam ediliyor", "progress": current.get("progress", 0),
                       "recent_stages": (current.get("timeout_report") or {}).get("recent_stages", current.get("recent_stages", [])),
                       "quality_findings": current.get("quality_findings", [])}
            if not inputs or not checkpoint or not (checkpoint.is_file() or edit.is_file() or
                                                     (final / "receipt.json").is_file()):
                resumed.update(state="failed", stage="Kayıtlı aşama bulunamadı",
                               error="Bu bilgisayarda devam etmek için gereken üretim kaydı bulunamadı. Baştan deneyebilirsin.")
            self.outbox(job).unlink(missing_ok=True)
            write_local(status, json.dumps(resumed, ensure_ascii=False).encode())
            # Publish the new budget after clearing the previous attempt's terminal status.
            inputs = {**{k:inputs[k] for k in ("codex_model","hybrid_voice","sources_only") if k in (inputs or {})},
                      "job": (inputs or {}).get("job", job), "scope": self.scope, "started": time.time() - JOB_LIMIT,
                      "pause_baseline": paused_total, "extension_seconds": extension,
                      "existing_only": (inputs or {}).get("existing_only", False)}
            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
        if result := self.saved_update(job):
            report(result)
            return
        if result_only:
            return
        if not extension:
            inputs = read_json(definition)
        if inputs is None:
            saved_job = {key: value for key, value in job.items() if key != "idea_performance"}
            inputs = {"job": saved_job, "scope": self.scope, "started": time.time(), "pause_baseline": paused_total}
            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
        paused = max(float(inputs.get("paused_seconds", 0)), paused_total - float(inputs.get("pause_baseline", 0)))
        local_pause = inputs.pop("local_pause", None)
        if local_pause:
            # Cloud may already have counted part of the time Windows was stopped.
            overlap = max(0., paused_total - local_pause["cloud_seconds"])
            inputs["started"] = float(inputs["started"]) + max(0., time.time() - local_pause["at"] - overlap)
        # Only explicit consent on this device authorizes the editor, never a remote mode field.
        cloud_request = None if local_job else self.hybrid_request(job)
        if cloud_request:
            job = cloud_request
            inputs["job"] = job
        external = bool(cloud_request) or (local_job and job.get("mode") in ("hybrid","cloud"))
        # Only the device can select the editor. Keep the same choice through automatic retries.
        if external and job.get("mode") == "hybrid" and "hybrid_voice" not in inputs:
            inputs["hybrid_voice"] = self.hybrid_voice
            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
        if external and job["provider"] == "codex" and "codex_model" not in inputs:
            inputs["codex_model"] = self.codex_model if cloud_request else director.codex_model(job.get("codex_model", ""))
            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
        existing = external or presentation_edit(job) or (job.get("kind") == "produce" and bool(self.edit_capabilities))
        if (existing and (local_job or cloud_request) and supports_sources(job) and not inputs.get("existing_only")
                and not (job.get("media") or {}).get("items")
                and not (self.workspace / "projects" / disk_key(job["project"]) / "inputs.json").exists()):
            inputs["sources_only"] = True
            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
        elif existing and not inputs.get("existing_only") and not inputs.get("sources_only"):
            inputs["existing_only"] = True
            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
        if local_pause or paused != inputs.get("paused_seconds", 0):
            inputs["paused_seconds"] = paused
            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
        started = float(inputs["started"])
        deadline = started + budget + paused
        finish_only = bool(edit and edit.is_file())

        def finish_window(now):
            nonlocal deadline, limit
            if not edit or not edit.is_file():
                return False
            if "finish_started" not in inputs:
                inputs["finish_started"] = now - paused
                write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
            # Keep the same clock across worker restarts. Never give a stuck edit another window.
            limit = budget + FINISH_SECONDS
            deadline = max(deadline, float(inputs["finish_started"]) + paused + FINISH_SECONDS)
            return now < deadline

        if finish_only or inputs.get("finish_started"):
            if not finish_window(time.time()):
                deadline = min(deadline, time.time())
        if time.time() >= deadline:
            current = read_json(status) or {}
            details = [current.get("stage"), current.get("error")]
            failed = {"state": "failed", "stage": "Süre doldu", "progress": current.get("progress", 0),
                      "error": (" · ".join(part for part in details if part) or
                                "Üretim süre sınırına ulaştı. Cihaz hazırlığını kontrol et.")[:1500],
                      "quality_findings": current.get("quality_findings", [])}
            if job.get("project"):
                failed["timeout_report"] = {"limit_seconds": min(limit, 4500),
                                            "recent_stages": current.get("recent_stages") or ([current["stage"]] if current.get("stage") else [])}
                if finish_only:
                    failed["error"] = ("Kurgu kaydedildi. Ek süreyle yalnızca kalan kontrolleri tamamlayabilirsin."
                                       if not extension else "Kayıtlı kurgu denetimi zamanında tamamlanamadı.")
                if not extension and (checkpoint.is_file() or finish_only):
                    failed["can_continue"] = True
            write_local(status, json.dumps(failed).encode())
            if final:
                finish_timing(deadline)
                failed["timing"] = inputs["finished_timing"]
            report(failed)
            return
        runtime_environment = self.engine_environment if job["kind"] == "ideas" else self.production_environment
        environment = runtime_environment(STUDIO_JOB_SECONDS=str(budget))
        environment.pop("CUETOCUT_FINISH_ONLY", None)
        if finish_only:
            environment["CUETOCUT_FINISH_ONLY"] = "1"
        environment.pop("CUETOCUT_EXTERNAL_EDITOR", None)
        environment.pop("CUETOCUT_CODEX_MODEL", None)
        if external:
            environment["CUETOCUT_EXTERNAL_EDITOR"] = job["provider"]
            if job["provider"] == "codex":
                environment["CUETOCUT_CODEX_MODEL"] = director.codex_model(inputs["codex_model"])
            environment["STUDIO_TR_VOICE"] = inputs.get("hybrid_voice", "ema")
            environment.pop("CUETOCUT_USE_INSTALLED_WRITER", None)
            for name in remote.required_keys(job["mode"],job["provider"]):
                environment["CUETOCUT_KEY_" + name.upper()] = self.ai_key(name)
        elif (self.readiness or {}).get("checks", {}).get("writer", {}).get("on_demand"):
            environment["CUETOCUT_USE_INSTALLED_WRITER"] = "1"
        # A remote job can never opt into a personal voice, even if it copies an identifier.
        if local_job and job.get("kind") == "produce" and job.get("mode") != "cloud" and job.get("voice_pin"):
            environment["STUDIO_TR_VOICE"] = vox_assets.NARRATOR
            environment[vox_assets.SESSION] = self.voice_session(job["voice_pin"])
        # Never let an implicit voice fallback or an older project fetch model weights.
        if not (external and job.get("mode") == "hybrid" and job.get("language") == "tr"
                and inputs.get("hybrid_voice") in POCKET_SPEAKERS
                and environment.get("STUDIO_TR_VOICE") == inputs["hybrid_voice"]):
            environment.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        if performance := job.get("idea_performance"):
            environment["CUETOCUT_IDEA_PERFORMANCE"] = json.dumps(performance, ensure_ascii=False)

        def cleanup_stopped_production():
            if final:
                self.cleanup_visual_job(definition, environment)

        terminated = False
        self.engine_active.set()
        try:
            if self.stop.is_set():
                return
            try:
                process = subprocess.Popen([self.python(), "-m", self.runner, str(definition)],
                                           cwd=self.root, env=environment, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                failed = {"state": "failed", "stage": "Üretim başlatılamadı", "progress": 0,
                          "error": "Yerel üretim için seçilen Python çalıştırılamadı."}
                write_local(status, json.dumps(failed).encode())
                if final:
                    finish_timing(time.time())
                    failed["timing"] = inputs["finished_timing"]
                report(failed)
                return
            last = None
            last_update = 0.
            try:
                while process.poll() is None:
                    now = time.time()
                    if now >= deadline:
                        if not finish_window(now):
                            break
                        self.message = "Süre doldu · hazır kurgu incelemeye hazırlanıyor"
                    if self.stop.is_set() or self.paused.is_set():
                        stopped_at = time.time()
                        if final:
                            inputs["local_pause"] = {"at": stopped_at, "cloud_seconds": float(job.get("paused_seconds", 0))}
                            write_local(definition, json.dumps(inputs, ensure_ascii=False).encode())
                        if self.paused.is_set() and not self.stop.is_set():
                            try:
                                update = {"state": "running", "stage": "Windows’ta duraklatıldı",
                                          "progress": (last or {}).get("progress", 0)}
                                if final:
                                    update["timing"] = timing(stopped_at)
                                report(update)
                            except CloudError:
                                pass
                        return
                    current = read_json(status) or {"state": "running", "stage": "Üretim başlatılıyor", "progress": 0}
                    if inputs.get("finish_started") and current.get("state") == "running":
                        current = {**current, "stage": ("Kayıtlı kurgu · " + current["stage"])[:120]}
                    if current["state"] == "running" and (current != last or time.monotonic() - last_update >= 8):
                        self.message = current["stage"]
                        try:
                            report({**current, "timing": timing(time.time())} if final else current)
                            last = current
                            last_update = time.monotonic()
                        except CloudError as error:
                            if error.status in (401, 404, 409):
                                raise
                    self.stop.wait(2)
            finally:
                if process.poll() is None:
                    terminated = True
                    stop_child_process(process)
                    cleanup_stopped_production()
            if process.returncode == 75:
                waiting = read_json(status) or {"state": "running", "progress": 0,
                                               "stage": "Bilgisayardaki etkin üretim bekleniyor."}
                self.message = waiting["stage"]
                if waiting != last:
                    report({**waiting, "timing": timing(time.time())} if final else waiting)
                return
            published = final and (final / "receipt.json").exists()
            current = read_json(status) or {}
            ended_at = time.time()
            if not published and current.get("state") not in ("done", "failed"):
                stage = current.get("stage")
                if stage and not terminated:
                    cleanup_stopped_production()
                if edit and edit.is_file() and not finish_only and not terminated:
                    # One recovery after an interrupted worker, never another full production.
                    if not inputs.get("finish_started"):
                        finish_window(ended_at)
                elif ended_at < deadline:
                    error = "Yerel Python, üretim araçları ve model kurulumunu kontrol et."
                    if stage:
                        detail = current.get("error") or "Windows’ta Üretim hazırlığını denetle."
                        error = f"Üretim bu aşamada beklenmedik şekilde durdu. {detail}"
                    current = {**current, "state": "failed", "stage": stage or "Üretim başlatılamadı",
                               "progress": current.get("progress", 0), "error": error[:1500]}
                    write_local(status, json.dumps(current).encode())
            if published or current.get("state") == "failed":
                finish_timing(ended_at)
        finally:
            marker = state / VISUAL_CLEANUP_PENDING
            if self.visual_cleanup is not None and marker.is_file():
                self.visual_cleanup[marker] = None
            self.engine_active.clear()
        # A killed process may still need the timeout report from the deadline branch.
        self.execute(job, result_only=bool(published or current.get("state")=="failed"), local_job=local_job)


def connection_path():
    data = Path(os.environ.get("CUETOCUT_CLIENT_DATA") or Path(os.environ["LOCALAPPDATA"]) / "CueToCut")
    return device_path(data) / "connection.dpapi"


def save_connection(origin, token, name, *, library_key=None):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise CloudError("Cloud cihaz bağlantısını doğrulamadı.")
    profile = {"origin": origin, "token": token, "name": name}
    if library_key:
        profile["library_key"] = library_key
    write_local(connection_path(), protect(json.dumps(profile).encode(), True))
    return profile


def load_connection():
    try:
        encrypted = connection_path().read_bytes()
        return json.loads(protect(encrypted, False))
    except FileNotFoundError:
        return None


def load_pair_attempt(path):
    try:
        pending = json.loads(protect(path.read_bytes(), False))
        if (pending["expires"] > time.time() and re.fullmatch(r"[A-HJ-NP-Z2-9]{12}", pending["code"])
                and re.fullmatch(r"[A-Za-z0-9_-]{43}", pending["attempt"])):
            cloud_origin(pending["origin"])
            return pending
    except (OSError, ValueError, TypeError, KeyError, CloudError):
        return None


def prepare_pair_attempt(path, origin, code, previous_token):
    previous = hashlib.sha256(previous_token.encode()).hexdigest() if previous_token else None
    saved = load_pair_attempt(path)
    if saved and (saved["origin"], saved["code"], saved.get("previous")) == (origin, code, previous):
        return saved["attempt"]
    pending = {"origin": origin, "code": code, "previous": previous,
               "attempt": secrets.token_urlsafe(32), "expires": time.time() + 300}
    write_local(path, protect(json.dumps(pending).encode(), True))
    return pending["attempt"]


def save_paired_device(client, result, name, previous):
    key = None
    if result.get("restored") is True:
        if not previous or previous["origin"] != client.origin:
            raise CloudError("Cloud önceki cihaz bağlantısını doğrulamadı.")
        key = previous.get("library_key") or LocalPlayback.library_key(client.origin, previous["token"])
    client.token = result["token"]
    local = LocalPlayback(client, library_key=key)
    return save_connection(client.origin, client.token, name, library_key=key), local


def installed_executable():
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_INSTALLATION) as key:
            installation, _ = winreg.QueryValueEx(key, "InstallLocation")
        executable = Path(installation) / "CueToCut.exe"
        if executable.resolve(strict=True) != Path(sys.executable).resolve(strict=True):
            return None
    except (OSError, ValueError, TypeError):
        return None
    return executable


def installed_startup_command():
    executable = installed_executable()
    if executable is None:
        return None
    command = f'"{executable}" {STARTUP_OPTION}'
    return command if len(command.encode("utf-16-le")) <= 520 else None


def startup_entry():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WINDOWS_STARTUP) as key:
            return winreg.QueryValueEx(key, "CueToCut")[0]
    except FileNotFoundError:
        return None


def set_startup(enabled):
    import winreg

    command = installed_startup_command()
    if command is None:
        raise OSError("CueToCut installation was not found.")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, WINDOWS_STARTUP, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
        try:
            current, _ = winreg.QueryValueEx(key, "CueToCut")
        except FileNotFoundError:
            current = None
        if current not in (None, command):
            raise OSError("CueToCut startup entry points to another installation.")
        if enabled:
            winreg.SetValueEx(key, "CueToCut", 0, winreg.REG_SZ, command)
        elif current is not None:
            winreg.DeleteValue(key, "CueToCut")


def restore_open_window():
    from ctypes import windll, wintypes

    user = windll.user32
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    user.ShowWindowAsync.argtypes = [wintypes.HWND, wintypes.INT]
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    if window := user.FindWindowW(None, "CueToCut"):
        user.ShowWindowAsync(window, 9)
        user.SetForegroundWindow(window)


def windows_light_theme():
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 1
    except OSError:
        return False


def clean_pairing_code(value):
    return re.sub(r"[\s-]", "", value).upper()


def local_clip_frame(path, configuration):
    directory = configured_video_tools(configuration)
    ffmpeg = str(directory / "ffmpeg.exe") if directory else shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        result = subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe", "-i", str(path),
             "-map", "0:v:0", "-frames:v", "1", "-filter_threads", "1",
             "-vf", "scale=340:172:force_original_aspect_ratio=decrease,pad=340:172:(ow-iw)/2:(oh-ih)/2:0x0b0d10",
             "-threads", "1", "-c:v", "ppm", "-f", "image2pipe", "pipe:1"],
            capture_output=True, check=True, timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.stdout.startswith(b"P6\n") and len(result.stdout) < 200_000 else None


def configure_windows_dpi():
    if os.name != "nt":
        return
    with suppress(Exception):
        from ctypes import c_ssize_t, windll
        user32 = windll.user32
        user32.SetProcessDpiAwarenessContext.argtypes = [c_ssize_t]
        if user32.SetProcessDpiAwarenessContext(c_ssize_t(-4)):
            return
    with suppress(Exception):
        from ctypes import windll
        windll.user32.SetProcessDPIAware()


def apply_windows_chrome(target, *, dark_titlebar=True):
    if os.name != "nt":
        return
    with suppress(Exception):
        from ctypes import byref, c_int, sizeof, windll, wintypes
        target.update_idletasks()
        hwnd = windll.user32.GetParent(wintypes.HWND(target.winfo_id())) or target.winfo_id()
        dark_val = c_int(1 if dark_titlebar else 0)
        windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 20, byref(dark_val), sizeof(dark_val))
        corner_val = c_int(2)
        windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, byref(corner_val), sizeof(corner_val))


def enable_windows_file_drop(window, on_files):
    if os.name != "nt":
        return lambda: None
    try:
        from ctypes import WINFUNCTYPE, c_int, c_size_t, c_ssize_t, c_uint, c_void_p, create_unicode_buffer, windll, wintypes
        user32 = windll.user32
        shell32 = windll.shell32
        window.update_idletasks()
        hwnd = user32.GetParent(wintypes.HWND(window.winfo_id())) or window.winfo_id()
        if not hwnd:
            return lambda: None

        WNDPROC = WINFUNCTYPE(c_ssize_t, wintypes.HWND, c_uint, c_size_t, c_ssize_t)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        set_long.argtypes = [wintypes.HWND, c_int, c_void_p]
        set_long.restype = c_void_p
        call_proc = user32.CallWindowProcW
        call_proc.argtypes = [c_void_p, wintypes.HWND, c_uint, c_size_t, c_ssize_t]
        call_proc.restype = c_ssize_t
        shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
        shell32.DragQueryFileW.argtypes = [c_void_p, c_uint, wintypes.LPWSTR, c_uint]
        shell32.DragQueryFileW.restype = c_uint
        shell32.DragFinish.argtypes = [c_void_p]

        WM_DROPFILES = 0x0233
        GWLP_WNDPROC = -4
        previous_proc = None

        @WNDPROC
        def wndproc(h_wnd, msg, w_param, l_param):
            if msg == WM_DROPFILES:
                handle = c_void_p(w_param)
                paths = []
                try:
                    count = shell32.DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
                    for idx in range(min(count, 24)):
                        length = shell32.DragQueryFileW(handle, idx, None, 0)
                        if length:
                            buf = create_unicode_buffer(length + 1)
                            shell32.DragQueryFileW(handle, idx, buf, length + 1)
                            paths.append(buf.value)
                finally:
                    shell32.DragFinish(handle)
                if paths and on_files:
                    with suppress(Exception):
                        on_files(tuple(paths))
                return 0
            return call_proc(previous_proc, h_wnd, msg, w_param, l_param)

        previous_proc = set_long(wintypes.HWND(hwnd), GWLP_WNDPROC, wndproc)
        if not previous_proc:
            return lambda: None
        shell32.DragAcceptFiles(wintypes.HWND(hwnd), True)
        # Keep the callback alive only while Windows can dispatch messages to it.
        window._cuetocut_drop_proc = wndproc

        def cleanup():
            nonlocal on_files
            on_files = None
            with suppress(Exception):
                shell32.DragAcceptFiles(wintypes.HWND(hwnd), False)
            if set_long(wintypes.HWND(hwnd), GWLP_WNDPROC, previous_proc) or not user32.IsWindow(wintypes.HWND(hwnd)):
                del window._cuetocut_drop_proc

        return cleanup
    except Exception:
        return lambda: None


def run(*, sign_in=False):
    import tkinter as tk
    import webbrowser
    from queue import Empty, Queue
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
    from studio_icons import load_icon
    from vitrin import ART, MINT, NIGHT, Stage, button_chrome, display_face

    configure_windows_dpi()
    window = tk.Tk()
    if sign_in:
        window.withdraw()
    window.title("CueToCut")
    app_mark = tk.PhotoImage(master=window, width=32, height=32)
    for y in range(6, 26):
        x = (25 - y) // 2
        for start in (x, x + 9):
            app_mark.put(MINT, to=(start, y, start + 5, y + 1))
        if 11 <= y <= 21:
            app_mark.put(MINT, to=(x + 18, y, min(32, x + 19 + min(y - 11, 21 - y) * 2), y + 1))
    window.iconphoto(True, app_mark)
    window.geometry(f"{min(1180, window.winfo_screenwidth()-48)}x{min(788, window.winfo_screenheight()-88)}")
    window.minsize(560, 570)
    window_timers = set()
    window_traces = []
    unhook_drop = lambda: None

    def schedule(delay, callback):
        def invoke():
            window_timers.discard(timer)
            callback()

        timer = window.after(delay, invoke)
        window_timers.add(timer)
        return timer

    def cancel_timer(timer):
        window.after_cancel(timer)
        window_timers.discard(timer)

    def watch_value(variable, callback):
        window_traces.append((variable, variable.trace_add("write", callback)))

    def clear_window_callbacks():
        nonlocal unhook_drop
        cover.stop()
        unhook_drop()
        unhook_drop = lambda: None
        for timer in tuple(window_timers):
            cancel_timer(timer)
        for variable, trace in window_traces:
            variable.trace_remove("write", trace)
        window_traces.clear()

    light = windows_light_theme()
    motion = False
    if os.name == "nt":
        import ctypes
        allowed = ctypes.c_int()
        # SPI_GETCLIENTAREAANIMATION follows the Windows accessibility preference.
        motion = bool(ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(allowed), 0) and allowed.value)
    chrome_applied = False

    def ensure_native_window_hooks(_event=None):
        nonlocal chrome_applied, unhook_drop
        if chrome_applied or closing:
            return
        chrome_applied = True
        apply_windows_chrome(window, dark_titlebar=not light)
        unhook_drop = enable_windows_file_drop(window, lambda dropped: schedule(0, lambda: handle_dropped_files(dropped)))

    window.bind("<Map>", ensure_native_window_hooks, add="+")
    background, surface, subtle, border, text, muted, accent, accent_hover, success, warning_color, error_color = (
        ("#f3f6f7", "#ffffff", "#edf3f4", "#c8d5d8", "#101a22", "#50616c", "#126352", "#0c5244", "#15674a", "#8a5007", "#a12c25")
        if light else
        (NIGHT, NIGHT, "#151e28", "#33414f", "#f5f8fa", "#afbdc9", MINT, "#cffcef", "#86ebca", "#f7c568", "#ffaaa2")
    )
    field = subtle
    on_accent = "#ffffff" if light else "#09251e"
    selection = "#d6f5ec" if light else "#193a36"
    masthead = NIGHT
    masthead_text = "#f4f8f8"
    rail_selected_fg = MINT
    rail_muted = "#b1bfca"

    window.configure(background=background)
    window.option_add("*Font", ("Segoe UI", 10))

    style = ttk.Style(window)
    style.theme_use("clam")
    window.vitrin_buttons = []
    style.configure("Action.TButton", padding=(15, 10), font=("Segoe UI", 10, "bold"), anchor="center")
    for role, fill, ink, edge, hover, ring in (
        ("Primary", accent, on_accent, accent, accent_hover, on_accent),
        ("Secondary", surface, text, border, selection, accent),
        ("Hero", MINT, "#09251e", MINT, "#d2fff0", "#146652"),
    ):
        key = role + ".Action.TButton"
        button_chrome(window, style, role, (fill, edge), (hover, accent), (subtle, border), (hover, ring))
        style.configure(key, foreground=ink, background=NIGHT if role == "Hero" else surface)
        style.configure("Panel." + key, background=subtle)
        style.map(key, foreground=[("disabled", muted)],
                  background=[("disabled", NIGHT if role == "Hero" else surface), ("active", NIGHT if role == "Hero" else surface)])
        style.map("Panel." + key, background=[("disabled", subtle), ("active", subtle)])
        style.configure("Preview." + key, padding=(7, 6))
    style.configure("Hero.Action.TButton", padding=(20, 12))
    for scheme, pad in (("Navigation", (10, 10)), ("RailUtility", (10, 8))):
        key = scheme + ".Secondary.Action.TButton"
        style.layout(key, style.layout("TButton"))
        style.configure(key, padding=pad, anchor="center", width=0, font=("Segoe UI", 10),
                        background=masthead, foreground=rail_muted, bordercolor=masthead,
                        darkcolor=masthead, lightcolor=masthead, focuscolor=MINT)
        style.map(key, background=[("disabled", masthead), ("active", "#19252c")],
                  foreground=[("disabled", "#74808a"), ("selected", MINT), ("active", "#ffffff")],
                  bordercolor=[("focus", MINT)])

    style.configure("Studio.TEntry", padding=(10, 8), foreground=text, fieldbackground=field,
                    bordercolor=border, darkcolor=field, lightcolor=field, insertcolor=text)
    style.map("Studio.TEntry", bordercolor=[("focus", accent)], foreground=[("disabled", muted)])
    style.configure("Code.Studio.TEntry", padding=(12, 9), font=("Consolas", 12, "bold"),
                    foreground=text, fieldbackground=field, bordercolor=border,
                    darkcolor=field, lightcolor=field, insertcolor=text)
    style.map("Code.Studio.TEntry", bordercolor=[("focus", accent)], foreground=[("disabled", muted)])

    style.configure("TCombobox", padding=(8, 6), foreground=text, fieldbackground=field,
                    background=surface, bordercolor=border, darkcolor=border, lightcolor=border, arrowcolor=text)
    style.map("TCombobox", fieldbackground=[("readonly", field)],
              foreground=[("readonly", text)], bordercolor=[("focus", accent)])
    window.option_add("*TCombobox*Listbox.background", surface)
    window.option_add("*TCombobox*Listbox.foreground", text)
    window.option_add("*TCombobox*Listbox.selectBackground", accent)
    window.option_add("*TCombobox*Listbox.selectForeground", on_accent)
    style.configure("Studio.Vertical.TScrollbar", troughcolor=background, background=border,
                    bordercolor=background, darkcolor=border, lightcolor=border, arrowcolor=text)
    style.configure("Setup.Treeview", background=field, fieldbackground=field, foreground=text,
                    bordercolor=border, lightcolor=field, darkcolor=field, rowheight=34)
    style.configure("Setup.Treeview.Heading", background=subtle, foreground=muted, darkcolor=border, lightcolor=border,
                    bordercolor=border, font=("Segoe UI", 9, "bold"), padding=(6, 5))
    style.map("Setup.Treeview.Heading", background=[("active", selection)])
    style.configure("TSeparator", background=border)
    style.map("Setup.Treeview", background=[("selected", selection)], foreground=[("selected", accent)])

    def label(parent, caption="", *, color=text, bg=surface, size=10, weight="normal", **options):
        return tk.Label(parent, text=caption, fg=color, bg=bg, font=(display_face() if size >= 14 else "Segoe UI", size, weight),
                        anchor="w", justify="left", **options)

    icon_cache = {}

    def cached_icon(name, color):
        key = (name, color)
        if key not in icon_cache:
            icon_cache[key] = load_icon(window, name, color)
        return icon_cache[key]

    def button(parent, caption, action, *, primary=False, icon=None, rail=False, rail_utility=False):
        scheme = "Navigation.Secondary" if rail else "RailUtility.Secondary" if rail_utility else ("Primary" if primary else "Secondary")
        options = {}
        if icon:
            if rail or rail_utility:
                options.update(
                    image=(
                        cached_icon(icon, masthead_text),
                        "selected", cached_icon(icon, rail_selected_fg),
                        "disabled", cached_icon(icon, "#5c6473"),
                    ),
                    compound="left",
                )
            else:
                color = on_accent if primary else text
                options.update(image=cached_icon(icon, color), compound="left")
        if not rail and not rail_utility and parent.cget("background") == subtle:
            scheme = "Panel." + scheme
        return ttk.Button(parent, text=caption, command=action, cursor="hand2", style=scheme + ".Action.TButton", **options)

    def enabled(widget, active):
        widget.state(["!disabled" if active else "disabled"])

    class StudioBar(tk.Canvas):
        def __init__(self, parent, *, height=8, track=None):
            super().__init__(parent, height=height, bg=track or subtle, highlightthickness=1,
                             highlightbackground=border, bd=0)
            self._segments = ()
            self._height = height
            self.bind("<Configure>", lambda _: self._draw())

        def set_fraction(self, fraction, color=accent):
            clamped = max(0.0, min(1.0, float(fraction)))
            self._segments = ((clamped, color),) if clamped > 0 else ()
            self._draw()

        def set_segments(self, segments):
            self._segments = tuple((max(0.0, min(1.0, float(part))), color) for part, color in segments if part > 0)
            self._draw()

        def _draw(self):
            self.delete("bar")
            width = max(1, self.winfo_width())
            cursor = 0.0
            for part, color in self._segments:
                span = max(2.0, width * part)
                end = min(float(width), cursor + span)
                if end > cursor:
                    self.create_rectangle(cursor, 0, end, self._height, fill=color, outline="", tags="bar")
                    cursor = end

    shell = tk.Frame(window, bg=background)
    shell.pack(fill="both", expand=True)
    top = tk.Frame(shell, bg=masthead, padx=24, pady=9)
    top.pack(fill="x")
    brand_row = tk.Frame(top, bg=masthead)
    brand_row.pack(side="left")
    tk.Label(brand_row, image=app_mark, bg=masthead, bd=0).pack(side="left", padx=(0, 6))
    tk.Label(brand_row, text="CueToCut", font=("Segoe UI", 15, "bold"), fg=masthead_text,
             bg=masthead).pack(side="left")
    tally = tk.Frame(top, bg=masthead)
    tally_dot = tk.Canvas(tally, width=10, height=10, bg=masthead, highlightthickness=0)
    tally_dot_item = tally_dot.create_oval(1, 1, 9, 9, fill="#f7c568", outline="")
    tally_dot.pack(side="left", padx=(0, 6))
    badge = label(tally, "Bağlantı bekleniyor", bg=masthead, color=masthead_text, size=9)
    badge.pack(side="left")

    tally_caption = "Bağlantı bekleniyor"

    def connection_caption():
        if shell.winfo_width() >= 760:
            return tally_caption
        return {"Cloud’a bağlı": "Bağlı", "Bu cihaz eşlendi": "Eşlendi", "Bağlantı bekleniyor": "Bekliyor",
                "Yeni bağlantı kodu gerekiyor": "Kod gerekli", "Sürüm uyumu gerekiyor": "Sürümü kontrol et"}.get(
                    tally_caption, tally_caption)

    def set_tally(caption, dot_color, text_color=masthead_text, subtitle=None):
        nonlocal tally_caption
        tally_caption = caption
        badge.configure(text=connection_caption(), fg=text_color)
        tally_dot.itemconfigure(tally_dot_item, fill=dot_color)
        if subtitle:
            tally_origin.configure(text=subtitle)

    navigation = tk.Frame(shell, bg=masthead)
    secondary = tk.Frame(shell, bg=masthead)
    secondary_row = tk.Frame(secondary, bg=masthead)
    secondary_row.pack()
    library_links = tk.Frame(top, bg=masthead)
    rule = tk.Frame(shell, bg=border, height=1)
    rule.pack(fill="x")
    main = tk.Frame(shell, bg=background, padx=28, pady=12)
    main.pack(fill="both", expand=True)
    header_area = tk.Frame(main, bg=background)
    heading = label(header_area, bg=background, size=26, weight="bold")
    heading.pack(fill="x")
    hint = label(header_area, bg=background, color=muted, size=10, wraplength=720)
    hint.pack(fill="x", pady=(2, 12))

    compatibility_banner = tk.Frame(main, bg=subtle, highlightthickness=1, highlightbackground=warning_color, padx=12, pady=9)
    compatibility_notice = label(compatibility_banner, bg=subtle, color=warning_color, wraplength=480)
    compatibility_notice.pack(side="left", fill="x", expand=True)

    reconnect_banner = tk.Frame(main, bg=subtle, highlightthickness=1, highlightbackground=error_color, padx=12, pady=9)
    label(reconnect_banner, "Cloud bağlantısı kaldırıldı. Yeni bağlantı koduyla devam et.",
          bg=subtle, color=error_color, wraplength=480).pack(side="left", fill="x", expand=True)

    body = tk.Frame(main, bg=background)
    body.pack(fill="both", expand=True)
    viewport = tk.Canvas(body, bg=background, borderwidth=0, highlightthickness=0, height=180)
    viewport.grid(row=0, column=0, sticky="nsew")
    body.rowconfigure(0, weight=1)
    body.columnconfigure(0, weight=1)
    scrollbar = ttk.Scrollbar(body, orient="vertical", command=viewport.yview, style="Studio.Vertical.TScrollbar")
    viewport.configure(yscrollcommand=scrollbar.set)
    spread = tk.Frame(viewport, bg=background)
    spread.columnconfigure(0, weight=1)
    card = tk.Frame(spread, bg=surface, padx=20, pady=14)
    card.grid(row=0, column=0, sticky="new")
    card_window = viewport.create_window(0, 0, window=spread, anchor="nw")
    inspector = tk.Frame(spread, bg=background)
    current_view = None
    layout = None

    def arrange_inspector():
        nonlocal layout
        width = viewport.winfo_width()
        target = current_view
        if not target:
            return
        picking = target == "library" and source is None and clip_version is None
        paired_intro = target == "setup" and width >= 868
        dock = target == "studio" and width >= 888
        compact = width < 880
        state = (target, picking, paired_intro, dock, compact)
        if layout == state:
            return
        layout = state
        inspector.grid_remove()
        spread.columnconfigure(0, weight=1, uniform="intro" if paired_intro else "")
        spread.columnconfigure(1, weight=int(paired_intro), uniform="intro" if paired_intro else "")
        card.grid(row=0, column=0, sticky="new", padx=0, pady=0)
        card.configure(padx=0 if target == "library" else 16, pady=0 if target == "library" else 14)
        for part in (style_title, cover, choices, cover_caption, style_action):
            part.pack_forget()
        style_action.place_forget()
        if picking:
            inspector.grid(row=0, column=0, sticky="ew", padx=0, pady=0)
            card.grid(row=1, column=0, pady=(18, 0))
            cover.configure(height=196 if compact else 264)
            cover.pack(fill="x")
            style_action.configure(text="Bu tarzla devam et", image=cached_icon("studio", "#09251e"),
                                   style="Hero.Action.TButton")
            style_action.place(in_=cover, x=24 if compact else 36, rely=1, y=-32, anchor="sw")
            style_title.configure(text="Görsel tarzlar")
            style_title.pack(fill="x", pady=(12, 5))
            choices.pack(fill="x")
        elif paired_intro:
            inspector.grid(row=0, column=0, sticky="nsew", padx=(0, 16), pady=0)
            card.grid(row=0, column=1, sticky="new")
            cover.configure(height=490)
            cover.pack(fill="both", expand=True)
        elif dock:
            inspector.grid(row=0, column=1, sticky="ne", padx=(22, 0), pady=0)
            style_title.pack(fill="x", pady=(8, 8))
            cover.configure(width=306, height=160)
            cover.pack(fill="x")
            cover_caption.pack(fill="x", pady=(8, 8))
            choices.pack(fill="x")
            style_action.configure(text="Tüm tarzları gör", image=cached_icon("studio", text),
                                   style="Secondary.Action.TButton")
            style_action.pack(fill="x", pady=(10, 0))
        if picking or dock:
            columns = 5 if dock else 6 if compact else 9
            for i in range(10):
                choices.columnconfigure(i, weight=int(i < columns), uniform="looks" if i < columns else "")
            for i, tile in enumerate(style_tiles):
                pair = style_tile_images.get(style_order[i])
                tile.configure(image=pair[int(dock)] if pair else "")
                tile.grid(row=i // columns, column=i % columns, sticky="nsew", padx=2, pady=2)
        if picking or dock or paired_intro:
            display_style(look_key)
        else:
            cover.stop()
        if picking or paired_intro:
            header_area.pack_forget()
        elif not header_area.winfo_manager():
            header_area.pack(fill="x", before=body)
        if target == "library" and not picking:
            heading.configure(text="Klibi incele")
            hint.configure(text="Önizlemeyi ve klip adını kontrol et. Dosya bu bilgisayarda kalır.")

    def adapt_shell_layout(event=None):
        if not current_view:
            return
        width = shell.winfo_width()
        narrow = width < 830
        main.configure(padx=14 if narrow else 28)
        top.configure(padx=14 if narrow else 24)
        short_studio = shell.winfo_height() < 675 and current_view == "studio"
        if short_studio:
            hint.pack_forget()
        elif not hint.winfo_manager():
            hint.pack(fill="x", pady=(2, 12))
        heading.configure(font=(display_face(), 19 if short_studio else 26, "bold"))
        studio_topic.configure(height=2 if short_studio else 6 if shell.winfo_height() >= 760 else 3)
        if narrow:
            telemetry_hint.pack_forget()
        elif not telemetry_hint.winfo_manager():
            telemetry_hint.pack(side="right", padx=(10, 0))
        signed = connection and current_view != "setup"
        if signed:
            dock_at_top = width >= 1100
            if navigation.winfo_manager() and navigation.pack_info()["in"] != (top if dock_at_top else shell):
                navigation.pack_forget()
            if dock_at_top:
                navigation.pack(in_=top, side="left", padx=(18, 0), fill="none")
            else:
                navigation.pack(in_=shell, side="top", before=rule, padx=0, fill="x")
            library_links.pack(side="right")
        else:
            navigation.pack_forget()
            library_links.pack_forget()
        tally.pack(side="right", padx=14)
        devices = current_view in ("storage", "archives", "work-mode", "updates")
        if devices or not signed:
            secondary.pack_forget()
            if signed:
                secondary.pack(in_=shell, before=rule, fill="x")
            else:
                secondary.pack(in_=top, side="right")
            for i, control in enumerate(device_controls):
                if signed or control == version_button:
                    cols = 3 if narrow else 5
                    control.grid(row=i // cols if signed else 0, column=i % cols if signed else 0, padx=1)
                else:
                    control.grid_remove()
        else:
            secondary.pack_forget()
        style.configure("Navigation.Secondary.Action.TButton", padding=(2 if width < 670 else 9, 8))
        for i, control in enumerate(top_controls):
            control.configure(compound="none" if width < 670 else "left", image="" if width < 670 else nav_images[i])
            nav_lines[i].configure(bg=MINT if control.instate(["selected"]) else NIGHT)
        badge.configure(text=connection_caption())
        if not signed and width < 690:
            tally.pack_forget()

    shell.bind("<Configure>", adapt_shell_layout, add="+")

    def fit_content(_=None):
        height = spread.winfo_reqheight()
        viewport.configure(scrollregion=(0, 0, viewport.winfo_width(), height))
        if height > viewport.winfo_height():
            scrollbar.grid(row=0, column=1, sticky="ns")
        else:
            scrollbar.grid_remove()
            viewport.yview_moveto(0)

    def fit_width(event):
        width = min(1320, event.width)
        viewport.coords(card_window, max(0, (event.width - width) // 2), 0)
        viewport.itemconfigure(card_window, width=width)
        arrange_inspector()
        header_area.configure(padx=max(0, (event.width - width) // 2))
        hint.configure(wraplength=max(280, width - 16))
        fit_content()

    def card_contains(widget):
        while widget is not None:
            if widget is spread:
                return True
            widget = getattr(widget, "master", None)
        return False

    def reveal_focus(event):
        widget = event.widget
        if not scrollbar.winfo_ismapped() or not card_contains(widget) or not widget.winfo_ismapped():
            return
        top = widget.winfo_rooty() - viewport.winfo_rooty()
        bottom = top + widget.winfo_height()
        if top < 6 or bottom > viewport.winfo_height() - 6:
            adjustment = top - 6 if top < 6 else bottom - viewport.winfo_height() + 6
            viewport.yview_moveto((viewport.canvasy(0) + adjustment) / max(1, spread.winfo_reqheight()))

    def scroll_content(event):
        if (scrollbar.winfo_ismapped() and card_contains(event.widget)
                and not isinstance(event.widget, (tk.Text, tk.Listbox, ttk.Treeview, ttk.Combobox))):
            viewport.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

    spread.bind("<Configure>", fit_content)
    viewport.bind("<Configure>", fit_width)
    window.bind("<FocusIn>", reveal_focus, add="+")
    window.bind("<MouseWheel>", scroll_content, add="+")

    footer = tk.Frame(main, bg=background)
    footer.pack(fill="x", pady=(10, 0))
    tk.Frame(footer, bg=border, height=1).pack(fill="x", pady=(0, 8))
    footer_row = tk.Frame(footer, bg=background)
    footer_row.pack(fill="x")

    tally_origin = label(footer_row, "CueToCut Windows", bg=background, color=muted, size=9)
    tally_origin.pack(side="left", padx=(0, 16))
    status = tk.StringVar()
    notice = label(footer_row, bg=background, color=muted, textvariable=status, wraplength=520)
    notice.pack(side="left", fill="x", expand=True)
    telemetry_hint = label(footer_row, "Sürükle-bırak etkin · Ctrl+1..7 hızlı geçiş", bg=background, color=muted, size=9)
    telemetry_hint.pack(side="right", padx=(10, 0))
    origin = tk.StringVar(value=os.environ.get("CUETOCUT_CLOUD_URL", "https://cuetocut.baydoganmirac.net"))
    code = tk.StringVar()
    pair_attempt_path = connection_path().with_name("pairing.dpapi")
    title = tk.StringVar()
    connection = None
    source = None
    clip_version = None
    server = None
    agent = None
    agent_thread = None
    playback_threads = ()
    stop_playback = threading.Event()
    stop_download = threading.Event()
    setup_download = None
    download_thread = None
    preparation_feedback = ("", muted)
    storage_temporary = 0
    storage_move_progress = None
    moving_storage = False
    archive_entries = []
    archive_executable = None
    studio_media = ()
    studio_channel_media = (None, ())
    studio_script = ""
    studio_style_override = None
    studio_draft_loaded = False
    studio_draft_id = None
    studio_draft_dirty = False
    studio_save_timer = None
    saving_studio_job = False
    close_after_studio = False
    studio_channels = []
    studio_jobs = []
    studio_refreshed = 0.0
    cloud_drafts = []
    busy = 0
    closing = False
    media_close_notice = None
    close_after_media = False

    def message(value="", color=muted):
        notice.configure(fg=color)
        status.set(value)

    def show_setup_feedback(value="", color=muted):
        nonlocal preparation_feedback
        preparation_feedback = (value, color)
        if preparation.winfo_manager():
            render_preparation()

    def start_playback(local, *, paused=False, keep_editor=False):
        nonlocal server, agent, agent_thread, playback_threads, stop_playback, clip_version
        nonlocal studio_style_override, studio_draft_loaded, studio_draft_id, studio_draft_dirty
        stop_playback.set()
        server = local
        if not keep_editor:
            clip_sync_box.pack_forget()
            pending_clips = local.pending_clips
            if isinstance(pending_clips, dict):
                for version in reversed(pending_clips):
                    entry = local.files.get(version)
                    clip_title = pending_clips[version]
                    path = entry.get("path") if isinstance(entry, dict) else None
                    if isinstance(path, str) and path and isinstance(clip_title, str):
                        clip_version = version
                        show_clip_file(Path(path), clip_title)
                        break
        stop_playback = threading.Event()
        playback_threads = tuple(threading.Thread(target=serve, args=(stop_playback,), daemon=True)
                                 for serve in (server.serve, server.serve_clip_registrations))
        for thread in playback_threads:
            thread.start()
        agent = JobAgent(server, stop_playback)
        show_studio_method(*agent.studio_method)
        if paused:
            agent.paused.set()
        if not keep_editor:
            studio_draft_loaded = False
            studio_draft_id = None
            studio_draft_dirty = False
            studio_topic.delete("1.0", "end")
            set_studio_genre()
            studio_topic.edit_modified(False)
            set_studio_script("")
            clear_studio_media()
            studio_style_override = None
            render_studio_channel(False)
        agent_thread = threading.Thread(target=agent.serve, daemon=True)
        agent_thread.start()

    def update_connection():
        if closing:
            return
        problem = server.compatibility_problem if server else None
        needs_pairing = server is not None and server.pairing_required
        if server:
            is_online = server.online.is_set()
            host_label = "Yerel önizleme" if urlsplit(server.client.origin).hostname in ("127.0.0.1", "localhost") else "CueToCut Cloud"
            if needs_pairing:
                set_tally("Yeni bağlantı kodu gerekiyor", "#fda49c", "#fda49c", host_label)
                enabled(send_button, False)
            elif problem:
                set_tally("Sürüm uyumu gerekiyor", "#f7c568", "#f7c568", host_label)
            elif is_online:
                set_tally("Cloud’a bağlı", "#76e0b8", "#76e0b8", host_label)
            else:
                set_tally("Bağlantı bekleniyor", "#f7c568", masthead_text, host_label)
        if needs_pairing and not setup.winfo_manager():
            if not reconnect_banner.winfo_manager():
                reconnect_banner.pack(fill="x", pady=(0, 12), before=body)
        elif reconnect_banner.winfo_manager():
            reconnect_banner.pack_forget()
        if problem:
            compatibility_notice.configure(text=problem)
            if not compatibility_banner.winfo_manager():
                compatibility_banner.pack(fill="x", pady=(0, 12), before=body)
        elif compatibility_banner.winfo_manager():
            compatibility_banner.pack_forget()
        if (library.winfo_manager() or preparation.winfo_manager() or studio.winfo_manager() or storage.winfo_manager()
                or archive_view.winfo_manager() or work_mode.winfo_manager()) and server:
            if library.winfo_manager():
                update_clip_controls()
                count = len(server.pending_clips)
                if count:
                    issue = server.registration_files.get(clip_to_locate())
                    clip_sync.configure(text=issue or server.registration_problem or f"{count} klip Cloud bağlantısını bekliyor.")
                    if not clip_sync_box.winfo_manager():
                        clip_sync_box.pack(fill="x", pady=(10, 0))
                elif clip_sync_box.winfo_manager():
                    clip_sync.configure(text="Bekleyen klipler Cloud’daki Projeler listesine eklendi.")
            if agent:
                job_name.configure(text=f"{agent.current} · {agent.message}" if agent.current else agent.message)
                for existing, (shortcut, overview) in route_labels.items():
                    route = setup_route(agent.preparation_status(), existing)
                    overview.configure(text=route["message"] + "\n" + route["size"])
                    enabled(shortcut, not busy and not closing and not close_after_media)
                needs_setup = not agent.current and not (agent.readiness or {}).get("ready")
                if needs_setup and not prepare_shortcut.winfo_manager():
                    prepare_shortcut.pack(side="top" if library.winfo_width() < 790 else "right",
                                          before=worker_actions, padx=8, pady=2)
                elif not needs_setup:
                    prepare_shortcut.pack_forget()
                enabled(prepare_shortcut, not busy and not closing and not close_after_media)
                pause_button.configure(text="Üretime devam et" if agent.paused.is_set() else "Üretimi duraklat")
                if preparation.winfo_manager():
                    render_preparation()
                if studio.winfo_manager():
                    render_studio(periodic=True)
                if storage.winfo_manager():
                    enabled(storage_cleanup, not busy and agent.current is None and storage_temporary > 0)
                    enabled(storage_move, not busy and agent.current is None and not agent.storage_problem())
                if archive_view.winfo_manager():
                    update_archive_controls()
        if moving_storage and storage_move_progress:
            done, total = storage_move_progress
            message(f"Dosyalar taşınıyor ve doğrulanıyor · {size_label(done)} / {size_label(total)}", accent)
        schedule(600, update_connection)

    def entry(parent, caption, value, *, entry_style="Studio.TEntry"):
        label(parent, caption, weight="bold").pack(fill="x", pady=(8, 4))
        widget = ttk.Entry(parent, textvariable=value, style=entry_style)
        widget.pack(fill="x")
        return widget

    setup = tk.Frame(card, bg=surface)
    label(setup, "Cloud ile eşleştir", size=20, weight="bold").pack(fill="x", pady=(0, 4))
    setup_start = tk.Frame(setup, bg=surface)
    setup_start.pack(fill="x", pady=(0, 12))
    label(setup_start, "Tarayıcıda hesabına giriş yap. Bilgisayarlar bölümünden tek kullanımlık kodunu al.",
          color=muted, wraplength=368).pack(fill="x", pady=(0, 12))
    code_entry = entry(setup, "Bağlantı kodu", code, entry_style="Code.Studio.TEntry")
    code_entry.configure(font=("Consolas", 15, "bold"))
    setup_code_hint = label(setup, color=muted, size=9, wraplength=370)
    setup_code_hint.pack(fill="x", pady=(4, 0))
    setup_address = tk.Frame(setup, bg=surface)
    origin_entry = entry(setup_address, "Cloud adresi", origin)
    setup_actions = tk.Frame(setup, bg=surface)
    setup_actions.pack(fill="x", pady=(16, 0))
    setup_tools = tk.Frame(setup, bg=surface)
    setup_tools.pack(fill="x", pady=(10, 0))
    setup_disk = tk.Frame(setup, bg=subtle, highlightthickness=1, highlightbackground=border, padx=14, pady=10)
    setup_disk_path = label(setup_disk, bg=subtle, color=muted, wraplength=390)
    setup_disk_path.pack(side="left", fill="x", expand=True)

    def toggle_address():
        if setup_address.winfo_manager():
            setup_address.pack_forget()
            address_button.configure(text="Bağlantı ayarları")
            address_button.focus_set()
        else:
            setup_address.pack(fill="x", before=setup_actions)
            address_button.configure(text="Ayarları gizle")
            origin_entry.focus_set()

    library = tk.Frame(card, bg=surface)
    library_status = tk.Frame(library, bg=surface)
    work_summary = tk.Frame(library_status, bg=surface)
    work_summary.pack(side="left", fill="x", expand=True)
    label(work_summary, "Yerel üretim", size=14, weight="bold").pack(fill="x")
    job_name = label(work_summary, "Üretim durumu yükleniyor", color=muted, wraplength=420)
    job_name.pack(fill="x")
    worker_actions = tk.Frame(library_status, bg=surface)
    worker_actions.pack(side="right")

    clip_preview = tk.Label(library, background=NIGHT, borderwidth=0, highlightthickness=0)
    file_row = tk.Frame(library, bg=subtle, padx=18, pady=12)
    file_row.pack(fill="x", pady=(0, 7))
    drop_art = tk.Label(file_row, image=cached_icon("clips", accent), bg=subtle)
    drop_art.pack(side="left", padx=(0, 12))
    file_text = tk.Frame(file_row, bg=subtle)
    file_name = label(file_text, "MP4 dosyanı buraya bırak", bg=subtle, size=12, weight="bold", wraplength=320)
    file_name.pack(fill="x")
    label(file_text, "Klip izle · Model indirmeden tarayıcıda izle. MP4 bilgisayarında kalır.",
          color=muted, bg=subtle, size=9, wraplength=410).pack(fill="x")
    file_text.pack(side="left", fill="x", expand=True)
    clip_fields = tk.Frame(library, bg=surface)
    title_field = entry(clip_fields, "Klip adı", title)
    clip_hint = label(library, "Klip bu bilgisayarda kalır. İzlerken CueToCut açık olmalı.", color=muted, wraplength=540)
    clip_hint.pack(fill="x")
    clip_actions = tk.Frame(library, bg=surface)
    clip_actions.pack(fill="x", pady=(8, 0))
    route_list = tk.Frame(library, bg=surface)
    route_list.pack(fill="x", pady=(12, 6))
    route_labels = {}
    for existing, caption, icon in ((True, "Mevcut medyayla üret", "clips"), (False, "Yeni görüntü üret", "studio")):
        route = tk.Frame(route_list, bg=subtle, padx=10, pady=8)
        route.pack(fill="x", pady=(0, 4))
        shortcut = button(route, caption, lambda path=existing: prepare_work(path), icon=icon)
        shortcut.pack(side="left", padx=(0, 12))
        overview = label(route, color=muted, size=9, bg=subtle)
        overview.pack(side="left", fill="x", expand=True)
        overview.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(110, event.width-6)))
        route_labels[existing] = (shortcut, overview)
    library_status.pack(fill="x", pady=(5, 0))
    clip_sync_box = tk.Frame(library, bg=subtle, highlightthickness=1, highlightbackground=border, padx=14, pady=10)
    clip_sync = label(clip_sync_box, "", bg=subtle, color=muted, wraplength=520)
    clip_sync.pack(fill="x")

    work_mode = tk.Frame(card, bg=surface)
    mode_choice = tk.StringVar()
    mode_options = (
        ("automatic", "Otomatik üretim", "Bilgisayar hazır olduğunda sıradaki fikir ve video işlerini alır."),
        ("idle", "Yalnızca bilgisayar boşta olduğunda",
         f"Klavye ve fare {IDLE_WORK_MINUTES} dakika kullanılmadığında yeni iş başlar. Başlamış işler tamamlanır."),
        ("playback", "Yalnızca izleme", "Önceki klipleri izleyebilirsin. Çalışan iş tamamlanır, yeni işler sırada bekler."),
    )
    for key, caption, explanation in mode_options:
        option_box = tk.Frame(work_mode, bg=subtle, highlightthickness=1, highlightbackground=border, padx=12, pady=10)
        option_box.pack(fill="x", pady=(0, 10))
        control = tk.Radiobutton(option_box, text=caption, value=key, variable=mode_choice, anchor="w",
                                 bg=subtle, fg=text, activebackground=subtle, activeforeground=text,
                                 selectcolor=surface, highlightbackground=subtle, highlightcolor=accent,
                                 font=("Segoe UI", 10, "bold"), padx=2, pady=2)
        control.pack(fill="x")
        label(option_box, explanation, bg=subtle, color=muted, wraplength=540).pack(anchor="w", padx=(24, 0), pady=(2, 0))
        if key == "automatic":
            first_mode = control
    mode_actions = tk.Frame(work_mode, bg=surface)
    mode_actions.pack(fill="x", pady=(4, 0))
    tk.Frame(work_mode, height=1, bg=border).pack(fill="x", pady=(18, 12))
    startup_box = tk.Frame(work_mode, bg=subtle, highlightthickness=1, highlightbackground=border, padx=12, pady=10)
    startup_box.pack(fill="x")
    startup_choice = tk.BooleanVar()
    startup_check = tk.Checkbutton(startup_box, text="Windows’ta oturum açınca başlat", variable=startup_choice,
                                   bg=subtle, fg=text, activebackground=subtle, activeforeground=text,
                                   selectcolor=surface, highlightbackground=subtle, highlightcolor=accent,
                                   font=("Segoe UI", 10, "bold"), padx=2, pady=2)
    startup_check.pack(anchor="w")
    startup_hint = label(startup_box, bg=subtle, color=muted, wraplength=540)
    startup_hint.pack(anchor="w", padx=(24, 0), pady=(2, 0))

    draft_files = tk.Frame(card, bg=surface)
    label(draft_files, "Cloud taslağı", weight="bold").pack(fill="x")
    draft_picker = ttk.Combobox(draft_files, state="readonly", height=8)
    draft_picker.pack(fill="x", pady=(4, 10))
    draft_drop_box = tk.Frame(draft_files, bg=subtle, highlightthickness=1, highlightbackground=border, padx=14, pady=12)
    draft_drop_box.pack(fill="x", pady=(0, 10))
    label(draft_drop_box, "Bağlı medya dosyaları · Pencereye dosya sürükleyip bırakabilirsin",
          bg=subtle, color=muted, size=9, weight="bold").pack(fill="x", pady=(0, 4))
    draft_files_text = label(draft_drop_box, bg=subtle, color=text, wraplength=540)
    draft_files_text.pack(fill="x")
    draft_file_actions = tk.Frame(draft_files, bg=surface)
    draft_file_actions.pack(fill="x")
    draft_audio_actions = tk.Frame(draft_files, bg=surface)
    draft_audio_actions.pack(fill="x", pady=(10, 0))

    studio = tk.Frame(card, bg=surface)
    studio_top_grid = tk.Frame(studio, bg=surface)
    studio_top_grid.pack(fill="x", pady=(0, 8))
    studio_top_grid.columnconfigure(0, weight=3)
    studio_top_grid.columnconfigure(1, weight=1)
    studio_channel_box = tk.Frame(studio_top_grid, bg=surface)
    studio_channel_box.grid(row=0, column=0, sticky="ew", padx=(0, 10))
    label(studio_channel_box, "Kanal", weight="bold").pack(fill="x")
    studio_channel = ttk.Combobox(studio_channel_box, state="readonly", height=8, width=10)
    studio_channel.pack(fill="x", pady=(3, 0))
    studio_genre_box = tk.Frame(studio_top_grid, bg=surface)
    studio_genre_box.grid(row=0, column=1, sticky="ew", padx=(0, 10))
    studio_genre_auto = True
    studio_genre_title = label(studio_genre_box, "Video türü", weight="bold")
    studio_genre_title.pack(fill="x")
    studio_genre = ttk.Combobox(studio_genre_box, values=tuple(LOCAL_GENRES.values()), state="readonly", width=14)
    studio_genre.current(0)
    studio_genre.pack(fill="x", pady=(3, 0))
    studio_duration_box = tk.Frame(studio_top_grid, bg=surface)
    studio_duration_box.grid(row=0, column=2, sticky="ew")
    label(studio_duration_box, "Hedef süre", weight="bold").pack(fill="x")
    studio_duration = ttk.Combobox(studio_duration_box, values=tuple(f"{s} saniye" for s in DURATION_CHOICES), state="readonly", width=12)
    studio_duration.current(0)
    studio_duration.pack(fill="x", pady=(3, 0))

    studio_topic_row = tk.Frame(studio, bg=surface)
    studio_topic_row.pack(fill="x", pady=(2, 0))
    label(studio_topic_row, "Video konusu", weight="bold").pack(side="left")
    studio_topic_count = label(studio_topic_row, "0 / 1600", color=muted, size=9)
    studio_topic_count.pack(side="left", padx=(8, 0))
    studio_topic = tk.Text(studio, height=3, wrap="word", undo=True, font=("Segoe UI", 11), bg=field, fg=text, bd=0, padx=12, pady=8,
                           highlightthickness=1, highlightbackground=border, highlightcolor=accent, insertbackground=text)
    studio_topic.pack(fill="x", pady=(4, 6))
    studio_options = tk.Frame(studio, bg=surface)
    studio_options.pack(fill="x", pady=(0, 6))
    studio_media_hint = "Buraya en fazla altı görsel, ses veya klip bırak."
    studio_media_row = tk.Frame(studio, bg=subtle, highlightthickness=1, highlightbackground=border, padx=12, pady=8)
    studio_media_row.pack(fill="x", pady=(0, 8))
    studio_filename = label(studio_media_row, studio_media_hint, bg=subtle, color=muted,
                            wraplength=420, size=9)
    studio_filename.pack(side="left", fill="x", expand=True, padx=(0, 8))
    studio_actions = tk.Frame(studio, bg=surface)
    studio_actions.pack(fill="x", pady=(2, 8))
    studio_list_panel = tk.Frame(studio, bg=surface)
    studio_list = ttk.Treeview(studio_list_panel, height=4, columns=("state",), selectmode="browse", style="Setup.Treeview")
    studio_scroll = ttk.Scrollbar(studio_list_panel, orient="vertical", command=studio_list.yview)
    studio_list.configure(yscrollcommand=studio_scroll.set)
    studio_list.pack(side="left", fill="x", expand=True)
    studio_list.heading("#0", text="Yerel işler ve klipler", anchor="w")
    studio_list.heading("state", text="Durum", anchor="w")
    studio_list.column("#0", width=310, stretch=True)
    studio_list.column("state", width=210, stretch=True)
    studio_job_actions = tk.Frame(studio, bg=surface)
    studio_feedback = label(studio, color=muted, size=9, wraplength=580)

    preparation = tk.Frame(card, bg=surface)
    setup_actions_row = tk.Frame(preparation, bg=surface)
    setup_actions_row.pack(side="bottom", fill="x", pady=(10, 0))
    setup_existing = False
    route_switch = tk.Frame(preparation, bg=surface)
    route_switch.pack(fill="x", pady=(0, 8))
    route_buttons = {}
    for path, caption in ((True, "Mevcut medya"), (False, "Yeni görüntü")):
        control = button(route_switch, caption, lambda value=path: prepare_work(value))
        control.pack(side="left", padx=(0, 6))
        route_buttons[path] = control
    package_picker = ttk.Combobox(route_switch, state="readonly", width=15, values=list(PACKAGE_NAMES.values()))
    package_picker.current(0)
    package_picker.bind("<<ComboboxSelected>>", lambda event: render_preparation())
    route_hint = label(preparation, color=muted, size=9, wraplength=510)
    route_hint.pack(fill="x", pady=(0, 8))
    preparation_top = tk.Frame(preparation, bg=surface)
    preparation_top.pack(fill="x", pady=(0, 6))
    readiness_summary = label(preparation_top, "Hazırlık denetleniyor…", weight="bold", wraplength=420)
    readiness_summary.pack(side="left", fill="x", expand=True, padx=(0, 8))
    prep_progress = StudioBar(preparation, height=8)
    readiness_rows = tk.Frame(preparation, bg=surface)
    readiness_rows.pack(fill="x")
    readiness_list = ttk.Treeview(readiness_rows, columns=("status",), height=6,
                                  selectmode="browse", style="Setup.Treeview")
    readiness_list.heading("#0", text="Gerekenler", anchor="w")
    readiness_list.heading("status", text="Durum", anchor="w")
    readiness_list.column("#0", width=360, minwidth=210, stretch=True)
    readiness_list.column("status", width=150, minwidth=120, stretch=False)
    readiness_scroll = ttk.Scrollbar(readiness_rows, orient="vertical", command=readiness_list.yview)
    readiness_list.configure(yscrollcommand=readiness_scroll.set)
    readiness_list.pack(side="left", fill="x", expand=True)
    detail_box = tk.Frame(preparation, bg=field, highlightthickness=1, highlightbackground=border, padx=4, pady=4)
    detail_box.pack(fill="x", pady=(10, 8))
    detail = tk.Text(detail_box, height=2, bg=field, fg=text, wrap="word", borderwidth=0,
                     font=("Segoe UI", 10), padx=7, pady=3, state="disabled")
    detail_scroll = ttk.Scrollbar(detail_box, orient="vertical", command=detail.yview)
    detail.configure(yscrollcommand=detail_scroll.set)
    detail_scroll.pack(side="right", fill="y")
    detail.pack(side="left", fill="x", expand=True)
    preparation_primary = tk.Frame(preparation, bg=surface)
    preparation_options = tk.Frame(preparation, bg=surface)
    preparation_options.pack(fill="x")
    rendered_setup = None

    sources_view = tk.Frame(card, bg=surface)
    source_choice = tk.StringVar(value="google_images")
    source_secret = tk.StringVar()
    source_status = {}
    source_radios = []
    for provider, (caption, _, _) in VISUAL_SOURCES.items():
        row = tk.Frame(sources_view, bg=subtle, highlightthickness=1, highlightbackground=border, padx=12, pady=8)
        row.pack(fill="x", pady=(0, 6))
        radio = tk.Radiobutton(row, text=caption, value=provider, variable=source_choice, anchor="w",
                               bg=subtle, fg=text, activebackground=subtle, activeforeground=text,
                               selectcolor=surface, highlightbackground=subtle, highlightcolor=accent,
                               font=("Segoe UI", 10, "bold"), command=lambda: select_source())
        radio.pack(side="left", fill="x", expand=True)
        source_radios.append(radio)
        source_status[provider] = label(row, bg=subtle, color=muted, wraplength=210)
        source_status[provider].pack(side="right")
    ttk.Separator(sources_view).pack(fill="x", pady=(8, 12))
    source_help = label(sources_view, color=muted, wraplength=540)
    source_help.pack(fill="x")
    source_entry = entry(sources_view, "Bağlantı anahtarı", source_secret)
    source_entry.configure(show="●")
    source_actions = tk.Frame(sources_view, bg=surface)
    source_actions.pack(fill="x", pady=(12, 0))
    source_back = button(sources_view, "Üretim hazırlığına dön", lambda: show("preparation"))
    source_back.pack(anchor="w", pady=(12, 0))

    storage = tk.Frame(card, bg=surface)
    storage_free = label(storage, "Boş alan hesaplanıyor…", size=20, weight="bold")
    storage_free.pack(fill="x")
    storage_bar = StudioBar(storage, height=9)
    storage_bar.pack(fill="x", pady=(6, 8))
    storage_folder = tk.Frame(storage, bg=surface)
    storage_folder.pack(fill="x", pady=(2, 0))
    storage_location = label(storage_folder, color=muted, wraplength=440)
    storage_location.pack(side="left", fill="x", expand=True)
    storage_summary = label(storage, color=muted, wraplength=560)
    storage_summary.pack(fill="x", pady=(4, 10))
    storage_table = tk.Frame(storage, bg=surface)
    storage_table.pack(fill="x")
    storage_list = ttk.Treeview(storage_table, columns=("total", "cache", "staging", "protected"), selectmode="browse", height=4,
                                style="Setup.Treeview")
    storage_list.heading("#0", text="Proje", anchor="w")
    storage_list.column("#0", width=210, minwidth=130, stretch=True)
    for key, caption in (("total", "Toplam"), ("cache", "Önbellek"), ("staging", "Geçici"), ("protected", "Korunan")):
        storage_list.heading(key, text=caption, anchor="e")
        storage_list.column(key, width=82, minwidth=68, stretch=False, anchor="e")
    storage_scroll = ttk.Scrollbar(storage_table, orient="vertical", command=storage_list.yview)
    storage_list.configure(yscrollcommand=storage_scroll.set)
    storage_scroll.pack(side="right", fill="y")
    storage_list.pack(side="left", fill="x", expand=True)
    storage_hint = label(storage, color=muted, wraplength=560)
    storage_hint.pack(fill="x", pady=(8, 0))
    storage_model_row = tk.Frame(storage, bg=subtle, highlightthickness=1, highlightbackground=border, padx=12, pady=9)
    storage_model_row.pack(fill="x", pady=(10, 0))
    storage_model_hint = label(storage_model_row, bg=subtle, color=muted, wraplength=350)
    storage_model_hint.pack(side="left", fill="x", expand=True)
    storage_actions = tk.Frame(storage, bg=surface)
    storage_actions.pack(fill="x", pady=(14, 0))

    archive_view = tk.Frame(card, bg=surface)
    archive_drive_box = tk.Frame(archive_view, bg=subtle, highlightthickness=1, highlightbackground=border, padx=14, pady=11)
    archive_drive_box.pack(fill="x", pady=(0, 12))
    archive_feedback = label(archive_drive_box, bg=subtle, color=muted, wraplength=540)
    archive_feedback.pack(fill="x", pady=(0, 8))
    drive_actions = tk.Frame(archive_drive_box, bg=subtle)
    drive_actions.pack(fill="x")
    drive_cancel = threading.Event()
    linking_drive = False
    label(archive_view, "Proje", weight="bold").pack(fill="x")
    archive_project_picker = ttk.Combobox(archive_view, state="readonly")
    archive_project_picker.pack(fill="x", pady=(4, 4))
    archive_target_fields = tk.Frame(archive_view, bg=surface)
    archive_target_fields.pack(fill="x")
    archive_target_fields.columnconfigure((0, 1), weight=1, uniform="archive-target")
    archive_account_field = tk.Frame(archive_target_fields, bg=surface)
    archive_account_field.grid(row=0, column=0, sticky="ew", padx=(0, 10))
    archive_folder_field = tk.Frame(archive_target_fields, bg=surface)
    archive_folder_field.grid(row=0, column=1, sticky="ew")
    label(archive_account_field, "Google Drive hesabı", weight="bold").pack(fill="x", pady=(8, 4))
    archive_drive = ttk.Combobox(archive_account_field, state="readonly")
    archive_drive.pack(fill="x")
    archive_folder = tk.StringVar(value=archives.DEFAULT_FOLDER)
    entry(archive_folder_field, "Drive’daki arşiv klasörü", archive_folder)
    archive_status_row = tk.Frame(archive_view, bg=subtle, highlightthickness=1, highlightbackground=border, padx=12, pady=9)
    archive_status_row.pack(fill="x", pady=(10, 8))
    archive_state = label(archive_status_row, bg=subtle, color=muted, wraplength=520)
    archive_state.pack(side="left", fill="x", expand=True)
    archive_actions = tk.Frame(archive_view, bg=surface)
    archive_actions.pack(fill="x", pady=(4, 0))
    archive_controls = tk.Frame(archive_view, bg=surface)
    archive_controls.pack(fill="x", pady=(8, 0))

    updates = tk.Frame(card, bg=surface)
    current_version = app_version()
    version_label = {"development": "Geliştirme sürümü", "unknown": "Sürüm bilgisi okunamadı"}.get(
        current_version, f"Bu bilgisayardaki sürüm · {current_version}")
    label(updates, version_label, size=11, weight="bold").pack(fill="x")
    update_summary = label(updates, "Yeni bir Windows önizlemesi olup olmadığını kontrol et.", color=muted, wraplength=560)
    update_summary.pack(fill="x", pady=(6, 10))
    update_progress = StudioBar(updates, height=8)
    update_actions = tk.Frame(updates, bg=surface)
    update_actions.pack(fill="x")
    update_files = tk.Frame(updates, bg=surface)
    update_ready = tk.Frame(updates, bg=surface)
    release_notes = tk.Frame(updates, bg=surface)
    release_notes_title = label(release_notes, weight="bold")
    release_notes_title.pack(fill="x", pady=(0, 5))
    release_notes_text = ScrolledText(release_notes, width=1, height=6, wrap="word", bg=field, fg=text,
                                      relief="flat", padx=10, pady=8, takefocus=True, state="disabled",
                                      highlightthickness=1, highlightbackground=border, highlightcolor=accent)
    release_notes_text.pack(fill="x")
    update_links = tk.Frame(updates, bg=surface)
    update_links.pack(fill="x", pady=(12, 0))
    windows_release = None
    verified_update = None
    pending_installer = None
    update_downloading = False

    def clip_to_locate():
        if server is None:
            return None
        pending = server.pending_clips
        problems = server.registration_files
        if problems:
            return next((item for item in problems if item in pending and server.can_locate_clip(item)), None)
        if not server.online.is_set() and clip_version in pending and server.can_locate_clip(clip_version):
            return clip_version
        return None

    def clip_controls_available():
        return not (closing or close_after_media) and (not busy or (busy == 1 and setup_download is not None))

    def update_clip_controls():
        saved = clip_version is not None
        pending = saved and clip_version in server.pending_clips
        caption = "Klip sırada" if pending else "Cloud’da izle" if saved else "Klip ekle"
        if send_button.cget("text") != caption:
            send_button.configure(text=caption)
        available = clip_controls_available()
        arrange_inspector()
        if source is None and not saved:
            clip_hint.pack_forget()
            clip_actions.pack_forget()
            file_name.configure(text="MP4 dosyanı buraya bırak")
        elif not clip_hint.winfo_manager():
            clip_hint.pack(fill="x", before=library_status)
            clip_actions.pack(fill="x", before=library_status, pady=(6, 12))
        enabled(clear_clip_button, available)
        if source is not None and not saved:
            if not clip_fields.winfo_manager():
                clip_fields.pack(fill="x", before=clip_hint, pady=(0, 8))
        else:
            clip_fields.pack_forget()
        clip_hint.configure(text=("Bu klip bağlantı gelince Cloud’da görünecek." if pending else
                                  "Bu klibi Cloud panelinden açabilirsin." if saved else
                                  "Klip adını kontrol edip Cloud’a ekle." if source is not None else
                                  "Klip bu bilgisayarda kalır. İzlerken CueToCut açık olmalı."))
        enabled(title_field, available and source is not None and not saved)
        if source is not None or saved:
            if not send_button.winfo_manager():
                send_button.pack(side="right")
        else:
            send_button.pack_forget()
        enabled(send_button, available and not pending and not (server and server.pairing_required) and
                (saved or (source is not None and bool(title.get().strip()))))
        if clip_to_locate():
            if not locate_clip_button.winfo_manager():
                locate_clip_button.pack(anchor="w", pady=(6, 0))
        else:
            locate_clip_button.pack_forget()
        enabled(locate_clip_button, available)

    def update_controls(*_):
        ready = bool(origin.get().strip()) and not busy
        cleaned = clean_pairing_code(code.get())
        valid_code = bool(PAIRING_CODE.fullmatch(cleaned))
        enabled(pair_button, ready and valid_code)
        pair_button.configure(style=("Primary" if valid_code else "Secondary") + ".Action.TButton")
        panel_button.configure(style=("Secondary" if valid_code else "Primary") + ".Action.TButton")
        invalid_code = bool(cleaned) and (len(cleaned) >= 12 and not valid_code or
                                           any(character not in "ABCDEFGHJKLMNPQRSTUVWXYZ23456789" for character in cleaned))
        setup_code_hint.configure(
            text=("Cloud’daki 12 karakterlik kodu kontrol et." if invalid_code else
                  "12 / 12 karakter · Eşlemeye hazır." if valid_code else
                  f"{len(cleaned)} / 12 karakter" if cleaned else
                  "12 karakter · Kodu boşluklu veya tireli yapıştırabilirsin."),
            fg=error_color if invalid_code else success if valid_code else muted,
        )
        enabled(panel_button, ready)
        enabled(setup_disk_button, not busy and not connection)
        enabled(origin_entry, not busy)
        enabled(code_entry, not busy)
        enabled(browse_button, clip_controls_available())
        update_clip_controls()
        enabled(change_button, not busy)
        enabled(reconnect_button, not busy)
        enabled(back_button, not busy)
        nav_available = not (closing or close_after_media) and not busy
        for dest_key, nav_btn in navigation_buttons.items():
            if dest_key in ("library", "preparation"):
                enabled(nav_btn, not (closing or close_after_media) and (not busy or (busy == 1 and setup_download is not None)))
            else:
                enabled(nav_btn, nav_available)
        enabled(prepare_shortcut, nav_available)
        enabled(computer_button, nav_available)
        enabled(version_button, not busy)
        enabled(style_action, nav_available)
        for tile in style_tiles:
            enabled(tile, nav_available)
        enabled(update_check, not busy)
        enabled(update_back, not busy)
        enabled(update_previous, not busy and bool(re.fullmatch(WINDOWS_VERSION, current_version)))
        verifiable = (windows_release is not None and windows_release.size is not None and windows_release.sha256 is not None)
        enabled(update_download, not stop_download.is_set() if update_downloading else not busy and verifiable)
        enabled(update_verify, not busy and verifiable)
        if verified_update and os.name == "nt":
            if not update_ready.winfo_manager():
                update_ready.pack(fill="x", pady=(8, 0), after=update_files)
            instruction = "Kurulum için kapat" if verified_update[0].suffix.lower() == ".exe" else "Paketin klasörünü aç"
            update_open.configure(text="Beklemeyi durdur" if pending_installer is not None else instruction)
            enabled(update_open, not closing and (pending_installer is not None or not busy))
        else:
            update_ready.pack_forget()
        enabled(source_button, not busy)
        if studio.winfo_manager():
            render_studio()
        if sources_view.winfo_manager():
            refresh_source_controls()
        if storage.winfo_manager():
            enabled(storage_refresh, not busy)
            enabled(storage_cleanup, not busy and agent.current is None and storage_temporary > 0)
            enabled(storage_move, not busy and agent.current is None and not agent.storage_problem())
            enabled(storage_model_button, not busy)
        if archive_view.winfo_manager():
            update_archive_controls()
        if preparation.winfo_manager():
            render_preparation()
        if draft_files.winfo_manager():
            render_draft_files()

    def show(target):
        nonlocal current_view
        if closing:
            return
        current_view = target
        if target == "library" and look_key == "auto":
            display_style("cinema")
        arrange_inspector()
        telemetry_hint.configure(text="Ctrl+1–7  Sekmeler     Ctrl+O  Cloud" if connection and target != "setup"
                                 else "Bağlantı kodu tek kullanımlıktır.")
        viewport.yview_moveto(0)
        active_nav = "preparation" if target == "sources" else target
        for destination, control in navigation_buttons.items():
            control.state(["selected" if destination == active_nav else "!selected"])
        version_button.state(["selected" if target == "updates" else "!selected"])
        computer_button.state(["selected" if target in ("storage", "work-mode", "archives", "updates") else "!selected"])
        adapt_shell_layout()
        setup.pack_forget()
        library.pack_forget()
        preparation.pack_forget()
        studio.pack_forget()
        draft_files.pack_forget()
        storage.pack_forget()
        archive_view.pack_forget()
        work_mode.pack_forget()
        updates.pack_forget()
        sources_view.pack_forget()
        if target == "setup":
            reconnect_banner.pack_forget()
            if server and server.pairing_required:
                heading.configure(text="Bilgisayarını yeniden bağla")
                hint.configure(text="Cloud panelinden yeni bir bağlantı kodu al ve aşağıya gir.")
            else:
                heading.configure(text="Bilgisayarını bağla")
                hint.configure(text="Kliplerini tarayıcıda izle ve videolarını bu bilgisayarda üret.")
            set_tally("Bağlantı gerekiyor", "#f7c568", masthead_text, "Eşleme bekleniyor")
            setup.pack(fill="x")
            if connection:
                setup_disk.pack_forget()
            else:
                setup_disk.pack(fill="x", pady=(10, 0))
                try:
                    path, marker = production_location(connection_path().parent)
                    setup_disk_path.configure(text=explorer_path(path) if marker else "Üretim klasörü · Bu bilgisayar")
                except ValueError as error:
                    setup_disk_path.configure(text=str(error))
            if not origin.get() and not setup_address.winfo_manager():
                toggle_address()
            (origin_entry if setup_address.winfo_manager() else code_entry).focus_set()
        elif target == "preparation":
            heading.configure(text="Üretim hazırlığı")
            hint.configure(text="Bilgisayarında nelerin hazır olduğunu gör. Eksik bir bileşeni seçerek kurabilirsin.")
            refresh_setup_shortcuts()
            preparation.pack(fill="x")
            readiness_list.focus_set()
        elif target == "sources":
            heading.configure(text="Görsel kaynakları")
            hint.configure(text="Açık arşivler otomatik taranır. Ek fotoğraf ve video kaynaklarını bu bilgisayara bağla.")
            sources_view.pack(fill="x")
            select_source()
            source_radios[0].focus_set()
        elif target == "studio":
            heading.configure(text="Yerel stüdyo")
            hint.configure(text="Konunu yaz veya hazır senaryonu ekle. Taslağın bu bilgisayarda saklanır.")
            studio.pack(fill="x")
            load_studio_draft()
            if studio_channel.current() >= 0:
                render_studio_channel(False)
            update_studio_topic_counter()
            studio_topic.focus_set()
        elif target == "draft-files":
            heading.configure(text="Taslak dosyaları")
            hint.configure(text="Cloud taslaklarına bilgisayarından görsel, anlatım kaydı veya klip ekle.")
            draft_files.pack(fill="x")
            draft_picker.focus_set()
        elif target == "storage":
            heading.configure(text="Depolama")
            hint.configure(text="Üretim diskinin doluluk oranını, proje boyutlarını ve temizlenebilir önbelleği yönet.")
            storage.pack(fill="x")
            storage_list.focus_set()
        elif target == "archives":
            heading.configure(text="Proje arşivi")
            hint.configure(text="Tamamlanan projeleri Google Drive’da doğrulanmış yedek olarak sakla veya geri yükle.")
            archive_view.pack(fill="x")
            archive_project_picker.focus_set()
        elif target == "work-mode":
            heading.configure(text="Çalışma ayarları")
            hint.configure(text="Bu bilgisayarın sıradaki üretim işlerini hangi koşullarda üstleneceğini belirle.")
            mode_choice.set(agent.work_mode)
            show_startup_setting()
            work_mode.pack(fill="x")
            first_mode.focus_set()
        elif target == "updates":
            heading.configure(text="Sürüm ve güncelleme")
            hint.configure(text="Kullandığın sürümü, doğrulanmış paket indirmelerini ve önizleme notlarını denetle.")
            updates.pack(fill="x")
            update_check.focus_set()
        else:
            heading.configure(text="Klibi incele")
            hint.configure(text="Önizlemeyi ve klip adını kontrol et. Dosya bu bilgisayarda kalır.")
            set_tally("Bu cihaz eşlendi", "#76e0b8", "#76e0b8")
            library.pack(fill="x")
            (style_action if inspector.winfo_manager() else browse_button).focus_set()
        if connection and not back_button.winfo_manager():
            back_button.pack(side="right", padx=(0, 8))
        elif not connection:
            back_button.pack_forget()
        if connection:
            update_back.pack_forget()
        elif not update_back.winfo_manager():
            update_back.pack(side="left", padx=(0, 6))
        update_controls()

    def start(work, complete, pending, *, notify=message, finished=None):
        nonlocal busy
        busy += 1
        notify(pending, accent)
        update_controls()
        responses = Queue()

        def task():
            try:
                responses.put((work(), None))
            except (archives.ArchiveError, CloudError, OSError, ValueError, KeyError, TypeError) as error:
                responses.put((None, error))

        def check():
            nonlocal busy
            if closing:
                return
            try:
                result, error = responses.get_nowait()
            except Empty:
                schedule(80, check)
                return
            busy -= 1
            try:
                if error:
                    notify(str(error) if isinstance(error, (archives.ArchiveError, CloudError))
                           else "İşlem tamamlanamadı. Tekrar dene.", error_color)
                else:
                    complete(result)
            finally:
                if finished is not None:
                    finished(error)
            if not closing:
                update_controls()

        thread = threading.Thread(target=task, daemon=True)
        thread.start()
        schedule(80, check)
        return thread

    def save_media(work, complete, pending, *, close_notice="Klip kaydı tamamlanınca CueToCut kapanacak."):
        nonlocal media_close_notice
        media_close_notice = close_notice

        def finished(error):
            nonlocal media_close_notice, close_after_media
            media_close_notice = None
            if close_after_media:
                close_after_media = False
                if error:
                    window.title("CueToCut")
                    if preparation.winfo_manager():
                        show("library")
                else:
                    close_window()

        start(work, complete, pending, finished=finished)

    def refresh_source_controls():
        provider = source_choice.get()
        for radio in source_radios:
            radio.configure(state="disabled" if busy else "normal")
        enabled(source_entry, not busy)
        enabled(source_connect, not busy and bool(source_secret.get().strip()))
        enabled(source_remove, not busy and agent.source_path(provider).is_file())
        enabled(source_back, not busy)

    def select_source():
        source_secret.set("")
        message()
        source_help.configure(text=VISUAL_SOURCES[source_choice.get()][1])
        for provider, variable in source_api.KEY_ENV.items():
            status_text = "Bağlantı yok"
            try:
                agent.source_key(provider)
                status_text = "Anahtar kayıtlı"
            except FileNotFoundError:
                if os.environ.get(variable, "").strip():
                    status_text = "Windows ortam ayarı etkin"
            except (OSError, UnicodeError):
                status_text = "Anahtarı yeniden ekle"
            source_status[provider].configure(text=status_text)
        refresh_source_controls()

    def connect_source():
        provider, key = source_choice.get(), source_secret.get()
        current = agent

        def connected(_):
            select_source()
            message(f"{VISUAL_SOURCES[provider][0]} bağlantısı doğrulandı. Anahtar bu bilgisayarda saklandı.", success)

        start(lambda: current.connect_source(provider, key), connected, "Kaynak bağlantısı doğrulanıyor…")

    def remove_source():
        provider = source_choice.get()
        try:
            agent.source_path(provider).unlink(missing_ok=True)
        except OSError:
            message("Kayıtlı anahtar kaldırılamadı. Tekrar dene.", error_color)
            return
        select_source()
        message(f"{VISUAL_SOURCES[provider][0]} için kayıtlı anahtar kaldırıldı.", success)

    def check_for_update(*, previous=False):
        nonlocal windows_release, verified_update
        windows_release = None
        verified_update = None
        update_files.pack_forget()
        release_notes.pack_forget()
        update_summary.configure(text="Önceki önizlemeler aranıyor…" if previous else "Windows önizlemeleri denetleniyor…", fg=muted)

        def lookup():
            try:
                return latest_windows_release(portable=installed_executable() is None,
                                              before=current_version if previous else None), None
            except CloudError as error:
                return None, str(error)

        def display(result):
            nonlocal windows_release
            release, problem = result
            if problem:
                update_summary.configure(text=problem)
                return message()
            windows_release = release
            version = release.version
            release_notes_title.configure(text=f"Windows {version} önizlemesinde neler değişti?")
            release_notes_text.configure(state="normal")
            release_notes_text.delete("1.0", "end")
            release_notes_text.insert("1.0", release.notes or "Bu önizleme için sürüm notu eklenmemiş.")
            release_notes_text.configure(state="disabled")
            release_notes_text.yview_moveto(0)
            update_files.pack(fill="x", pady=(10, 0), before=update_links)
            release_notes.pack(fill="x", pady=(15, 0), before=update_links)
            if release.size is None or release.sha256 is None:
                update_summary.configure(text="Paketin doğrulama bilgisi bulunamadı. Ayrıntılar için sürüm sayfasını aç.")
            elif previous:
                update_summary.configure(text=f"Geri dönmek için Windows {version} önizlemesini indirebilirsin.")
            elif re.fullmatch(WINDOWS_VERSION, current_version):
                if tuple(map(int, current_version.split("."))) >= tuple(map(int, version.split("."))):
                    update_summary.configure(text=f"Daha yeni bir önizleme yok. Yayımlanan son paket Windows {version}.")
                else:
                    update_summary.configure(text=f"Windows {version} önizlemesi hazır. Kurulumdan önce çalışan işin tamamlanmasını bekle.")
            else:
                update_summary.configure(text=f"GitHub’daki güncel Windows önizlemesi {version}.")
            message()

        start(lookup, display, "")

    def show_verified_update(path, release, signature):
        nonlocal verified_update
        verified_update = path, release
        instruction = (
            "Kurulum için kapat’a basınca CueToCut, sürmekte olan işi bitirip paketin klasörünü açacak."
            if path.suffix.lower() == ".exe" else "Paketi yeni bir klasöre çıkarıp CueToCut.exe dosyasını açabilirsin."
        )
        status, signed = signature
        update_summary.configure(text=f"{path.name} · SHA-256 eşleşti. {status} {instruction}",
                                 fg=success if signed else muted)

    def save_update():
        nonlocal update_downloading, download_thread, verified_update
        if update_downloading:
            stop_download.set()
            update_controls()
            return
        release = windows_release
        if release is None or release.size is None or release.sha256 is None or busy:
            return
        folder = filedialog.askdirectory(parent=window, title=f"Windows {release.version} paketini kaydedeceğin klasör",
                                        mustexist=True)
        if not folder:
            return
        verified_update = None
        stop_download.clear()
        update_downloading = True
        update_download.configure(text="İndirmeyi durdur")
        progress = (0, release.size, False)

        def record(done, size, verified):
            nonlocal progress
            progress = done, size, verified

        def download():
            try:
                path = download_windows_package(Path(folder), release, record, stop_download.is_set)
                return path, windows_publisher_check(path), None
            except CloudError as error:
                return None, None, str(error)

        def display(result):
            nonlocal update_downloading
            update_downloading = False
            update_progress.pack_forget()
            update_progress.set_fraction(0)
            update_download.configure(text="İndir ve doğrula")
            path, signature, problem = result
            if problem:
                update_summary.configure(text=problem, fg=error_color)
            else:
                show_verified_update(path, release, signature)

        def show_progress():
            if not update_downloading or download_thread is not thread:
                return
            done, size, verified = progress
            if not update_progress.winfo_manager():
                update_progress.pack(fill="x", pady=(0, 10), before=update_actions)
            update_progress.set_fraction(1.0 if verified else (done / max(1, size)))
            status = "İndirme durduruluyor…" if stop_download.is_set() else (
                "Dosya özeti eşleşti. Paket kontrol ediliyor…" if verified else f"İndiriliyor · {size_label(done)} / {size_label(size)}"
            )
            update_summary.configure(text=status, fg=muted)
            schedule(150, show_progress)

        thread = start(download, display, "")
        download_thread = thread
        show_progress()

    def verify_update():
        nonlocal verified_update
        release = windows_release
        if release is None or busy:
            return
        suffix = Path(release.filename).suffix
        picked = filedialog.askopenfilename(parent=window, title=f"İndirdiğin Windows {release.version} paketini seç",
                                             initialfile=release.filename, filetypes=[("CueToCut paketi", "*" + suffix)])
        if not picked:
            return
        verified_update = None
        path = Path(picked)

        def verify():
            try:
                if path.suffix.lower() != suffix:
                    raise CloudError(f"{suffix} uzantılı paketi seç.")
                verify_windows_package(path, release)
                return windows_publisher_check(path), None
            except CloudError as error:
                return None, str(error)

        def display(result):
            signature, problem = result
            if problem:
                update_summary.configure(text=problem, fg=error_color)
            else:
                show_verified_update(path, release, signature)

        update_summary.configure(text="İndirilen dosya denetleniyor…", fg=muted)
        start(verify, display, "")

    def open_update_folder():
        nonlocal busy, pending_installer, verified_update
        if pending_installer is not None:
            pending_installer = None
            if agent:
                agent.update_wait.clear()
            busy = 0
            update_summary.configure(text="Kurulum bekletildi. İstediğinde yeniden hazırlayabilirsin.", fg=muted)
            update_controls()
            return
        if not verified_update or busy:
            return
        path, release = verified_update
        if path.suffix.lower() != ".exe":
            try:
                os.startfile(explorer_path(path.parent))
            except OSError:
                update_summary.configure(text="Paketin klasörü açılamadı. Klasöre erişimi kontrol et.", fg=error_color)
            return
        request = object()
        pending_installer = request
        busy = 1
        if agent:
            agent.update_idle.clear()
            agent.update_wait.set()
        update_summary.configure(text=f"Süren işlemler bitince {path.name} dosyasının klasörü açılacak.", fg=muted)
        update_controls()

        def wait_for_installer():
            nonlocal busy, pending_installer
            if closing or pending_installer is not request:
                return
            if agent_thread and agent_thread.is_alive() and not agent.update_idle.is_set():
                schedule(100, wait_for_installer)
                return
            pending_installer = None
            busy = 0

            def verify_again():
                try:
                    verify_windows_package(path, release)
                    windows_publisher_check(path)
                except CloudError as error:
                    return str(error)

            def complete(problem):
                nonlocal verified_update
                if problem is not None:
                    verified_update = None
                else:
                    try:
                        os.startfile(explorer_path(path.parent))
                    except OSError:
                        problem = "Paketin klasörü açılamadı. Klasöre erişimi kontrol et."
                    else:
                        close_window()
                        return
                if agent:
                    agent.update_wait.clear()
                update_summary.configure(text=problem, fg=error_color)

            update_summary.configure(text="Kurulum dosyası yeniden doğrulanıyor…", fg=muted)
            start(verify_again, complete, "")

        wait_for_installer()

    def panel(value, fragment=""):
        try:
            address = cloud_origin(value)
        except CloudError as error:
            message(str(error), error_color)
            return
        webbrowser.open(address + "/" + fragment)

    def size_label(size):
        for unit, divisor in (("GB", 10**9), ("MB", 10**6), ("KB", 1000)):
            if size >= divisor:
                return f"{size / divisor:.1f}".replace(".", ",") + " " + unit
        return f"{size} B"

    def read_storage():
        receipts = archives.project_receipts(agent.workspace)
        titles = {disk_key(identifier): receipt["title"] for identifier, receipt in receipts.items()}
        report = storage_report(agent.workspace, agent.storage_volume(), disk_key, archive_titles=titles)
        if directory := agent.model_download_directory():
            try:
                report["model_partial_bytes"] = sum(identity[0] for identity in model_partials(directory).values())
            except OSError:
                report["model_partial_bytes"] = None
        return report

    def render_storage(report, selected=()):
        nonlocal storage_temporary
        rows = report["projects"]
        total_project_bytes = sum(row["bytes"] for row in rows)
        storage_free.configure(text=size_label(report["free"]) + " boş")
        storage_summary.configure(text=(f"{len(rows)} yerel proje · {size_label(total_project_bytes)}" if rows
                                        else "Bu hesapta yerel proje dosyası yok."))
        storage_list.delete(*storage_list.get_children())
        for row in rows:
            storage_list.insert("", "end", iid=row["key"], text=row["name"],
                                values=tuple(size_label(row[key]) for key in ("bytes", "cache", "temporary", "protected")))
        if selected and storage_list.exists(selected[0]):
            storage_list.selection_set(selected[0])
            storage_list.focus(selected[0])
        storage_temporary = sum(row["temporary"] for row in rows)
        partial_bytes = report.get("model_partial_bytes")
        reclaimable = storage_temporary + (partial_bytes or 0)
        denom = max(1, report["free"] + total_project_bytes + (partial_bytes or 0))
        active_bytes = max(0, total_project_bytes - storage_temporary)
        storage_bar.set_segments(((active_bytes / denom, accent), (reclaimable / denom, warning_color)))
        help_text = (f"{size_label(storage_temporary)} geçici dosya var. Üretim boşta olduğunda temizlenebilir."
                     if storage_temporary else "Temizlenebilecek geçici render dosyası yok.")
        if any(row["protected"] for row in rows):
            help_text += " Korunan dosyalar, arşiv işlemlerinde saklanan eski yerel kopyalardır."
        storage_hint.configure(text=help_text)
        model_hint = "Bir model klasörünü denetleyebilirsin."
        if partial_bytes is not None:
            model_hint = (f"Son model klasöründe {size_label(partial_bytes)} yarım indirme var."
                          if partial_bytes else "Son model klasöründe yarım indirme yok.")
        storage_model_hint.configure(text=model_hint)

    def refresh_storage(note=None):
        nonlocal storage_temporary
        selected = storage_list.selection()
        storage_temporary = 0
        storage_free.configure(text="Boş alan hesaplanıyor…")
        storage_summary.configure(text="")
        storage_list.delete(*storage_list.get_children())
        storage_hint.configure(text="")
        storage_model_hint.configure(text="Model klasörünü denetle")
        if problem := agent.storage_problem():
            storage_free.configure(text="Üretim klasörü erişilemiyor")
            storage_summary.configure(text=problem)
            message(*note) if note else message()
            update_controls()
            return

        def complete(report):
            render_storage(report, selected)
            message(*note) if note else message()

        start(read_storage, complete, "Disk kullanımı hesaplanıyor…")

    def show_storage():
        storage_location.configure(text=explorer_path(agent.data) if not agent.storage_error else "")
        show("storage")
        refresh_storage()

    def move_storage():
        nonlocal moving_storage, storage_move_progress
        if busy or agent.current is not None:
            return
        folder = filedialog.askdirectory(parent=window, title="Yeni üretim konumunu seç", mustexist=True)
        if not folder or agent.current is not None:
            return
        if not messagebox.askokcancel("Üretim klasörünü taşı", parent=window, message=(
            "Projeler, klipler ve üretim araçları seçtiğin yerdeki CueToCut Projects klasörüne taşınacak. "
            "Aktarım sırasında üretim ve Cloud’dan izleme bekler. Kopya doğrulanınca eski dosyalar temizlenir."
        )):
            return
        current_agent, local = agent, server
        current_agent.preparing.set()
        if current_agent.current is not None:
            current_agent.preparing.clear()
            message("Üretim başladı. İş tamamlandıktan sonra tekrar dene.", error_color)
            return
        moving_storage = True
        storage_move_progress = None
        previous_threads = (*playback_threads, agent_thread)
        was_paused, old_root = current_agent.paused.is_set(), current_agent.data
        profile = local.path.parent
        stop_playback.set()

        def progress(done, total):
            nonlocal storage_move_progress
            storage_move_progress = done, total

        def work():
            for thread in previous_threads:
                if thread:
                    thread.join()
            try:
                return move_production(profile, Path(folder), progress), None
            except (DeviceBusy, OSError, ValueError, KeyError, TypeError) as error:
                return None, error

        def complete(outcome):
            nonlocal moving_storage, storage_move_progress, source
            moving_storage = False
            storage_move_progress = None
            result, error = outcome
            if (profile / MOVE_RECORD).exists():
                message("Taşıma kaydı bekliyor. Diskleri bağlı tutup CueToCut’u yeniden aç.", error_color)
                return
            if result is None:
                text = str(error) if isinstance(error, ValueError) else "Taşıma tamamlanamadı. Eski üretim klasörü açıldı."
                note = text, error_color
            else:
                target, retained = result
                if relocated := mapped_path(str(source) if source else None, old_root, target):
                    source = relocated
                note = ((f"Üretim klasörü taşındı. Kalan eski dosyalar {explorer_path(old_root)} konumunda." if retained
                         else "Üretim klasörü taşındı." if target != old_root else "Bu konum zaten kullanılıyor."), success)
            start_playback(LocalPlayback(local.client, local.path), paused=was_paused, keep_editor=True)
            storage_location.configure(text=explorer_path(agent.data))
            refresh_storage(note)

        start(work, complete, "Üretim ve izleme durduruluyor…")

    def clear_temporary():
        if not messagebox.askokcancel("Geçici dosyaları temizle", parent=window, message=(
                "Yarım kalmış render dosyaları silinecek. Videolar, proje dosyaları ve kayıtlı üretim planları korunacak.")):
            return
        selected = storage_list.selection()

        def work():
            agent.preparing.set()
            try:
                result = clean_staging(agent.data, agent.workspace)
                return result, read_storage()
            except DeviceBusy:
                raise CloudError("Bu bilgisayarda üretim sürüyor. İş bittiğinde tekrar dene.") from None
            finally:
                agent.preparing.clear()
                agent.recheck.set()

        def complete(result):
            (removed, failed), report = result
            render_storage(report, selected)
            if failed:
                message(f"{size_label(removed)} temizlendi. Bazı klasörler açık veya erişilemiyor.", error_color)
            else:
                message(f"{size_label(removed)} geçici dosya temizlendi.", success)

        start(work, complete, "Geçici dosyalar temizleniyor…")

    def manage_model_partials():
        directory = agent.model_download_directory()
        chosen = filedialog.askdirectory(parent=window, title="Model indirmelerinin bulunduğu klasörü seç",
                                         initialdir=str(directory) if directory else None, mustexist=True)
        if not chosen:
            return

        def inspect():
            try:
                folder = models_directory(chosen)
                return folder, model_partials(folder)
            except ModelSetupError as error:
                raise CloudError(str(error)) from error
            except OSError as error:
                raise CloudError("Model klasörü okunamadı. Diski ve klasör erişimini kontrol et.") from error

        def confirm(result):
            folder, partials = result
            if not partials:
                message("Bu klasörde CueToCut’a ait yarım model indirmesi bulunamadı.")
                return
            size = size_label(sum(identity[0] for identity in partials.values()))
            if not messagebox.askokcancel("Yarım model indirmelerini sil", parent=window, default="cancel", message=(
                    f"{len(partials)} yarım indirme silinecek. Bu işlem {size} alan açabilir. "
                    "Bu modellere tekrar ihtiyaç duyarsan indirme baştan başlar.\n\n" + str(folder))):
                return

            def remove():
                try:
                    return clean_model_partials(folder, partials)
                except ModelSetupError as error:
                    raise CloudError(str(error)) from error

            def complete(outcome):
                removed, failed = outcome
                note = (f"{size_label(removed)} temizlendi. Bazı indirmeler değişti veya dosyaları açık.", error_color) if failed else (
                    f"Yarım model indirmelerinden {size_label(removed)} alan açıldı.", success)
                refresh_storage(note)

            start(remove, complete, "Yarım model indirmeleri siliniyor…")

        start(inspect, confirm, "Model klasörü denetleniyor…")

    def read_archives():
        workspace = agent.workspace
        executable = archives.archive_helper(agent.data)
        managed = archives.drive_connected(workspace)
        try:
            drives = archives.drive_accounts(executable) if executable else []
        except archives.ArchiveError:
            if not managed:
                raise
            drives = []
        if managed:
            drives.insert(0, archives.MANAGED_DRIVE)
        receipts = archives.project_receipts(agent.workspace)
        names = {identifier: row["title"] for identifier, row in receipts.items()}
        names.update(job_titles(agent.workspace, lambda value: str(UUID(value))))
        entries = []
        for identifier, name in names.items():
            path = archives.project_location(agent.data, agent.workspace, identifier)
            receipt = receipts.get(identifier)
            if receipt or (path / "versions").is_dir():
                local = path.is_dir()
                entries.append((identifier, name, local, receipt, estimated_archive_space(path) if local else None))
        entries.sort(key=lambda row: row[1].casefold())
        return executable, drives, entries

    def render_archives(result, identifier=None, *, project_key=None):
        nonlocal archive_executable, archive_entries
        archive_executable, drives, archive_entries = result
        labels = []
        used = set()
        for _, name, _, _, _ in archive_entries:
            display = name
            copy = 2
            while display in used:
                display = f"{name} ({copy})"
                copy += 1
            used.add(display)
            labels.append(display)
        archive_project_picker.configure(values=labels)
        selected = next((i for i, row in enumerate(archive_entries)
                         if row[0] == identifier or (project_key and disk_key(row[0]) == project_key)), None)
        if selected is not None:
            archive_project_picker.current(selected)
        elif archive_entries and project_key is None:
            archive_project_picker.current(0)
        else:
            archive_project_picker.set("")
        existing = archive_drive.get()
        archive_drive.configure(values=drives)
        if drives:
            archive_drive.current(drives.index(existing) if existing in drives else 0)
        else:
            archive_drive.set("")
        update_archive_controls()

    def selected_archive():
        index = archive_project_picker.current()
        return archive_entries[index] if 0 <= index < len(archive_entries) else None

    def preserved_archive_folder(row):
        if not row or not row[3]:
            return None
        workspace = agent.workspace
        base = archives.project_location(agent.data, workspace, row[0])
        return archives.preserved_local_folder(base, row[3])

    def open_preserved_files():
        try:
            folder = preserved_archive_folder(selected_archive())
            if folder is not None:
                os.startfile(explorer_path(folder))
        except (CloudError, archives.ArchiveError, OSError):
            message("Korunan dosyaların klasörü açılamadı. Depolama bağlantısını kontrol et.", error_color)

    def update_archive_controls():
        nonlocal linking_drive
        if not busy:
            linking_drive = False
        row = selected_archive()
        problem = agent.storage_problem() if agent else None
        available = not busy and agent is not None and agent.current is None and not problem
        drive = archive_drive.get()
        receipt = row[3] if row else None
        known_drive = receipt and receipt["target"].partition(":")[0] in archive_drive["values"]
        can_archive = bool(available and drive and row and row[2] and server.online.is_set() and archive_folder.get().strip())
        enabled(archive_make, can_archive)
        enabled(archive_reclaim, can_archive and agent.archive_space)
        enabled(archive_restore, bool(available and known_drive))
        enabled(archive_save_location, bool(available and drive and archive_folder.get().strip()))
        linked = archives.MANAGED_DRIVE in archive_drive["values"]
        setup_allowed = agent and agent.archive_drive_setup is not False
        archive_feedback.configure(text="Google Drive bağlı." if linked else
                                   "Bu Cloud adresinde yeni Google Drive bağlantıları henüz açık değil." if not setup_allowed else
                                   "Yedeklerini Google Drive’da saklamak için hesabını bağla.")
        archive_connect.configure(text="Vazgeç" if linking_drive else "Bu bilgisayardan ayır" if linked else "Google Drive’ı bağla")
        enabled(archive_connect, linking_drive or bool(available and (linked or (setup_allowed and server.online.is_set()))))
        enabled(archive_back, not busy)
        enabled(archive_refresh, not busy)
        preserved = None
        if problem:
            state = problem
        elif receipt:
            state = "Doğrulanmış arşiv var" + (" · Proje bu bilgisayarda" if row[2] else " · Geri yüklenebilir")
            try:
                preserved = preserved_archive_folder(row)
                if agent.archive_local_marker(row[0]).exists():
                    state = "Yerel kopya Cloud’a bildirilmeyi bekliyor."
                elif not known_drive:
                    state = "Arşivi açmak için kayıtlı Drive hesabını bağla."
            except (CloudError, archives.ArchiveError, OSError) as error:
                state = str(error) if isinstance(error, (CloudError, archives.ArchiveError)) else state
            if preserved is not None:
                state = "Geri yüklemeden önceki yerel dosyaların korundu."
        elif row:
            state = "Cloud’a bağlanınca projeyi arşivleyebilirsin." if not server.online.is_set() else "Proje bu bilgisayarda."
        elif archive_entries:
            state = "Arşivlemek veya geri yüklemek için bir proje seç."
        else:
            state = "Bu bilgisayarda arşivlenecek proje yok. Cloud’dan geri yükleyebilirsin."
        if row and row[4] is not None:
            state += f" · Arşivden sonra yaklaşık {size_label(row[4])} açılabilir."
        archive_state.configure(text=state, wraplength=275 if preserved is not None else 455)
        if preserved is not None:
            if not archive_recovery.winfo_manager():
                archive_recovery.pack(side="right", padx=(7, 0), before=archive_state)
            enabled(archive_recovery, not busy)
        else:
            archive_recovery.pack_forget()

    def refresh_archives(*, project_key=None):
        row = selected_archive()

        def complete(result):
            render_archives(result, row[0] if row and project_key is None else None, project_key=project_key)
            message()

        start(read_archives, complete, "Arşivler kontrol ediliyor…")

    def show_archives(*, project_key=None):
        if problem := agent.storage_problem():
            message(problem, error_color)
            return
        try:
            drive, _, folder = archives.saved_restore_target(agent.workspace).partition(":")
        except (CloudError, OSError, UnicodeError):
            drive, folder = "", ""
        archive_drive.set(drive)
        archive_folder.set(folder or archives.DEFAULT_FOLDER)
        show("archives")
        refresh_archives(project_key=project_key)

    def show_storage_archive():
        selected = storage_list.selection()
        show_archives(project_key=selected[0] if selected else None)

    def save_archive_location():
        try:
            target = archives.archive_target(archive_executable, agent.workspace, archive_drive.get() + ":" + archive_folder.get())
            write_local(agent.workspace / "archive-target.txt", target.address.encode("utf-8"))
        except (archives.ArchiveError, CloudError, OSError) as error:
            message(str(error) if isinstance(error, (archives.ArchiveError, CloudError))
                    else "Arşiv konumu kaydedilemedi.", error_color)
            return
        message("Arşiv konumu kaydedildi. Cloud’dan bu bilgisayara geri yükleyebilirsin.", success)

    def configure_archive_drive():
        nonlocal linking_drive
        if linking_drive:
            drive_cancel.set()
            message("Google Drive bağlantısı iptal ediliyor…", muted)
            return
        current = agent
        row = selected_archive()
        try:
            unlink = archives.drive_connected(current.workspace)
        except CloudError as error:
            message(str(error), error_color)
            return
        if unlink and not messagebox.askyesno(
            "Google Drive bağlantısı",
            "Google Drive bu bilgisayardan ayrılacak. Yedeklerin Drive’da kalacak.", parent=window,
        ):
            return
        drive_cancel.clear()
        linking_drive = not unlink

        def work():
            current.preparing.set()
            try:
                if unlink:
                    archives.disconnect_drive(current.data, current.workspace)
                else:
                    try:
                        credentials = current.local.client.request("GET", "/api/v1/archive-drive/config")
                    except CloudError as error:
                        if error.status == 404:
                            raise CloudError("Cloud, Drive bağlantısını henüz desteklemiyor.") from None
                        raise
                    archives.connect_drive(current.data, current.workspace, credentials["client_id"], credentials["client_secret"],
                                           lambda: drive_cancel.is_set() or current.stop.is_set())
                return read_archives()
            except DeviceBusy:
                raise CloudError("Bilgisayarda başka bir işlem sürüyor. İş bittiğinde tekrar dene.") from None
            finally:
                current.preparing.clear()
                current.recheck.set()

        def complete(result):
            if not unlink:
                archive_drive.set(archives.MANAGED_DRIVE)
            render_archives(result, row[0] if row else None)
            message("Google Drive bağlantısı kaldırıldı." if unlink else "Google Drive bağlandı.", success)

        start(work, complete, "Google Drive bağlantısı kaldırılıyor…" if unlink else
              "Google Drive hazırlanıyor. Tarayıcı açıldığında Google hesabınla izin ver.")

    def manage_archive(restore=False, *, free_space=False):
        row = selected_archive()
        if not row or not archive_executable or (restore and not row[3]):
            return
        identifier, name, _, receipt, reclaimable = row
        address = receipt["target"] if restore else archive_drive.get() + ":" + archive_folder.get()
        estimate = f"Tahmini boşalacak alan {size_label(reclaimable)}.\n\n" if reclaimable is not None else ""
        if free_space and not messagebox.askyesno(
            "Arşivle ve yer aç",
            f"“{name}” projesi Drive’a arşivlenecek ve yedek doğrulanınca bu bilgisayardaki proje dosyaları kaldırılacak.\n\n"
            f"{estimate}Daha sonra projeyi arşivden geri yükleyebilirsin.",
            parent=window,
        ):
            return

        def work():
            agent.preparing.set()
            try:
                target = archives.archive_target(archive_executable, agent.workspace, address)
                if restore:
                    agent.restore_archived_project(receipt, target)
                else:
                    agent.archive_project(identifier, target, free_space=free_space)
                return read_archives()
            except DeviceBusy:
                raise CloudError("Üretim sürüyor. İş bittiğinde tekrar dene.") from None
            finally:
                agent.preparing.clear()
                agent.recheck.set()

        def complete(result):
            render_archives(result, identifier)
            message("Proje geri yüklendi." if restore else
                    "Arşiv doğrulandı ve diskte yer açıldı." if free_space else "Arşiv doğrulandı.", success)

        start(work, complete, "Proje geri yükleniyor…" if restore else "Proje arşivleniyor ve uzak kopya doğrulanıyor…")

    def choose_setup_disk():
        if busy or connection:
            return
        folder = filedialog.askdirectory(parent=window, title="Üretim dosyalarının saklanacağı konumu seç", mustexist=True)
        if not folder:
            return

        def work():
            try:
                return select_production_location(connection_path().parent, Path(folder))
            except ValueError as error:
                raise CloudError(str(error)) from None
            except OSError:
                raise CloudError("CueToCut bu konuma klasör açamadı. Yazılabilir başka bir klasör seç.") from None

        def complete(path):
            setup_disk_path.configure(text=explorer_path(path))
            message("Üretim dosyaları seçtiğin klasöre kaydedilecek.", success)

        start(work, complete, "Üretim klasörü hazırlanıyor…")

    def pair():
        if studio_draft_dirty and not save_studio_draft():
            return
        address, entered = origin.get(), code.get()
        name = socket.gethostname()[:64]
        previous_stop = stop_playback
        previous_threads = (*playback_threads, agent_thread)

        def work():
            client = Client(address)
            previous = connection if connection and connection["origin"] == client.origin else None
            result = client.pair(entered, name, previous_token=previous["token"] if previous else None,
                                 attempt_path=pair_attempt_path)
            if previous and result.get("restored") is True:
                previous_stop.set()
                deadline = time.monotonic() + 25
                for thread in previous_threads:
                    if thread:
                        thread.join(max(0, deadline - time.monotonic()))
                        if thread.is_alive():
                            raise CloudError("Önceki iş henüz durmadı. Yerel dosyalar saklandı. Biraz sonra tekrar dene.")
            saved = save_paired_device(client, result, name, previous)
            with suppress(OSError):
                pair_attempt_path.unlink(missing_ok=True)
            return saved

        def complete(result):
            nonlocal connection, clip_version
            connection, local = result
            clip_version = None
            start_playback(local)
            origin.set(connection["origin"])
            code.set("")
            show("library")
            message("Bilgisayar yeniden bağlandı. Önceki klipler ve yerel sıra açıldı."
                    if connection.get("library_key") else "Bilgisayarın Cloud hesabına bağlandı.", success)

        start(work, complete, "Cihaz bağlanıyor…")

    def show_clip_file(path, clip_title):
        nonlocal source
        source = path
        filename = path.name
        if len(filename) > 70:
            filename = filename[:48] + "…" + filename[-18:]
        width = file_row.winfo_width()
        file_name.configure(text=filename, wraplength=max(180, width - 175) if width > 1 else 295)
        title.set(clip_title)
        clip_preview.pack_forget()
        clip_preview.configure(image="")
        clip_preview.image = None
        responses = Queue()
        configuration = connection_path().parent / "video-tools.json"

        def check_frame():
            if closing or source != path or clip_preview.image:
                return
            try:
                frame = responses.get_nowait()
            except Empty:
                schedule(90, check_frame)
                return
            if frame:
                try:
                    clip_preview.image = tk.PhotoImage(data=frame, format="PPM")
                except tk.TclError:
                    return
                clip_preview.configure(image=clip_preview.image)
                clip_preview.pack(fill="x", before=file_row, pady=(0, 5))

        threading.Thread(target=lambda: responses.put(local_clip_frame(path, configuration)), daemon=True).start()
        schedule(90, check_frame)

    def browse():
        nonlocal clip_version
        if not clip_controls_available():
            return
        path = filedialog.askopenfilename(parent=window, title="Hazır bir MP4 seç", filetypes=[("MP4 video", "*.mp4")])
        if path and clip_controls_available():
            clip_version = None
            selected = Path(path)
            show_clip_file(selected, selected.stem[:120])
            if server and not server.pending_clips:
                clip_sync_box.pack_forget()
            message()
            update_controls()
            send_button.focus_set()

    def locate_pending_clip():
        if not clip_controls_available():
            return
        local = server
        version = clip_to_locate()
        if not version:
            return
        clip_title = local.pending_clips.get(version)
        if clip_title is None:
            return
        path = filedialog.askopenfilename(parent=window, title=f"“{clip_title}” klibinin MP4 dosyasını seç",
                                          filetypes=[("MP4 video", "*.mp4")])
        if not path or local is not server or not clip_controls_available():
            return

        def complete(found):
            nonlocal clip_version
            if local is not server:
                return
            message(f"“{clip_title}” klibinin dosyası bulundu.", success)
            if source is not None and clip_version is None:
                return
            clip_version = version
            show_clip_file(found, clip_title)
            if version in local.pending_clips:
                browse_button.focus_set()
            else:
                send_button.focus_set()

        save_media(lambda: local.locate_clip(version, path), complete, "Klip doğrulanıyor…")

    def add_clip():
        local = server
        if local is None or not clip_controls_available():
            return
        if clip_version is not None:
            if clip_version not in local.pending_clips:
                webbrowser.open(local.clip_url(clip_version))
            return
        if source is None:
            return
        path, clip_title = source, title.get().strip()

        def complete(result):
            nonlocal clip_version
            clip_version, _ = result
            if clip_version not in local.pending_clips:
                message("Klip projeye eklendi. İzlemek için CueToCut’u açık tut.", success)
            else:
                message()

        save_media(lambda: local.register_clip(path, clip_title, defer=not local.online.is_set()), complete, "Klip kaydediliyor…")

    def change():
        if busy or closing:
            return
        origin.set(connection["origin"])
        message()
        show("setup")

    def pause_work():
        if not agent:
            return
        paused = not agent.paused.is_set()
        try:
            agent.set_paused(paused)
        except OSError:
            message("Üretim şu an duraklatıldı. Ayar kaydedilemediği için yeniden açılınca üretim başlayabilir."
                    if paused else "Üretim hâlâ duraklatılmış durumda. Devam etmek için tekrar dene.", error_color)
        else:
            message("Üretim duraklatıldı. Bu seçim uygulamayı yeniden açınca da korunur." if paused else "")
        pause_button.configure(text="Üretime devam et" if agent.paused.is_set() else "Üretimi duraklat")

    def save_work_mode():
        try:
            agent.set_work_mode(mode_choice.get())
        except OSError:
            message("Çalışma ayarı kaydedilemedi. Depolama erişimini kontrol edip tekrar dene.", error_color)
            return
        show("library")
        message("Çalışma ayarı kaydedildi.", success)

    def show_startup_setting():
        command = installed_startup_command()
        note = "CueToCut oturum açıldığında görev çubuğunda simge durumunda başlar."
        if command is None:
            startup_choice.set(False)
            startup_check.configure(state="disabled")
            startup_hint.configure(text="Bu seçenek Windows kurulum paketiyle kullanılabilir.")
            return
        try:
            saved = startup_entry()
        except OSError:
            startup_choice.set(False)
            startup_check.configure(state="disabled")
            startup_hint.configure(text="Windows başlangıç ayarı okunamadı.")
            return
        startup_choice.set(saved == command)
        startup_check.configure(state="normal" if saved in (None, command) else "disabled")
        startup_hint.configure(text=note if saved in (None, command) else
                               "Windows başlangıç ayarında başka bir CueToCut kurulumu kayıtlı.")

    def save_startup_setting():
        try:
            set_startup(startup_choice.get())
        except OSError:
            message("Windows başlangıç ayarı kaydedilemedi. Ayarı tekrar dene.", error_color)
        else:
            message("Windows başlangıç ayarı kaydedildi.", success)
        show_startup_setting()

    def open_outputs():
        if agent:
            try:
                folder = agent.workspace / "projects"
                folder.mkdir(parents=True, exist_ok=True)
                os.startfile(explorer_path(folder))
            except (CloudError, OSError) as error:
                message(str(error) if isinstance(error, CloudError) else "Üretim klasörü açılamadı.", error_color)

    def clear_studio_media():
        nonlocal studio_media, studio_channel_media
        studio_media = ()
        studio_channel_media = (None, ())
        render_studio_media()

    def save_studio_draft(*, submitting=False):
        nonlocal studio_save_timer, studio_draft_id, studio_draft_dirty
        if studio_save_timer is not None:
            cancel_timer(studio_save_timer)
            studio_save_timer = None
        if not agent or not studio_draft_loaded:
            return False
        topic = studio_topic.get("1.0", "end-1c")
        index = studio_channel.current()
        channel = studio_channels[index]["id"] if index >= 0 else None
        selected_files = studio_channel_media[1] if studio_channel_media[0] == channel else ()
        try:
            if not submitting and not (topic.strip() or studio_script or studio_media or selected_files
                                       or studio_style_override or studio_genre.current() > 0):
                if studio_draft_id:
                    agent.studio_draft_path.unlink(missing_ok=True)
                    studio_draft_id = None
                studio_draft_dirty = False
                return True
            studio_draft_id = studio_draft_id or str(uuid4())
            agent.save_studio_draft({
                "id": studio_draft_id, "channel": channel, "topic": topic, "script": studio_script,
                "seconds": int(studio_duration.get().split()[0]), "style": studio_style_override,
                "genre": tuple(LOCAL_GENRES)[studio_genre.current()],
                "media": list(map(str, studio_media)), "channel_media": list(map(str, selected_files)),
                "submitting": submitting,
            })
        except OSError:
            message("Taslak kaydedilemedi. Windows’ta dosya erişimini kontrol edip tekrar dene.", error_color)
            return False
        studio_draft_dirty = False
        return True

    def load_studio_draft():
        nonlocal studio_draft_loaded, studio_draft_id, studio_media, studio_channel_media, studio_style_override
        if studio_draft_loaded:
            return
        try:
            draft = agent.load_studio_draft()
        except (CloudError, OSError, ValueError):
            message("Yerel taslak açılamadı. Üretim klasörüne erişimi kontrol edip Yerel stüdyo’yu yeniden aç.", error_color)
            return
        studio_draft_loaded = True
        if not draft:
            return
        render_studio()
        index = next((i for i, channel in enumerate(studio_channels) if channel["id"] == draft.get("channel")), None)
        if index is not None:
            studio_channel.current(index)
            studio_channel_media = (draft["channel"], tuple(map(device_path, draft["channel_media"])))
        studio_media = tuple(map(device_path, draft["media"]))
        studio_style_override = draft["style"]
        studio_duration.current(duration_index(draft["seconds"]))
        set_studio_genre(draft.get("genre", "fiction"))
        set_studio_script(draft["script"])
        studio_topic.insert("1.0", draft["topic"])
        studio_topic.edit_modified(False)
        studio_draft_id = draft["id"]
        render_studio_channel(False)
        message("Kaldığın taslak açıldı.", success)

    def remember_studio_draft(_=None):
        nonlocal studio_save_timer, studio_draft_dirty
        if not studio_draft_loaded or saving_studio_job:
            return
        studio_draft_dirty = True
        if studio_save_timer is not None:
            cancel_timer(studio_save_timer)
        studio_save_timer = schedule(350, save_studio_draft)

    def update_studio_topic_counter():
        length = len(studio_topic.get("1.0", "end-1c"))
        studio_topic_count.configure(text=f"{length} / 1600",
                                     fg=error_color if length > 1600 else muted)

    def set_studio_genre(selected=None):
        nonlocal studio_genre_auto
        studio_genre_auto = selected is None
        topic = studio_topic.get("1.0", "end-1c").strip()
        studio_genre.set(LOCAL_GENRES[selected or suggested_genre(topic)])
        studio_genre_title.configure(text="Video türü · Öneri" if studio_genre_auto and topic else "Video türü")

    def choose_studio_genre(_):
        set_studio_genre(tuple(LOCAL_GENRES)[studio_genre.current()])
        remember_studio_draft()

    def studio_topic_changed(_):
        if studio_topic.edit_modified():
            studio_topic.edit_modified(False)
            update_studio_topic_counter()
            if studio_genre_auto:
                set_studio_genre()
            remember_studio_draft()

    def select_studio_channel(_):
        render_studio_channel(True)
        remember_studio_draft()

    def clear_studio_selection():
        clear_studio_media()
        remember_studio_draft()

    def set_studio_script(script):
        nonlocal studio_script
        studio_script = script
        studio_script_button.configure(text="Senaryoyu düzenle" if script else "Hazır senaryom var")

    def reel_preview():
        topic = studio_topic.get("1.0", "end-1c").strip()
        if busy or not agent:
            return
        if not 3 <= len(topic) <= 2500:
            message("Önce konu alanına 3–2500 karakterlik bir konu yaz.", error_color)
            studio_topic.focus_set()
            return
        worker = agent
        seconds = int(studio_duration.get().split()[0])
        genre = suggested_genre(topic) if studio_genre_auto else tuple(LOCAL_GENRES)[studio_genre.current()]
        selected = studio_channel.current()
        dialog = tk.Toplevel(window, bg=surface, padx=16, pady=14)
        dialog.title("Reels senaryosu")
        dialog.transient(window)
        apply_windows_chrome(dialog, dark_titlebar=not light)
        label(dialog, "Kanca ve senaryo", weight="bold").pack(fill="x")
        label(dialog, f"{topic[:92]} · {seconds} sn", wraplength=490).pack(fill="x", pady=(3, 8))
        row = tk.Frame(dialog, bg=surface)
        row.pack(fill="x")
        label(row, "Hedef dil").pack(side="left")
        locale = ttk.Combobox(row, width=14, values=("tr", "en", "es-MX", "pt-BR", "fr", "de", "ar", "hi", "ja", "zh-Hant"))
        locale.set(studio_channels[selected]["language"] if selected >= 0 else "tr")
        locale.pack(side="left", padx=8)
        label(dialog, "Listede olmayan bir dil kodunu da yazabilirsin. Codex’e konu, dil, tür ve süre gönderilir. "
              "Bu taslak kaynak doğrulaması, seslendirme veya video üretimi başlatmaz.",
              color=muted, wraplength=490).pack(fill="x", pady=(6, 0))
        status = label(dialog, "", wraplength=490)
        status.pack(fill="x", pady=(6, 2))
        body = tk.Text(dialog, wrap="word", width=58, height=14, padx=10, pady=8, bg=field,
                       fg=text, insertbackground=text, highlightbackground=border, state="disabled")
        body.pack(fill="both", expand=True)
        actions = tk.Frame(dialog, bg=surface)
        actions.pack(fill="x", pady=(10, 0))
        def notify_preview(line, color):
            if dialog.winfo_exists():
                status.configure(text=line, fg=color)
        def ready(draft):
            if not dialog.winfo_exists():
                return
            from cuetocut.engine import storytelling
            script = "\n".join(s["narration"] for s in draft["shots"])
            alternatives = "\n\n".join(" ".join(filter(None, (h["line"], h.get("next_line"))))
                                        for h in draft["hooks"][1:])
            body.configure(state="normal")
            body.delete("1.0", "end")
            heading = "Diğer girişler ve devamları" if "next_line" in draft["hooks"][0] else "Diğer kanca seçenekleri"
            arc = draft["arc"]
            body.insert("1.0", f"{storytelling.preview_text(draft)}\n\nDönüm noktası · {draft['narrative']['turn']}. sahne"
                               f"\n{draft['narrative']['link']}"
                               f"\n\nSon kare\n{arc['last_image']}\n\n{heading}\n{alternatives}")
            body.configure(state="disabled")
            def copy():
                window.clipboard_clear()
                window.clipboard_append(script)
                notify_preview("Seslendirilecek metin kopyalandı.", accent)
            copy_button.configure(command=copy, state="normal")
            notify_preview(f"{draft['language']} · İlk cümle seçilen kanca. Kopyalama yalnızca ana metni alır.", accent)
        def draft_script():
            from cuetocut.engine import reels
            try:
                language = reels.locale(locale.get().strip())
            except ValueError as error:
                notify_preview(str(error), error_color)
                return
            def work():
                try:
                    return director.reel_script(worker.root, topic, seconds, genre, language, model=worker.codex_model)
                except ValueError as error:
                    raise CloudError(str(error)) from error
            def finish(error):
                if dialog.winfo_exists():
                    locale.configure(state="normal")
                    generate_button.configure(state="normal")
            generate_button.configure(state="disabled")
            copy_button.configure(state="disabled")
            locale.configure(state="disabled")
            body.configure(state="normal")
            body.delete("1.0", "end")
            body.configure(state="disabled")
            start(work, ready, "Üç giriş hazırlanıyor ve seçilen metin denetleniyor…",
                  notify=notify_preview, finished=finish)
        generate_button = button(row, "Codex ile yaz", draft_script, primary=True)
        generate_button.pack(side="right")
        button(actions, "Kapat", dialog.destroy).pack(side="left")
        copy_button = button(actions, "Senaryoyu kopyala", lambda: None)
        copy_button.pack(side="right")
        copy_button.configure(state="disabled")
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()
        locale.focus_set()

    def edit_studio_script():
        editor = tk.Toplevel(window, bg=surface, padx=18, pady=15)
        editor.title("Hazır senaryo")
        editor.transient(window)
        apply_windows_chrome(editor, dark_titlebar=not light)
        label(editor, "Seslendirilecek metin", weight="bold").pack(fill="x")
        label(editor, "Çekimler metnine göre planlanır.", color=muted).pack(fill="x", pady=(2, 7))
        content = tk.Text(editor, height=7, width=46, wrap="word", bg=field, fg=text, padx=8, pady=6,
                          highlightthickness=1, highlightbackground=border, highlightcolor=accent, insertbackground=text)
        content.pack(fill="both", expand=True)
        content.insert("1.0", studio_script)
        duration_row = tk.Frame(editor, bg=surface)
        duration_row.pack(fill="x", pady=(9, 4))
        label(duration_row, "Süre").pack(side="left", padx=(0, 8))
        duration = ttk.Combobox(duration_row, values=studio_duration["values"], state="readonly", width=10)
        duration.set(studio_duration.get())
        duration.pack(side="left")
        feedback = label(editor, color=error_color, wraplength=405)
        feedback.pack(fill="x")
        actions = tk.Frame(editor, bg=surface)
        actions.pack(fill="x", pady=(6, 0))

        def close():
            editor.destroy()
            studio_script_button.focus_set()

        def use_script():
            script = content.get("1.0", "end-1c").strip()
            if not script:
                feedback.configure(text="Kullanmak istediğin senaryoyu yapıştır.")
                content.focus_set()
                return
            seconds = int(duration.get().split()[0])
            if problem := local_script_error(script, seconds):
                feedback.configure(text=problem)
                return
            set_studio_script(script)
            studio_duration.set(duration.get())
            remember_studio_draft()
            close()

        def remove_script():
            set_studio_script("")
            remember_studio_draft()
            close()

        button(actions, "Vazgeç", close).pack(side="left")
        if studio_script:
            button(actions, "Senaryoyu kaldır", remove_script).pack(side="left", padx=6)
        button(actions, "Senaryoyu kullan", use_script, primary=True).pack(side="right")
        editor.protocol("WM_DELETE_WINDOW", close)
        editor.bind("<Escape>", lambda _: close())
        editor.grab_set()
        content.focus_set()

    def studio_input_paths():
        index = studio_channel.current()
        channel, saved_files = studio_channel_media
        if index < 0 or studio_channels[index]["id"] != channel:
            return studio_media
        return tuple(dict.fromkeys((*studio_media, *saved_files)))

    def render_studio_media():
        files = studio_input_paths()
        caption = (studio_media_hint if not files else
                   files[0].name[:100] if len(files) == 1 else f"{len(files)} dosya seçildi")
        studio_filename.configure(text=caption)
        if files:
            studio_clear.pack(side="left")
        else:
            studio_clear.pack_forget()

    def select_studio_media():
        nonlocal studio_media
        selected = filedialog.askopenfilenames(parent=window, title="Videoda kullanılacak dosyaları seç",
                                               filetypes=MEDIA_FILE_TYPES)
        if not selected:
            return
        paths = tuple(device_path(path) for path in selected)
        try:
            check_media_selection(tuple(dict.fromkeys((*studio_input_paths(), *paths))))
        except CloudError as error:
            message(str(error), error_color)
            return
        studio_media = tuple(dict.fromkeys((*studio_media, *paths)))
        render_studio_media()
        message()
        remember_studio_draft()

    def show_channel_files(channel, name, apply_files, *, selected=(), replacing=False):
        try:
            files = agent.channel_files(channel)
        except CloudError as error:
            message(str(error), error_color)
            return
        picker = tk.Toplevel(window, bg=surface, padx=18, pady=15)
        picker.title("Kanal dosyaları")
        picker.transient(window)
        apply_windows_chrome(picker, dark_titlebar=not light)
        label(picker, name, weight="bold", wraplength=430).pack(fill="x")
        guidance = ("Seçtiklerin taslaktaki dosyaların yerini alır." if replacing else
                    "Bu kanalda tekrar kullanacağın dosyaları seç.")
        label(picker, guidance, color=muted, wraplength=430).pack(fill="x", pady=(3, 8))
        file_list = tk.Frame(picker, bg=surface)
        file_list.pack(fill="both", expand=True)
        entries = tk.Listbox(file_list, height=6, width=48, selectmode="multiple", exportselection=False,
                             bg=field, fg=text, selectbackground=accent, selectforeground=on_accent,
                             highlightthickness=1, highlightbackground=border, highlightcolor=accent)
        entries.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(file_list, orient="vertical", command=entries.yview)
        scroll.pack(side="right", fill="y")
        entries.configure(yscrollcommand=scroll.set)
        status = label(picker, color=muted, wraplength=430)
        status.pack(fill="x", pady=(6, 8))
        actions = tk.Frame(picker, bg=surface)
        actions.pack(fill="x")

        def selection():
            return tuple(files[index] for index in entries.curselection())

        def enable_actions(_event=None):
            chosen = bool(entries.curselection())
            enabled(remove, chosen)
            enabled(use, chosen)

        def file_available(path):
            try:
                return path.is_file()
            except OSError:
                return False

        def render(checked):
            entries.delete(0, "end")
            for index, path in enumerate(files):
                caption = f"{path.name} · {path.parent.name}" if path.parent.name else path.name
                entries.insert("end", caption if file_available(path) else f"{caption} · Dosya bulunamadı")
                if path in checked:
                    entries.selection_set(index)
            status.configure(
                text="Dosyalar bilgisayarında kalır." if files else "Kanalın listesi boş. Bilgisayarından dosya ekle.",
                fg=muted,
            )
            enable_actions()

        def change(*, additions=(), removals=()):
            nonlocal files
            checked = selection()
            try:
                files = agent.update_channel_files(channel, add=additions, remove=removals)
            except CloudError as error:
                status.configure(text=str(error), fg=error_color)
                return
            render(checked)
            entries.focus_set()

        def add_files():
            paths = filedialog.askopenfilenames(parent=picker, title="Kanal dosyalarını seç", filetypes=MEDIA_FILE_TYPES)
            if paths:
                change(additions=paths)

        def use_files():
            chosen = selection()
            if not chosen:
                return
            try:
                if any(not file_available(path) for path in chosen):
                    raise CloudError("Bir dosya bulunamadı. Dosyayı listeden çıkar ve yeni konumundan ekle.")
                check_media_selection(chosen)
                apply_files(chosen)
            except CloudError as error:
                status.configure(text=str(error), fg=error_color)
                return
            picker.destroy()

        add = button(actions, "Listeye ekle", add_files)
        add.pack(side="left")
        remove = button(actions, "Listeden çıkar", lambda: change(removals=selection()))
        remove.pack(side="left", padx=6)
        use = button(actions, "Seçilenleri kullan", use_files, primary=True)
        use.pack(side="right")
        entries.bind("<<ListboxSelect>>", enable_actions)
        picker.bind("<Escape>", lambda _: picker.destroy())
        render(selected)
        picker.grab_set()
        (entries if files else add).focus_set()

    def select_studio_channel_files():
        index = studio_channel.current()
        if index < 0:
            return
        channel = studio_channels[index]

        def apply_files(paths):
            nonlocal studio_channel_media
            if studio_channel.current() != index or studio_channels[index]["id"] != channel["id"]:
                raise CloudError("Kanal değişti. Seçmek için kanal dosyalarını yeniden aç.")
            check_media_selection(tuple(dict.fromkeys((*studio_media, *paths))))
            studio_channel_media = (channel["id"], paths)
            render_studio_media()
            message()
            remember_studio_draft()

        selected = studio_channel_media[1] if studio_channel_media[0] == channel["id"] else ()
        show_channel_files(channel["id"], channel["name"], apply_files, selected=selected)

    def selected_draft():
        index = draft_picker.current()
        return cloud_drafts[index] if 0 <= index < len(cloud_drafts) else None

    def render_draft_files():
        draft = selected_draft()
        items = draft["media_items"] if draft else []
        planned = bool(draft and draft.get("production_at"))
        repair_only = bool(draft and draft.get("repair_only"))
        names = "\n".join(item["name"] for item in items)
        if not cloud_drafts:
            names = "Cloud’da bir taslak kaydet ve listeyi yenile."
        elif not names:
            names = "Bu taslağa henüz dosya eklenmedi."
        if repair_only:
            names += "\n\nOnaylanan dosyanın aynı kopyasını seç. Ardından Cloud’da Yeniden dene’yi kullan."
        elif planned:
            names += "\n\n" + DRAFT_MEDIA_PLANNED
        draft_files_text.configure(text=names)
        enabled(draft_add, not busy and draft is not None and not planned and not repair_only)
        if draft and draft.get("channel_id") and not repair_only:
            if not draft_channel_files.winfo_manager():
                draft_channel_files.pack(side="right")
            enabled(draft_channel_files, not busy and not planned)
        else:
            draft_channel_files.pack_forget()
        enabled(draft_clear, not busy and bool(items) and not planned and not repair_only)
        if repair_only:
            if not draft_repair.winfo_manager():
                draft_repair.pack(side="right")
            enabled(draft_repair, not busy)
        else:
            draft_repair.pack_forget()
        enabled(draft_check_audio, not busy)
        enabled(draft_refresh, not busy)
        enabled(draft_back, not busy)
        draft_picker.configure(state="disabled" if busy else "readonly")
        draft_add.configure(text="Dosyaları değiştir" if items else "Dosya ekle")

    def refresh_draft_files():
        previous = selected_draft()

        def complete(rows):
            nonlocal cloud_drafts
            cloud_drafts = rows
            draft_picker.configure(values=[row["title"] + (" · Üretim durdu" if row.get("repair_only") else f" · {row['channel'] or ''}")
                                           for row in rows])
            if rows:
                draft_picker.current(next((i for i, row in enumerate(rows) if previous and row["id"] == previous["id"]), 0))
            else:
                draft_picker.set("")
            message()

        start(agent.media_drafts, complete, "Cloud taslakları okunuyor…")

    def show_draft_files():
        if agent:
            show("draft-files")
            refresh_draft_files()

    def choose_draft_files(clear=False):
        draft = selected_draft()
        if not draft or draft.get("production_at") or draft.get("repair_only"):
            return
        paths = () if clear else filedialog.askopenfilenames(parent=window, title="Taslağa eklenecek dosyaları seç",
                                                              filetypes=MEDIA_FILE_TYPES)
        if not clear and not paths:
            return
        save_draft_files(draft, paths)

    def select_draft_channel_files():
        draft = selected_draft()
        if draft and draft.get("channel_id") and not draft.get("production_at") and not draft.get("repair_only"):
            show_channel_files(draft["channel_id"], draft["channel"],
                               lambda paths: save_draft_files(draft, paths, expected_channel=draft["channel_id"]),
                               replacing=bool(draft["media_items"]))

    def save_draft_files(draft, paths, *, expected_channel=None):
        def complete(saved):
            index = next(i for i, row in enumerate(cloud_drafts) if row["id"] == saved["id"])
            cloud_drafts[index] = saved
            message("Taslağın dosyaları güncellendi. Cloud panelinden devam edebilirsin.", success)

        save_media(lambda: agent.set_draft_media(draft, paths, expected_channel=expected_channel),
                   complete, "Dosyalar bu bilgisayarda hazırlanıyor…",
                   close_notice="Taslak dosyaları kaydedilince CueToCut kapanacak.")

    def prepare_recording():
        start(agent.prepare_draft_audio, lambda _: message("Anlatım kayıtları için hazırlık tamamlandı.", success),
              "Anlatım kaydı hazırlığı denetleniyor…")

    def repair_draft_file():
        draft = selected_draft()
        if not draft or not draft.get("repair_only"):
            return
        source = filedialog.askopenfilename(parent=window, title="Onaylanan dosyanın sağlam kopyasını seç", filetypes=MEDIA_FILE_TYPES)
        if source:
            save_media(lambda: agent.repair_draft_file(draft, source),
                       lambda name: message(f"{name} onarıldı. Cloud’da yeniden deneyebilirsin." if name
                                            else "Bu dosya zaten sağlam.", success),
                       "Dosyanın içeriği doğrulanıyor…", close_notice="Dosya onarımı tamamlanınca CueToCut kapanacak.")

    # Reuse the packaged gallery for the dock and the modal. The dock changes
    # only the preview on the clips page and only the local draft in the studio.
    previews = ART
    style_images = {}
    for key in LOCAL_STYLES:
        if key != "auto":
            try:
                style_images[key] = tk.PhotoImage(master=window, file=previews / (key + ".png"))
            except tk.TclError:
                pass

    style_order = ("cinema", "gouache", "clay", "noir", "documentary", "technical", "ink", "retro", "pastel", "collage",
                   *art_direction.LOOKS)
    style_titles = ("Sinema", "Guaj", "Kil", "Noir", "Belgesel", "Teknik", "Çizim", "Retro", "Pastel", "Kolaj",
                    *(v.short for v in art_direction.LOOKS.values()))
    style_tile_images = {key: (image.zoom(2).subsample(3), image.subsample(3)) for key, image in style_images.items()}
    style_tiles = []
    look_key = "cinema"
    style_title = label(inspector, "Görsel tarzlar", bg=background, size=18, weight="bold")
    cover = Stage(inspector, motion)
    cover_caption = label(inspector, bg=background, color=accent, weight="bold", wraplength=292)
    choices = tk.Frame(inspector, bg=background)

    def display_style(key):
        nonlocal look_key
        look_key = key
        example = "cinema" if key == "auto" else key
        cover_caption.configure(text="Stüdyo seçsin · Örnek görünüm" if key == "auto" else LOCAL_STYLES[key])
        for tile, value in zip(style_tiles, style_order):
            tile.state(["selected" if value == key else "!selected"])
        if inspector.winfo_manager():
            cover.select(current_view, "aurora" if current_view == "setup" else example, LOCAL_STYLES[key])

    def choose_inline(key):
        nonlocal studio_style_override
        if busy:
            return
        if current_view != "studio":
            display_style(key)
        elif studio_channel.current() >= 0 and studio_draft_loaded:
            studio_style_override = key
            render_studio_channel(False)
            remember_studio_draft()

    def open_look():
        if current_view == "studio":
            choose_studio_style()
        elif current_view == "library" and not busy:
            choice = look_key
            show("studio")
            if not studio_channels:
                return
            if studio_topic.get("1.0", "end-1c").strip() or studio_script or studio_media or studio_style_override:
                message("Mevcut taslağın açıldı. Tarzı değiştirmek için sağdan bir görsel seç.", muted)
            else:
                choose_inline(choice)

    style.configure("Look.TButton", padding=(2, 4), background=background, foreground=muted,
                    font=("Segoe UI", 9), bordercolor=background, darkcolor=background, lightcolor=background,
                    focuscolor=accent)
    style.map("Look.TButton", bordercolor=[("focus", text), ("selected", accent), ("active", muted)],
              background=[("selected", selection), ("active", subtle)], foreground=[("selected", accent)])
    for index, (key, caption) in enumerate(zip(style_order, style_titles)):
        tile = ttk.Button(choices, text=caption, command=lambda key=key: choose_inline(key), width=6, cursor="hand2",
                          style="Look.TButton", compound="top")
        style_tiles.append(tile)
    style_action = button(inspector, "Bu tarzla devam et", open_look, icon="studio")
    for i, tile in enumerate(style_tiles):
        def step_style(event, index=i):
            target = style_tiles[(index + (1 if event.keysym == "Right" else -1)) % len(style_tiles)]
            target.focus_set()
            target.invoke()
            return "break"
        tile.bind("<Right>", step_style)
        tile.bind("<Left>", step_style)

    def render_studio_channel(reset_duration):
        nonlocal studio_channel_media, studio_style_override
        index = studio_channel.current()
        if index < 0 or studio_channel_media[0] != studio_channels[index]["id"]:
            studio_channel_media = (None, ())
        render_studio_media()
        if index < 0:
            if current_view == "studio":
                display_style("auto")
            studio_style_override = None
            studio_style.configure(text="Görsel tarz")
            return
        channel = studio_channels[index]
        if reset_duration:
            studio_style_override = None
            studio_duration.current(duration_index(channel.get("default_seconds")))
        selected_style = studio_style_override or channel_style(channel)
        full_scene = channel.get("default_style") == "full3d" and studio_style_override is None
        studio_style.configure(text="Görsel tarz · Tam 3D" if full_scene else f"Görsel tarz · {LOCAL_STYLES[selected_style]}")
        if full_scene and studio_genre_auto:
            studio_genre.set(LOCAL_GENRES["factual"])
        if current_view == "studio":
            display_style(selected_style)

    def choose_studio_style():
        index = studio_channel.current()
        if index < 0 or busy:
            return
        channel = studio_channels[index]
        current = studio_style_override or channel_style(channel)
        picker = tk.Toplevel(window, bg=surface)
        picker.title("Görsel tarz seç")
        picker.transient(window)
        picker.resizable(False, False)
        apply_windows_chrome(picker, dark_titlebar=not light)
        body = tk.Frame(picker, bg=surface, padx=18, pady=15)
        body.pack(fill="both", expand=True)
        heading = label(body, "Görsel tarzlar", size=14, weight="bold")
        heading.pack(fill="x", pady=(0, 6))
        filters = tk.Frame(body, bg=surface)
        filters.pack(fill="x", pady=(0, 6))
        group = "Tümü"
        filter_buttons = {}
        gallery = tk.Frame(body, bg=surface)
        gallery.pack(fill="x")

        def dismiss():
            picker.destroy()
            studio_style.focus_set()

        def choose(key):
            nonlocal studio_style_override
            selected = studio_channel.current()
            if selected >= 0 and studio_channels[selected]["id"] == channel["id"]:
                studio_style_override = key
                render_studio_channel(False)
                remember_studio_draft()
            dismiss()

        screen = window.winfo_screenwidth()
        columns = 6 if screen >= 1140 else 5 if screen >= 960 else 4 if screen >= 720 else 3
        compact_previews = window.winfo_screenheight() < 154*((len(LOCAL_STYLES)-2)//columns+1)+258
        selected_card = None
        samples = {}
        cards = {}
        active = current if current != "auto" else "cinema"
        expanded = False
        styles = [(key, caption) for key, caption in LOCAL_STYLES.items() if key != "auto"]
        for position, (key, caption) in enumerate(styles):
            tile = button(gallery, caption, lambda key=key: choose(key), primary=key == current)
            cards[key] = tile
            tile.bind("<Enter>", lambda event, key=key: describe(key))
            tile.bind("<FocusIn>", lambda event, key=key: describe(key))
            tile.configure(style="Preview." + tile.cget("style"))
            try:
                tile.preview = style_images[key].subsample(2) if compact_previews else style_images[key]
            except KeyError:
                pass
            else:
                tile.configure(image=tile.preview, compound="top")
                if compact_previews:
                    tile.configure(width=17)
            row, column = divmod(position, columns)
            gallery.grid_columnconfigure(column, weight=1, uniform="preview")
            tile.grid(row=row, column=column, sticky="nsew", padx=3, pady=3)
            if key == current:
                selected_card = tile

        sample_info = tk.Frame(body, bg=surface)
        sample_info.pack(fill="x", pady=(6,0))
        summary = label(sample_info, color=accent, wraplength=410)
        summary.pack(side="left",fill="x",expand=True)

        def watch_sample():
            sample = samples.get(active)
            if sample and not busy:
                dismiss()
                start(lambda:verified_style_clip(sample),open_studio_clip,"Örnek dosyası doğrulanıyor…")

        watch = button(sample_info,"Klibi aç",watch_sample)

        def describe(key):
            nonlocal active
            active = key
            sample = samples.get(key)
            timing = "Temsili kapak · Bu seçim için henüz ölçüm yok"
            if sample:
                seconds = sample["estimate"] or sample["elapsed"]
                stamp = sample["start_ms"] // 1000
                timing = ("Tahmini üretim" if sample["estimate"] else "Son üretim") + f" · {seconds//60} dk {seconds%60} sn"
                watch.configure(text=f"Klibi aç · {stamp//60:02}:{stamp%60:02}")
                watch.pack(side="right")
            else:
                watch.pack_forget()
            summary.configure(text=LOCAL_STYLES[key] + " · " + STYLE_USES[key] + "\n" + timing)

        def layout_samples():
            limited = samples and not expanded
            visible = [key for key in cards if ((key in samples or key == current) if limited
                       else (group == "Tümü" or key in STYLE_GROUPS[group]))]
            if limited:
                filters.pack_forget()
            elif not filters.winfo_manager():
                filters.pack(fill="x", pady=(0,6), before=gallery)
            for card in cards.values():
                card.grid_remove()
            for i, key in enumerate(visible):
                row, column = divmod(i,columns)
                cards[key].grid(row=row,column=column)
            heading.configure(text="Bu bilgisayardan örnekler" if limited else f"Görsel tarzlar · {len(visible)}")
            more.configure(text="Örnekli tarzlar" if expanded else "Tüm tarzlar")
            if samples and len(samples)<len(cards):
                more.pack(side="right",padx=(6,0))
            describe(active if active in visible and (not limited or active in samples)
                     else next(iter(samples)) if limited else visible[0])

        def filter_group(name):
            nonlocal group
            group = name
            for caption, control in filter_buttons.items():
                control.configure(style=("Primary" if caption == name else "Secondary") + ".Action.TButton")
            layout_samples()

        def toggle_samples():
            nonlocal expanded
            expanded = not expanded
            layout_samples()

        more = button(sample_info,"Tüm tarzlar",toggle_samples)
        for idx, name in enumerate(("Tümü", *STYLE_GROUPS)):
            control = button(filters, name, lambda name=name: filter_group(name), primary=name == group)
            filter_buttons[name] = control
            control.grid(row=idx // (6 if screen >= 720 else 3), column=idx % (6 if screen >= 720 else 3),
                         sticky="ew", padx=3, pady=1)
            filters.columnconfigure(idx % (6 if screen >= 720 else 3), weight=1)
        layout_samples()
        results = Queue()
        genre = list(LOCAL_GENRES)[studio_genre.current()]
        seconds = int(studio_duration.get().split()[0])
        def load_samples():
            try:
                results.put(style_history(agent.workspace,channel["id"],genre,seconds))
            except (OSError, CloudError, ValueError):
                results.put({})

        def ready_samples():
            if closing or not picker.winfo_exists():
                return
            try:
                samples.update(results.get_nowait())
            except Empty:
                schedule(100, ready_samples)
            else:
                if samples:
                    layout_samples()

        threading.Thread(target=load_samples,daemon=True).start()
        schedule(100, ready_samples)
        actions = tk.Frame(body, bg=surface)
        actions.pack(fill="x", pady=(11, 0))
        automatic = button(actions, LOCAL_STYLES["auto"], lambda: choose("auto"), primary=current == "auto")
        automatic.pack(side="left", padx=(3, 0))
        if studio_style_override is not None:
            button(actions, "Kanalın tarzını kullan", lambda: choose(None)).pack(side="left", padx=6)
        button(actions, "Vazgeç", dismiss).pack(side="right", padx=(0, 3))
        picker.bind("<Escape>", lambda _: dismiss())
        picker.protocol("WM_DELETE_WINDOW", dismiss)
        picker.grab_set()
        (selected_card or automatic).focus_set()

    def render_studio(*, periodic=False):
        nonlocal studio_channels, studio_jobs, studio_refreshed
        now = time.monotonic()
        if periodic and now - studio_refreshed < 3:
            return
        studio_refreshed = now
        if agent.channels != studio_channels:
            previous = studio_channel.current()
            channel_id = studio_channels[previous]["id"] if previous >= 0 else None
            studio_channels = agent.channels
            names = []
            for item in studio_channels:
                name = item["name"]
                names.append(name if name not in names else f"{name} · {len(names) + 1}")
            studio_channel.configure(values=names)
            if names:
                index = next((i for i, item in enumerate(studio_channels) if item["id"] == channel_id), 0)
                studio_channel.current(index)
                render_studio_channel(studio_channels[index]["id"] != channel_id)
            else:
                studio_channel.set("")
                render_studio_channel(False)
        rows = agent.studio_rows()
        if rows != studio_jobs:
            selected = studio_list.selection()
            studio_list.delete(*studio_list.get_children())
            for identifier, title, state_name in rows:
                studio_list.insert("", "end", iid=identifier, text=title, values=(state_name,))
            if selected and studio_list.exists(selected[0]):
                studio_list.selection_set(selected[0])
                studio_list.focus(selected[0])
                studio_list.see(selected[0])
            studio_jobs = rows
        if rows:
            studio_list_panel.pack(fill="x", pady=(2, 0))
        else:
            studio_list_panel.pack_forget()
        if len(rows) > int(studio_list["height"]):
            studio_scroll.pack(side="right", fill="y")
        else:
            studio_scroll.pack_forget()
        selected = studio_list.selection()
        playable = selected and any(identifier == selected[0] and state_name.startswith("Hazır")
                                    for identifier, _, state_name in rows)
        locatable = selected and server.can_locate_clip(selected[0])
        removable = selected and agent.can_remove_local_job(selected[0])
        held = removable and agent.is_held_local_job({"id": selected[0], "project": selected[0]})
        first_waiting = next((identifier for identifier, _, stage in rows if stage == "Sırada"), None)
        queued = {identifier for identifier, _, stage in rows if stage == "Sırada"}
        needs_setup = (bool(queued) and not (agent.readiness or {}).get("ready")
                       and any(job["id"] in queued and agent.language_wait(job) for job in agent.local_jobs()))
        if playable:
            studio_watch.pack(side="left", before=studio_locate if studio_locate.winfo_manager() else None)
        else:
            studio_watch.pack_forget()
        if locatable:
            studio_locate.pack(side="left", padx=(6 if playable else 0, 0))
        else:
            studio_locate.pack_forget()
        if removable:
            studio_remove.pack(side="left")
            studio_hold.configure(text="Devam et" if held else "Beklet")
            studio_hold.pack(side="left", padx=(0, 6), before=studio_remove)
        else:
            studio_remove.pack_forget()
            studio_hold.pack_forget()
        if removable and not held and first_waiting != selected[0]:
            studio_prioritize.pack(side="left", padx=(0, 6), before=studio_hold)
        else:
            studio_prioritize.pack_forget()
        if needs_setup:
            studio_setup.pack(side="right")
        else:
            studio_setup.pack_forget()
        if playable or locatable or removable or needs_setup:
            studio_job_actions.pack(fill="x", pady=(4, 0), after=studio_list_panel)
        else:
            studio_job_actions.pack_forget()
        enabled(studio_remove, not busy)
        enabled(studio_watch, not busy)
        enabled(studio_locate, not busy)
        enabled(studio_hold, not busy)
        enabled(studio_prioritize, not busy)
        selected_stage = next((stage for identifier, _, stage in rows if selected and identifier == selected[0]), "")
        explanation = agent.local_sync_problem(selected[0]) if selected_stage and selected_stage != "Hazır" else ""
        if not explanation and selected_stage == "Hazır · Eşitleme bekliyor":
            explanation = ("Klip bu bilgisayarda. CueToCut Cloud’a kaydetmeyi yeniden deneyecek." if agent.local.online.is_set()
                           else "Klip bu bilgisayarda. Cloud bağlantısı dönünce otomatik eşitlenecek.")
        if not explanation and not selected and any(stage != "Hazır" for _, _, stage in rows):
            explanation = agent.local_problem
        if not explanation and not studio_channels and not playable and not locatable:
            explanation = "Cloud’a bağlanıp bir kanal oluştur. Kanalın bu bilgisayarda saklanınca çevrimdışı kullanabilirsin."
        studio_feedback.configure(text=explanation)
        if explanation:
            studio_feedback.pack(fill="x")
        else:
            studio_feedback.pack_forget()
        studio_topic.configure(state="disabled" if saving_studio_job else "normal")
        studio_channel.configure(state="disabled" if saving_studio_job else "readonly")
        studio_duration.configure(state="disabled" if saving_studio_job else "readonly")
        studio_genre.configure(state="disabled" if saving_studio_job else "readonly")
        enabled(studio_submit, bool(studio_channels) and studio_draft_loaded and not busy)
        enabled(studio_codex, bool(studio_channels) and studio_draft_loaded and not busy)
        enabled(studio_method, not busy)
        enabled(studio_style, bool(studio_channels) and not busy)
        enabled(style_action, bool(studio_channels) and not busy)
        for tile in style_tiles:
            enabled(tile, bool(studio_channels) and not busy)
        enabled(studio_asset, not busy)
        enabled(studio_files, bool(studio_channels) and not busy)
        enabled(studio_script_button, not busy)
        enabled(studio_reel_button, not busy)
        enabled(studio_clear, not busy)
        enabled(studio_back, not busy)

    studio_mode, studio_provider = "local", None

    def personal_voice_settings(parent, refresh):
        worker = agent
        box = tk.Toplevel(parent, bg=surface, padx=20, pady=16)
        box.title("Kendi sesim · Seslendirme yönetmeni")
        box.transient(parent)
        apply_windows_chrome(box, dark_titlebar=not light)
        label(box, "Kendi sesim", weight="bold", size=15).pack(fill="x")
        label(box, "Yerel ve Hybrid videolarında aynı ses örneği kullanılır. Yapay zekâ her sahnenin "
              "duygusunu seçer. Cloud işleri ve hazır ses dosyası olan projeler bu ayarı kullanmaz.",
              color=muted, wraplength=450).pack(fill="x", pady=(4,12))
        pack_row = tk.Frame(box, bg=subtle, padx=10, pady=8)
        pack_row.pack(fill="x")
        pack_state = label(pack_row, bg=subtle)
        pack_state.pack(side="left")
        service_row = tk.Frame(box, bg=surface)
        service_row.pack(fill="x", pady=(6,0))
        label(service_row, "Yerel ses motoru", color=muted).pack(side="left")
        engine_hint = label(box, "", color=muted, wraplength=445)
        engine_hint.pack(fill="x", pady=(5,0))
        label(box, "Ses örneği", weight="bold").pack(fill="x", pady=(14,2))
        label(box, "5–30 saniyelik temiz bir kayıt seç. Tek başına, müziksiz ve doğal konuş. "
              "Kayıt Windows hesabında şifreli saklanır. Üretilen ses videoda duyulur.",
              color=muted, wraplength=450).pack(fill="x")
        consent = tk.BooleanVar(box, value=False)
        tk.Checkbutton(box, text="Bu ses bana ait ve klonlanmasına izin veriyorum.", variable=consent,
                       bg=surface, fg=text, activebackground=surface, activeforeground=text,
                       selectcolor=field, anchor="w").pack(fill="x", pady=6)
        row = tk.Frame(box, bg=surface)
        row.pack(fill="x")
        status = label(box, "", color=muted, wraplength=445)
        status.pack(fill="x", pady=(10,6))
        footer = tk.Frame(box, bg=surface)
        footer.pack(fill="x")
        cancel = threading.Event()
        running = False
        progress = None

        def show(message, color=muted):
            status.configure(text=message, fg=color)

        def redraw():
            ready = worker.vox_ready()
            saved = worker.voice_profile.is_file()
            full = worker.full_voice_root()
            state = (vox_assets.engine_name(full) + (" · Hazır" if ready else " · Eksik")) if full else (
                "Ses paketi hazır" if ready else "İsteğe bağlı paket · 3,63 GB")
            pack_state.configure(text=state)
            install.configure(text="Doğrula" if ready or full else "Paketi indir")
            allow = not running and not os.environ.get(vox_assets.FULL)
            enabled(service_button, allow)
            enabled(detach, bool(full) and allow)
            engine_hint.configure(text=(
                "Yönetmen her bölüm için üç okuma dener. Metni, ses benzerliğini, vurguyu ve durakları karşılaştırır."
                if vox_assets.is_chatterbox(full) else
                "Yerel CUDA için chatterbox-v3 veya vox-full klasörünü seç."))
            load.configure(text="Örneği değiştir" if saved else "Ses dosyası seç")
            toggle.configure(text="Kullanmayı bırak" if worker.personal_voice else "Sesimi kullan")
            for control, available in ((install,True), (load,True), (remove,saved), (preview,ready and saved),
                                       (toggle, worker.personal_voice or (ready and saved)), (close,True)):
                enabled(control, available and not running)
            if not running:
                refresh()

        def close_box():
            if running:
                cancel.set()
                show("İşlem bittiğinde pencereyi kapatabilirsin.")
                return
            box.destroy()
            parent.grab_set()

        def perform(action, message, result):
            nonlocal running, progress
            cancel.clear()
            running = True
            progress = None
            redraw()

            def finish(error):
                nonlocal running
                running = False
                redraw()

            def work():
                try:
                    action()
                except (DownloadError, ModelSetupError, ValueError) as exc:
                    raise CloudError(str(exc)) from None
                except RuntimeError:
                    raise CloudError("Ses önizlemesi oynatılamadı. Ses çıkışını denetle.") from None

            def report():
                if running and box.winfo_exists():
                    if progress:
                        done, total, verifying = progress
                        show("Dosyalar doğrulanıyor…" if verifying else f"Ses paketi indiriliyor · %{100*done//max(total,1)}")
                    box.after(300, report)

            start(work, lambda _: show(result, success), message, notify=show, finished=finish)
            report()

        def prepare():
            def track(done, total, checking):
                nonlocal progress
                progress = done, total, checking
            perform(lambda: worker.prepare_vox(track, lambda: cancel.is_set() or worker.stop.is_set()),
                    "Ses paketi hazırlanıyor…", "Paket hazır. Ses örneğini seçip deneme yapabilirsin.")

        def choose_sample():
            if not consent.get():
                show("Önce sesin sana ait olduğunu onayla.", error_color)
                return
            path = filedialog.askopenfilename(parent=box, title="Ses örneğini seç",
                    filetypes=[("Ses dosyası", "*.wav *.mp3 *.m4a *.ogg *.flac *.webm")])
            if not path:
                return
            if worker.voice_profile.exists() and not messagebox.askyesno("Örneği değiştir",
                    "Önceki örneğin üzerine yazılacak. Sıradaki eski işler aynı kayıt geri yüklenene kadar "
                    "üretilemez. Devam edilsin mi?", parent=box, default="no"):
                return
            consent.set(False)
            perform(lambda: worker.import_voice(path, consent=True), "Kayıt kontrol ediliyor…",
                    "Ses örneği kaydedildi. İki farklı tonu dinlemek için Sesimi dene’yi seç.")

        def listen():
            def play():
                import winsound
                winsound.PlaySound(worker.preview_voice(), winsound.SND_MEMORY)
            perform(play, "Meraklı ve sıcak iki cümle hazırlanıyor. Deneme birkaç dakika sürebilir.",
                    "Deneme tamamlandı. Videolarda kullanmak için Sesimi kullan’ı seç.")

        def forget():
            if messagebox.askyesno("Örneği kaldır", "Şifreli ses örneği silinsin mi? Sıradaki işler bu kayıt olmadan "
                    "üretilemez. Kaynak dosyan ve üretilmiş videolar korunur.", parent=box, default="no"):
                perform(worker.forget_voice, "Kaldırılıyor…", "Örnek kaldırıldı.")

        def enable():
            try:
                worker.set_personal_voice(not worker.personal_voice)
                close_box()
                refresh()
            except (OSError, CloudError, ValueError) as exc:
                show(str(exc) if not isinstance(exc,OSError) else "Ses tercihi kaydedilemedi.", error_color)

        def disconnect():
            perform(lambda: worker.set_full_voice(""), "Servis ayrılıyor…", "Standart ses paketi seçildi.")

        def service_folder():
            current = worker.full_voice_root()
            folder = filedialog.askdirectory(parent=box, title="chatterbox-v3 veya vox-full klasörünü seç",
                                             initialdir=str(Path(current).parent) if current else "", mustexist=True)
            if not folder:
                return
            name = vox_assets.engine_name(folder)
            paths = str(Path(folder))
            if vox_assets.is_chatterbox(folder):
                paths += f"\n{vox_assets.runtime(folder)}"
            if not messagebox.askyesno("Yerel ses servisi",
                    f"{name} ses örneğini okuyacak. Yalnızca güvendiğin klasörleri kullan. "
                    f"Python ve model kodu şu konumlardan çalışacak.\n\n{paths}\n\nBağlansın mı?",
                    parent=box, default="no"):
                return
            perform(lambda: worker.set_full_voice(folder), "Yerel modeller doğrulanıyor…", f"{name} bağlandı.")

        service_button = button(service_row, "Motor seç…", service_folder)
        service_button.pack(side="right")
        detach = button(service_row, "Ayır", disconnect)
        detach.pack(side="right", padx=6)
        install = button(pack_row, "Paketi indir", prepare)
        install.pack(side="right")
        load = button(row, "Ses dosyası seç", choose_sample)
        load.pack(side="left")
        preview = button(row, "Sesimi dene", listen)
        preview.pack(side="left", padx=6)
        remove = button(row, "Kaldır", forget)
        remove.pack(side="right")
        close = button(footer, "Kapat", close_box)
        close.pack(side="left")
        toggle = button(footer, "Sesimi kullan", enable, primary=True)
        toggle.pack(side="right")
        box.protocol("WM_DELETE_WINDOW", close_box)
        box.bind("<Escape>", lambda _: close_box())
        redraw()
        box.grab_set()
        box.focus_set()

    def show_studio_method(mode, provider):
        nonlocal studio_mode, studio_provider
        studio_mode, studio_provider = mode, provider
        if mode == "local":
            studio_method.configure(text="Yerel ▾")
            studio_submit.configure(text="Yerelde üret")
            studio_codex.pack(side="right")
        else:
            title = "Hybrid" if mode == "hybrid" else "Cloud AI"
            studio_method.configure(text=f"{title} · {remote.LABELS[provider]} ▾")
            studio_submit.configure(text=f"{title} ile üret")
            studio_codex.pack_forget()

    def select_production_method():
        if not agent:
            message("Üretim yöntemini seçmek için önce bu bilgisayarı bağla.", error_color)
            return
        owner = agent
        dialog = tk.Toplevel(window, bg=surface, padx=20, pady=16)
        dialog.title("Üretim yöntemi")
        dialog.transient(window)
        apply_windows_chrome(dialog, dark_titlebar=not light)
        label(dialog, "Stüdyo için varsayılan yöntem", weight="bold", size=14).pack(fill="x")
        method = tk.StringVar(dialog, value=studio_mode)
        choices = [
            ("local", "Yerel", "Modelleri Üretim hazırlığı ekranından kendin indirirsin. İlk planı Codex’e hazırlatabilirsin."),
            ("hybrid", "Hybrid", "Seçtiğin yapay zekâ planlar ve denetler. Ses ve kurgu bilgisayarında hazırlanır."),
            ("cloud", "Cloud AI", "Seçtiğin yapay zekâ planlar ve denetler. Gemini seslendirir, bilgisayarın kurgular."),
        ]
        for key, title, info in choices:
            tk.Radiobutton(dialog, text=title, value=key, variable=method, anchor="w", bg=surface,
                           fg=text, selectcolor=field, activebackground=surface, activeforeground=text,
                           font=("Segoe UI", 11, "bold"), command=lambda: update()).pack(fill="x",pady=(10,0))
            label(dialog, info, color=muted, wraplength=430).pack(fill="x",padx=(24,0))
        settings = tk.Frame(dialog, bg=subtle, padx=12, pady=10)
        provider_row = tk.Frame(settings, bg=subtle)
        provider_row.pack(fill="x",pady=(0,6))
        label(provider_row, "Yapay zekâ", weight="bold", bg=subtle).pack(side="left")
        editor = ttk.Combobox(provider_row, state="readonly", values=tuple(remote.LABELS.values()), width=23)
        editor.set(remote.LABELS[studio_provider or "codex"])
        editor.pack(side="right")
        connections = tk.Frame(settings,bg=subtle)
        connections.pack(fill="x")
        voice_row = tk.Frame(settings, bg=subtle)
        label(voice_row, "Türkçe anlatıcı", weight="bold", bg=subtle).pack(side="left")
        voice_box = ttk.Combobox(voice_row, state="readonly", values=tuple(HYBRID_VOICES.values()), width=23)
        try:
            voice_box.set(HYBRID_VOICES[agent.hybrid_voice])
        except (CloudError, OSError, UnicodeError):
            voice_box.current(0)
        voice_box.pack(side="right")
        hint = label(settings,bg=subtle,color=muted,wraplength=410)
        hint.pack(fill="x",pady=(4,0))
        cloud_jobs = tk.BooleanVar(dialog, value=agent.cloud_codex)
        model_row = tk.Frame(dialog, bg=surface)
        model_row.pack(fill="x", pady=(10,0))
        label(model_row, "Codex modeli", weight="bold").pack(side="left")
        models = director.CODEX_MODELS
        model_box = ttk.Combobox(model_row, state="readonly", values=tuple(models.values()), width=23)
        try:
            model_box.set(models[agent.codex_model])
        except CloudError:
            model_box.set(models[""])
        model_box.pack(side="right")
        label(dialog, "Bu bilgisayardaki yeni Codex işlerine uygulanır. Belirli bir model seçmek 3B tasarımda "
              "düşünme düzeyini yükseltir, süre ve kullanımı artırabilir.",
              color=muted, wraplength=430).pack(fill="x", pady=(4,0))
        tk.Checkbutton(dialog, text="Cloud’dan gelen bilgilendirici konular için Codex Hybrid kullan",
                       variable=cloud_jobs, bg=surface, fg=text, selectcolor=field, anchor="w",
                       activebackground=surface, activeforeground=text, wraplength=420,
                       justify="left").pack(fill="x", pady=(12,0))
        label(dialog, "Konu, yayın sınırları, kaynak alıntıları, metin ve kontrol kareleri Codex’e gönderilir. "
              "Dosyalar, hazır senaryolar ve revizyonlar kapsam dışıdır.",
              color=muted, wraplength=420).pack(fill="x",padx=(24,0))
        actions = tk.Frame(dialog,bg=surface)
        actions.pack(fill="x",pady=(14,0))

        def manage(name, remove=False):
            from tkinter import simpledialog
            title = remote.LABELS[name] + " API anahtarı"
            try:
                if remove:
                    if not messagebox.askyesno(title,"Bu bilgisayardaki kayıtlı anahtar silinsin mi?",
                                              parent=dialog,default="no"):
                        return
                    agent.ai_key_path(name).unlink(missing_ok=True)
                else:
                    value = simpledialog.askstring(title, "Anahtar Windows hesabında şifreli saklanır.\n"
                                                    "CueToCut Cloud’a yüklenmez. Kullanım ücretli olabilir.",
                                                    show="•",parent=dialog)
                    if not value:
                        return
                    agent.save_ai_key(name,value)
                update()
            except (CloudError,OSError) as exc:
                messagebox.showerror(title,str(exc) if isinstance(exc,CloudError) else
                                     "Anahtar kaydı güncellenemedi.",parent=dialog)
            finally:
                dialog.grab_set()

        def update():
            personal = agent.personal_voice
            personal_button.configure(text="Kendi sesim ✓" if personal and method.get() != "cloud" else "Kendi sesim…")
            enabled(personal_button, method.get() != "cloud")
            for row in connections.winfo_children():
                row.destroy()
            if method.get() == "local":
                settings.pack_forget()
            else:
                settings.pack(fill="x",pady=(10,0),before=model_row)
                provider = editor.get().lower()
                needed = remote.required_keys(method.get(),provider)
                for name in sorted(needed):
                    saved = agent.ai_key_path(name).is_file()
                    status = "Kayıtlı" if saved else "Ortamda tanımlı" if os.getenv(remote.KEYS[name]) else "Gerekli"
                    row = tk.Frame(connections,bg=subtle)
                    row.pack(fill="x",pady=(0,3))
                    label(row,f"{remote.LABELS[name]} · {status}",bg=subtle).pack(side="left")
                    if saved:
                        button(row,"Kaldır",lambda n=name: manage(n,True)).pack(side="right")
                    button(row,"Değiştir" if saved else "Anahtar ekle",lambda n=name: manage(n)).pack(side="right",padx=4)
                if method.get() == "hybrid" and not personal:
                    voice_row.pack(fill="x", pady=(6,0), before=hint)
                else:
                    voice_row.pack_forget()
                hint.configure(text=("Codex hesabında erişimin olan bir model seç. " if provider=="codex" else "")
                               + ("API kullanımı ücretli olabilir. " if needed else "")
                               + (f"{vox_assets.engine_name(agent.full_voice_root())} kendi sesini ve sahneye uygun duyguyu kullanır." if personal and method.get()=="hybrid"
                                  else "Pocket seçersen ilk Türkçe seslendirmede yaklaşık 440 MB indirilir. "
                                  "Yerel yazım modeli gerekmez." if method.get()=="hybrid"
                                  else "Görüntü işleme ve kurgu bilgisayarında kalır."))

        editor.bind("<<ComboboxSelected>>",lambda event:update())

        def choose():
            if agent is not owner:
                dialog.destroy()
                return
            mode = method.get()
            provider = editor.get().lower() if mode != "local" else None
            try:
                agent.set_codex_model(tuple(models)[model_box.current()])
                if mode == "hybrid":
                    agent.set_hybrid_voice(tuple(HYBRID_VOICES)[voice_box.current()])
                if agent.cloud_codex != cloud_jobs.get():
                    agent.set_cloud_codex(cloud_jobs.get())
                agent.set_studio_method(mode, provider)
            except (OSError, CloudError):
                messagebox.showerror("Cloud", "Bu bilgisayarda yöntem kaydedilemedi.", parent=dialog)
                return
            show_studio_method(mode, provider)
            dialog.destroy()

        button(actions,"Vazgeç",dialog.destroy).pack(side="left")
        personal_button = button(actions, "Kendi sesim…", lambda: personal_voice_settings(dialog, update))
        personal_button.pack(side="left", padx=6)
        button(actions,"Yöntemi seç",choose,primary=True).pack(side="right")
        dialog.bind("<Escape>",lambda event: dialog.destroy())
        update()
        dialog.grab_set()
        dialog.focus_set()

    def queue_studio_job(codex=False):
        nonlocal saving_studio_job
        channel_index = studio_channel.current()
        if channel_index < 0 or busy or not save_studio_draft(submitting=True):
            return
        worker, identifier = agent, studio_draft_id
        channel = studio_channels[channel_index]["id"]
        topic = studio_topic.get("1.0", "end-1c")
        seconds = int(studio_duration.get().split()[0])
        media = studio_input_paths()
        script = studio_script
        visual_style = studio_style_override
        genre = suggested_genre(topic) if studio_genre_auto else tuple(LOCAL_GENRES)[studio_genre.current()]
        mode, provider = studio_mode, studio_provider
        full_scene = studio_channels[channel_index].get("default_style") == "full3d" and visual_style is None
        if full_scene:
            if studio_genre_auto:
                genre = "factual"
            if mode != "hybrid" or provider != "codex" or genre != "factual" or script or media:
                message("Tam 3D için yalnızca konu yaz. Bilgilendirici ve Hybrid → Codex seç. Blender gerekli.", error_color)
                return
        if mode != "local":
            profile = studio_channels[channel_index]
            visual_style = visual_style or channel_style(profile)
            if script or media or genre != "factual" or visual_style not in art_direction.SOURCE_STYLES:
                message("Yalnızca konu yaz. Bilgilendirici türünü ve uyumlu bir tarzı seç. " +
                        ", ".join(LOCAL_STYLES[k] for k in art_direction.SOURCE_STYLES), error_color)
                return
            if not 3 <= len(topic.strip()) <= 2500:
                message("Önce video konusunu 3–2500 karakterle yaz.", error_color)
                return
            title = "Hybrid" if mode == "hybrid" else "Cloud AI"
            name = remote.LABELS[provider]
            if provider == "codex":
                name = director.CODEX_MODELS[worker.codex_model]
            voice = ("Gemini, seslendirme metnini ve telaffuz denetimi için kısa ses kesitlerini alır."
                     if mode == "cloud" else "Seslendirme bilgisayarında yapılır.")
            billing = ("API çağrıları, otomatik düzeltmeler dahil, ücretli olabilir."
                       if remote.required_keys(mode,provider) else "Codex kullanım limitlerin geçerli.")
            style_name = "Tam 3D · Blender" if full_scene else LOCAL_STYLES[visual_style]
            description = (f"{topic}\n\n{seconds} sn · {profile['language'].upper()} · {style_name}\n\n"
                           f"{name} üretim ve otomatik düzeltmeler sırasında konuyu, kaynak alıntılarını, "
                           f"senaryoyu ve inceleme karelerini alır. {voice}\n\n{billing} Üretim başlasın mı?")
            if not messagebox.askyesno(f"{title} · {name}", description, parent=window, default="no"):
                return
        elif codex:
            if script or media:
                message("Codex yalnızca konuyla başlar. Hazır metin veya dosyalar için Yerelde üret’i seç.", error_color)
                return
            if not 3 <= len(topic.strip()) <= 2500:
                message("Önce video konusunu 3–2500 karakterle yaz.", error_color)
                return
            profile = studio_channels[channel_index]
            visual_style = visual_style or channel_style(profile)
            description = (f"{seconds} sn · {LOCAL_GENRES[genre]} · {LOCAL_STYLES[visual_style]} · "
                           f"{profile['language'].upper()}\n\n{topic}\n\n"
                           "Yukarıdaki metin ve seçimler planlama için Codex hesabına gönderilecek. "
                           "Kullanım limitlerin geçerli. Görüntüler, ses ve kontroller yerelde işlenir. "
                           "Ollama gerekli. Plan hazır olunca yerel üretim sırasına eklensin mi?")
            if not messagebox.askyesno("Codex ile planla ve yerelde üret", description, parent=window, default="no"):
                return

        def complete(job):
            nonlocal studio_style_override, studio_draft_id
            try:
                worker.studio_draft_path.unlink(missing_ok=True)
            except OSError:
                # The accepted job identifier lets the next launch discard this draft.
                pass
            studio_draft_id = None
            studio_topic.configure(state="normal")
            studio_topic.delete("1.0", "end")
            set_studio_genre()
            studio_topic.edit_modified(False)
            set_studio_script("")
            clear_studio_media()
            studio_style_override = None
            render_studio_channel(False)
            render_studio()
            if studio_list.exists(job["id"]):
                studio_list.selection_set(job["id"])
            message("İş bu bilgisayarın sırasına eklendi.", success)

        def finished(error):
            nonlocal saving_studio_job, close_after_studio
            saving_studio_job = False
            if close_after_studio:
                close_after_studio = False
                if error:
                    window.title("CueToCut")
                else:
                    close_window()

        saving_studio_job = True
        start(lambda: worker.create_local_job(channel, topic, seconds, media, script=script,
                                               visual_style=None if full_scene else visual_style, genre=genre, draft_id=identifier, codex=codex,
                                               mode=mode, provider=provider,
                                               confirmed_language=profile["language"] if codex or provider else None),
              complete, "Çekim planı hazırlanıyor…" if codex or provider else "Yerel proje kaydediliyor…", finished=finished)

    def open_studio_clip(clip):
        try:
            os.startfile(explorer_path(clip))
            message()
        except OSError:
            message("Klip açılamadı. Bu bilgisayarda bir video oynatıcı seçip yeniden dene.", error_color)

    def watch_studio_job(_=None):
        selected = studio_list.selection()
        if not selected or busy:
            return
        identifier = selected[0]
        if server.imported_title(identifier):
            start(lambda: server.imported_clip(identifier), open_studio_clip, "Klip doğrulanıyor…")
        elif clip := agent.studio_clip(identifier):
            open_studio_clip(clip)

    def locate_studio_clip():
        local = server
        selected = studio_list.selection()
        if closing or busy or not selected or not local or not local.can_locate_clip(selected[0]):
            return
        identifier = selected[0]
        clip_title = local.imported_title(identifier)
        path = filedialog.askopenfilename(parent=window, title=f"“{clip_title}” klibinin MP4 dosyasını seç",
                                          filetypes=[("MP4 video", "*.mp4")])
        if path and local is server and not busy and not closing:
            def complete(found):
                if clip_version == identifier:
                    show_clip_file(found, clip_title)
                render_studio()
                message(f"“{clip_title}” klibinin dosyası bulundu.", success)
                studio_watch.focus_set()

            save_media(lambda: local.locate_clip(identifier, path), complete, "Klip doğrulanıyor…")

    def remove_studio_job():
        selected = studio_list.selection()
        if not selected:
            return
        identifier = selected[0]
        title = studio_list.item(identifier, "text")
        if not messagebox.askyesno("Sıradan çıkar", f"“{title}” işini sıradan çıkarmak istiyor musun? "
                                   "Eklediğin dosyalar bu bilgisayarda kalır.", parent=window):
            return

        def complete(_):
            render_studio()
            studio_topic.focus_set()
            message("İş sıradan çıkarıldı.", success)

        start(lambda: agent.remove_waiting_local_job(identifier), complete, "İş sıradan çıkarılıyor…")

    def prioritize_studio_job():
        selected = studio_list.selection()
        if not selected:
            return
        identifier = selected[0]

        def complete(_):
            render_studio()
            studio_list.focus_set()
            message("İş bekleyenlerin önüne alındı.", success)

        start(lambda: agent.prioritize_local_job(identifier), complete, "İş sırası güncelleniyor…")

    def toggle_studio_job_hold():
        selected = studio_list.selection()
        if not selected:
            return
        identifier = selected[0]
        held = not agent.is_held_local_job({"id": identifier, "project": identifier})

        def complete(_):
            render_studio()
            studio_list.focus_set()
            message("İş beklemeye alındı." if held else "İş yeniden sıraya alındı.", success)

        start(lambda: agent.set_local_job_held(identifier, held=held), complete, "İş sırası güncelleniyor…")

    guide = "https://github.com/BaydoganMirac/cuetocut/blob/main/DEVELOPMENT.md#yerel-üretim"
    setup_links = {
        "python": ("Python’u indir", "https://www.python.org/downloads/windows/"),
        "ffmpeg": ("FFmpeg’i indir", "https://ffmpeg.org/download.html"),
        "ollama": ("Ollama’yı indir", "https://ollama.com/download/windows"),
        "comfy": ("ComfyUI kurulumunu aç", "https://docs.comfy.org/installation/desktop/overview"),
        "comfy-gpu": ("Ekran kartı kurulumunu aç", "https://docs.comfy.org/installation/desktop/overview"),
        "comfy-update": ("ComfyUI güncelleme kılavuzu", "https://docs.comfy.org/installation/update_comfyui"),
        "windows-speech": ("Windows konuşma ayarlarını aç", "ms-settings:speech"),
        "guide": ("Kurulum kılavuzunu aç", guide),
        "disk": ("Depolamayı aç", None),
    }
    setup_apps = {
        "ollama": (("Ollama",), "Ollama’yı aç", "Ollama açıldıktan sonra Yeniden denetle’yi seç."),
        "comfy": (("ComfyUI", "Comfy Desktop"), "ComfyUI’ı aç",
                  "ComfyUI’da bu bilgisayardaki kurulumu aç. Ardından Yeniden denetle’yi seç."),
    }
    setup_shortcuts = {}

    def refresh_setup_shortcuts():
        setup_shortcuts.clear()
        for action, (names, _, _) in setup_apps.items():
            if shortcut := preparation_app_shortcut(names):
                setup_shortcuts[action] = shortcut

    setup_work = {
        "engine": ("Bileşenleri kur", "Üretim bileşenleri indiriliyor…"),
        "pull-writer": ("Yazım modelini indir", "Yazım modeli indiriliyor…"),
        "pull-voice": ("Türkçe ses modelini indir", "Ses modeli indiriliyor…"),
        "comfy-models": ("Görsel modellerini indir", "Görsel ve hareket modelleri hazırlanıyor…"),
    }
    if os.name == "nt":
        del setup_links["python"]
        setup_work["python"] = ("Python’u kur", "Python hazırlanıyor…")
        del setup_links["ffmpeg"]
        setup_work["ffmpeg"] = ("Video araçlarını kur", "Video araçları indiriliyor…")

    def selected_check():
        selection = readiness_list.selection()
        if rendered_setup and selection:
            return rendered_setup.get("checks", {}).get(selection[0], {})
        return {}

    def render_preparation():
        nonlocal rendered_setup
        current = agent.preparation_status() if agent else None
        choice = list(PACKAGE_NAMES)[package_picker.current()]
        route = setup_route(current, setup_existing, choice)
        if current and (setup_existing or route["checks"] != current.get("checks", {})):
            current = {**current, **route}
        checks = route["checks"]
        graphics = checks.get("graphics", {})
        if not setup_existing and graphics.get("recommended") and graphics.get("problem") is None:
            if not package_picker.winfo_manager():
                package_picker.pack(side="left")
            package_picker.configure(state="disabled" if busy or setup_download else "readonly")
        else:
            package_picker.pack_forget()
        for key, control in route_buttons.items():
            control.configure(style=("Primary" if key == setup_existing else "Secondary") + ".Action.TButton")
            enabled(control, not busy and not setup_download)
        need = ("Kendi görüntülerini düzenle veya masaüstünde bilgi videosu için izinli çekim ve çizimleri kullan."
                if setup_existing else graphics.get("recommendation") or
                "Yeni görüntüler ve hareket için ComfyUI ile uyumlu ekran kartı gerekir.")
        if not setup_existing and choice == "auto" and graphics.get("recommended") == "image" and graphics.get("missing"):
            if package_selection(graphics, choice)[0] == "motion":
                need = "Görsel paketi kurulu. Yeni çekim için hareket paketini ekleyebilirsin."
        route_hint.configure(text=need + "\n" + route["size"] + ". Araçlar ve proje dosyaları hariç.")
        if current != rendered_setup:
            previous = readiness_list.selection()
            previous_checks = rendered_setup.get("checks", {}) if rendered_setup else {}
            state = agent.readiness or {} if agent else {}
            language_ready = bool(state.get("edit_languages") or state.get("edit_recording")) if setup_existing else state.get("ready")
            readiness_list.delete(*readiness_list.get_children())
            for key, name in SETUP_NAMES.items():
                if item := checks.get(key):
                    if item["ready"]:
                        step_status = "Hazır"
                    elif language_ready and key in ("voice", "voice_en"):
                        step_status = "İsteğe bağlı"
                    else:
                        step_status = "İşlem gerekiyor"
                    readiness_list.insert("", "end", iid=key, text=name, values=(step_status,))
            children = readiness_list.get_children()
            rows = min(6, max(1, len(children)))
            readiness_list.configure(height=rows)
            if len(children) > rows:
                readiness_scroll.pack(side="right", fill="y")
            else:
                readiness_scroll.pack_forget()
            choice = preparation_selection(checks, previous[0] if previous else None, previous_checks,
                                           current["ready"] if current else False)
            if choice:
                readiness_list.selection_set(choice)
                readiness_list.focus(choice)
                readiness_list.see(choice)
            if current and current.get("hardware"):
                hardware_button.pack(side="right")
            else:
                hardware_button.pack_forget()
            rendered_setup = current

        progress = agent.setup_progress if agent else None
        summary = "Hazırlık denetleniyor…" if current is None else current["message"]
        summary_color = text
        if progress:
            done, size, *checking = progress
            if not prep_progress.winfo_manager():
                prep_progress.pack(fill="x", pady=(0, 8), before=readiness_rows)
            prep_progress.set_fraction(1.0 if (checking and checking[0]) else (done / max(1, size)))
            if setup_download in ("ffmpeg", "python"):
                tool = "Python" if setup_download == "python" else "Video araçları"
                summary = f"{tool} doğrulanıyor ve açılıyor…" if checking and checking[0] else (
                    f"{tool} indiriliyor · {done / 10**6:.0f} / {size / 10**6:.0f} MB")
            elif setup_download == "models":
                summary = "Model dosyası doğrulanıyor…" if checking and checking[0] else (
                    f"İndiriliyor · {done / 10**9:.2f} / {size / 10**9:.2f} GB")
            elif setup_download == "pull-voice":
                summary = "Ses modeli dosyaları doğrulanıyor…" if checking and checking[0] else (
                    f"Ses modeli indiriliyor · {size_label(done)} / {size_label(size)}")
            else:
                summary = f"Model parçası indiriliyor · {done / 10**6:.0f} / {size / 10**6:.0f} MB"
        else:
            if prep_progress.winfo_manager():
                prep_progress.pack_forget()
            prep_progress.set_fraction(0)
            if setup_download == "graphics-check":
                summary = "Deneme çekimleri hazırlanıyor… Bu işlem birkaç dakika sürebilir."
            elif setup_download == "pull-writer":
                summary = "Yazım modeli hazırlanıyor…"
            elif setup_download in ("engine", "pull-voice"):
                summary = setup_work[setup_download][1]
        if close_after_media:
            summary, summary_color = media_close_notice, accent
        elif setup_download and stop_download.is_set():
            summary = "Kurulum durduruluyor…" if setup_download == "engine" else "İndirme durduruluyor…"
            if setup_download == "graphics-check":
                summary = "Deneme çekimleri durduruluyor…"
        elif not setup_download and preparation_feedback[0]:
            summary, summary_color = preparation_feedback
        readiness_summary.configure(text=summary, fg=summary_color)

        item = selected_check()
        action = item.get("action")
        app = setup_apps[action] if action in setup_shortcuts else None
        selected_detail = app[2] if app else item.get("detail", "Bir hazırlık adımını seç.")
        if detail.get("1.0", "end-1c") != selected_detail:
            detail.configure(state="normal")
            detail.delete("1.0", "end")
            detail.insert("1.0", selected_detail)
            detail.configure(state="disabled")
        caption = app[1] if app else (setup_work.get(action) or setup_links.get(action) or ("",))[0]
        if caption or setup_download:
            if not preparation_primary.winfo_manager():
                preparation_primary.pack(fill="x", pady=(0, 5), before=preparation_options)
            stop_caption = "Kurulumu durdur" if setup_download == "engine" else "İndirmeyi durdur"
            if setup_download == "graphics-check":
                stop_caption = "Denemeyi durdur"
            setup_action.configure(text=stop_caption if setup_download else caption)
        else:
            if window.focus_get() is setup_action:
                readiness_list.focus_set()
            preparation_primary.pack_forget()
        can_start = bool(action) and not busy and (action in setup_links or agent.current is None)
        enabled(setup_action, not close_after_media and (not stop_download.is_set() if setup_download else can_start))
        if os.name == "nt" and readiness_list.selection() == ("ffmpeg",):
            if not video_tools_button.winfo_manager():
                video_tools_button.pack(side="left")
            enabled(video_tools_button, not busy and agent.current is None)
        else:
            video_tools_button.pack_forget()
        if action == "engine" and readiness_list.selection() == ("engine",) and not setup_download:
            if not core_button.winfo_manager():
                core_button.pack(side="left")
            enabled(core_button, can_start)
        else:
            core_button.pack_forget()
        if action == "comfy-models" and item.get("directories") and not setup_download:
            if not model_folder_button.winfo_manager():
                model_folder_button.pack(side="left")
            enabled(model_folder_button, can_start)
        else:
            model_folder_button.pack_forget()
        enabled(recheck_button, not busy)
        enabled(graphics_button, not busy and agent is not None and agent.current is None)
        enabled(remotion_button, not busy and agent is not None and agent.current is None)
        remotion_button.configure(text="Remotion açık" if agent and agent.remotion_runtime() else "Remotion")
        enabled(prep_back, not (closing or close_after_media) and (not busy or setup_download is not None))

    def run_setup(work=None, pending="Üretim hazırlığı denetleniyor…", download=None, requested=()):
        nonlocal setup_download, download_thread
        if not agent or busy or (work and agent.current is not None):
            return
        refresh_setup_shortcuts()
        current = agent
        if work:
            current.preparing.set()
        if download:
            setup_download = download
            stop_download.clear()

        def work_and_check():
            nonlocal setup_download
            try:
                if work:
                    result = work()
                    if download == "graphics-check":
                        return result
                    if download == "pull-writer" and result is False:
                        return "Yazım modeli indirmesi durduruldu. Yeniden başlatabilirsin."
                _, current.message = current.check_runtime()
                if hold := current.check_work_resources():
                    current.message = hold
                if download == "models":
                    graphics = current.readiness.get("checks", {}).get("graphics", {})
                    if not graphics.get("ready"):
                        if graphics.get("missing") and not set(requested).intersection(graphics["missing"]):
                            return "Seçtiğin paket hazır. Diğer dosyaları daha sonra ekleyebilirsin."
                        raise CloudError("Dosyalar doğrulandı. ComfyUI’nin seçtiğin klasörü kullandığını kontrol et, "
                                         "ComfyUI’ı yeniden aç ve tekrar denetle.")
                if download == "pull-writer" and not current.ideas_ready:
                    raise CloudError("Yazım modeli hazır görünmüyor. Ollama’yı açık tutup Yeniden denetle’yi seç.")
                if work and isinstance(result, str):
                    return result
            finally:
                if download:
                    current.setup_progress = None
                    setup_download = None
                if work:
                    current.preparing.clear()
                    current.recheck.set()

        done = {"models": "Görsel ve hareket modelleri hazır.", "ffmpeg": "Video araçları kuruldu.",
                "engine": "Üretim bileşenleri kuruldu.", "pull-voice": "Türkçe ses modeli hazır.",
                "pull-writer": "Yazım modeli hazır.",
                "python": "Python hazır. Üretim bileşenleri adımından devam edebilirsin."}.get(download, "")
        def completed(result):
            if download == "graphics-check":
                show_setup_feedback("Deneme çekimleri tamamlandı.")
                lines = [f"{name}   ·   {detail}" for name, detail in result.items()]
                if not (current.readiness or {}).get("checks", {}).get("engine", {}).get("ready"):
                    lines.append("Video üretimi için Üretim hazırlığı’nda Python bileşenlerini kontrol et.")
                messagebox.showinfo("Deneme çekimleri", "\n\n".join(lines), parent=window)
            else:
                show_setup_feedback(result or done)

        thread = start(work_and_check, completed, pending, notify=show_setup_feedback)
        if download:
            download_thread = thread

    def choose_video_tools():
        current = agent
        directory = current.video_tools_directory()
        folder = filedialog.askdirectory(parent=window, title="FFmpeg ve FFprobe klasörünü seç",
                                         initialdir=str(directory) if directory else None, mustexist=True)
        if folder:
            run_setup(lambda: current.set_video_tools_directory(folder), "Video araçları denetleniyor…")

    def prepare_models(item, *, choose_folder=False):
        current = agent
        configured = item.get("directories") or ()
        directory = current.model_download_directory(configured)
        folder = directory
        if choose_folder or not configured or directory is None:
            initial = (current.model_download_directory() or directory) if choose_folder else directory
            folder = filedialog.askdirectory(parent=window, title="ComfyUI’nin model klasörünü seç",
                                             initialdir=str(initial) if initial else None, mustexist=True)
        if not folder:
            return
        try:
            root = models_directory(folder)
            models = missing_models(item.get("missing"))
            remaining = download_size(root, models, reserve=disk_reserve())
            free = shutil.disk_usage(root).free
        except ModelSetupError as error:
            show_setup_feedback(str(error), error_color)
            return
        except OSError:
            show_setup_feedback("Model klasörü açılamadı. Erişim izinlerini kontrol et.", error_color)
            return
        confirmation = (f"{len(models)} model dosyası hazırlanacak.\nKalan indirme {remaining / 10**9:.2f} GB. "
                        f"Bu diskte {free / 10**9:.1f} GB boş. Mevcut dosyalar da doğrulanır.\n\n{root}")
        if configured and root not in (Path(path) for path in configured):
            confirmation += ("\n\nComfyUI bu klasörü bildirmedi. Dosyaları bu konuma indireceksen "
                             "ComfyUI’ye de ekle. ComfyUI şu klasörü öneriyor.\n" + str(directory))
        if not messagebox.askokcancel("Görsel ve hareket modelleri", parent=window, message=confirmation,
                                      default="cancel"):
            return
        if busy or current.current is not None:
            show_setup_feedback("Bu cihazda üretim sürüyor. İş bittiğinde modelleri indirebilirsin.", error_color)
            return
        def report(done, total, checking):
            current.setup_progress = (done, total, checking)

        def download():
            try:
                current.save_model_download_directory(root)
                install_models(root, models, report, lambda: stop_download.is_set() or current.stop.is_set(),
                               reserve=disk_reserve())
            except ModelSetupError as error:
                raise CloudError(str(error)) from error

        run_setup(download, setup_work["comfy-models"][1], download="models", requested=item["missing"])

    def cancel_setup_download():
        stop_download.set()
        if setup_download == "pull-writer" and agent:
            agent.interrupt_writer_download()

    def choose_setup_action():
        if setup_download:
            cancel_setup_download()
            render_preparation()
            return
        item = selected_check()
        action = item.get("action")
        if action in ("pull-writer", "pull-voice"):
            current = agent
            model = (f"Ollama · {item.get('model') or 'Yazım modeli'}" if action == "pull-writer"
                     else "EMA Lightning · Türkçe ses modeli")
            info = "Codex Hybrid için yerel yazım modeli gerekmez.\n\n" if action == "pull-writer" else ""
            if not messagebox.askyesno("Yerel model indir", f"{info}{model} bu bilgisayara indirilsin mi?",
                                       parent=window, default="no"):
                return
            if agent is not current or setup_download or busy or current.current is not None:
                return
        if action == "comfy-models":
            prepare_models(item)
        elif action == "pull-writer":
            current = agent
            run_setup(lambda: current.download_writer(item, lambda: stop_download.is_set() or current.stop.is_set()),
                      setup_work[action][1], download=action)
        elif action in ("ffmpeg", "python") and os.name == "nt":
            prepare = agent.prepare_python if action == "python" else agent.prepare_video_tools
            stop_worker = agent.stop
            run_setup(lambda: prepare(lambda: stop_download.is_set() or stop_worker.is_set()),
                      setup_work[action][1], download=action)
        elif action in setup_shortcuts:
            try:
                os.startfile(str(setup_shortcuts[action]))
            except OSError:
                setup_shortcuts.pop(action, None)
                show_setup_feedback("Uygulama açılamadı. Windows Başlat menüsünden açabilir veya kurulum adımına dönebilirsin.",
                                    error_color)
            else:
                show_setup_feedback()
        elif action in setup_links:
            url = setup_links[action][1]
            if action == "windows-speech":
                os.startfile(url)
            elif url:
                webbrowser.open(url)
            else:
                show_storage()
        elif action in ("engine", "pull-voice"):
            prepare = agent.prepare_dependencies if action == "engine" else agent.download_voice
            stop_worker = agent.stop
            run_setup(lambda: prepare(lambda: stop_download.is_set() or stop_worker.is_set()),
                      setup_work[action][1], download=action)

    def prepare_core():
        if not agent or busy:
            return
        current = agent
        run_setup(lambda: current.prepare_dependencies(
            lambda: stop_download.is_set() or current.stop.is_set(), core=True),
            "Temel bileşenler kuruluyor…", download="engine")

    def choose_remotion():
        worker = agent
        if busy or not worker or worker.current is not None:
            return
        root = worker.remotion_runtime()
        existing = None
        if root:
            if not messagebox.askyesno("Remotion", f"Etkin proje\n{root}\n\nRemotion kapatılsın mı? "
                                      "Kurulu dosyalar ve diğer grafik ayarları korunur.", parent=window):
                return
        else:
            answer = messagebox.askyesnocancel("Remotion",
                "Hareketli şemaları ve ölçülü çizimleri Remotion ile üretebilirsin. Node.js ve Chrome veya Edge gerekir. "
                "Üç kişiden büyük ekipler remotion.dev/pricing adresinden lisansı kontrol etmeli.\n\n"
                "Evet ile kur veya mevcut kurulumu aç. Hayır ile güvendiğin bir CueToCut Remotion klasörü seç.",
                parent=window)
            if answer is None:
                return
            if not answer:
                existing = filedialog.askdirectory(parent=window, title="CueToCut Remotion projesini seç")
                if not existing:
                    return
        def switch():
            worker.remotion_switch(not root, existing)
            return "Remotion kapatıldı." if root else "Remotion hareketli şemalar için hazır."
        run_setup(switch, "Remotion kapatılıyor…" if root else "Remotion hazırlanıyor…")

    def choose_graphics():
        worker = agent
        if busy or not worker or worker.current is not None:
            return
        dialog = tk.Toplevel(window, bg=surface, padx=20, pady=16)
        dialog.title("Grafikler")
        dialog.transient(window)
        apply_windows_chrome(dialog, dark_titlebar=not light)
        label(dialog, "Görsel üretim araçları", size=15, weight="bold").pack(fill="x")
        label(dialog, "Yalnızca güvendiğin kurulumları bağla. Bağlantıyı kaldırmak dosyaları silmez.",
              wraplength=470, color=muted).pack(fill="x", pady=(4, 12))

        def section(title, detail):
            label(dialog, title, weight="bold", size=11).pack(fill="x")
            label(dialog, detail, color=muted, wraplength=470).pack(fill="x", pady=(2, 6))
            row = tk.Frame(dialog, bg=surface)
            row.pack(fill="x", pady=(0, 14))
            return row

        def apply(change, pending):
            dialog.destroy()
            if agent is worker:
                run_setup(change, pending)

        def connect():
            path = filedialog.askdirectory(parent=dialog, title="CueToCut HyperFrames klasörünü seç", mustexist=True)
            if path:
                def link():
                    worker.graphics_switch(True, existing=path)
                    return "Grafik klasörü bağlandı. Grafikler’den deneme çekimi yapabilirsin."
                apply(link, "Grafik klasörü doğrulanıyor…")

        def switch(enable):
            if enable and not messagebox.askokcancel("Web animasyonu",
                    "HyperFrames ve Three.js için eksik dosyalar indirilecek. Node.js 22.19 veya üstü, "
                    "npm ve Chrome ya da Edge gerekir. Three.js için WebGL 2 desteği gerekir.", parent=dialog):
                return
            def change():
                worker.graphics_switch(enable, three=enable)
                return "Grafikler açıldı. Deneme çekimi yapabilirsin." if enable else "Web animasyonu kapatıldı."
            apply(change, "Grafikler hazırlanıyor…" if enable else "Web animasyonu kapatılıyor…")

        linked = worker.linked_tool("graphics")
        active = worker.graphics_enabled()
        has_three = active and hyperframes.three_ready(worker.graphics_runtime())
        if active:
            three = "Three.js kurulu" if has_three else "Three.js eksik"
            detail = ("Bağlı klasör" if linked else "Kurulu") + " · " + three
            if linked:
                detail += "\n" + str(linked)
        elif linked:
            detail = "Klasör doğrulanamadı. Yeniden bağla.\n" + str(linked)
        else:
            detail = "Kapalı. Kurabilir veya mevcut CueToCut HyperFrames klasörünü bağlayabilirsin."
        row = section("Web animasyonu  ·  HyperFrames", detail)
        if not linked and not has_three:
            button(row, "Three.js ekle" if active else "Kur veya aç", lambda: switch(True)).pack(side="left", padx=(0, 8))
        button(row, "Klasörü bağla…", connect).pack(side="left")
        if linked or active:
            button(row, "Kapat", lambda: switch(False)).pack(side="left", padx=(8, 0))

        def blender():
            path = filedialog.askopenfilename(parent=dialog, title="Güvendiğin blender.exe dosyasını seç",
                                              filetypes=[("Blender", "blender.exe")])
            if path and messagebox.askokcancel("Blender", f"Sürümü doğrulamak için bu dosya çalıştırılacak.\n\n{path}",
                                               parent=dialog, default="cancel"):
                apply(lambda: worker.select_blender(path), "Blender sürümü doğrulanıyor…")

        custom = worker.linked_tool("blender")
        detected = (worker.readiness or {}).get("blender_ready")
        detail = ("Otomatik olarak bulundu." if detected else "Otomatik arama · Taşınabilir bir kurulum seçebilirsin.")
        if custom:
            detail = ("Seçilen dosya" if custom.is_file() else "Dosya bulunamadı") + "\n" + str(custom)
        row = section("Blender", detail)
        button(row, "Blender seç…", blender).pack(side="left")
        if custom:
            button(row, "Otomatik ara", lambda: apply(lambda: worker.select_blender(None),
                                                    "Blender aranıyor…")).pack(side="left", padx=(8, 0))

        def test():
            dialog.destroy()
            if agent is worker:
                run_setup(lambda: worker.check_graphics(lambda: stop_download.is_set() or worker.stop.is_set()),
                          "Deneme çekimleri hazırlanıyor…", download="graphics-check")

        ttk.Separator(dialog).pack(fill="x", pady=(0, 10))
        label(dialog, "Açık araçları ve Remotion’ı kısa çekimlerle sına. Görüntüler geçici olarak "
              "oluşturulur. Yapay zekâ çağrısı yapılmaz.", color=muted, wraplength=470).pack(fill="x")
        actions = tk.Frame(dialog, bg=surface)
        actions.pack(fill="x", pady=(12, 0))
        button(actions, "Geri", dialog.destroy).pack(side="left")
        button(actions, "Deneme çekimi yap", test, primary=True).pack(side="right")
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()
        dialog.focus_set()


    def prepare_work(existing=False):
        nonlocal setup_existing, rendered_setup
        if existing != setup_existing:
            setup_existing = existing
            rendered_setup = None
        show("preparation")
        render_preparation()
        if not agent.readiness:
            run_setup()

    def show_computer_information():
        details = (agent.readiness or {}).get("hardware", [])
        if details:
            if not agent.storage_problem():
                details = [*details, *latest_measurements(agent.workspace)]
            messagebox.showinfo("Bilgisayar bilgileri", "\n".join(details), parent=window)

    def save_diagnostics(notify=message):
        report = support_report(
            agent.preparation_status() if agent else None, paired=connection is not None,
            connected=server is not None and server.online.is_set(),
            producing=agent is not None and agent.current is not None,
        )
        destination = filedialog.asksaveasfilename(
            parent=window, title=f"CueToCut {report['cuetocut_version']} · Tanılama raporunu kaydet",
            initialfile="CueToCut-tanilama.json", defaultextension=".json", filetypes=[("JSON", "*.json")],
        )
        if not destination:
            return
        try:
            write_local(Path(destination), (json.dumps(report, indent=2) + "\n").encode("utf-8"))
        except OSError:
            notify("Tanılama raporu kaydedilemedi. Başka bir klasör seç.", error_color)
            return
        notify("Tanılama raporu kaydedildi. Gerekirse destekle paylaşabilirsin.", success)

    panel_button = button(setup_start, "Tarayıcıdan kod al", lambda: panel(origin.get(), "#bilgisayari-bagla"))
    panel_button.pack(anchor="w")
    address_button = button(setup_tools, "Bağlantı ayarları", toggle_address)
    address_button.pack(side="left")
    button(setup_tools, "Destek raporu", save_diagnostics).pack(side="right")
    setup_disk_button = button(setup_disk, "Üretim diski seç", choose_setup_disk)
    setup_disk_button.pack(side="right")

    version_button = button(secondary_row, "Sürüm ve güncelleme", lambda: show("updates"), icon="refresh", rail_utility=True)

    update_back = button(update_actions, "Geri dön", lambda: show("library" if connection else "setup"))
    button(update_actions, "Sürüm sayfasını aç",
           lambda: webbrowser.open(windows_release.page if windows_release else RELEASES_PAGE)).pack(side="left", padx=(0, 6))
    update_check = button(update_actions, "Güncellemeyi denetle", check_for_update, primary=True)
    update_check.pack(side="right")
    update_download = button(update_files, "İndir ve doğrula", save_update)
    update_download.pack(side="left")
    update_verify = button(update_files, "İndirilen dosyayı doğrula", verify_update)
    update_verify.pack(side="left", padx=(8, 0))
    update_open = button(update_ready, "Paketin klasörünü aç", open_update_folder, primary=True)
    update_open.pack(side="left")
    changes_button = button(update_links, "Tüm yenilikleri gör", lambda: webbrowser.open(CHANGELOG_PAGE))
    changes_button.pack(side="left")
    update_previous = button(update_links, "Önceki sürümü bul", lambda: check_for_update(previous=True))
    update_previous.pack(side="right")

    pair_button = button(setup_actions, "Cihazı bağla", pair, primary=True)
    pair_button.pack(side="right", fill="x", expand=True)
    reconnect_button = button(reconnect_banner, "Yeniden bağla", change)
    reconnect_button.pack(side="right", padx=(8, 0))
    back_button = button(setup_actions, "Vazgeç", lambda: show("library"))
    browse_button = button(file_row, "MP4 seç", browse, primary=True, icon="folder")
    browse_button.pack(side="right", before=file_text)
    for zone in (drop_art, file_row, file_text, *file_text.winfo_children()):
        zone.configure(cursor="hand2")
        zone.bind("<Button-1>", lambda _: browse_button.invoke())
    def clear_clip():
        nonlocal source, clip_version
        if not clip_controls_available():
            return
        source = clip_version = None
        title.set("")
        clip_preview.pack_forget()
        clip_preview.configure(image="")
        clip_preview.image = None
        update_clip_controls()
        viewport.yview_moveto(0)
        browse_button.focus_set()

    clear_clip_button = button(clip_actions, "Kliplere dön", clear_clip)
    clear_clip_button.pack(side="left")
    send_button = button(clip_actions, "Klip ekle", add_clip, primary=True, icon="plus")
    send_button.pack(side="right")
    locate_clip_button = button(clip_sync_box, "Dosyayı bul", locate_pending_clip)

    storage_refresh = button(storage_actions, "Yenile", refresh_storage)
    storage_refresh.pack(side="left")
    button(storage_actions, "Seçili projeyi arşivle", show_storage_archive).pack(side="left", padx=(8, 0))
    storage_cleanup = button(storage_actions, "Geçici dosyaları temizle", clear_temporary, primary=True)
    storage_cleanup.pack(side="right")
    storage_move = button(storage_folder, "Klasörü taşı", move_storage)
    storage_move.pack(side="right", padx=(6, 0))
    storage_model_button = button(storage_model_row, "Yarım indirmeleri yönet", manage_model_partials)
    storage_model_button.pack(side="right", padx=(6, 0))

    archive_back = button(archive_actions, "Depolama özeti", show_storage)
    archive_back.pack(side="left")
    archive_recovery = button(archive_status_row, "Yerel dosyaları aç", open_preserved_files)
    archive_make = button(archive_actions, "Arşivle", manage_archive, primary=True)
    archive_make.pack(side="right")
    archive_restore = button(archive_actions, "Geri yükle", lambda: manage_archive(True))
    archive_restore.pack(side="right", padx=6)
    archive_connect = button(drive_actions, "Google Drive’ı bağla", configure_archive_drive)
    archive_connect.pack(side="left")
    button(drive_actions, "Drive yardımı", lambda: webbrowser.open("https://rclone.org/drive/#configuration")).pack(side="right")
    archive_refresh = button(archive_controls, "Yenile", refresh_archives)
    archive_refresh.pack(side="left")
    archive_reclaim = button(archive_controls, "Arşivle ve yer aç", lambda: manage_archive(free_space=True))
    archive_reclaim.pack(side="left", padx=6)
    archive_save_location = button(archive_controls, "Konumu kaydet", save_archive_location)
    archive_save_location.pack(side="left", padx=6)
    archive_project_picker.bind("<<ComboboxSelected>>", lambda _: update_archive_controls())
    archive_drive.bind("<<ComboboxSelected>>", lambda _: update_archive_controls())
    watch_value(archive_folder, lambda *_: update_archive_controls())

    prepare_shortcut = button(library_status, "Üretim hazırlığını aç", prepare_work, icon="preparation")
    pause_button = button(worker_actions, "Üretimi duraklat", pause_work)
    pause_button.pack(side="left", padx=(0, 8))
    button(worker_actions, "Çıktıları aç", open_outputs, icon="folder").pack(side="right")

    def layout_work(event):
        small = event.width < 790
        work_summary.pack_configure(side="top" if small else "left")
        worker_actions.pack_configure(side="bottom" if small else "right", pady=(6 if small else 0, 0))
        if prepare_shortcut.winfo_manager():
            prepare_shortcut.pack_configure(side="top" if small else "right", padx=8)
        job_name.configure(wraplength=event.width - 12 if small else max(200, event.width - 520))
    library.bind("<Configure>", layout_work)


    navigation_buttons = {}

    def navigation_button(destination, caption, action, icon):
        main_tab = len(navigation_buttons) < 4
        control = button(navigation if main_tab else secondary_row, caption, action, icon=icon, rail=True)
        navigation_buttons[destination] = control
        return control

    navigation_button("library", "Klipler", lambda: show("library"), "clips")
    studio_button = navigation_button("studio", "Yerel stüdyo", lambda: show("studio"), "studio")
    draft_media_button = navigation_button("draft-files", "Taslak dosyaları", show_draft_files, "folder")
    prepare_button = navigation_button("preparation", "Üretim hazırlığı", prepare_work, "preparation")
    storage_button = navigation_button("storage", "Depolama", show_storage, "disk")
    storage_archive = navigation_button("archives", "Proje arşivi", lambda: show_archives(), "archive")
    mode_button = navigation_button("work-mode", "Çalışma ayarları", lambda: show("work-mode"), "settings")

    button(mode_actions, "Çalışma ayarını kaydet", save_work_mode, primary=True).pack(side="right")
    startup_check.configure(command=save_startup_setting)

    button(library_links, "Cloud panelini aç", lambda: panel(connection["origin"]),
           icon="external", rail_utility=True).pack(side="right")
    change_button = button(secondary_row, "Bağlantıyı değiştir", change, icon="link", rail_utility=True)
    computer_button = button(navigation, "Bilgisayarım", mode_button.invoke, icon="settings", rail=True)
    top_controls = (*list(navigation_buttons.values())[:4], computer_button)
    device_controls = (mode_button, storage_button, storage_archive, version_button, change_button)
    nav_images = [control.cget("image") for control in top_controls]
    nav_lines = []
    for i, control in enumerate(top_controls):
        control.grid(row=0, column=i, sticky="ew")
        navigation.columnconfigure(i, weight=1)
        line = tk.Frame(navigation, height=2, bg=NIGHT)
        line.grid(row=1, column=i, sticky="ew", padx=10)
        nav_lines.append(line)

    studio_back = button(studio_actions, "Kliplere dön", lambda: show("library"))
    studio_script_button = button(studio_topic_row, "Hazır senaryom var", edit_studio_script)
    studio_script_button.pack(side="right")
    studio_reel_button = button(studio_topic_row, "Reels senaryosu", reel_preview)
    studio_reel_button.pack(side="right", padx=4)
    studio_style = button(studio_options, "Görsel tarz", choose_studio_style)
    studio_style.pack(side="left")
    studio_method = button(studio_options, "Yerel ▾", select_production_method)
    studio_method.pack(side="right", padx=(4,0))
    studio_codex = button(studio_options, "Codex ile planla", lambda: queue_studio_job(True))
    studio_codex.pack(side="right")
    studio_asset = button(studio_actions, "Dosya ekle", select_studio_media, icon="plus")
    studio_asset.pack(side="left")
    studio_files = button(studio_media_row, "Kanal dosyaları", select_studio_channel_files)
    studio_files.pack(side="right", before=studio_filename)
    studio_media_row.bind("<Configure>", lambda event: studio_filename.configure(
        wraplength=max(120, event.width - studio_files.winfo_reqwidth() - 44)))
    studio_clear = button(studio_actions, "Seçimi temizle", clear_studio_selection)
    studio_submit = button(studio_actions, "Yerelde üret", queue_studio_job, primary=True, icon="studio")
    studio_submit.pack(side="right")
    studio_watch = button(studio_job_actions, "Klibi bu bilgisayarda izle", watch_studio_job)
    studio_locate = button(studio_job_actions, "Klip dosyasını bul", locate_studio_clip)
    studio_remove = button(studio_job_actions, "Sıradan çıkar", remove_studio_job)
    studio_hold = button(studio_job_actions, "Beklet", toggle_studio_job_hold)
    studio_prioritize = button(studio_job_actions, "Öne al", prioritize_studio_job)
    studio_setup = button(studio_job_actions, "Eksik hazırlığı aç", prepare_work)
    studio_list.bind("<<TreeviewSelect>>", lambda _: render_studio())
    studio_topic.bind("<<Modified>>", studio_topic_changed)
    studio_topic.bind("<Tab>", lambda _: (studio_style.focus_set(), "break")[1])
    studio_topic.bind("<Shift-Tab>", lambda _: (studio_script_button.focus_set(), "break")[1])
    studio_channel.bind("<<ComboboxSelected>>", select_studio_channel)
    studio_duration.bind("<<ComboboxSelected>>", remember_studio_draft)
    studio_genre.bind("<<ComboboxSelected>>", choose_studio_genre)
    studio_list.bind("<Double-1>", watch_studio_job)
    studio_list.bind("<Return>", watch_studio_job)

    draft_back = button(draft_file_actions, "Kliplere dön", lambda: show("library"))
    draft_refresh = button(draft_file_actions, "Yenile", refresh_draft_files)
    draft_refresh.pack(side="left")
    draft_add = button(draft_file_actions, "Dosya ekle", choose_draft_files, primary=True)
    draft_add.pack(side="right")
    draft_clear = button(draft_file_actions, "Kaldır", lambda: choose_draft_files(True))
    draft_clear.pack(side="right", padx=6)
    draft_check_audio = button(draft_audio_actions, "Anlatım kaydını hazırla", prepare_recording)
    draft_check_audio.pack(side="left")
    draft_channel_files = button(draft_audio_actions, "Kanal dosyaları", select_draft_channel_files)
    draft_repair = button(draft_audio_actions, "Dosyayı onar", repair_draft_file, primary=True)
    draft_picker.bind("<<ComboboxSelected>>", lambda _: render_draft_files())

    prep_back = button(setup_actions_row, "Kliplere dön", lambda: show("library"))
    recheck_button = button(setup_actions_row, "Yeniden denetle", run_setup)
    recheck_button.pack(side="left")
    graphics_button = button(setup_actions_row, "Grafikler", choose_graphics)
    graphics_button.pack(side="left", padx=(8, 0))
    remotion_button = button(setup_actions_row, "Remotion", choose_remotion)
    remotion_button.pack(side="left", padx=(8, 0))
    button(setup_actions_row, "Tanılama raporu", lambda: save_diagnostics(show_setup_feedback)).pack(side="left", padx=(8, 0))
    setup_action = button(preparation_primary, "Hazırlık adımı", choose_setup_action, primary=True)
    setup_action.pack(side="left")
    source_button = button(preparation_top, "Görsel kaynakları", lambda: show("sources"))
    source_button.pack(side="right")
    button(source_actions, "Kurulum yardımı", lambda: webbrowser.open(VISUAL_SOURCES[source_choice.get()][2])).pack(side="left")
    source_remove = button(source_actions, "Anahtarı kaldır", remove_source)
    source_remove.pack(side="left", padx=6)
    source_connect = button(source_actions, "Doğrula ve bağla", connect_source, primary=True)
    source_connect.pack(side="right")
    watch_value(source_secret, update_controls)
    source_entry.bind("<Return>", lambda _: source_connect.invoke())
    video_tools_button = button(preparation_options, "Video araçlarının klasörünü seç", choose_video_tools)
    core_button = button(preparation_options, "Temel kurulum (ses paketleri hariç)", prepare_core)
    model_folder_button = button(preparation_options, "Model klasörünü değiştir",
                                 lambda: prepare_models(selected_check(), choose_folder=True))
    hardware_button = button(preparation_options, "Bilgisayar bilgileri", show_computer_information)
    readiness_list.bind("<<TreeviewSelect>>", lambda _: render_preparation())
    for value in (origin, code, title):
        watch_value(value, update_controls)
    code_entry.bind("<Return>", lambda _: pair_button.invoke())
    title_field.bind("<Return>", lambda _: send_button.invoke())

    def handle_dropped_files(raw_paths):
        nonlocal clip_version, studio_media
        if closing or busy or not connection:
            return
        resolved = tuple(device_path(p) for p in raw_paths if p)
        if not resolved:
            return
        if studio.winfo_manager():
            if not studio_channels:
                return
            try:
                combined = tuple(dict.fromkeys((*studio_input_paths(), *resolved)))
                check_media_selection(combined)
            except CloudError as error:
                message(str(error), error_color)
                return
            studio_media = tuple(dict.fromkeys((*studio_media, *resolved)))
            render_studio_media()
            remember_studio_draft()
            message("Sürüklenen dosyalar yerel stüdyo taslağına eklendi.", success)
            return
        if draft_files.winfo_manager():
            draft = selected_draft()
            if draft and not draft.get("production_at") and not draft.get("repair_only"):
                save_draft_files(draft, tuple(str(p) for p in resolved))
            return
        mp4 = next((Path(p) for p in raw_paths if Path(p).suffix.lower() == ".mp4"), None)
        if mp4 and clip_controls_available():
            if not library.winfo_manager():
                show("library")
            clip_version = None
            show_clip_file(mp4, mp4.stem[:120])
            if server and not server.pending_clips:
                clip_sync_box.pack_forget()
            message("MP4 dosyası alındı. Klip adını kontrol edip Cloud’a ekle.", accent)
            update_controls()
            send_button.focus_set()

    if not sign_in:
        ensure_native_window_hooks()

    shortcut_Order = ("library", "studio", "draft-files", "preparation", "storage", "archives", "work-mode")
    for idx, dest_name in enumerate(shortcut_Order, start=1):
        def _jump(_event=None, target_name=dest_name):
            if connection and not closing and not close_after_media and (not busy or (target_name in ("library", "preparation") and busy == 1 and setup_download is not None)):
                if target_name == "draft-files":
                    show_draft_files()
                elif target_name == "preparation":
                    prepare_work()
                elif target_name == "storage":
                    show_storage()
                elif target_name == "archives":
                    show_archives()
                else:
                    show(target_name)
                return "break"
        window.bind(f"<Control-Key-{idx}>", _jump, add="+")
    window.bind("<Control-o>", lambda _: panel(connection["origin"]) if connection else None, add="+")
    window.bind("<Control-O>", lambda _: panel(connection["origin"]) if connection else None, add="+")

    try:
        connection = load_connection()
        if connection:
            origin.set(cloud_origin(connection["origin"]))
            if not isinstance(connection.get("token"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", connection["token"]):
                raise ValueError("Invalid stored connection")
            start_playback(LocalPlayback(Client(connection["origin"], connection["token"]), library_key=connection.get("library_key")))
    except (CloudError, OSError, ValueError, TypeError, KeyError):
        connection = None
        message("Önceki bağlantı okunamadı. Cloud panelinden yeni eşleme kodu al.", error_color)
    pending = load_pair_attempt(pair_attempt_path)
    previous = (hashlib.sha256(connection["token"].encode()).hexdigest()
                if pending and connection and pending["origin"] == connection["origin"] else None)
    if pending and pending.get("previous") == previous:
        origin.set(pending["origin"])
        code.set(pending["code"])
        show("setup")
        message("Önceki cihaz bağlantısını tamamlamak için Cihazı bağla’ya bas.")
    else:
        show("library" if connection else "setup")
    update_connection()
    if sign_in:
        window.iconify()

    def finish_close():
        if (agent and agent.engine_active.is_set()) or (download_thread and download_thread.is_alive()):
            schedule(100, finish_close)
        else:
            clear_window_callbacks()
            window.destroy()

    def close_window():
        nonlocal busy, closing, close_after_media, close_after_studio
        if closing or close_after_media or close_after_studio:
            return
        if moving_storage:
            message("Dosyalar doğrulanırken CueToCut açık kalmalı.", accent)
            return
        if media_close_notice:
            close_after_media = True
            window.title("CueToCut kapanıyor")
            message(media_close_notice, accent)
            update_controls()
            return
        if saving_studio_job:
            close_after_studio = True
            window.title("CueToCut kapanıyor")
            message("Yerel iş kaydedilince CueToCut kapanacak.", accent)
            return
        if studio_draft_dirty and not save_studio_draft():
            if not messagebox.askyesno("Taslak kaydedilemedi",
                                       "Son düzenlemeler bu bilgisayara yazılamadı. Yine de CueToCut’u kapatmak istiyor musun?",
                                       parent=window, default="no"):
                return
        closing = True
        stop_playback.set()
        cancel_setup_download()
        if agent and agent.engine_active.is_set():
            busy = max(1, busy)
            window.title("CueToCut kapanıyor")
            message("İlerlemen korunuyor. Üretim durduğunda CueToCut kapanacak.", accent)
            enabled(pause_button, False)
            update_controls()
        elif download_thread and download_thread.is_alive():
            message("Hazırlık durduruluyor. İşlem bittiğinde CueToCut kapanacak.", accent)
        finish_close()

    window.protocol("WM_DELETE_WINDOW", close_window)
    try:
        window.mainloop()
    finally:
        clear_window_callbacks()
        if not closing:
            cancel_setup_download()
            stop_playback.set()
        if download_thread:
            download_thread.join(30)
        if agent_thread:
            agent_thread.join(15)


def launch(*, sign_in=False):
    if os.name != "nt":
        run(sign_in=sign_in)
        return
    profile = connection_path().parent
    try:
        profile.mkdir(parents=True, exist_ok=True)
        with device_slot(profile):
            try:
                recovered = resume_production_move(profile)
            except (ValueError, KeyError, TypeError) as error:
                if not sign_in:
                    from tkinter import messagebox

                    messagebox.showerror("Üretim klasörü açılamadı", str(error) if isinstance(error, ValueError) else
                                         "Tamamlanmamış üretim taşımasının kaydı okunamadı.")
                return
            if recovered is not None:
                from tkinter import messagebox

                messagebox.showinfo("Üretim klasörü taşındı", "Yeni konum açılıyor. Önceki klasördeki dosyalar korundu.")
            run(sign_in=sign_in)
    except DeviceBusy:
        if not sign_in:
            restore_open_window()
    except OSError:
        if not sign_in:
            from tkinter import messagebox

            messagebox.showerror("CueToCut açılamadı", "CueToCut çalışma klasörüne erişemedi. Depolama erişimini kontrol et.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        import tkinter as tk

        window = tk.Tk()
        window.withdraw()
        window.update_idletasks()
        window.destroy()
        sample = b"cuetocut-windows-smoke-test"
        if protect(protect(sample, True), False) != sample:
            raise SystemExit(1)
        if getattr(sys, "frozen", False):
            engine = Path(sys._MEIPASS) / "engine"
            storytelling.directions("tr", engine)
            # Exercise the packaged script reviewer without opening a provider connection.
            sample_script = [{"narration":"¿Qué flota?"}, {"narration":"El hielo flota."}]
            sample_verdict = dict(opening="Qué flota", change="Buz", payoff="El hielo", verdict="pass",
                                  scene=2, reason="Yanıt ikinci cümlede.")
            storytelling.review("codex", dict(brief="Hielo", language="es-MX", genre="factual"),
                                sample_script, judge=lambda *args, **kwargs: sample_verdict, root=engine)
            storytelling.guidance(storytelling.ANIMATION, engine)
            (engine / director.SKILL).read_text(encoding="utf-8")
            if app_version() == "unknown" or not all((engine / name).is_file() for name in (
                "client/production_runner.py", "client/comfy_models.py", "client/ffmpeg_tools.py", "client/local_storage.py",
                "client/python_runtime.py", "client/setup_download.py", "client/archives.py",
                "client/requirements-engine.txt", "client/requirements-core.txt",
                "cuetocut/engine/assets/remotion/overlay.cjs", "cuetocut/engine/assets/remotion/src/overlay.jsx",
                "cuetocut/archive_stream.py", "cuetocut/readiness.py",
                "cuetocut/engine/production.py", "cuetocut/engine/graphics_check.py",
                "cuetocut/engine/voice.ps1", "cuetocut/engine/voxcpm.py",
                "cuetocut/engine/vox_assets.py", "cuetocut/engine/voice_match.py",
                "cuetocut/engine/whole_voice.py", "cuetocut/engine/vox_service.py",
                "cuetocut/engine/flux.py", "cuetocut/engine/render.py", "cuetocut/engine/wan.py",
                "cuetocut/engine/assets/shore.ogg", "cuetocut/engine/source_api.py",
                "cuetocut/engine/assets/music-calm.ogg", "cuetocut/engine/assets/music-reveal.ogg",
            )):
                raise SystemExit(2)
    else:
        launch(sign_in=sys.argv[1:] == [STARTUP_OPTION])
