"""Local measurements for a single worker run. Stored on the device alongside the working files."""

import os
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar


active = ContextVar("production_measurements", default=None)


def record(**durations):
    current = active.get()
    if current is not None:
        for name, seconds in durations.items():
            current[name] = current.get(name, 0) + max(0, round(seconds * 1000))


@contextmanager
def measure(name):
    started = time.perf_counter()
    try:
        yield
    finally:
        record(**{name: time.perf_counter() - started})


def sample_resources(folder, memory):
    result = {}
    if ram := memory():
        result["system_ram_used_mib"] = (ram[0] - ram[1]) // 2**20
    for key, path in (("project_free_mib", folder), ("temp_free_mib", tempfile.gettempdir())):
        try:
            result[key] = shutil.disk_usage(path).free // 2**20
        except OSError:
            pass
    if os.name == "nt":
        try:
            values = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                    timeout=3, capture_output=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
            result["max_gpu_used_mib"] = max(map(int, values.stdout.splitlines()))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return result


class Measurements:
    def __init__(self, folder, memory, save):
        self.folder, self.memory, self.save = folder, memory, save
        self.stages = []
        self.attempts = []
        self.resources = {}
        self.totals = {}
        self.stop = threading.Event()

    def sample(self):
        while not self.stop.is_set():
            values = sample_resources(self.folder, self.memory)
            self.resources = {**self.resources, **{
                key: (min if "free" in key else max)(self.resources.get(key, value), value)
                for key, value in values.items()
            }}
            self.stop.wait(10)

    def begin_attempt(self):
        now = time.perf_counter()
        if self.attempts:
            self.attempts[-1]["elapsed_ms"] = round((now - self.attempt_start) * 1000)
        self.attempt_start = now
        self.attempts.append({"number": len(self.attempts) + 1})

    def retry_seconds(self, motion_scene=None):
        """A single retake should never be priced as a full production attempt."""
        if not self.attempts:
            return None
        now = time.perf_counter()
        current = [s for s in self.stages if s["attempt"] == len(self.attempts)]
        if isinstance(motion_scene, (tuple, list)) and motion_scene:
            # Recheck the whole preview and final edit but price only changed 3D renders.
            selected = tuple(f"Sahne {n} · " for n in motion_scene)
            post = False
            cost = 0
            for stage in current:
                label = stage["stage"]
                post |= label.startswith("Ses ve kurgu")
                if post or label.startswith(("Mekanik çekim", *selected)):
                    cost += stage.get("elapsed_ms", (now - self.since) * 1000) / 1000
            return cost or None
        if motion_scene:
            prefix = f"Sahne {motion_scene} · Hareket"
            costs = [s.get("elapsed_ms", (now - self.since) * 1000) / 1000
                     for s in current if s["stage"].startswith(prefix)]
            return sum(costs) or None
        if any(s["stage"].startswith("Senaryo ve çekim planı") for s in current):
            return now - self.attempt_start
        return None

    def stage(self, label, outcome="running"):
        now = time.perf_counter()
        if self.stages:
            self.stages[-1]["elapsed_ms"] = round((now - self.since) * 1000)
            self.stages[-1]["tools_ms"] = {k: v - self.baseline.get(k, 0) for k, v in self.totals.items()
                                          if v != self.baseline.get(k, 0)}
        if self.attempts:
            self.attempts[-1]["elapsed_ms"] = round((now - self.attempt_start) * 1000)
        if label:
            self.stages.append({"stage": label, "attempt": len(self.attempts)})
            self.baseline = self.totals.copy()
            self.since = now
        report = {"state": outcome, "elapsed_ms": round((now - self.started) * 1000),
                  "attempts": self.attempts, "stages": self.stages[-200:],
                  "tools_ms": self.totals, "samples": self.resources}
        try:
            self.save(self.folder / "metrics.json", report)
        except OSError:
            pass  # Diagnostics must not discard a completed film.

    @contextmanager
    def track(self):
        self.started = time.perf_counter()
        token = active.set(self.totals)
        watcher = threading.Thread(target=self.sample, daemon=True)
        try:
            watcher.start()
        except RuntimeError:
            watcher = None
        outcome = "stopped"
        try:
            self.stage("Hazırlık")
            yield
            outcome = "done"
        finally:
            self.stop.set()
            if watcher:
                watcher.join(timeout=3.5)
            active.reset(token)
            self.stage(None, outcome)
