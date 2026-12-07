"""Install the pinned Windows video tools into the CueToCut profile."""

import hashlib
import os
import shutil
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile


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


def install_video_tools(profile, progress, stopped):
    root = profile / "video-tools"
    installed = root / BUILD

    def check_stopped():
        if stopped():
            raise VideoToolsError("Video araçları indirmesi durduruldu. Hazır olduğunda tekrar başlatabilirsin.")

    try:
        check_stopped()
        if os.path.lexists(installed):
            if installed.is_symlink() or installed.is_junction() or not all((installed / name).is_file() for name in FILES):
                raise VideoToolsError("CueToCut’un video araçları klasörü eksik. Video araçlarının başka bir klasörünü seç.")
            return installed / "bin"
        root.mkdir(parents=True, exist_ok=True)
        minimum_space = DOWNLOAD_BYTES + INSTALL_BYTES
        if shutil.disk_usage(root).free < minimum_space:
            raise VideoToolsError(f"Video araçlarını kurmak için bu diskte en az {minimum_space / 10**6:.0f} MB boş yer aç.")

        with tempfile.TemporaryDirectory(prefix="install-", dir=root) as scratch:
            archive_path = Path(scratch) / "tools.zip"
            pending = archive_path.parent / BUILD
            (pending / "bin").mkdir(parents=True)
            checksum = hashlib.sha256()
            done = 0
            progress(done, DOWNLOAD_BYTES, False)
            with urlopen(DOWNLOAD_URL, timeout=25) as response, archive_path.open("xb") as output:
                while done < DOWNLOAD_BYTES:
                    check_stopped()
                    block = response.read(min(1024**2, DOWNLOAD_BYTES - done))
                    if not block:
                        raise VideoToolsError("Video araçları indirmesi yarım kaldı. Tekrar dene.")
                    output.write(block)
                    checksum.update(block)
                    done += len(block)
                    progress(done, DOWNLOAD_BYTES, False)
                if response.read(1) or checksum.hexdigest() != DOWNLOAD_SHA256:
                    raise VideoToolsError("İndirilen video araçları doğrulanamadı. Tekrar dene.")
            check_stopped()
            progress(done, DOWNLOAD_BYTES, True)
            with ZipFile(archive_path) as archive:
                for name in FILES:
                    check_stopped()
                    with archive.open(f"{BUILD}/{name}") as source, (pending / name).open("xb") as dest:
                        shutil.copyfileobj(source, dest)
            check_stopped()
            pending.rename(installed)
    except (BadZipFile, KeyError) as error:
        raise VideoToolsError("Video araçları paketi açılamadı. Tekrar dene.") from error
    except (OSError, HTTPException) as error:
        raise VideoToolsError("Video araçları kurulamadı. İnternet bağlantısını ve boş disk alanını kontrol et.") from error
    return installed / "bin"
