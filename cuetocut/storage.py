"""Available space on the volume that holds the studio's projects."""

import shutil

from . import config


class LowSpace(RuntimeError):
    pass


def free_bytes(path=None):
    return shutil.disk_usage(path or config.DATA).free


def require_space(size=0, path=None):
    free = free_bytes(path)
    if free < config.DISK_RESERVE + size:
        needed = (config.DISK_RESERVE + size - free + 1024**2 - 1) // 1024**2
        raise LowSpace(f"Stüdyo diskinde en az {needed} MiB daha boş alan gerekli.")
