"""Create identical, seek-free ZIP streams for hashing and uploading project media."""

import hashlib
import os
import re
import shutil
import stat
import subprocess
import zipfile


class ArchiveStream:
    def __init__(self, destination=None):
        self.destination = destination
        self.hash = hashlib.sha256()
        self.size = 0

    def tell(self):
        return self.size

    def write(self, data):
        if self.destination is not None:
            self.destination.write(data)
        self.hash.update(data)
        self.size += len(data)
        return len(data)

    def flush(self):
        if self.destination is not None:
            self.destination.flush()


VOICE_NAME = re.compile(r"[0-9a-f]{64}\.(?:wav|words\.json)")


def media_files(base, *, complete=False, voices=None):
    excluded = {".import-verified", ".restore-verified"}
    if not complete:
        excluded.add("staging")
    if linked(base):
        raise ValueError("Arşivde bağlantılı klasör bulunamaz.")

    def walk(folder):
        for item in sorted(folder.iterdir()):
            if folder == base and item.name in excluded:
                continue
            # Standard backups keep reusable speech, never unfinished scenes or model caches.
            if not complete and item.is_relative_to(base / "work"):
                if folder == base / "work" and item.name != "voice":
                    continue
                if folder == base / "work" / "voice" and (
                    not VOICE_NAME.fullmatch(item.name) or voices is not None and item.name not in voices
                ):
                    continue
            if linked(item):
                raise ValueError("Arşivde bağlantılı dosya bulunamaz.")
            if not complete and item in (base / "work", base / "work" / "voice") and not item.is_dir():
                continue
            if item.is_dir():
                if not complete and folder == base / "work" / "voice":
                    raise ValueError("Ses kaydı yerine klasör bulundu.")
                yield from walk(item)
            elif item.is_file():
                yield item
            else:
                raise ValueError("Arşivde okunamayan bir dosya var.")

    return list(walk(base))


def linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


class MemberDigestMismatch(ValueError):
    pass


def write_bundle(base, files, records, destination=None, *, expected_hashes=None):
    stream = ArchiveStream(destination)
    remaining = dict(expected_hashes or {})
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_STORED) as bundle:
        # Stable timestamp for the generated entry lets an interrupted upload resume by content ID.
        bundle.writestr(zipfile.ZipInfo("studio-records.json"), records)
        root = base.resolve()
        for path in files:
            if linked(path) or not path.resolve().is_relative_to(root):
                raise ValueError("Arşivde bağlantılı dosya bulunamaz.")
            relative = path.relative_to(base).as_posix()
            name = "media/" + relative
            expected = remaining.pop(relative, None)
            if expected is None:
                bundle.write(path, name)
                continue
            info = zipfile.ZipInfo.from_file(path, name)
            with path.open("rb") as source, bundle.open(info, "w") as member:
                output = ArchiveStream(member)
                shutil.copyfileobj(source, output)
            if output.hash.hexdigest() != expected:
                raise MemberDigestMismatch(relative)
        if remaining:
            raise MemberDigestMismatch(next(iter(remaining)))
    return stream.hash.hexdigest(), stream.size


def upload(executable, target, expected, base, files, records, *, config_path=None, env=None):
    digest, size = expected
    with subprocess.Popen(
        [
            executable,
            "rcat",
            target,
            "--size",
            str(size),
            "--retries",
            "1",
            "--contimeout",
            "15s",
            "--timeout",
            "2m",
            *(["--config", str(config_path)] if config_path else []),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    ) as proc:
        try:
            written = write_bundle(base, files, records, proc.stdin)
            proc.stdin.close()
            status = proc.wait(timeout=1800)
        except BaseException:
            proc.kill()
            raise
    if status or written != (digest, size):
        raise RuntimeError(
            "Arşiv akışı tamamlanamadı veya kaynak aktarım sırasında değişti. Yerel kopya korundu."
        )
