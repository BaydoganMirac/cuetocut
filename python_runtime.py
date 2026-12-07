"""Prepare a portable Python for the Windows production environment."""

import os
import shutil
import subprocess
import tarfile
import tempfile
from http.client import HTTPException
from pathlib import Path

if __package__:
    from .setup_download import DownloadError, check_stopped, download_checked
else:
    from setup_download import DownloadError, check_stopped, download_checked


VERSION = (3, 14, 10)
RUNTIME_NAME = "cpython-3.14.10-20261201"
DOWNLOAD_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261201/"
                "cpython-3.14.10%2B20261201-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
DOWNLOAD_BYTES = 23_711_089
DOWNLOAD_SHA256 = "9da2532eff1a9e6615487c342e62dfc023ade01e7c1d55e87ad68b2a034599d3"
REQUIRED_SPACE = DOWNLOAD_BYTES + 63_192_703 + 16 * 1024**2
REQUIRED_FILES = ("python.exe", "python314.dll", "Lib/venv/__init__.py", "Lib/ensurepip/__init__.py", "LICENSE.txt")


class PythonRuntimeError(Exception):
    pass


def installed_python(profile):
    folder = profile / "python-runtime" / RUNTIME_NAME
    if not folder.is_symlink() and not folder.is_junction() and all((folder / name).is_file() for name in REQUIRED_FILES):
        return folder / "python.exe"
    return None


def install_python(profile, progress, stopped):
    root = profile / "python-runtime"
    target = root / RUNTIME_NAME
    probe = ("import ensurepip, ssl, sys, sysconfig, venv; "
             f"assert sys.version_info[:3] == {VERSION!r} and sysconfig.get_platform() == 'win-amd64'")
    try:
        check_stopped(stopped)
        if executable := installed_python(profile):
            return executable
        if os.path.lexists(target):
            raise PythonRuntimeError("CueToCut’un Python klasörü eksik. Python kurulumunu yeniden denetle.")
        root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(root).free < REQUIRED_SPACE:
            raise PythonRuntimeError(f"Python’u kurmak için bu diskte en az {REQUIRED_SPACE / 10**6:.0f} MB boş yer aç.")

        def archive_member(member, destination):
            check_stopped(stopped)
            if ("\\" in member.name or not (member.name == "python" or member.name.startswith("python/"))
                    or not (member.isfile() or member.isdir())):
                raise PythonRuntimeError("Python arşivinde beklenmeyen bir dosya bulundu.")
            return tarfile.data_filter(member, destination)

        with tempfile.TemporaryDirectory(prefix="install-", dir=root) as folder:
            staging = Path(folder)
            archive_path = staging / "python.tar.gz"
            download_checked(archive_path, DOWNLOAD_URL, DOWNLOAD_BYTES, DOWNLOAD_SHA256, progress, stopped)
            with tarfile.open(archive_path, "r:gz") as archive:
                archive.extractall(staging, filter=archive_member)
            check_stopped(stopped)
            pending = staging / "python"
            if not all((pending / name).is_file() for name in REQUIRED_FILES):
                raise PythonRuntimeError("İndirilen Python paketinde gerekli dosyalar bulunamadı.")
            subprocess.run([str(pending / "python.exe"), "-I", "-c", probe], check=True, timeout=25,
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            check_stopped(stopped)
            pending.rename(target)
    except DownloadError as error:
        raise PythonRuntimeError(str(error)) from error
    except tarfile.TarError as error:
        raise PythonRuntimeError("Python arşivi açılamadı. Tekrar dene.") from error
    except subprocess.SubprocessError as error:
        raise PythonRuntimeError("İndirilen Python çalışmadı. Windows x64 kurulumunu kontrol et.") from error
    except (OSError, HTTPException) as error:
        raise PythonRuntimeError("Python kurulamadı. İnternet bağlantısını ve boş disk alanını kontrol et.") from error
    return target / "python.exe"
