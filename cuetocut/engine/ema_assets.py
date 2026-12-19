"""The EMA Lightning checkpoints used by CueToCut."""

import hashlib
import os
import stat
from pathlib import Path


EMA_REPO = "canberkkkkkk/ema-lightning"
EMA_REVISION = "e7c96f2fc0ba843cd0f86e02786655bb56f50df8"
EMA_MODELS_ENV = "STUDIO_EMA_MODEL_DIR"
HYBRID_VOICES = {"ema": "EMA · Kelime zamanlı", "pocket_male": "Pocket · Tok erkek",
                 "pocket_female": "Pocket · Yumuşak kadın"}
POCKET_SPEAKERS = {"pocket_male": "male_3", "pocket_female": "female_1"}
POCKET_REVISION = "fcbd37c74dc127be846face0ff36062e9a939f7b"
EMA_FILES = {
    "config.json": (342, "27546c470dd4e86d9ab8172fd1c85c45a4bffdf52d9ccb3f511c4b0c3ae38241"),
    "ema.pt": (22285878, "95aec03dafbe0e1d69bca774ab597c779464729a14bc99bfcb52480090c7dfe6"),
    "decoder.pt": (12103269, "9595819b173f411340f63d11332695121a97f8bf1f6d8b6fef0b21cf99c7ad67"),
}


def valid_ema_file(path, size, digest):
    if not isinstance(path, (str, Path)):
        return False
    try:
        with Path(path).open("rb") as model:
            return os.fstat(model.fileno()).st_size == size and hashlib.file_digest(model, "sha256").hexdigest() == digest
    except OSError:
        return False


def managed_ema_file(path, size, digest):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
    except OSError:
        return False
    return valid_ema_file(path, size, digest)


def installed_ema_files():
    directory = os.environ.get(EMA_MODELS_ENV)
    if not directory:
        return None
    root = Path(directory)
    if not root.is_absolute():
        return None
    try:
        for folder in (root.parent, root):
            info = folder.lstat()
            if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return None
    except OSError:
        return None
    files = {name: root / name for name in EMA_FILES}
    if all(managed_ema_file(files[name], *proof) for name, proof in EMA_FILES.items()):
        return files
    return None


def cached_ema_files(models):
    from huggingface_hub import try_to_load_from_cache

    files = {}
    for name, (size, digest) in models.items():
        path = try_to_load_from_cache(EMA_REPO, name)
        if not valid_ema_file(path, size, digest):
            return None
        files[name] = path
    return files
