"""Run the studio engine in a local subprocess with files for job recovery."""

import json
import importlib.util
import os
import shutil
import sys
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
if __package__:
    from .cuetocut_client import disk_key, read_json, write_local
else:
    from cuetocut_client import disk_key, read_json, write_local


def save(path, value):
    write_local(path, json.dumps(value, ensure_ascii=False, allow_nan=False).encode())


def concise(value, limit):
    value = value.strip()
    if len(value) <= limit:
        return value
    return value[:limit - 1].rsplit(" ", 1)[0].rstrip(".,;: ") + "…"


@contextmanager
def device_slot(root):
    with (root / "worker.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit(75) from None
        yield


def local_services(config):
    return all(urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")
               for url in (config.OLLAMA_URL, config.COMFY_URL))


class LocalProduction:
    def __init__(self, job, project_dir, status):
        self.job = job
        self.project_dir = project_dir
        self.status = status
        self.last_report = ""

    def inputs(self):
        from sahnevi.engine.production import note_scenes

        base = self.job["base"]
        previous = None
        notes = []
        if self.job["kind"] == "revise":
            base = disk_key(base)
            path = self.project_dir / "versions" / base / "receipt.json"
            if not path.is_file():
                raise ValueError("Önceki sürüm bu bilgisayarda bulunamadı. Arşivden geri yükle.")
            previous = json.loads(path.read_text(encoding="utf-8"))["manifest"]
            notes = note_scenes([
                {"channel": note.get("channel", "scene"), "start": note["start_ms"] / 1000, "end": note["end_ms"] / 1000,
                 "text": note["body"]}
                for note in self.job["comments"]
            ], previous)
        project = {
            "id": self.job["project"], "title": self.job["title"], "brief": self.job["topic"], "profile_id": self.job["channel"],
            "current_version": base, "motion": 8, "device_draft": True, **self.job["options"],
        }
        profile = {
            "id": self.job["channel"], "name": self.job["channel_name"], "concept": self.job["concept"],
            "language": self.job["language"], "examples": "", "platforms": "instagram,tiktok",
        }
        return project, profile, self.job.get("preferences", []), [], previous, notes

    def notify(self, stage, progress):
        from sahnevi import storage

        storage.require_space()
        save(self.status, {"state": "running", "stage": stage[:120], "progress": progress,
                           "error": self.last_report or None})

    def report(self, message):
        try:
            findings = json.loads(message)
        except ValueError:
            findings = None
        if isinstance(findings, list):
            details = [f"Sahne {item['scene']} — {item['detail']}" for item in findings[:3]
                       if isinstance(item, dict) and type(item.get("scene")) is int and item.get("detail")]
            if details:
                message = " · ".join(details)
        self.last_report = concise(message, 1000)
        if current := read_json(self.status):
            save(self.status, {**current, "error": self.last_report})

    def publish(self, out, final, manifest, checks, duration):
        if not checks or not all(check["passed"] for check in checks):
            raise ValueError("Kalite kontrolünden geçmeyen sürüm yayımlanamaz.")
        sources = list(dict.fromkeys(item.get("url") or item.get("source") for item in manifest["credits"]))
        summary = {
            "duration_ms": round(duration * 1000),
            "quality_passed": True,
            "script": " ".join(s["narration"] for s in manifest["story"]["shots"])[:1200],
            "quality": " · ".join(check["name"] for check in checks)[:450],
            "sources": [url for url in sources if isinstance(url, str) and url.startswith("https://")
                        and len(url) <= 350][:3],
        }
        for attribute, filename, limit in (
            ("cover_size", "cover.jpg", 5 * 1024**2), ("package_size", "publish.zip", 4 * 1024**3)
        ):
            file = out / filename
            if file.is_file() and 0 < (size := file.stat().st_size) <= limit:
                summary[attribute] = size
        save(out / "receipt.json", {"manifest": manifest, "checks": checks, "summary": summary})
        out.rename(final)


def run(path):
    os.environ["CUETOCUT_DEVICE_RUNTIME"] = "1"
    os.environ["STUDIO_DISABLE_CODEX"] = "1"
    status = path.with_name("status.json")
    local = None
    engine_job = None
    owns_slot = False
    complete = False
    try:
        from sahnevi import config, storage
        from sahnevi.engine.production import produce

        if not local_services(config):
            raise ValueError("Ollama ve ComfyUI bu bilgisayarda çalışmalı.")
        config.DATA.mkdir(parents=True, exist_ok=True)
        details = json.loads(path.read_text(encoding="utf-8"))
        job = details["job"]
        if job["kind"] == "ideas":
            from sahnevi.engine.editorial import propose

            save(status, {"state": "running", "stage": "Fikirler hazırlanıyor", "progress": 25})
            profile = {**{key: job[key] for key in ("concept", "language")}, "name": job["channel_name"]}
            with device_slot(config.DATA):
                suggestions = propose("ollama", profile, job["topic"], 3, job.get("history", []))
            limits = {"title": 100, "hook": 220, "angle": 260, "reason": 220}
            ideas = [{key: concise(item[key], size) for key, size in limits.items()} for item in suggestions]
            save(status, {"state": "done", "stage": "Fikirler hazır", "progress": 100, "ideas": ideas})
            return
        workspace = disk_key(details["scope"])
        project_id, job_id = disk_key(job["project"]), disk_key(job["id"])
        project_dir = config.project_dir(workspace, project_id)
        local = LocalProduction(job, project_dir, status)
        storage.require_space()
        final = project_dir / "versions" / job_id
        if (final / "receipt.json").is_file() and (final / "video.mp4").is_file():
            return
        if any(shutil.which(bin_name) is None for bin_name in ("ffmpeg", "ffprobe")):
            raise ValueError("Bu bilgisayarda FFmpeg ve FFprobe kurulmalı.")
        started = float(details["started"])
        engine_job = {
            "workspace": workspace, "project_id": project_id, "id": job_id, "kind": job["kind"],
            "provider": "ollama", "created": started, "started": time.time(),
            "elapsed": max(0, time.time() - started),
        }
        with device_slot(config.DATA):
            owns_slot = True
            produce(engine_job, local=local)
            complete = True
    except Exception as error:
        write_local(path.with_name("error.log"), traceback.format_exc(limit=18).encode())
        current = read_json(status) or {}
        useful = str(error) if isinstance(error, (ValueError, RuntimeError)) else (
            "Bu aşamada yerel üretim durdu. Tekrar dene veya cihazdaki hata kaydını incele."
        )
        info = [part for part in (current.get("stage"), useful, current.get("error")) if part]
        save(status, {
            "state": "failed", "stage": "Bilgisayarda işlem gerekiyor", "progress": current.get("progress", 0),
            "error": concise(" · ".join(info), 1400),
        })
    finally:
        if engine_job and owns_slot:
            from sahnevi.engine.comfy import release, yield_idle_gpu

            try:
                release(engine_job, interrupt=not complete)
                yield_idle_gpu()
            except (OSError, RuntimeError, ValueError):
                write_local(path.with_name("cleanup.log"), traceback.format_exc(limit=10).encode())


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        from sahnevi import config, storage
        from sahnevi.readiness import services

        if not local_services(config):
            print(json.dumps({"ready": False, "message": "Ollama ve ComfyUI bu bilgisayarda çalışmalı."}))
            raise SystemExit(0)
        tools = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
        voice = importlib.util.find_spec("ema_lightning")
        missing = ([", ".join(tools) + " kurulmalı"] if tools else []) + (["Türkçe ses modeli kurulmalı"] if not voice else [])
        config.DATA.mkdir(parents=True, exist_ok=True)
        if storage.free_bytes() < config.DISK_RESERVE:
            missing.append("Üretim için disk alanı aç")
        for service in services():
            if not service["ready"]:
                missing.append(service["name"] + ": " + service["detail"])
        print(json.dumps({"ready": not missing, "message": (" · ".join(missing)[:300] if missing else "Üretime hazır")}))
    elif len(sys.argv) == 3 and sys.argv[1] == "--cleanup":
        from sahnevi import config
        from sahnevi.engine.comfy import release, yield_idle_gpu

        details = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        job = details["job"]
        if local_services(config):
            release({"workspace": disk_key(details["scope"]), "project_id": disk_key(job["project"]),
                     "id": disk_key(job["id"])}, interrupt=True)
            yield_idle_gpu()
    else:
        run(Path(sys.argv[1]).resolve())
