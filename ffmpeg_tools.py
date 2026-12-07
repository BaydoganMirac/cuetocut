"""Install the pinned Windows video tools in the selected setup location."""

import os
import shutil
import tempfile
from http.client import HTTPException
from pathlib import Path
from zipfile import BadZipFile, ZipFile

if __package__:
    from .local_storage import DeviceBusy, device_slot
    from .setup_download import DownloadError, check_stopped, download_checked, partial_download_size
else:
    from local_storage import DeviceBusy, device_slot
    from setup_download import DownloadError, check_stopped, download_checked, partial_download_size


BUILD = "ffmpeg-9.1-full_build-shared"
DOWNLOAD_URL = f"https://github.com/GyanD/codexffmpeg/releases/download/9.1/{BUILD}.zip"
DOWNLOAD_BYTES = 104_990_867
DOWNLOAD_SHA256 = "d010a19b78d5eae62dca8d4c7f195acd56dae8ed6fb85f72821edd9437da2898"
INSTALL_BYTES = 246_268_113
WINDOWS_VIDEO_TOOLS = ("ffmpeg.exe", "ffprobe.exe")
FILES = (
    "LICENSE", "README.txt", "bin/ffmpeg.exe", "bin/ffprobe.exe",
    "bin/avcodec-63.dll", "bin/avdevice-63.dll", "bin/avfilter-12.dll",
    "bin/avformat-63.dll", "bin/avutil-61.dll", "bin/swresample-7.dll", "bin/swscale-10.dll",
)


class VideoToolsError(Exception):
    pass


def installed_video_tools(profile):
    installed = profile / "video-tools" / BUILD
    if not installed.is_symlink() and not installed.is_junction() and all((installed / name).is_file() for name in FILES):
        return installed / "bin"
    return None


def install_video_tools(profile, progress, stopped):
    root = profile / "video-tools"
    installed = root / BUILD

    try:
        check_stopped(stopped)
        if tools := installed_video_tools(profile):
            return tools
        root.mkdir(parents=True, exist_ok=True)
        if root.is_symlink() or root.is_junction():
            raise VideoToolsError("Video araçları klasörü başka bir konuma yönlendiriliyor. Üretim diski seçimini kontrol et.")
        with device_slot(root):
            if os.path.lexists(installed):
                if tools := installed_video_tools(profile):
                    return tools
                raise VideoToolsError("CueToCut’un video araçları klasörü eksik. Video araçlarının başka bir klasörünü seç.")
            archive_path = root / f".{BUILD}-{DOWNLOAD_SHA256[:12]}.part"
            remaining = DOWNLOAD_BYTES - partial_download_size(archive_path, DOWNLOAD_BYTES)
            minimum_space = remaining + INSTALL_BYTES
            if shutil.disk_usage(root).free < minimum_space:
                raise VideoToolsError(f"Video araçlarını kurmak için bu diskte en az {minimum_space / 10**6:.0f} MB boş yer aç.")
            download_checked(archive_path, DOWNLOAD_URL, DOWNLOAD_BYTES, DOWNLOAD_SHA256, progress, stopped, resume=True)
            with tempfile.TemporaryDirectory(prefix="install-", dir=root) as scratch:
                pending = Path(scratch) / BUILD
                (pending / "bin").mkdir(parents=True)
                try:
                    with ZipFile(archive_path) as archive:
                        for name in FILES:
                            check_stopped(stopped)
                            with archive.open(f"{BUILD}/{name}") as source, (pending / name).open("xb") as dest:
                                shutil.copyfileobj(source, dest)
                except (BadZipFile, KeyError) as error:
                    archive_path.unlink()
                    raise VideoToolsError("Video araçları paketi açılamadı. Tekrar dene.") from error
                check_stopped(stopped)
                archive_path.unlink()
                pending.rename(installed)
    except DownloadError as error:
        raise VideoToolsError(str(error)) from error
    except DeviceBusy as error:
        raise VideoToolsError("Bu diskte video araçları hazırlanıyor. Kurulum tamamlanınca yeniden denetle.") from error
    except (OSError, HTTPException) as error:
        raise VideoToolsError("Video araçları kurulamadı. İnternet bağlantısını ve boş disk alanını kontrol et.") from error
    return installed / "bin"
