"""Download and verify pinned preparation files."""

import hashlib
import os
import stat
from urllib.request import Request, urlopen

if __package__:
    from .local_storage import file_stat
else:
    from local_storage import file_stat


class DownloadError(Exception):
    pass


def check_stopped(stopped):
    if stopped():
        raise DownloadError("İndirme durduruldu. Hazır olduğunda tekrar başlatabilirsin.")


def partial_download_size(path, size):
    info = file_stat(path)
    if info is None and not os.path.lexists(path):
        return 0
    if info is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > size:
        raise DownloadError("Yarım indirme dosyası okunamıyor. Üretim diski seçimini kontrol et.")
    return info.st_size


def download_checked(destination, url, size, expected_hash, progress, stopped, *, resume=False):
    check_stopped(stopped)
    done = partial_download_size(destination, size) if resume else 0
    progress(done, size, False)
    if done < size:
        request = Request(url, headers={"Range": f"bytes={done}-"}) if done else url
        with urlopen(request, timeout=25) as response:
            if done and response.status == 200:
                done = 0
                progress(done, size, False)
            elif done and (response.status != 206 or
                           response.headers.get("Content-Range") != f"bytes {done}-{size - 1}/{size}"):
                raise DownloadError("İndirmeye kaldığı yerden devam edilemedi. Tekrar dene.")
            elif not done and getattr(response, "status", 200) != 200:
                raise DownloadError("İndirme sunucusu beklenmeyen bir yanıt verdi. Tekrar dene.")
            check_stopped(stopped)
            mode = "ab" if done else "wb" if resume else "xb"
            with destination.open(mode) as output:
                while done < size:
                    check_stopped(stopped)
                    block = response.read1(min(256 * 1024, size - done))
                    if not block:
                        raise DownloadError("İndirme yarım kaldı. Tekrar dene.")
                    output.write(block)
                    done += len(block)
                    progress(done, size, False)
            if response.read(1):
                if resume:
                    destination.unlink()
                raise DownloadError("İndirilen dosya doğrulanamadı. Tekrar dene.")
    check_stopped(stopped)
    progress(done, size, True)
    with destination.open("rb") as downloaded:
        checksum = hashlib.file_digest(downloaded, "sha256").hexdigest()
    if checksum != expected_hash:
        if resume:
            destination.unlink()
        raise DownloadError("İndirilen dosya doğrulanamadı. Tekrar dene.")
    check_stopped(stopped)
