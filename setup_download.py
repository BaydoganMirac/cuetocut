"""Fetch pinned preparation files into a caller-owned temporary directory."""

import hashlib
from urllib.request import urlopen


class DownloadError(Exception):
    pass


def check_stopped(stopped):
    if stopped():
        raise DownloadError("İndirme durduruldu. Hazır olduğunda tekrar başlatabilirsin.")


def download_checked(destination, url, size, expected_hash, progress, stopped):
    check_stopped(stopped)
    checksum = hashlib.sha256()
    done = 0
    progress(done, size, False)
    with urlopen(url, timeout=25) as response, destination.open("xb") as output:
        while done < size:
            check_stopped(stopped)
            block = response.read(min(1024**2, size - done))
            if not block:
                raise DownloadError("İndirme yarım kaldı. Tekrar dene.")
            output.write(block)
            checksum.update(block)
            done += len(block)
            progress(done, size, False)
        if response.read(1) or checksum.hexdigest() != expected_hash:
            raise DownloadError("İndirilen dosya doğrulanamadı. Tekrar dene.")
    check_stopped(stopped)
    progress(done, size, True)
