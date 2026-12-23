"""Job-local checkpoints. Only the editor and the review pass can resume here."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path

from . import channel_studio
from .media import digest


def _stamp(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


class ReviewStage:
    def __init__(self, base, job, local):
        self.base = base.resolve()
        if not job["id"] or Path(job["id"]).name != job["id"] or job["id"] == "..":
            raise ValueError("Geçersiz kurgu kimliği.")
        self.folder = base / "staging" / job["id"]
        self.record = self.folder / "finish.json"
        self.inputs = None
        self.mix = None
        self.cut = None
        self.encoded = None
        self.layout = None
        self.files = {}
        self.resuming = self.record.is_file()
        self.enabled = hasattr(local, "job")
        request = dict(getattr(local, "job", {}))
        if request.pop("generated_guide", False):
            request.pop("scene_guide", None)
        self.identity = _stamp([1, job["workspace"], job["project_id"], job["id"], job["provider"],
                                request, channel_studio.revision(), os.environ.get("CUETOCUT_CODEX_MODEL"),
                                os.environ.get("STUDIO_TR_VOICE")])

    def _relative(self, file):
        resolved = file.resolve()
        if os.name == "nt":
            # FFmpeg uses normal working directories, while device paths may have an extended prefix.
            def plain(path):
                name = str(path).removeprefix("\\\\?\\")
                return Path("\\\\" + name[4:] if name.startswith("UNC\\") else name)
            return plain(resolved).relative_to(plain(self.base)).as_posix()
        return resolved.relative_to(self.base).as_posix()

    def _file(self, name):
        file = (self.base / name).resolve()
        if self._relative(file) != name:
            raise ValueError("Kurgu dosyası bu projeye ait değil.")
        return file

    def _encode(self, value):
        if isinstance(value, Path):
            return {"__project_file__": self._relative(value)}
        raise TypeError(type(value).__name__)

    def _decode(self, value):
        if value.keys() == {"__project_file__"}:
            return self._file(value["__project_file__"])
        return value

    def _save(self, files=()):
        for file in files:
            self.files[self._relative(file)] = digest(file)
        body = dict(identity=self.identity, files=self.files, inputs=self.inputs, mix=self.mix,
                    cut=self.cut, encoded=self.encoded, layout=self.layout)
        payload = json.dumps(body, default=self._encode, ensure_ascii=False)
        temp = self.record.with_suffix(".tmp")
        temp.write_text(json.dumps([_stamp(payload), payload], ensure_ascii=False), encoding="utf-8")
        temp.replace(self.record)

    def load(self):
        try:
            checksum, payload = json.loads(self.record.read_bytes())
            if checksum != _stamp(payload):
                raise ValueError
            body = json.loads(payload, object_hook=self._decode)
            if body["identity"] != self.identity or not body["files"]:
                raise ValueError
            for name, expected in body["files"].items():
                if digest(self._file(name)) != expected:
                    raise ValueError
            self.files, self.inputs = body["files"], body["inputs"]
            self.mix, self.cut = body["mix"], body["cut"]
            self.encoded, self.layout = body["encoded"], body["layout"]
            if not (self.mix or self.cut):
                raise ValueError
        except (KeyError, TypeError, OSError, ValueError) as error:
            raise RuntimeError("Kayıtlı kurgu veya kanal ayarları değişti. Yeni çekim başlatılmadı.") from error

    def ready(self, mix):
        """All source shots, timed pictures and voice takes now exist."""
        # finish_mix adds effects, captions and sync results in place.
        self.mix = deepcopy(mix)
        files = [*mix["videos"], *mix["audios"]]
        if self.inputs["audio"]:
            files.append(self.inputs["audio"])
        for source in self.inputs["media"]:
            files.extend([source["path"], *source.get("layers", {}).values()])
        self._save(files)

    def rendered(self, video, layout):
        self.encoded = digest(video)
        self.files[self._relative(video)] = self.encoded
        self.layout = layout
        self._save()

    def assembled(self, scenes, observations, checks):
        self.cut = dict(scenes=scenes, observations=observations, checks=checks)
        self.mix = self.layout = None
        out = self.folder / "revision"
        # The mix files are not needed to review a verified export.
        self.files = {k: v for k, v in self.files.items() if not self._file(k).is_relative_to(
            (self.folder / "mix").resolve())}
        self._save([out / "video.mp4", out / "captions.srt", out / "cover.jpg",
                    *self.folder.glob("*.jpg"), *out.glob("scene-*.jpg")])
        shutil.rmtree(self.folder / "mix", ignore_errors=True)

    @contextmanager
    def editing(self):
        if not self.enabled:
            with tempfile.TemporaryDirectory(dir=self.folder.parent) as path:
                yield Path(path)
            return
        if self.folder.resolve() != self.base / "staging" / self.folder.name or self.folder.is_symlink():
            raise ValueError("Kurgu çalışma klasörü geçersiz.")
        owner = self.folder / ".cuetocut-edit"
        if self.folder.exists() and (not owner.is_file() or owner.read_text() != self.folder.name):
            raise RuntimeError("Kurgu çalışma klasörü bu işe ait değil.")
        if self.resuming:
            self.load()
        else:
            self.mix = self.cut = self.encoded = self.layout = None
            self.files.clear()
            # A crash before the first completed timeline has no resumable edit.
            if self.folder.is_dir():
                shutil.rmtree(self.folder)
            self.folder.mkdir()
            owner.write_text(self.folder.name)
        keep = False
        try:
            yield self.folder
        except (TimeoutError, subprocess.TimeoutExpired):
            # Preserve a completed timeline on the first timeout, not on a failed quality gate.
            keep = self.record.is_file() and not self.resuming
            raise
        finally:
            if not keep:
                shutil.rmtree(self.folder, ignore_errors=True)
