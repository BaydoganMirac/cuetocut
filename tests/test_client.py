"""Windows client regression tests without a Cloud service or installed AI models."""

import gc
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Queue
from unittest.mock import MagicMock, Mock, call, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen
from uuid import UUID, uuid4

import archives
import comfy_models
import storage_move
import cuetocut_client as desktop
from cuetocut_client import BLOCK, Client, CloudError, JobAgent, LocalPlayback, device_path, disk_key, explorer_path, support_report, write_local
from local_storage import (PRODUCTION_LOCATION, PRODUCTION_UNREADABLE, DeviceBusy, clean_staging, device_slot, estimated_archive_space,
                           production_location, select_production_location, storage_report)
import production_runner


def new_test_window(case, tk):
    # Collect Tcl objects on the UI thread, before the next test starts workers.
    case.addCleanup(gc.collect)
    return tk.Tk()


class ProductionCleanupTests(unittest.TestCase):
    def setUp(self):
        from cuetocut import config
        from cuetocut.engine import comfy

        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.comfy = comfy
        self.enterContext(patch("cuetocut.engine.metrics.sample_resources", return_value={}))
        self.config = config
        self.enterContext(patch.object(config, "DATA", self.root))
        self.enterContext(patch.object(config, "COMFY_URL", "http://127.0.0.1:8188"))
        self.runtime_device = self.enterContext(patch("cuetocut.readiness.comfy_device", return_value=None))
        self.enterContext(patch.dict(os.environ))
        self.job = {"workspace": "workspace", "project_id": "project", "id": "job"}
        self.work = config.project_dir("workspace", "project") / "work"
        self.work.mkdir(parents=True)

    @staticmethod
    def queue(running=(), pending=()):
        def items(jobs):
            return [[0, prompt, {}, {"client_id": client}, []] for prompt, client in jobs]

        return json.dumps({"queue_running": items(running), "queue_pending": items(pending)}).encode()

    def test_cleanup_only_removes_unchanged_outputs_of_the_current_job(self):
        output = self.root / "outputs"
        receipt = self.comfy.StudioComfy(self.work, self.job["id"])
        with patch.dict(os.environ, {"STUDIO_COMFY_OUTPUT_DIR": str(output)}):
            files = []
            for name in ("cuetocut/job/a.png", "cuetocut/other/b.png", "cuetocut/job/c.png"):
                file = output / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(b"temporary")
                receipt.record(kind="output", name=name, sha=self.comfy.digest(file))
                files.append(file)
            files[2].write_bytes(b"updated")
            self.comfy.release(self.job)
            self.assertFalse(files[0].exists())
            self.assertEqual(files[1].read_bytes(), b"temporary")
            self.assertEqual(files[2].read_bytes(), b"updated")

    def test_pending_cleanup_preserves_inputs_until_owned_prompt_stops(self):
        input_dir = self.root / "inputs"
        input_dir.mkdir()
        image = input_dir / ("cuetocut_" + "1" * 32 + ".png")
        image.write_bytes(b"temporary input")
        os.environ["STUDIO_COMFY_INPUT_DIR"] = str(input_dir)
        receipt = self.comfy.StudioComfy(self.work, "job")
        receipt.record(client="submitted-without-response")
        receipt.record(prompt="old-receipt")
        receipt.record(kind="input", name=image.name, sha=self.comfy.digest(image))
        other = ("other-job", "other-client")
        active = ("running", "submitted-without-response")
        waiting = ("old-receipt", "")
        before = self.queue([active], [waiting, other])
        stopping = self.queue([active], [other])
        with (patch.object(self.comfy, "cleanup_client") as transport, patch.object(self.comfy.time, "sleep")):
            request = transport.return_value.request
            request.side_effect = [before, b"", stopping, b"", stopping, stopping, stopping, stopping]
            with self.assertRaises(self.comfy.CleanupPending):
                self.comfy.release(self.job, interrupt=True)
            self.assertTrue(image.is_file())
            self.assertTrue(receipt.receipt.is_file())
            mutations = [sent for sent in request.call_args_list if len(sent.args) == 2]
            self.assertEqual(mutations, [call("/queue", b'{"delete": ["old-receipt"]}'),
                                         call("/api/jobs/running/cancel", b"{}")])
            request.side_effect = None
            request.return_value = self.queue([other])
            self.comfy.release(self.job, interrupt=True)
        self.assertFalse(image.exists())
        self.assertFalse(receipt.receipt.exists())

    def test_small_device_tiles_only_the_wan_decode_step(self):
        from cuetocut.engine.wan import wan_workflow
        def graph():
            return wan_workflow("test.png", "A cloud drifts", 1, "test", (480, 832))
        with patch.dict(os.environ, {}), patch.object(production_runner, "physical_memory") as memory:
            os.environ.pop("CUETOCUT_TILED_VIDEO", None)
            memory.return_value = (32 * 1024**3, 18 * 1024**3)
            production_runner.configure_review_device()
            large = graph()
            memory.return_value = (16 * 1024**3, 6 * 1024**3)
            production_runner.configure_review_device()
            small = graph()
            self.assertEqual(large.pop("10")["class_type"], "VAEDecode")
            tiled = small.pop("10")
            self.assertEqual(tiled["class_type"], "VAEDecodeTiled")
            self.assertEqual(small, large)
            self.assertEqual(tiled["inputs"]["samples"], ["9", 0])
            self.assertLess(tiled["inputs"]["temporal_size"], small["8"]["inputs"]["length"])
            self.assertGreater(tiled["inputs"]["temporal_overlap"], 0)

    def test_small_pc_splits_vision_without_moving_the_screenwriter(self):
        from cuetocut.engine import providers
        with patch.dict(os.environ, {}), patch.object(production_runner, "physical_memory") as memory:
            os.environ.pop("CUETOCUT_SPLIT_REVIEW", None)
            os.environ["STUDIO_OLLAMA_MODEL"] = "qwen3.5:4b"
            os.environ["STUDIO_OLLAMA_CPU"] = "0"
            memory.return_value = (16 * 1024**3, 2 * 1024**3)
            production_runner.configure_review_device()
            self.assertNotIn("CUETOCUT_SPLIT_REVIEW", os.environ)
            del os.environ["STUDIO_OLLAMA_CPU"]
            memory.return_value = (32 * 1024**3, 20 * 1024**3)
            production_runner.configure_review_device()
            self.assertNotIn("CUETOCUT_SPLIT_REVIEW", os.environ)
            memory.return_value = (16 * 1024**3, 2 * 1024**3)
            production_runner.configure_review_device()
            frame = self.work / "frame"
            frame.write_bytes(b"image")
            with patch.object(providers, "build_opener") as opener:
                send = opener.return_value.open
                send.side_effect = InterruptedError
                for images in ([frame], []):
                    with self.assertRaises(providers.ProviderUnavailable):
                        providers.ollama("Review", {}, images)
                    options = json.loads(send.call_args.args[0].data)["options"]
                    self.assertEqual(options.get("num_gpu"), 20 if images else None)

    def test_local_review_waits_for_idle_renderer_and_leaves_other_jobs_alone(self):
        with patch.object(self.comfy, "cleanup_client") as transport, patch.object(self.comfy.time, "sleep"):
            request = transport.return_value.request
            request.side_effect = [self.queue(), b"", b'{"devices":[{"torch_vram_total":2900000000}]}',
                                   b'{"devices":[{"torch_vram_total":0}]}']
            self.comfy.yield_idle_gpu(wait=True)
            self.assertEqual([c.args[0] for c in request.call_args_list], ["/queue", "/free", "/system_stats", "/system_stats"])
            request.reset_mock()
            request.side_effect = [self.queue(pending=[("other", "elsewhere")])]
            self.comfy.yield_idle_gpu(wait=True)
            request.assert_called_once_with("/queue")

    def test_older_comfy_waits_without_sending_a_global_interrupt(self):
        receipt = self.comfy.StudioComfy(self.work, "job")
        receipt.record(prompt="own")
        active = self.queue([("own", "client")])
        unavailable = RuntimeError("No targeted cancellation")
        unavailable.__cause__ = HTTPError("http://127.0.0.1:8188/api/jobs/own/cancel", 404, "Missing", {}, None)
        with (patch.object(self.comfy, "cleanup_client") as transport, patch.object(self.comfy.time, "sleep")):
            request = transport.return_value.request
            request.side_effect = [active, unavailable, active, self.queue()]
            self.comfy.release(self.job, interrupt=True)
            self.assertEqual(request.call_args_list, [call("/queue"), call("/api/jobs/own/cancel", b"{}"),
                                                      call("/queue"), call("/queue")])
        self.assertFalse(receipt.receipt.exists())

    def test_queue_failure_keeps_ownership_and_never_yields_gpu(self):
        receipt = self.comfy.StudioComfy(self.work, "job")
        receipt.record(prompt="own")
        definition = self.work / "job.json"
        with (patch.object(self.comfy, "cleanup_client") as transport, patch.object(self.comfy, "yield_idle_gpu") as idle):
            request = transport.return_value.request
            request.return_value = b'{"queue_running": []}'
            production_runner.cleanup_gpu(definition, self.job, interrupt=True)
            idle.assert_not_called()
        self.assertTrue(receipt.receipt.is_file())
        self.assertIn("kuyruk yanıtı okunamadı", definition.with_name("cleanup.log").read_text(encoding="utf-8"))

    def test_stopped_job_cleanup_only_needs_comfy_and_holds_the_device_slot(self):
        definition = self.root / "job.json"
        scope, project, job_id = (str(uuid4()) for _ in range(3))
        production_runner.save(definition, {"scope": scope, "job": {"project": project, "id": job_id}})

        def release(*_args, **_kwargs):
            with self.assertRaises(DeviceBusy), device_slot(self.root):
                self.fail("Device slot was released before cleanup")

        with (patch.object(self.config, "OLLAMA_URL", "http://192.0.2.10:11434"),
              patch.object(self.comfy, "release", side_effect=release) as cleanup,
              patch.object(self.comfy, "yield_idle_gpu") as idle):
            with device_slot(self.root):
                production_runner.cleanup_stopped_job(definition)
                cleanup.assert_not_called()
            production_runner.cleanup_stopped_job(definition)
            cleanup.assert_called_once_with({"workspace": disk_key(scope), "project_id": disk_key(project),
                                             "id": disk_key(job_id)}, interrupt=True)
            idle.assert_called_once_with(strict=True)

    def test_idle_worker_retries_pending_visual_cleanup_after_restart(self):
        playback = LocalPlayback(Client("http://127.0.0.1:8765"), self.root / "index.json")
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "revise"}
        first = JobAgent(playback, threading.Event())
        state, _ = first.job_paths(job)
        definition = state / "job.json"
        pending = state / "comfy-cleanup.json"
        endpoint = "http://127.0.0.1:9191"
        production_runner.save(definition, {"job": job, "scope": first.scope})
        production_runner.save(pending, {"endpoint": endpoint})
        original = {"workspace": disk_key(first.scope), "project_id": disk_key(job["project"]),
                    "id": disk_key(job["id"])}

        restarted = JobAgent(playback, threading.Event())
        restarted.comfy_endpoint = "http://127.0.0.1:8288"
        self.enterContext(patch.object(restarted.stop, "wait", side_effect=lambda _timeout: restarted.stop.set()))
        request = Mock()
        request.side_effect = [self.queue(), b""]

        def cleanup_process(args, **options):
            self.assertEqual(args[-2:], ["--cleanup", str(definition)])
            self.assertEqual(options["env"]["STUDIO_COMFY_URL"], endpoint)
            with patch.object(self.config, "COMFY_URL", endpoint):
                production_runner.cleanup_stopped_job(definition)

        with (patch.object(self.config, "DATA", restarted.data), patch.object(subprocess, "run", side_effect=cleanup_process) as runner,
              patch.object(self.comfy, "release", wraps=self.comfy.release) as release,
              patch.object(self.comfy, "cleanup_client", return_value=Mock(request=request))):
            restarted.serve()

        runner.assert_called_once()
        release.assert_called_once_with(original, interrupt=True)
        self.assertEqual(request.call_args_list, [call("/queue"), call("/free", b'{"unload_models":true,"free_memory":true}')])
        self.assertFalse(pending.exists())
        self.assertTrue(restarted.recheck.is_set())

    def test_visual_cleanup_keeps_a_pending_record_if_memory_release_fails(self):
        from cuetocut import storage

        definition = self.root / "job.json"
        marker = definition.with_name(desktop.VISUAL_CLEANUP_PENDING)
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        production_runner.save(definition, {"job": job, "scope": str(uuid4()), "started": time.time()})
        endpoint = "http://127.0.0.1:8188"

        def produce(_job, *, local):
            self.assertEqual(production_runner.read_json(marker), {"endpoint": endpoint})

        with (patch.object(self.config, "OLLAMA_URL", "http://127.0.0.1:11434"),
              patch.object(storage, "require_space"), patch.object(production_runner.shutil, "which", return_value="found"),
              patch.dict(sys.modules, {"cuetocut.engine.production": Mock(produce=produce)}),
              patch.object(self.comfy, "cleanup_client") as client):
            request = client.return_value.request
            request.side_effect = [self.queue(), OSError("ComfyUI connection dropped")]
            production_runner.run(definition)
            self.assertEqual(production_runner.read_json(marker), {"endpoint": endpoint})
            self.assertTrue(definition.with_name("cleanup.log").is_file())

            request.reset_mock()
            with patch.object(self.config, "COMFY_URL", "http://127.0.0.1:8288"):
                production_runner.cleanup_stopped_job(definition)
                production_runner.run(definition)
            request.assert_not_called()
            self.assertTrue(marker.is_file())
            stopped = production_runner.read_json(definition.with_name("status.json"))
            self.assertEqual(stopped["state"], "failed")
            self.assertIn("ComfyUI bağlantısı değişti.", stopped["error"])

            request.side_effect = [self.queue(running=[("other-job", "other-client")])]
            production_runner.cleanup_stopped_job(definition)
            request.assert_called_once_with("/queue")
            self.assertFalse(marker.exists())
            self.assertFalse(definition.with_name("cleanup.log").exists())

    def test_resume_reports_wait_and_produces_only_after_previous_prompt_stops(self):
        client = Client("http://127.0.0.1:8765")
        agent = JobAgent(LocalPlayback(client, self.root / "index.json"), threading.Event())
        agent.send = Mock()
        agent.python = Mock(return_value=sys.executable)
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        definition = agent.job_paths(job)[0] / "job.json"
        status = definition.with_name("status.json")
        stage = "Önceki görsel işlemin durması bekleniyor."
        sequence = []

        def release(_job, *, interrupt):
            with self.assertRaises(DeviceBusy), device_slot(self.root):
                self.fail("Device slot was released during cleanup")
            sequence.append(interrupt)
            if len(sequence) == 1:
                raise self.comfy.CleanupPending(stage)

        def local_process(args, **_kwargs):
            try:
                production_runner.run(Path(args[-1]))
            except SystemExit as error:
                return Mock(returncode=error.code, poll=Mock(return_value=error.code))
            return Mock(returncode=0, poll=Mock(return_value=0))

        def produce(_job, *, local):
            sequence.append("produce")
            production_runner.save(local.status, {"state": "running", "stage": "Hazırlanıyor", "progress": 20})

        with (patch.object(self.config, "OLLAMA_URL", "http://127.0.0.1:11434"),
              patch.dict(sys.modules, {"cuetocut.engine.production": Mock(produce=produce)}),
              patch.object(production_runner.shutil, "which", return_value="found"),
              patch.object(self.comfy, "release", side_effect=release), patch.object(self.comfy, "yield_idle_gpu"),
              patch.object(subprocess, "Popen", side_effect=local_process)):
            agent.execute(job)
            self.assertEqual(sequence, [True])
            self.assertEqual(agent.message, stage)
            self.assertEqual(agent.send.call_args.args[2]["stage"], stage)
            self.assertEqual(json.loads(status.read_bytes())["state"], "running")
            production_runner.run(definition)
        self.assertEqual(sequence, [True, True, "produce", False])

    def test_source_search_failure_reaches_cloud_without_changing_the_job_body(self):
        from cuetocut import storage
        from cuetocut.engine.research import MissingOriginal

        client = Client("http://127.0.0.1:8765")
        agent = JobAgent(LocalPlayback(client, self.root / "index.json"), threading.Event())
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "revise"}
        definition = agent.job_paths(job)[0] / "job.json"
        definition.parent.mkdir(parents=True, exist_ok=True)
        definition.write_text(json.dumps({"job": job, "scope": agent.scope, "started": 0}), encoding="utf-8")
        failure = MissingOriginal(2, {"commons_check": "partial", "google_images": {"state": "quota"},
                                      "counts": {"commons": {"candidates": 3, "wrong_type": 3}},
                                      "video_catalogs": [{"name": "YouTube", "state": "authorization"}]})
        steps = ["Sahne planı hazırlanıyor", "Sahne 2 · Görüntü aranıyor"]

        def produce(_job, *, local):
            for step in steps:
                local.notify(step, 30)
            raise failure

        producer = Mock(produce=produce)
        with (patch.dict(sys.modules, {"cuetocut.engine.production": producer}),
              patch.object(production_runner, "local_services", return_value=True),
              patch.object(production_runner.shutil, "which", return_value="found"),
              patch.object(storage, "require_space"), patch.object(self.comfy, "release"),
              patch.object(self.comfy, "yield_idle_gpu"), patch.object(client, "request") as request):
            production_runner.run(definition)
            agent.execute(job, result_only=True)
            legacy_headers = request.call_args.args[-1]
            agent.source_diagnostics = True
            agent.source_counts = True
            agent.execute(job, result_only=True)
        method, path, payload, headers = request.call_args.args
        self.assertEqual((method, path), ("PUT", f"/api/v1/jobs/{job['id']}"))
        body = json.loads(payload)
        self.assertEqual(body["state"], "failed")
        self.assertIn("2. sahne", body["error"])
        self.assertIn("arama kotası", body["error"])
        self.assertNotIn("source_report", body)
        self.assertNotIn("recent_stages", body)
        self.assertEqual(production_runner.read_json(definition.with_name("status.json"))["recent_stages"], steps)
        self.assertEqual(json.loads(headers["X-CueToCut-Failure-Report"]), {"recent_stages": steps})
        self.assertTrue(legacy_headers["X-CueToCut-Failure-Report"].isascii())
        self.assertEqual(json.loads(legacy_headers["X-CueToCut-Source-Report"]), {
            "scene": 2, "checks": {"commons": "partial", "google_images": "unavailable", "youtube": "unavailable"},
        })
        self.assertEqual(json.loads(headers["X-CueToCut-Source-Report"]), failure.source_report)

    def test_stopped_quality_report_keeps_the_blocking_scenes_in_the_cloud_update(self):
        from cuetocut import storage
        from cuetocut.engine.quality import QualityFailure

        client = Client("http://127.0.0.1:8765")
        agent = JobAgent(LocalPlayback(client, self.root / "index.json"), threading.Event())
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "revise"}
        definition = agent.job_paths(job)[0] / "job.json"
        write_local(definition, json.dumps({"job": job, "scope": agent.scope, "started": time.time()}).encode())
        first = {"scene": 1, "category": "continuity", "severity": "blocking", "detail": "Nesne değişti."}
        motion = {**first, "category": "motion", "detail": "4.5–8.0 sn aralığında görüntü sabit kaldı."}
        sound = {**first, "scene": 4, "category": "sound", "detail": "Anlatım müziğin altında kalıyor."}
        findings = [
            {**first, "severity": "note", "detail": "Renk tercihi."}, first, first, motion,
            {**first, "scene": 0, "category": "accuracy", "detail": "İddianın kaynağı eksik."}, sound,
            {**first, "scene": 2, "category": "captions", "detail": "Altyazı kesildi."},
        ]
        message = json.dumps(findings, ensure_ascii=False)
        expected = [
            "Sahne 1 — Nesne değişti.", "Video geneli — İddianın kaynağı eksik.",
            "Sahne 4 — Anlatım müziğin altında kalıyor.", "Sahne 2 — Altyazı kesildi.",
            "Sahne 1 — 4.5–8.0 sn aralığında görüntü sabit kaldı.",
        ]

        def produce(_job, *, local):
            local.notify("Kalite denetimi", 85)
            local.report(message)
            running = production_runner.read_json(definition.with_name("status.json"))
            self.assertEqual(running["error"].splitlines(), expected)
            raise QualityFailure(message)

        with (patch.dict(sys.modules, {"cuetocut.engine.production": Mock(produce=produce)}),
              patch.object(production_runner, "local_services", return_value=True),
              patch.object(production_runner.shutil, "which", return_value="found"),
              patch.object(storage, "require_space"), patch.object(self.comfy, "release"),
              patch.object(self.comfy, "yield_idle_gpu"), patch.object(client, "request") as request):
            production_runner.run(definition)
            agent.execute(job, result_only=True)
        _, _, payload, headers = request.call_args.args
        body = json.loads(payload)
        self.assertEqual((body["state"], body["progress"]), ("failed", 85))
        self.assertEqual(body["error"], "Kalite denetimi · " + "\n".join(expected))
        self.assertNotIn("video", body)
        self.assertEqual(headers["X-CueToCut-Quality-Findings"], "accuracy,captions,continuity,sound,visual")

    @unittest.skipUnless(os.name == "nt", "Windows production profile")
    def test_worker_does_not_probe_or_interrupt_comfy_for_existing_assets(self):
        from cuetocut import storage
        definition = self.root / "job.json"
        self.runtime_device.return_value = {"type": "cpu"}
        for kind in ("produce", "revise", "sources"):
            job = {"id":str(uuid4()), "project":str(uuid4()), "kind":kind, "comments":[{"channel":"captions"}]}
            details = dict(job=job, scope=str(uuid4()), started=time.time(), existing_only=kind=="produce")
            if kind == "sources":
                job.update(kind="produce", options={"genre": "factual", "style": "technical"})
                details["sources_only"] = True
            definition.write_text(json.dumps(details), encoding="utf-8")
            producer = Mock()
            with (patch.dict(sys.modules, {"cuetocut.engine.production":Mock(produce=producer)}),
                  patch("cuetocut.readiness.local_endpoint",return_value=True), patch.object(storage,"require_space"),
                  patch.object(production_runner.shutil,"which",return_value="tool"),
                  patch.object(self.comfy,"release") as release, patch.object(self.comfy,"yield_idle_gpu") as idle):
                production_runner.run(definition)
                production_runner.cleanup_stopped_job(definition)
            producer.assert_called_once()
            self.assertEqual(producer.call_args.kwargs["local"].existing_only, kind != "sources")
            self.assertEqual(producer.call_args.kwargs["local"].sources_only, kind == "sources")
            self.runtime_device.assert_not_called()
            release.assert_not_called()
            idle.assert_not_called()

    def test_worker_rechecks_comfy_device_before_starting_a_video(self):
        from cuetocut import storage

        definition = self.root / "job.json"
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        definition.write_text(json.dumps({"job": job, "scope": str(uuid4()), "started": 0}), encoding="utf-8")
        self.runtime_device.return_value = {"type": "cpu"}
        producer = Mock()
        with (patch.dict(sys.modules, {"cuetocut.engine.production": Mock(produce=producer)}),
              patch.object(production_runner, "local_services", return_value=True), patch.object(storage, "require_space"),
              patch.object(self.comfy, "release") as release):
            production_runner.run(definition)
        stopped = json.loads((self.root / "status.json").read_bytes())
        self.assertEqual(stopped["state"], "failed")
        self.assertIn("işlemci modunda", stopped["error"])
        release.assert_not_called()
        producer.assert_not_called()


class WindowsReleaseTests(unittest.TestCase):
    def test_pairing_works_at_small_and_large_widths_without_contacting_cloud(self):
        import tkinter as tk
        from tkinter import ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        failures = []
        window.report_callback_exception = lambda _, err, trace: failures.append(err.with_traceback(trace))

        def widgets(parent):
            for item in parent.winfo_children():
                yield item
                yield from widgets(item)

        def check():
            for size in ("560x570", "1180x788", "760x610"):
                window.geometry(size)
                window.update_idletasks()
                buttons = {w.cget("text"): w for w in widgets(window) if isinstance(w, ttk.Button) and w.winfo_ismapped()}
                self.assertNotIn("Klipler", buttons)
                self.assertIn("Tarayıcıdan kod al", buttons)
                code = next(w for w in widgets(window) if isinstance(w, ttk.Entry) and w.winfo_ismapped())
                code.delete(0, "end")
                self.assertTrue(buttons["Cihazı bağla"].instate(["disabled"]))
                code.insert(0, "ABCD-EFGH-2345")
                self.assertFalse(buttons["Cihazı bağla"].instate(["disabled"]))
                self.assertLessEqual(code.winfo_rootx()+code.winfo_width(), window.winfo_rootx()+window.winfo_width())
            window.after_cancel(timeout)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        window.after(200, check)
        timeout = window.after(5000, lambda: window.tk.eval(window.protocol("WM_DELETE_WINDOW")))
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=None),
              patch.object(Client, "request", side_effect=AssertionError("Unexpected Cloud request"))):
            desktop.run()
        if failures:
            raise failures[0]

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_install_handoff_can_wait_cancel_and_recheck_the_package(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = root / "CueToCut-Setup-0.2.88-x64.exe"
        # Windows rejects a text file renamed to .exe even when its checksum matches.
        # Exercise the real trust check on a PE file without launching it.
        contents = Path(sys.executable).read_bytes()
        package.write_bytes(contents)
        release = desktop.WindowsRelease("0.2.88", "", "", "", package.name, len(contents),
                                         hashlib.sha256(contents).hexdigest())
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        workers, failures = [], []
        window.report_callback_exception = lambda _kind, error, _traceback: failures.append(error)
        finished = threading.Event()

        def serve(worker):
            workers.append(worker)
            while not worker.stop.wait(0.02):
                if worker.update_wait.is_set() and finished.is_set():
                    worker.update_idle.set()
                else:
                    worker.update_idle.clear()

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        def change_package():
            self.assertTrue(workers[0].update_wait.is_set())
            self.assertFalse(workers[0].stop.is_set())
            reveal.assert_not_called()
            package.write_bytes(b"x" * len(contents))
            finished.set()

        def expect_problem():
            return any(isinstance(widget, tk.Label) and "içeriği yayımlanan paketle eşleşmiyor" in widget.cget("text")
                       for widget in widgets(window))

        def restore_package():
            self.assertFalse(workers[0].update_wait.is_set())
            self.assertFalse(workers[0].stop.is_set())
            reveal.assert_not_called()
            package.write_bytes(contents)

        actions = [
            ("Sürüm ve güncelleme", lambda: bool(workers), None),
            ("Güncellemeyi denetle", lambda: True, None),
            ("İndirilen dosyayı doğrula", lambda: True, None),
            ("Kurulum için kapat", lambda: True, None),
            ("Beklemeyi durdur", lambda: workers[0].update_wait.is_set(), None),
            ("Kurulum için kapat", lambda: not workers[0].update_wait.is_set(), None),
            ("Beklemeyi durdur", lambda: True, change_package),
            ("İndirilen dosyayı doğrula", expect_problem, restore_package),
            ("İndirilen dosyayı doğrula", lambda: True, None),
            ("Kurulum için kapat", lambda: True, None),
        ]
        deadline = time.monotonic() + 12

        def drive():
            try:
                if actions:
                    caption, ready, callback = actions[0]
                    button = next((widget for widget in widgets(window) if isinstance(widget, ttk.Button)
                                   and widget.cget("text") == caption and widget.instate(("!disabled",))), None)
                    if button is not None and ready():
                        actions.pop(0)
                        if callback:
                            callback()
                        else:
                            button.invoke()
                self.assertLess(time.monotonic(), deadline, actions[0][0] if actions else "closing")
                window.after(40, drive)
            except Exception as error:
                failures.append(error)
                window.destroy()

        window.after(50, drive)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(filedialog, "askopenfilename", return_value=str(package)),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(desktop, "latest_windows_release", return_value=release),
              patch.object(desktop, "installed_executable", return_value=root / "CueToCut.exe"),
              patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
              patch.object(JobAgent, "serve", serve), patch.object(os, "startfile") as reveal):
            desktop.run()
        if failures:
            raise failures[0]
        self.assertFalse(actions)
        self.assertTrue(workers[0].stop.is_set())
        reveal.assert_called_once_with(explorer_path(root))

    def test_selects_the_newest_published_package_for_each_edition(self):
        def release(version, editions, **fields):
            assets = []
            for edition in editions:
                filename = (f"CueToCut-Setup-{version}-x64.exe" if edition == "setup"
                            else f"CueToCut-Portable-{version}-x64.zip")
                assets.append({"name": filename, "state": "uploaded", "size": 50, "digest": "sha256:" + "A" * 64,
                               "browser_download_url": "https://example.org/untrusted"})
                assets.append({"name": filename + ".sha256", "state": "uploaded", "size": 100})
            return {"tag_name": f"v{version}-preview", "draft": False, "prerelease": True,
                    "html_url": "https://example.org/untrusted", "assets": assets, **fields}

        incomplete = release("0.3.0", ["setup"])
        incomplete["assets"][1]["state"] = "starter"
        missing_digest = release("0.3.1", ["setup", "portable"])
        missing_digest["assets"][0]["digest"] = None
        missing_digest["assets"][2]["digest"] = "sha256:not-ready"
        empty_checksum = release("0.3.2", ["setup", "portable"])
        empty_checksum["assets"][1]["size"] = 0
        empty_checksum["assets"][3]["size"] = 0
        fixtures = [release("0.2.9", ["setup", "portable"]), incomplete, missing_digest, empty_checksum,
                    release("0.2.39", ["setup"], body_text=" Arşiv onayı korunur.\n"),
                    release("1.0.0", ["setup", "portable"], draft=True, body_text="Draft release"),
                    release("0.2.38", ["setup", "portable"], body_text=None)]
        with patch.object(desktop.http.client, "HTTPSConnection") as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(fixtures).encode()
            setup = desktop.latest_windows_release(portable=False)
            self.assertEqual((setup.version, setup.page, setup.notes),
                             ("0.2.39", desktop.RELEASES_PAGE + "/tag/v0.2.39-preview", "Arşiv onayı korunur."))
            self.assertEqual(setup.filename, "CueToCut-Setup-0.2.39-x64.exe")
            self.assertEqual(setup.download, desktop.RELEASES_PAGE + "/download/v0.2.39-preview/" + setup.filename)
            self.assertEqual((setup.size, setup.sha256), (50, "a" * 64))
            portable = desktop.latest_windows_release(portable=True)
            self.assertEqual((portable.version, portable.page, portable.notes),
                             ("0.2.38", desktop.RELEASES_PAGE + "/tag/v0.2.38-preview", ""))
            self.assertEqual(portable.filename, "CueToCut-Portable-0.2.38-x64.zip")
            previous = desktop.latest_windows_release(portable=False, before="0.2.39")
            self.assertEqual(previous.version, "0.2.38")
            request = connection.request.call_args
            self.assertTrue(request.args[1].startswith("/repos/BaydoganMirac/cuetocut/releases?"))
            self.assertEqual(request.kwargs["headers"]["Accept"], "application/vnd.github.text+json")
            self.assertNotIn("Authorization", request.kwargs["headers"])
            self.assertEqual(connection.close.call_count, 3)

    def test_windows_signature_is_independent_of_the_release_checksum(self):
        name = Path("CueToCut $test [1].exe")
        with patch.object(desktop.subprocess,"run") as check:
            self.assertFalse(desktop.windows_publisher_check(Path("preview.zip"))[1])
            check.assert_not_called()
            for status, expected in [(b"NotSigned",False),(b"Valid",True)]:
                check.return_value.stdout = status
                self.assertIs(desktop.windows_publisher_check(name)[1],expected)
                args = check.call_args
                self.assertEqual(args.kwargs["env"]["CUETOCUT_SETUP_CHECK"],str(name.resolve()))
                self.assertNotIn(name.name,args.args[0][-1])
                self.assertIn("-LiteralPath",args.args[0][-1])
            for status in (b"HashMismatch",b"NotTrusted",b"UnknownError",b""):
                check.return_value.stdout = status
                with self.assertRaises(CloudError):
                    desktop.windows_publisher_check(name)
            check.side_effect = OSError()
            with self.assertRaises(CloudError):
                desktop.windows_publisher_check(name)

    def test_checks_a_local_package_against_published_bytes(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = folder / "CueToCut-Portable.zip"
        payload = b"Windows release fixture"
        release = desktop.WindowsRelease("0.2.53", "", "", "", package.name, len(payload),
                                         hashlib.sha256(payload).hexdigest())
        package.write_bytes(payload)
        desktop.verify_windows_package(package, release)
        package.write_bytes(payload[:-1])
        with self.assertRaisesRegex(CloudError, "boyutu yayımlanan paketle eşleşmiyor"):
            desktop.verify_windows_package(package, release)
        package.write_bytes(payload.swapcase())
        with self.assertRaisesRegex(CloudError, "içeriği yayımlanan paketle eşleşmiyor"):
            desktop.verify_windows_package(package, release)
        with self.assertRaisesRegex(CloudError, "Dosya okunamadı"):
            desktop.verify_windows_package(folder / "missing.zip", release)
        unknown = desktop.WindowsRelease("0.2.53", "", "", "", package.name, None, None)
        with self.assertRaisesRegex(CloudError, "doğrulama bilgisi bulunamadı"):
            desktop.verify_windows_package(package, unknown)

    def test_release_lookup_reports_network_and_incomplete_response(self):
        with patch.object(desktop.http.client, "HTTPSConnection") as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.read.return_value = b'["invalid"]'
            with self.assertRaisesRegex(CloudError, "uygun bir Windows"):
                desktop.latest_windows_release(portable=False)
            response.read.side_effect = OSError("fixture network error")
            with self.assertRaisesRegex(CloudError, "bağlantını kontrol"):
                desktop.latest_windows_release(portable=True)
            self.assertEqual(connection.close.call_count, 2)

    def test_downloads_verified_package_and_keeps_windows_download_origin(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        payload = b"Windows release fixture"
        name = "CueToCut-Setup-0.2.61-x64.exe"
        url = desktop.RELEASES_PAGE + "/download/v0.2.61-preview/" + name
        release = desktop.WindowsRelease("0.2.61", "", "", url, name, len(payload), hashlib.sha256(payload).hexdigest())
        downloader = sys.modules[desktop.download_checked.__module__]
        progress = Mock()
        with patch.object(downloader, "urlopen", return_value=io.BytesIO(payload)) as fetch:
            saved = desktop.download_windows_package(folder, release, progress, lambda: False)
        fetch.assert_called_once_with(url, timeout=25)
        self.assertEqual(saved, folder / name)
        desktop.verify_windows_package(saved, release)
        progress.assert_called_with(len(payload), len(payload), True)
        self.assertEqual(list(folder.iterdir()), [saved])
        if os.name == "nt":
            marker = Path(str(saved) + ":Zone.Identifier").read_text(encoding="ascii")
            self.assertIn("ZoneId=3\n", marker)
            self.assertIn("HostUrl=" + url, marker)

    def test_interrupted_or_unverified_download_leaves_no_visible_package(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        payload = b"Windows release fixture"
        name = "CueToCut-Portable-0.2.61-x64.zip"
        release = desktop.WindowsRelease("0.2.61", "", "", "https://github.com", name, len(payload),
                                         hashlib.sha256(payload).hexdigest())
        downloader = sys.modules[desktop.download_checked.__module__]
        for returned, reason in ((payload[:-1], "yarım kaldı"), (payload.swapcase(), "doğrulanamadı"),
                                 (payload + b"extra", "doğrulanamadı")):
            with self.subTest(reason=reason), patch.object(downloader, "urlopen", return_value=io.BytesIO(returned)):
                with self.assertRaisesRegex(CloudError, reason):
                    desktop.download_windows_package(folder, release, Mock(), lambda: False)
            self.assertEqual(list(folder.iterdir()), [])
        stop = threading.Event()

        def interrupt(done, _size, _verified):
            if done:
                stop.set()

        with patch.object(downloader, "urlopen", return_value=io.BytesIO(payload)):
            with self.assertRaisesRegex(CloudError, "İndirme durduruldu"):
                desktop.download_windows_package(folder, release, interrupt, stop.is_set)
        self.assertEqual(list(folder.iterdir()), [])

    def test_download_refuses_low_space_and_preserves_a_concurrently_created_file(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        payload = b"Windows release fixture"
        name = "CueToCut-Setup-0.2.61-x64.exe"
        release = desktop.WindowsRelease("0.2.61", "", "", "https://github.com", name, len(payload),
                                         hashlib.sha256(payload).hexdigest())
        downloader = sys.modules[desktop.download_checked.__module__]
        with patch.object(desktop.shutil, "disk_usage", return_value=Mock(free=len(payload) - 1)), \
                patch.object(downloader, "urlopen") as fetch:
            with self.assertRaisesRegex(CloudError, "yeterli boş alan yok"):
                desktop.download_windows_package(folder, release, Mock(), lambda: False)
            fetch.assert_not_called()
        destination = folder / name

        def create_other_file(_done, _size, verified):
            if verified:
                destination.write_bytes(b"existing user data")

        with patch.object(downloader, "urlopen", return_value=io.BytesIO(payload)):
            with self.assertRaisesRegex(CloudError, "aynı adlı bir paket var"):
                desktop.download_windows_package(folder, release, create_other_file, lambda: False)
        self.assertEqual(destination.read_bytes(), b"existing user data")
        self.assertEqual(list(folder.iterdir()), [destination])


class ArchiveTests(unittest.TestCase):
    def test_multi_version_snapshot_uses_archive_limit_without_enlarging_small_replies(self):
        project = str(uuid4())
        path = f"/api/v1/archive-projects/{project}"
        client = desktop.Client("https://studio.example")
        data = {"project": {"id": project}, "versions": [{"script": "a"*9000}, {"script": "b"*9000}]}
        payload = json.dumps(data).encode()
        with patch.object(desktop.http.client, "HTTPSConnection") as connector:
            response = connector.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = lambda size: payload[:size]
            self.assertEqual(client.request("GET", path), data)
            response.read.assert_called_with(archives.RECORD_LIMIT + 1)
            with patch.object(archives, "RECORD_LIMIT", len(payload)-1):
                with self.assertRaisesRegex(desktop.CloudError, "arşiv için çok büyük"):
                    client.request("GET", path)
            for method, route in (("PUT", path), ("GET", "/healthz")):
                client.request(method, route)
                response.read.assert_called_with(16_385)

    def test_archive_refuses_to_release_a_changed_video_of_the_same_size(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = root / "workspaces" / "paired"
        project, version = str(uuid4()), str(uuid4())
        base = archives.project_location(root, workspace, project)
        video = base / "versions" / disk_key(version) / "video.mp4"
        digest = hashlib.sha256(b"video").hexdigest()
        confirm = Mock()
        for details in ({"video_sha256": digest}, {}):
            with self.subTest(cloud_digest=bool(details)):
                write_local(video, b"other")
                if not details:
                    write_local(video.with_name("receipt.json"), json.dumps({"video_sha256": digest}).encode())
                snapshot = {"schema_version": 1, "project": {"id": project, "title": "Atölye"},
                            "versions": [{"id": version, "size": 5, "details": details}]}
                target = Mock(address="Drive:Atölye", target="Drive:Atölye")
                target.run.return_value = b""
                with self.assertRaises(archives.ArchiveError) as failure:
                    archives.archive_project(root, workspace, snapshot, target, free_local=confirm)
                self.assertEqual(failure.exception.code, "files")
                self.assertEqual(video.read_bytes(), b"other")
                target.run.assert_not_called()
                confirm.assert_not_called()

    def test_restore_refuses_a_bundle_with_a_changed_version_video(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project, version = str(uuid4()), str(uuid4())
        snapshot = {"schema_version": 1, "project": {"id": project},
                    "versions": [{"id": version, "size": 5,
                                  "details": {"video_sha256": hashlib.sha256(b"video").hexdigest()}}]}
        for data in (b"other", b"video"):
            with self.subTest(data=data):
                bundle = io.BytesIO()
                with zipfile.ZipFile(bundle, "w") as writer:
                    writer.writestr("studio-records.json", json.dumps(snapshot))
                    writer.writestr(f"media/versions/{disk_key(version)}/video.mp4", data)
                with zipfile.ZipFile(bundle) as reader:
                    if data == b"other":
                        with self.assertRaises(archives.ArchiveError) as failure:
                            archives.restore_files(reader, root / "bad", project)
                        self.assertEqual(failure.exception.code, "integrity")
                    else:
                        restored, _ = archives.restore_files(reader, root / "good", project)
                        self.assertEqual(restored, snapshot)

    def test_archiving_and_restoring_check_publication_artifacts(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = root / "workspaces" / "paired"
        project, version = str(uuid4()), str(uuid4())
        base = archives.project_location(root, workspace, project)
        folder = base / "versions" / disk_key(version)
        clip, captions = b"video", b"original"
        details = {"video_sha256": hashlib.sha256(clip).hexdigest(), "captions_size": len(captions)}
        snapshot = {"schema_version": 1, "project": {"id": project, "title": "Atölye"},
                    "versions": [{"id": version, "size": len(clip), "details": details}]}
        proof = json.dumps({"summary": {"quality_passed": True, "captions_size": len(captions)},
                            "video_sha256": details["video_sha256"],
                            "artifact_sha256": {"captions": hashlib.sha256(captions).hexdigest()}}).encode()
        write_local(folder / "receipt.json", proof)
        write_local(folder / "video.mp4", clip)
        write_local(folder / "captions.srt", b"modified")
        confirm = Mock()
        target = Mock(address="Drive:Atölye", target="Drive:Atölye")
        with self.assertRaisesRegex(archives.ArchiveError, "yayın dosyası") as failure:
            archives.archive_project(root, workspace, snapshot, target, free_local=confirm)
        self.assertEqual(failure.exception.code, "files")
        self.assertEqual((folder / "captions.srt").read_bytes(), b"modified")
        target.run.assert_not_called()
        confirm.assert_not_called()

        for data in (b"modified", captions):
            with self.subTest(data=data):
                bundle = io.BytesIO()
                prefix = f"media/versions/{disk_key(version)}"
                with zipfile.ZipFile(bundle, "w") as writer:
                    writer.writestr("studio-records.json", json.dumps(snapshot))
                    writer.writestr(f"{prefix}/receipt.json", proof)
                    writer.writestr(f"{prefix}/video.mp4", clip)
                    writer.writestr(f"{prefix}/captions.srt", data)
                with zipfile.ZipFile(bundle) as reader:
                    if data == captions:
                        restored, _ = archives.restore_files(reader, root / "good", project)
                        self.assertEqual(restored, snapshot)
                    else:
                        with self.assertRaisesRegex(archives.ArchiveError, "yayın dosyası") as failure:
                            archives.restore_files(reader, root / "bad", project)
                        self.assertEqual(failure.exception.code, "integrity")

    def test_restore_uses_the_receipt_for_the_requested_digest(self):
        workspace = device_path(self.enterContext(tempfile.TemporaryDirectory()))
        project, version = str(uuid4()), str(uuid4())
        folder = workspace / "archives"
        key = disk_key(project)
        previous = {"project": project, "title": "Atölye", "target": "Original:Fixture", "sha256": "c" * 64,
                    "size": 8192, "versions": [version]}
        latest = {**previous, "target": "Updated:Fixture", "sha256": "d" * 64}
        write_local(folder / f"{key}.json", json.dumps(latest).encode())
        write_local(folder / f"{key}-{previous['sha256']}.receipt", json.dumps(previous).encode())
        self.assertEqual(archives.receipt_for_restore(workspace, project, previous["sha256"]), previous)
        self.assertEqual(archives.receipt_for_restore(workspace, project, latest["sha256"]), latest)
        self.assertIsNone(archives.receipt_for_restore(workspace, project, "0" * 64))
        self.assertEqual(archives.project_receipts(workspace), {project: latest})

    def test_restore_reports_an_already_verified_copy_without_drive_tools(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        local = LocalPlayback(client, root / "index.json")
        agent = JobAgent(local, threading.Event())
        project, version, operation = (str(uuid4()) for _ in range(3))
        digest = "a" * 64
        task = {"id": operation, "project": project, "title": "Atölye", "sha256": digest,
                "size": 400, "versions": [version], "current": True}
        receipt = {key: task[key] for key in ("project", "title", "sha256", "size", "versions")}
        archives.save_receipt(agent.workspace, {**receipt, "target": "Drive:CueToCut"})
        _, final = agent.job_paths({"project": project, "id": version})
        video = final / "video.mp4"
        write_local(video, b"verified fixture")
        payload = {"project": {"id": project}, "versions": [{"id": version, "size": video.stat().st_size}]}
        proof = archives.project_location(agent.data, agent.workspace, project) / ".restore-verified"
        write_local(proof, json.dumps({"sha256": digest, "snapshot": payload}).encode())

        retry = JobAgent(local, threading.Event())
        with (patch.object(archives, "archive_helper", return_value=None) as helper,
              patch.object(local, "index") as index,
              patch.object(client, "request", side_effect=[{"restore": task}, {}, {"restore": task}, {}]) as cloud):
            retry.sync_archive_restore()
            index.assert_called_once_with(video, version, expected_digest=None, expected_artifacts=None)
            self.assertEqual(json.loads(cloud.call_args.args[2]), {"problem": None})
            video.unlink()
            retry.sync_archive_restore()
            self.assertEqual(json.loads(cloud.call_args.args[2]), {"problem": "existing"})
        self.assertEqual(cloud.call_args.args[:2], ("PUT", "/api/v1/archive-restores/" + operation))
        helper.assert_not_called()

    def test_archive_status_retries_after_restart_without_sharing_drive_location(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:1", "a" * 43)
        data = root / "videos.json"
        agent = JobAgent(LocalPlayback(client, data), threading.Event())
        identifier, version = str(uuid4()), str(uuid4())
        receipt = {"project": identifier, "title": "Sınama", "target": "Private Drive:CueToCut",
                   "sha256": "b" * 64, "size": 2048, "records_sha256": "d" * 64}
        folder = agent.workspace / "archives"
        path = folder / (disk_key(identifier) + ".json")
        write_local(path, json.dumps(receipt).encode())
        with patch.object(client, "request", side_effect=[CloudError("Kesildi", 503), {"recorded": True},
                                                         {"recorded": True}]) as request:
            agent.sync_archive_status()
            request.assert_not_called()
            write_local(path, json.dumps({**receipt, "versions": [version]}).encode())
            agent.sync_archive_status()
            self.assertEqual(request.call_count, 1)
            self.assertEqual(list(folder.glob("*.recorded")), [])
            restarted = JobAgent(LocalPlayback(client, data), threading.Event())
            restarted.sync_archive_status()
            self.assertEqual(request.call_count, 2)
            method, endpoint, body, headers = request.call_args.args
            self.assertEqual((method, endpoint), ("PUT", f"/api/v1/archive-projects/{identifier}"))
            self.assertEqual(json.loads(body), {"sha256": "b" * 64, "size": 2048, "versions": [version]})
            self.assertEqual(headers["X-CueToCut-Archive-Records-SHA256"], "d" * 64)
            restarted.sync_archive_status()
            self.assertEqual(request.call_count, 2)
            write_local(path, json.dumps({**receipt, "sha256": "c" * 64, "versions": [version]}).encode())
            restarted.sync_archive_status()
            self.assertEqual(request.call_count, 3)

    def test_scheduled_receipt_cannot_be_reported_as_a_manual_backup(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:1", "a" * 43)
        agent = JobAgent(LocalPlayback(client, root / "videos.json"), threading.Event())
        project, version = str(uuid4()), str(uuid4())
        archives.save_receipt(agent.workspace, {"project": project, "title": "Sınama", "target": "Drive:CueToCut",
                                               "sha256": "b" * 64, "size": 2048, "versions": [version],
                                               "schedule": str(uuid4())})
        with patch.object(client, "request") as request:
            agent.sync_archive_status()
            request.assert_not_called()

    def test_automatic_archive_checks_its_target_only_when_needed(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:1", "a" * 43)
        agent = JobAgent(LocalPlayback(client, root / "videos.json"), threading.Event())
        project, run = str(uuid4()), str(uuid4())
        task = {"project": project, "run": run, "title": "Sınama", "mode": "backup", "state": "running"}
        check = {"state": "check"}
        receipts = [{"archive": archive} for archive in (None, check, None, check, task)]
        target, receipt = Mock(), {"project": project}

        with patch.object(client, "request", side_effect=receipts) as request, patch.object(
            archives, "archive_helper", return_value="rclone.exe",
        ) as helper, patch.object(
            archives, "transfer_target", side_effect=[archives.ArchiveError("Konumu seç.", code="location"), target],
        ) as transfer, patch.object(agent, "archive_project", return_value=receipt) as archive, patch.object(
            agent, "send_archive_receipt",
        ) as send:
            agent.sync_archive_schedule()
            helper.assert_not_called()
            agent.sync_archive_schedule()
            archive.assert_not_called()
            agent.sync_archive_schedule()

        self.assertEqual([json.loads(probe.args[2]) for probe in request.call_args_list],
                         [{"target": status} for status in ("check", "check", "location", "check", "ready")])
        self.assertEqual(transfer.call_count, 2)
        archive.assert_called_once_with(project, target, free_space=False, schedule=run)
        send.assert_called_once_with(receipt, schedule=run)

    def test_resumed_scheduled_cleanup_preserves_changed_local_files(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = root / "workspaces" / "paired"
        project = str(uuid4())
        base = archives.project_location(root, workspace, project)
        source = base / "work" / "source.txt"
        write_local(source, b"first")
        snapshot = {"project": {"id": project}}
        contents = json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
        digest, size = archives.archive_stream.write_bundle(base, [source], contents)
        write_local(base / ".restore-verified", json.dumps({"sha256": digest, "snapshot": snapshot, "staged": True}).encode())
        write_local(source, b"later")
        target, confirm = Mock(), Mock()
        with self.assertRaises(archives.ArchiveError) as failed:
            archives.finish_scheduled_cleanup(root, workspace, {"project": project, "sha256": digest, "size": size},
                                              target, confirm)
        self.assertEqual(failed.exception.code, "cleanup")
        self.assertEqual(source.read_bytes(), b"later")
        target.matches.assert_not_called()
        confirm.assert_not_called()

    def test_local_cleanup_checks_files_after_the_remote_verification(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = root / "workspaces" / "paired"
        project = str(uuid4())
        base = archives.project_location(root, workspace, project)
        source = base / "work" / "source.txt"
        write_local(source, b"first")
        snapshot = {"project": {"id": project}}
        records = json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
        digest, size = archives.archive_stream.write_bundle(base, [source], records)
        staged = archives.reclaim_path(base, digest)
        receipt = {"project": project, "sha256": digest, "size": size, "full_project": True}

        def verify_remote(*_):
            write_local(staged / "work" / "source.txt", b"later")
            return True

        target, confirm = Mock(target="Drive:CueToCut"), Mock()
        target.matches.side_effect = verify_remote
        with self.assertRaisesRegex(archives.ArchiveError, "Yerel kopya korundu"):
            archives.release_local_copy(base, snapshot, records, receipt, target, confirm)
        confirm.assert_not_called()
        self.assertEqual(source.read_bytes(), b"later")
        self.assertFalse(staged.exists())

    def test_local_cleanup_retains_edits_during_cloud_confirmation(self):
        for resumed in (False, True):
            with self.subTest(resumed=resumed):
                root = Path(self.enterContext(tempfile.TemporaryDirectory()))
                workspace = root / "workspaces" / "paired"
                project, version = str(uuid4()), str(uuid4())
                base = archives.project_location(root, workspace, project)
                relative = Path("work") / "source.txt"
                write_local(base / relative, b"first")
                video = base / "versions" / disk_key(version) / "video.mp4"
                write_local(video, b"video")
                snapshot = {"project": {"id": project}, "versions": [{"id": version, "size": 5}]}
                records = json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
                files = archives.archive_stream.media_files(base, complete=True)
                digest, size = archives.archive_stream.write_bundle(base, files, records)
                receipt = {"project": project, "sha256": digest, "size": size, "full_project": True}
                staged = archives.reclaim_path(base, digest)

                def confirm(_):
                    write_local(staged / relative, b"later")

                target = Mock(target="Drive:CueToCut")
                target.matches.return_value = True
                with self.assertRaisesRegex(archives.ArchiveError, "Kopya bu bilgisayarda korundu") as failure:
                    if resumed:
                        staged.parent.mkdir(parents=True)
                        base.rename(staged)
                        write_local(staged / ".restore-verified", json.dumps(
                            {"sha256": digest, "snapshot": snapshot, "staged": True},
                        ).encode())
                        archives.finish_scheduled_cleanup(root, workspace, receipt, target, confirm)
                    else:
                        archives.release_local_copy(base, snapshot, records, receipt, target, confirm)
                self.assertEqual(failure.exception.code, "cleanup")
                preserved = archives.preserved_local_folder(base, receipt)
                copy, = tuple(preserved.iterdir())
                self.assertEqual((copy / relative).read_bytes(), b"later")
                self.assertFalse(base.exists())
                self.assertFalse(staged.exists())

    def test_pending_manual_archive_does_not_report_a_changed_staged_copy(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:1", "a" * 43)
        agent = JobAgent(LocalPlayback(client, root / "videos.json"), threading.Event())
        project, version = str(uuid4()), str(uuid4())
        base = archives.project_location(agent.data, agent.workspace, project)
        relative = Path("versions") / disk_key(version) / "video.mp4"
        write_local(base / relative, b"original")
        snapshot = {"project": {"id": project}, "versions": [{"id": version, "size": 8}]}
        records = json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
        digest, size = archives.archive_stream.write_bundle(base, [base / relative], records)
        staged = archives.reclaim_path(base, digest)
        staged.parent.mkdir(parents=True, exist_ok=True)
        base.rename(staged)
        write_local(staged / ".restore-verified", json.dumps({"sha256": digest, "snapshot": snapshot, "staged": True}).encode())
        write_local(staged / relative, b"changed!")
        archives.save_receipt(agent.workspace, {"project": project, "title": "Klip", "target": "Drive:CueToCut",
                                               "sha256": digest, "size": size, "versions": [version], "full_project": True})
        marker = agent.archive_local_marker(project)
        write_local(marker, digest.encode("ascii"))

        with patch.object(client, "request") as request:
            agent.sync_archive_local_copies()
        request.assert_not_called()
        self.assertFalse(base.exists())
        self.assertTrue(marker.exists())
        self.assertEqual((staged / relative).read_bytes(), b"changed!")

    def test_only_drive_accounts_are_displayed(self):
        output = b"Work Backup: drive\nLocal: local\nPersonal: drive\nwrong!: drive\nWork Backup: drive\n"
        with patch.object(archives.subprocess, "run", return_value=Mock(stdout=output)):
            self.assertEqual(archives.drive_accounts("rclone"), ["Personal", "Work Backup"])

    @unittest.skipUnless(os.name == "nt" and os.environ.get("CUETOCUT_TEST_RCLONE"), "Windows and rclone required")
    def test_drive_connection_keeps_tokens_local_and_archives_with_encrypted_config(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = root / "workspaces" / "paired"
        executable = os.environ["CUETOCUT_TEST_RCLONE"]
        permissions = []

        class OAuthFixture(BaseHTTPRequestHandler):
            def log_message(self, *_):
                return

            def do_GET(self):
                fields = parse_qs(urlsplit(self.path).query)
                permissions.extend(fields["scope"])
                callback = fields["redirect_uri"][0] + "?" + urlencode({"state": fields["state"][0], "code": "fixture"})
                self.send_response(302)
                self.send_header("Location", callback)
                self.end_headers()

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"access_token":"private-fixture-oauth-token","refresh_token":"fixture-refresh",'
                                 b'"token_type":"Bearer","expires_in":3600}')

        oauth = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), OAuthFixture))
        thread = threading.Thread(target=oauth.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(oauth.shutdown)
        origin = f"http://127.0.0.1:{oauth.server_port}"
        launch, run = subprocess.Popen, subprocess.run

        def browser_fixture(command, **options):
            if "scope=drive.file" not in command:
                return launch(command, **options)
            options["stderr"] = subprocess.PIPE
            process = launch([*command, "config_auth_no_browser=true", f"auth_url={origin}/auth", f"token_url={origin}/token"], **options)
            links = Queue()

            def read_link():
                for line in iter(process.stderr.readline, b""):
                    if match := re.search(rb"http://127\.0\.0\.1:53682/auth\?state=\S+", line):
                        links.put(match[0].decode())
                        return
                links.put(None)

            reader = threading.Thread(target=read_link, daemon=True)
            reader.start()
            try:
                link = links.get(timeout=12)
                self.assertIsNotNone(link, "rclone did not start the browser authorization flow")
                with urlopen(link, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                return process
            except BaseException:
                if process.poll() is None:
                    process.kill()
                reader.join(3)
                process.communicate(timeout=6)
                raise

        def verify_fixture(command, **options):
            if "lsf" in command and "cuetocut:" in command:
                dump = run([*command[:command.index("lsf")], "config", "dump"],
                           env=options["env"], capture_output=True, timeout=8, check=True)
                token = json.loads(json.loads(dump.stdout)["cuetocut"]["token"])
                self.assertEqual(token["refresh_token"], "fixture-refresh")
                return subprocess.CompletedProcess(command, 0)
            return run(command, **options)

        with patch.object(archives, "download_helper", return_value=executable), patch.object(
            archives.subprocess, "Popen", side_effect=browser_fixture,
        ), patch.object(archives.subprocess, "run", side_effect=verify_fixture):
            archives.connect_drive(root, workspace, "fixture.apps.googleusercontent.com", "fixture-secret", lambda: False)
        self.assertEqual(permissions, ["https://www.googleapis.com/auth/drive.file"])
        self.assertTrue(archives.drive_connected(workspace))
        config, key = archives.drive_files(workspace)
        self.assertIn(b"RCLONE_ENCRYPT_V0:", config.read_bytes())
        self.assertNotIn(b"private-fixture-oauth-token", config.read_bytes())
        self.assertNotIn(archives.protect(key.read_bytes(), False), key.read_bytes())
        address = f"{archives.MANAGED_DRIVE}:CueToCut"
        target = archives.archive_target(executable, workspace, address)
        self.assertEqual((target.address, target.target), (address, "cuetocut:CueToCut"))

        # Use the same encrypted configuration and rclone data path against isolated local storage.
        remote = root / "remote"
        command = [executable, "--config", str(config), "--ask-password=false", "config"]
        run([*command, "delete", "cuetocut"], env=target.env, capture_output=True, timeout=8, check=True)
        run([*command, "create", "cuetocut", "alias", f"remote={remote.as_posix()}", "--no-output"],
            env=target.env, capture_output=True, timeout=8, check=True)
        project, version = str(uuid4()), str(uuid4())
        snapshot = {"schema_version": 1, "project": {"id": project, "title": "Atölye"},
                    "versions": [{"id": version, "size": 20}]}
        base = archives.project_location(root, workspace, project)
        write_local(base / "versions" / disk_key(version) / "video.mp4", b"x" * 20)
        receipt = archives.archive_project(root, workspace, snapshot, target)
        self.assertEqual(receipt["target"], address)
        base.rename(base.with_name("fixture-before-restore"))
        copy = remote / "CueToCut" / project / (receipt["sha256"] + ".zip")
        self.assertTrue(copy.is_file())
        with zipfile.ZipFile(copy) as archive:
            restored_bytes = sum(item.file_size for item in archive.infolist())
        self.assertLess(restored_bytes, receipt["size"])
        with patch.object(archives.shutil, "disk_usage", return_value=Mock(free=restored_bytes)):
            self.assertEqual(archives.restore_project(root, workspace, receipt, target), snapshot)
        self.assertEqual((base / "versions" / disk_key(version) / "video.mp4").read_bytes(), b"x" * 20)
        write_local(workspace / "archive-target.txt", address.encode())
        archives.disconnect_drive(root, workspace)
        self.assertFalse(archives.drive_connected(workspace))
        self.assertEqual(archives.saved_restore_target(workspace), "")
        self.assertTrue(copy.is_file())

    def test_cancelled_drive_setup_does_not_save_a_connection(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = root / "workspaces" / "paired"
        flow = MagicMock(returncode=None)
        flow.__enter__.return_value = flow
        flow.poll.return_value = None
        with patch.object(archives, "download_helper", return_value="fixture.exe"), patch.object(
            archives.subprocess, "run",
        ), patch.object(archives.subprocess, "Popen", return_value=flow):
            with self.assertRaisesRegex(archives.ArchiveError, "iptal edildi"):
                archives.connect_drive(root, workspace, "fixture.apps.googleusercontent.com", "fixture-secret", lambda: True)
        flow.kill.assert_called_once_with()
        self.assertFalse(archives.drive_connected(workspace))

    def test_ignore_damaged_receipts(self):
        workspace = device_path(self.enterContext(tempfile.TemporaryDirectory()))
        project = str(uuid4())
        receipt = {"project": project, "title": "Atölye", "target": "Drive:Atölye", "size": 60, "sha256": "f" * 64}
        path = workspace / "archives" / (disk_key(project) + ".json")
        for invalid in ({"title": []}, {"target": 12}, {"sha256": "f"}, {"size": True}):
            write_local(path, json.dumps({**receipt, **invalid}).encode())
            self.assertEqual(archives.project_receipts(workspace), {})
        write_local(path, json.dumps(receipt).encode())
        self.assertEqual(archives.project_receipts(workspace), {project: receipt})

    def test_archive_cannot_restore_files_outside_the_project(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        identifier = str(uuid4())
        records = {"schema_version": 1, "project": {"id": identifier}, "versions": []}
        bundle = root / "restore.zip"
        destination = root / "staging"
        destination.mkdir()
        for unsafe in ("media/../outside.txt", "media/NUL.txt", "media/video.mp4:stream"):
            with zipfile.ZipFile(bundle, "w") as writer:
                writer.writestr("studio-records.json", json.dumps(records))
                writer.writestr(unsafe, "unsafe")
            with zipfile.ZipFile(bundle) as archive:
                with self.assertRaisesRegex(archives.ArchiveError, "geçersiz bir dosya yolu"):
                    archives.restore_files(archive, destination, identifier)
        self.assertEqual(list(destination.iterdir()), [])
        self.assertFalse((root / "outside.txt").exists())

    def test_streamed_archive_verifies_index_and_full_hash_before_replacing_project(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = root / "workspaces" / "paired"
        project, version = str(uuid4()), str(uuid4())
        snapshot = {"schema_version": 1, "project": {"id": project, "title": "Atölye"},
                    "versions": [{"id": version, "size": 5}]}
        base = archives.project_location(root, workspace, project)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(f"media/versions/{disk_key(version)}/video.mp4", b"video")
            archive.writestr("studio-records.json", json.dumps(snapshot))
            archive.comment = b"original"
        original = buffer.getvalue()
        changed = original[:-8] + b"modified"
        receipt = {"project": project, "sha256": hashlib.sha256(original).hexdigest(),
                   "size": len(original), "target": "Drive:Atölye", "full_project": True}
        target = Mock(address=receipt["target"], target=receipt["target"])
        staged = archives.reclaim_path(base, receipt["sha256"])
        local_changes = staged / "work" / "changed.txt"
        write_local(local_changes, b"yerelde kalan degisiklik")

        def index(*args):
            if args[0] == "lsjson":
                return json.dumps({"Size": len(original), "IsDir": False}).encode()
            self.assertEqual((args[0], args[2], args[4]), ("cat", "--offset", "--count"))
            start, length = args[3], args[5]
            return indexed[start:start + length]

        target.run.side_effect = index
        for indexed, streamed, reason in (
            (original, changed, "aktarım sırasında değişti"),
            (changed, changed, "beklenen özetle eşleşmedi"),
            (original, original[:-4], "eksik veya değişmiş"),
        ):
            with self.subTest(reason=reason):
                target.download.return_value = nullcontext(io.BytesIO(streamed))
                with self.assertRaisesRegex(archives.ArchiveError, reason) as failure:
                    archives.restore_project(root, workspace, receipt, target)
                self.assertEqual(failure.exception.code, "integrity")
                self.assertEqual(list(base.parent.iterdir()), [])
                self.assertTrue(local_changes.is_file())

        indexed = original
        target.download.reset_mock()
        with patch.object(archives.shutil, "disk_usage", return_value=Mock(free=4)):
            with self.assertRaises(archives.ArchiveError) as failure:
                archives.restore_project(root, workspace, receipt, target)
        self.assertEqual(failure.exception.code, "space")
        target.download.assert_not_called()
        target.download.return_value = nullcontext(io.BytesIO(original))

        rename = Path.rename

        def locked_move(folder, destination):
            if folder == staged:
                raise PermissionError("Local file is open")
            return rename(folder, destination)

        with patch.object(Path, "rename", locked_move):
            self.assertEqual(archives.restore_project(root, workspace, receipt, target), snapshot)
        self.assertEqual(archives.preserved_local_folder(base, receipt), staged)
        self.assertEqual((base / "versions" / disk_key(version) / "video.mp4").read_bytes(), b"video")
        self.assertEqual(local_changes.read_bytes(), b"yerelde kalan degisiklik")

        target.download.reset_mock()
        self.assertEqual(archives.restore_project(root, workspace, receipt, target), snapshot)
        target.download.assert_not_called()
        preserved = archives.preserved_local_folder(base, receipt)
        self.assertEqual(preserved, workspace / "recovery" / base.name)
        (entry,) = preserved.iterdir()
        self.assertEqual((entry / "work" / "changed.txt").read_bytes(), b"yerelde kalan degisiklik")
        self.assertFalse(staged.exists())

        video = base / "versions" / disk_key(version) / "video.mp4"
        metadata = video.stat()
        video.write_bytes(b"other")
        os.utime(video, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
        with self.assertRaises(archives.ArchiveError) as failure:
            archives.restore_project(root, workspace, receipt)
        self.assertEqual(failure.exception.code, "existing")
        self.assertEqual(video.read_bytes(), b"other")
        self.assertEqual((entry / "work" / "changed.txt").read_bytes(), b"yerelde kalan degisiklik")


class LocalStorageTests(unittest.TestCase):
    def setUp(self):
        self.root = device_path(self.enterContext(tempfile.TemporaryDirectory()))
        self.workspace = self.root / "workspaces" / "paired"
        identifier = str(uuid4())
        self.project = self.workspace / "projects" / disk_key(identifier)
        definition = self.workspace / "jobs" / "example" / "job.json"
        write_local(definition, json.dumps({"job": {"project": identifier, "title": "Atölye öyküsü"}}).encode())
        write_local(self.workspace / "jobs" / "damaged" / "job.json", b"{broken")

    def test_storage_counts_shared_media_once_and_only_cleans_abandoned_staging(self):
        clip = self.project / "versions" / "finished" / "video.mp4"
        work = self.project / "work"
        work.mkdir(parents=True)
        write_local(clip, b"v" * 200)
        os.link(clip, work / "same-source.mp4")
        plan = work / "saved-plan.json"
        write_local(plan, b"p" * 25)
        original = self.project / "inputs" / "source.png"
        write_local(original, b"i" * 10)
        abandoned = self.project / "staging" / "tmpabcdefgh"
        write_local(abandoned / "preview.mp4", b"t" * 40)
        unexpected = self.project / "staging" / "manual-export"
        write_local(unexpected / "user.mp4", b"u" * 12)
        other_space = self.root / "workspaces" / "other" / "projects" / "project" / "staging" / "tmpabcdefgh" / "preview.mp4"
        write_local(other_space, b"private")

        summary = storage_report(self.workspace, self.root, disk_key)
        self.assertEqual(summary["projects"], [{"key": self.project.name, "name": "Atölye öyküsü", "bytes": 287,
                                               "cache": 25, "temporary": 40, "protected": 0}])
        self.assertGreater(summary["free"], 0)
        self.assertEqual(clean_staging(self.root, self.workspace), (40, 0))
        self.assertFalse(abandoned.exists())
        for path in (clip, plan, original, unexpected / "user.mp4", other_space):
            self.assertTrue(path.is_file(), path)
        self.assertEqual(clean_staging(self.root, self.workspace), (0, 0))

    def test_storage_includes_copies_kept_after_interrupted_archive_actions(self):
        video = self.project / "versions" / "original" / "video.mp4"
        write_local(video, b"x" * 100)
        recovery = self.workspace / "recovery" / self.project.name / uuid4().hex
        write_local(recovery / "captions.srt", b"s" * 15)
        os.link(video, recovery / "video.mp4")
        archived_key = disk_key(str(uuid4()))
        staged = self.workspace / "reclaim" / (archived_key + "-" + "a" * 64)
        write_local(staged / "video.mp4", b"r" * 300)
        write_local(self.workspace / "reclaim" / "unrelated" / "file", b"ignored")

        self.assertEqual(storage_report(self.workspace, self.root, disk_key,
                                        archive_titles={archived_key: "Arşivdeki proje"})["projects"], [
            {"key": archived_key, "name": "Arşivdeki proje", "bytes": 300, "cache": 0, "temporary": 0, "protected": 300},
            {"key": self.project.name, "name": "Atölye öyküsü", "bytes": 115, "cache": 0, "temporary": 0, "protected": 115},
        ])
        self.assertEqual(clean_staging(self.root, self.workspace), (0, 0))
        self.assertTrue((staged / "video.mp4").is_file())
        self.assertTrue((recovery / "video.mp4").is_file())

    def test_archive_estimate_excludes_files_shared_outside_the_project(self):
        clip = self.project / "versions" / "ready" / "video.mp4"
        write_local(clip, b"v" * 200)
        write_local(self.project / "inputs" / "supplied.txt", b"input")
        os.link(clip, self.project / "versions" / "ready" / "another-name.mp4")
        self.assertEqual(estimated_archive_space(self.project), 205)
        os.link(clip, self.root / "keep.mp4")
        self.assertEqual(estimated_archive_space(self.project), 5)
        self.assertIsNone(estimated_archive_space(self.root / "missing"))

    def test_cleanup_cannot_run_while_production_holds_the_device(self):
        abandoned = self.project / "staging" / "tmpabcdefgh" / "preview.mp4"
        write_local(abandoned, b"render in progress")
        with device_slot(self.root), self.assertRaises(DeviceBusy):
            clean_staging(self.root, self.workspace)
        self.assertTrue(abandoned.is_file())

    def test_cleanup_does_not_follow_a_link_out_of_render_staging(self):
        target = self.root / "other-data"
        write_local(target / "keep.mp4", b"keep")
        abandoned = self.project / "staging" / "tmpabcdefgh"
        abandoned.mkdir(parents=True)
        linked = abandoned / "linked"
        if os.name == "nt":
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", explorer_path(linked), explorer_path(target)],
                           check=True, capture_output=True, timeout=4)
        else:
            linked.symlink_to(target, target_is_directory=True)
        self.assertEqual(clean_staging(self.root, self.workspace), (0, 0))
        self.assertTrue((target / "keep.mp4").is_file())
        self.assertTrue(abandoned.exists())


class ProductionLocationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.root / "profile"
        self.folder = self.root / "working-drive"
        self.folder.mkdir()
        self.client = Client("http://127.0.0.1:8765")
        self.playback = LocalPlayback(self.client, self.profile / "index.json")
        self.stop = threading.Event()

    def test_location_survives_restart_and_reports_free_space_on_selected_drive(self):
        second = self.root / "another-drive"
        second.mkdir()
        chosen = select_production_location(self.profile, self.folder)
        select_production_location(self.profile, second)
        self.assertEqual(select_production_location(self.profile, self.folder), chosen)
        worker = JobAgent(self.playback, self.stop)
        self.assertEqual(worker.workspace.parent.parent, chosen)
        self.assertEqual(worker.engine_environment()["CUETOCUT_PRODUCTION_DATA"], str(chosen))

        with (patch.dict(os.environ, {"STUDIO_DISK_RESERVE_MIB": "1024"}),
              patch.object(desktop.shutil, "disk_usage", return_value=Mock(free=100)) as usage):
            self.assertIn("boş disk alanı", worker.work_hold())
        usage.assert_called_once_with(chosen)
        self.assertFalse((self.profile / "production").exists())

    def test_voice_model_install_uses_the_selected_disk_and_survives_a_move(self):
        from cuetocut.engine import ema_assets, voice

        chosen = select_production_location(self.profile, self.folder)
        worker = JobAgent(self.playback, self.stop)
        directory = worker.ema_models_folder()
        self.assertEqual(directory, chosen / "models" / "ema-lightning")
        weights = {"config.json": b"{}", "ema.pt": b"acoustic", "decoder.pt": b"decoder"}
        catalog = {name: (len(content), hashlib.sha256(content).hexdigest()) for name, content in weights.items()}
        write_local(directory / "ema.pt", b"bad model")
        write_local(directory / ".download" / "decoder.pt", b"invalid")
        engine = Mock()
        hub = Mock()
        hub.try_to_load_from_cache.return_value = None

        def transfer(model, part, offset, report, stopped):
            self.assertEqual(part.parent.resolve(), (directory / ".download").resolve())
            part.write_bytes(weights[model.path])
            report(len(weights[model.path]))

        self.addCleanup(voice.ema_voice.cache_clear)
        with (patch.object(desktop, "EMA_FILES", catalog), patch.object(ema_assets, "EMA_FILES", catalog),
              patch.object(voice, "EMA_FILES", catalog),
              patch.object(comfy_models, "transfer", side_effect=transfer) as download,
              patch.dict(sys.modules, {"ema_lightning": engine, "ema_lightning.api": engine.api,
                                       "torch": Mock(), "huggingface_hub": hub})):
            worker.download_voice()
            worker.download_voice()
            self.assertEqual(download.call_count, len(catalog))
            self.assertEqual({name: (directory / name).read_bytes() for name in weights}, weights)
            self.assertFalse((self.profile / "models").exists())
            with patch.dict(os.environ, worker.engine_environment()):
                self.assertTrue(production_runner.voice_cached())
                self.assertIs(voice.ema_voice(), engine.EMA._from_parts.return_value)
            engine.EMA.assert_not_called()
            hub.hf_hub_download.assert_not_called()
            hub.try_to_load_from_cache.assert_not_called()

            target = self.root / "new-working-drive"
            target.mkdir()
            moved, _ = storage_move.move_production(self.profile, target, Mock())
            restarted = JobAgent(self.playback, threading.Event())
            self.assertEqual(restarted.ema_models_folder(), moved / "models" / "ema-lightning")
            with patch.dict(os.environ, restarted.engine_environment()):
                self.assertTrue(production_runner.voice_cached())
                voice.ema_voice.cache_clear()
                voice.ema_voice()
            self.assertEqual(Path(engine.api.load_acoustic.call_args.args[0]), restarted.ema_models_folder() / "ema.pt")
            self.assertEqual(download.call_count, len(catalog))

            hub.try_to_load_from_cache.side_effect = lambda _, name: str(restarted.ema_models_folder() / name)
            with (patch.dict(os.environ, {ema_assets.EMA_MODELS_ENV: str(target / "not-installed")}),
                  patch.object(production_runner, "EMA_FILES", catalog)):
                self.assertTrue(production_runner.voice_cached())
                voice.ema_voice.cache_clear()
                self.assertIs(voice.ema_voice(), engine.EMA._from_parts.return_value)
            self.assertEqual(Path(engine.api.load_decoder.call_args.args[0]), restarted.ema_models_folder() / "decoder.pt")
            hub.hf_hub_download.assert_not_called()

    def test_preparation_reflects_resource_waits_without_hiding_setup_steps(self):
        worker = JobAgent(self.playback, self.stop)
        original = {"ready": True, "message": "Türkçe üretime hazır",
                    "checks": {"engine": {"ready": True, "detail": "Üretim bileşenleri kurulu."}}}
        worker.readiness = original
        gib = 1024**3
        with (patch.dict(os.environ, {"STUDIO_DISK_RESERVE_MIB": "1024"}),
              patch.object(desktop.shutil, "disk_usage", return_value=Mock(free=2 * gib)) as usage,
              patch.object(desktop, "physical_memory", return_value=(8 * gib, gib - 1)) as memory):
            hold = worker.work_hold()
            self.assertIn("boş bellek", hold)
            status = worker.preparation_status()
            self.assertEqual((status["ready"], status["message"]), (False, hold))
            self.assertFalse(status["checks"]["memory"]["ready"])
            self.assertTrue(status["checks"]["engine"]["ready"])
            self.assertIs(worker.readiness, original)

            usage.return_value.free = 512 * 1024**2
            hold = worker.work_hold()
            self.assertIn("boş disk alanı", hold)
            status = worker.preparation_status()
            self.assertEqual(status["checks"]["disk"]["action"], "disk")
            self.assertNotIn("memory", status["checks"])
            self.assertEqual(status["message"], hold)

            usage.side_effect = [Mock(free=2 * gib), Mock(free=gib - 1)]
            self.assertIn("geçici dosya diskinde", worker.check_work_resources())
            usage.side_effect = None
            usage.return_value.free = 2 * gib
            memory.return_value = (8 * gib, gib)
            self.assertIsNone(worker.work_hold())
            self.assertIs(worker.preparation_status(), original)

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_preparation_window_updates_resource_status_at_small_size(self):
        import tkinter as tk
        from tkinter import ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        gib = 1024**3
        disk = Mock(free=2 * gib)
        memory = [8 * gib, gib - 1]
        agents, snapshots = [], []
        connection = {"origin": self.client.origin, "token": "a" * 43}

        def initialize(agent):
            agent.readiness = {
                "ready": True, "message": "Türkçe üretime hazır",
                "checks": {"engine": {"ready": True, "detail": "Üretim bileşenleri kurulu."},
                           "disk": {"ready": True, "detail": "Üretim diski hazır."},
                           "voice_en": {"ready": False, "detail": "İngilizce anlatım isteğe bağlı."}},
            }
            agent.work_hold()
            agents.append(agent)

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        def close():
            for callback in window.tk.splitlist(window.tk.call("after", "info")):
                window.after_cancel(callback)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        def inspect():
            form = list(widgets(window))
            panel = next((widget for widget in form if isinstance(widget, ttk.Treeview) and widget.exists("engine")), None)
            if panel is None:
                window.after(50, inspect)
                return
            values = {key: panel.set(key, "status") for key in panel.get_children()}
            message = agents[0].preparation_status()["message"]
            if not any(isinstance(widget, tk.Label) and widget.cget("text") == message for widget in form):
                window.after(50, inspect)
                return
            snapshots.append((values, window.winfo_width(), window.winfo_height()))
            if len(snapshots) == 1:
                disk.free = 512 * 1024**2
            elif len(snapshots) == 2:
                disk.free = 2 * gib
                memory[1] = gib
            else:
                close()
                return
            agents[0].work_hold()
            window.after(650, inspect)

        def open_setup():
            if not agents:
                window.after(50, open_setup)
                return
            window.geometry("560x570")
            setup = next(widget for widget in widgets(window)
                         if isinstance(widget, ttk.Button) and widget.cget("text") == "Üretim hazırlığı")
            setup.invoke()
            window.after(50, inspect)

        window.after(50, open_setup)
        window.after(6000, close)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(self.profile), "STUDIO_DISK_RESERVE_MIB": "1024"}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
              patch.object(JobAgent, "serve", initialize),
              patch.object(desktop.shutil, "disk_usage", return_value=disk),
              patch.object(desktop, "physical_memory", side_effect=lambda: tuple(memory))):
            desktop.run(sign_in=True)

        self.assertEqual(snapshots, [
            ({"engine": "Hazır", "disk": "Hazır", "memory": "İşlem gerekiyor", "voice_en": "İsteğe bağlı"}, 560, 570),
            ({"engine": "Hazır", "disk": "İşlem gerekiyor", "voice_en": "İsteğe bağlı"}, 560, 570),
            ({"engine": "Hazır", "disk": "Hazır", "voice_en": "İsteğe bağlı"}, 560, 570),
        ])

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_preparation_opens_installed_apps_and_keeps_installation_help(self):
        import tkinter as tk
        from tkinter import ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        folder = Path("Microsoft/Windows/Start Menu/Programs")
        user, shared = self.root / "User", self.root / "Shared"
        ollama = user / folder / "Ollama" / "Ollama.lnk"
        comfy = shared / folder / "Comfy Desktop.lnk"
        ollama.parent.mkdir(parents=True)
        ollama.touch()
        comfy.parent.mkdir(parents=True)
        connection = {"origin": self.client.origin, "token": "a" * 43}
        readiness = {"ready": False, "message": "Üretim hazırlığı gerekiyor.", "checks": {
            "writer": {"ready": False, "detail": "Ollama’yı kurup aç.", "action": "ollama"},
            "graphics": {"ready": False, "detail": "ComfyUI’ı aç.", "action": "comfy"},
        }}
        calls = []
        errors = []

        def probe(agent):
            agent.readiness = readiness
            return False, readiness["message"]

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        def button(caption):
            return next((widget for widget in widgets(window) if isinstance(widget, ttk.Button)
                         and widget.cget("text") == caption and widget.winfo_manager()), None)

        def invoke(caption):
            control = button(caption)
            if not control or not control.instate(("!disabled",)):
                return False
            control.invoke()
            return True

        def launch(path):
            calls.append(Path(path))
            if calls.count(comfy) == 2:
                raise OSError("Broken installed shortcut")

        def close():
            for callback in window.tk.splitlist(window.tk.call("after", "info")):
                window.after_cancel(callback)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        phase = "setup"
        deadline = time.monotonic() + 8

        def drive():
            nonlocal phase
            try:
                if phase == "setup" and invoke("Üretim hazırlığı"):
                    phase = "ollama"
                elif phase == "ollama" and invoke("Ollama’yı aç"):
                    panel = next(widget for widget in widgets(window)
                                 if isinstance(widget, ttk.Treeview) and widget.exists("graphics"))
                    panel.selection_set("graphics")
                    panel.event_generate("<<TreeviewSelect>>")
                    phase = "download"
                elif phase == "download" and invoke("ComfyUI kurulumunu aç"):
                    comfy.touch()
                    self.assertTrue(invoke("Yeniden denetle"))
                    phase = "comfy"
                elif phase == "comfy" and invoke("ComfyUI’ı aç"):
                    self.assertTrue(invoke("ComfyUI’ı aç"))
                    self.assertIsNotNone(button("ComfyUI kurulumunu aç"))
                    close()
                    return
                if time.monotonic() >= deadline:
                    raise AssertionError(f"Preparation never reached {phase}. Opened: {calls}")
                window.after(75, drive)
            except Exception as error:
                errors.append(error)
                close()

        window.after(50, drive)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(self.profile), "APPDATA": str(user),
                                      "PROGRAMDATA": str(shared)}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
              patch.object(JobAgent, "serve", probe), patch.object(JobAgent, "check_runtime", probe),
              patch.object(JobAgent, "check_work_resources", return_value=None),
              patch.object(os, "startfile", side_effect=launch), patch("webbrowser.open") as guide):
            desktop.run(sign_in=True)

        if errors:
            raise errors[0]
        self.assertEqual(calls, [ollama, comfy, comfy])
        guide.assert_called_once_with("https://docs.comfy.org/installation/desktop/overview")

    def test_move_reopens_queued_work_and_same_clip_version(self):
        source = select_production_location(self.profile, self.folder)
        secondary_parent = os.environ.get("CUETOCUT_TEST_PRODUCTION_MOVE_DIR")
        target_folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=secondary_parent)))
        local = LocalPlayback(self.client, self.profile / ("video-" + "1" * 64 + ".json"))
        worker = JobAgent(local, self.stop)
        project_id = str(uuid4())
        project = worker.workspace / "projects" / disk_key(project_id)
        project.mkdir(parents=True)
        media = project / "clip.mp4"
        clip = b"0000ftyp00000000" + b"local video body"
        media.write_bytes(clip)
        (project / "captions.srt").write_bytes(b"caption data")
        video_id = str(uuid4())
        local.index(media, video_id, expected_digest=hashlib.sha256(clip).hexdigest())
        imported = project / "imported.mp4"
        imported.write_bytes(clip)
        imported_id, _ = local.index(imported)
        info = imported.stat()
        os.utime(imported, ns=(info.st_atime_ns, info.st_mtime_ns + 2 * 10**9))
        outside = self.root / "external.mp4"
        outside.write_bytes(clip)
        external_id, _ = local.index(outside)
        job_file = worker.outbox({"id": project_id})
        write_local(job_file, json.dumps({"id": project_id}).encode())
        runtime = source / "tools" / "engine-runtime" / "pyvenv.cfg"
        write_local(runtime, f"home = {explorer_path(source / 'tools' / 'python')}\nversion = 3.14.0\n".encode())
        tool_config = self.profile / "video-tools.json"
        write_local(tool_config, json.dumps(explorer_path(source / "tools" / "ffmpeg")).encode())

        progress = Mock()
        target, retained = storage_move.move_production(self.profile, target_folder, progress)
        self.assertFalse(retained)
        self.assertFalse(source.exists())
        self.assertEqual(production_location(self.profile)[0], target)
        self.assertEqual(progress.call_args.args[0], progress.call_args.args[1])
        reopened = LocalPlayback(self.client, local.path)
        self.assertEqual(reopened.read({"version": video_id, "offset": 0, "length": len(clip)}), clip)
        self.assertEqual(reopened.read({"version": imported_id, "offset": 0, "length": len(clip)}), clip)
        self.assertEqual(Path(reopened.files[imported_id]["path"]).resolve(), (target / imported.relative_to(source)).resolve())
        self.assertEqual(reopened.read({"version": video_id, "artifact": "captions", "offset": 0, "length": 7}), b"caption")
        self.assertEqual(Path(reopened.files[external_id]["path"]).resolve(), outside.resolve())
        reopened_worker = JobAgent(reopened, self.stop)
        self.assertEqual(json.loads(reopened_worker.outbox({"id": project_id}).read_bytes())["id"], project_id)
        self.assertEqual(device_path(json.loads(tool_config.read_bytes())), target / "tools" / "ffmpeg")
        self.assertIn(f"home = {target / 'tools' / 'python'}", (target / runtime.relative_to(source)).read_text(encoding="utf-8"))

    def test_move_copy_failure_preserves_the_active_folder(self):
        source = select_production_location(self.profile, self.folder)
        media = source / "clip.mp4"
        media.write_bytes(b"original clip")
        target = self.root / "other-drive"
        target.mkdir()

        def corrupt_copy(_source, destination, **_options):
            destination.write_bytes(b"damaged copy")

        with patch.object(storage_move.shutil, "copy2", side_effect=corrupt_copy):
            with self.assertRaisesRegex(ValueError, "doğrulanamadı"):
                storage_move.move_production(self.profile, target, Mock())
        self.assertEqual(production_location(self.profile)[0], source)
        self.assertEqual(media.read_bytes(), b"original clip")
        self.assertEqual(list(target.iterdir()), [])
        self.assertFalse((self.profile / storage_move.MOVE_RECORD).exists())

    def test_move_resumes_verified_copy_without_discarding_the_old_files(self):
        source = select_production_location(self.profile, self.folder)
        (source / "video.mp4").write_bytes(b"original")
        target = self.root / "new-drive"
        target.mkdir()
        settings = self.profile / PRODUCTION_LOCATION
        original_save = storage_move.save_json

        def failed_switch(path, value):
            if path == settings:
                raise OSError("profile temporarily unavailable")
            original_save(path, value)

        with patch.object(storage_move, "save_json", side_effect=failed_switch):
            with self.assertRaises(OSError):
                storage_move.move_production(self.profile, target, Mock())
        self.assertEqual(production_location(self.profile)[0], source)
        self.assertTrue((self.profile / storage_move.MOVE_RECORD).is_file())
        copied = target / "CueToCut Projects" / "video.mp4"
        copied.write_bytes(b"changed!")
        with self.assertRaisesRegex(ValueError, "dosyalar değişmiş"):
            storage_move.resume_production_move(self.profile)
        self.assertEqual(production_location(self.profile)[0], source)
        copied.write_bytes(b"original")
        self.assertEqual(storage_move.resume_production_move(self.profile), source)
        self.assertEqual(production_location(self.profile)[0], device_path(target.resolve() / "CueToCut Projects"))
        self.assertEqual(copied.read_bytes(), b"original")
        self.assertEqual((source / "video.mp4").read_bytes(), b"original")
        self.assertIsNone(storage_move.resume_production_move(self.profile))

    def test_move_requires_space_and_refuses_to_merge_existing_folders(self):
        source = select_production_location(self.profile, self.folder)
        (source / "clip.mp4").write_bytes(b"original")
        target = self.root / "other-drive"
        target.mkdir()
        with patch.object(storage_move.shutil, "disk_usage", return_value=Mock(free=1)):
            with self.assertRaisesRegex(ValueError, "boş alan"):
                storage_move.move_production(self.profile, target, Mock())
        existing = target / "CueToCut Projects"
        existing.mkdir()
        (existing / "keep.mp4").write_bytes(b"existing")
        with self.assertRaisesRegex(ValueError, "zaten"):
            storage_move.move_production(self.profile, target, Mock())
        self.assertEqual((existing / "keep.mp4").read_bytes(), b"existing")
        self.assertEqual(production_location(self.profile)[0], source)

    def test_move_keeps_the_source_if_destination_changes_before_cleanup(self):
        source = select_production_location(self.profile, self.folder)
        (source / "clip.mp4").write_bytes(b"original")
        folder = self.root / "new-drive"
        folder.mkdir()
        resume = storage_move.resume_production_move

        def change_before_cleanup(profile, **options):
            previous = resume(profile, **options)
            if options.get("copy_checked"):
                (folder / "CueToCut Projects" / "clip.mp4").write_bytes(b"modified")
            return previous

        with patch.object(storage_move, "resume_production_move", side_effect=change_before_cleanup):
            target, retained = storage_move.move_production(self.profile, folder, Mock())
        self.assertTrue(retained)
        self.assertEqual(production_location(self.profile)[0], target)
        self.assertEqual((source / "clip.mp4").read_bytes(), b"original")

    def test_new_windows_tools_and_setup_temporaries_use_the_selected_disk(self):
        chosen = select_production_location(self.profile, self.folder)
        worker = JobAgent(self.playback, self.stop)
        tools = chosen / "tools"
        self.assertEqual(worker.python_env, tools / "engine-runtime")
        worker.requirements = self.root / "requirements-engine.txt"
        worker.requirements.touch()
        stopped = Mock(return_value=False)
        ffmpeg = tools / "video-tools" / "installed" / "bin"
        seen_temporary = []

        def run(*args, env, **kwargs):
            temporary = Path(env["TEMP"])
            self.assertEqual(temporary.parent, tools)
            self.assertTrue(temporary.is_dir())
            self.assertEqual(env["TEMP"], env["TMP"])
            self.assertEqual(env["TEMP"], env["TMPDIR"])
            seen_temporary.append(temporary)

        with (patch.object(desktop, "install_python") as python,
              patch.object(desktop, "install_video_tools", return_value=ffmpeg) as video,
              patch.object(worker, "set_video_tools_directory") as select_video,
              patch.object(worker, "base_python", return_value=sys.executable),
              patch.object(desktop, "run_preparation_process", side_effect=run)):
            worker.prepare_python(stopped)
            worker.prepare_video_tools(stopped)
            worker.prepare_dependencies()

        self.assertEqual(python.call_args.args[0], tools)
        self.assertEqual(video.call_args.args[0], tools)
        select_video.assert_called_once_with(ffmpeg)
        self.assertEqual(len(seen_temporary), 3)
        self.assertEqual(len(set(seen_temporary)), 1)
        self.assertFalse(seen_temporary[0].exists())
        self.assertFalse((self.profile / "engine-runtime").exists())
        self.assertTrue((tools / "engine-runtime" / "setup.ok").is_file())

    def test_installers_reuse_existing_tools_from_before_the_disk_setting(self):
        chosen = select_production_location(self.profile, self.folder)
        environment = self.profile / "engine-runtime"
        executable = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        write_local(executable, b"existing Python")
        write_local(environment / "setup.ok", b"ok")
        worker = JobAgent(self.playback, self.stop)
        self.assertEqual(worker.python(), str(executable))
        stopped = Mock(return_value=False)
        old_python = self.profile / "python-runtime" / "existing.exe"
        old_video = self.profile / "video-tools" / "installed" / "bin"
        with (patch.object(desktop, "installed_python", return_value=old_python),
              patch.object(desktop, "installed_video_tools", return_value=old_video),
              patch.object(desktop, "install_python") as python,
              patch.object(desktop, "install_video_tools", return_value=old_video) as video,
              patch.object(worker, "set_video_tools_directory")):
            worker.prepare_python(stopped)
            worker.prepare_video_tools(stopped)
        self.assertEqual(python.call_args.args[0], self.profile)
        self.assertEqual(video.call_args.args[0], self.profile)
        self.assertFalse((chosen / "tools").exists())

    def test_worker_waits_on_a_replaced_drive_and_can_read_an_independent_clip(self):
        chosen = select_production_location(self.profile, self.folder)
        clip = self.root / "independent.mp4"
        clip_content = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        clip.write_bytes(clip_content)
        clip_id, size = self.playback.index(clip)
        worker = JobAgent(self.playback, self.stop)
        parked = chosen.with_name("disconnected")
        chosen.rename(parked)
        chosen.mkdir()
        self.playback.online.set()

        with (patch.object(self.client, "request", return_value={"archive_space": True}) as request,
              patch.object(self.stop, "wait", side_effect=lambda _: self.stop.set())):
            worker.serve()
        request.assert_called_once()
        method, path, body, headers = request.call_args.args
        self.assertEqual((method, path), ("PUT", "/api/v1/device/status"))
        self.assertFalse(json.loads(body)["ready"])
        self.assertIn("yeniden bağla", json.loads(body)["message"])
        self.assertEqual(headers["X-CueToCut-Archive-Drive"], "0")
        self.assertEqual(list(chosen.iterdir()), [])
        self.assertFalse((self.profile / "production").exists())
        with self.assertRaisesRegex(CloudError, "yeniden bağla"):
            worker.storage_volume()
        for prepare in (worker.prepare_python, worker.prepare_video_tools):
            with self.assertRaisesRegex(CloudError, "yeniden bağla"):
                prepare(lambda: False)
        with self.assertRaisesRegex(CloudError, "yeniden bağla"):
            worker.prepare_dependencies()
        self.assertEqual(self.playback.read({"version": clip_id, "offset": 0, "length": size}), clip_content)

        chosen.rmdir()
        parked.rename(chosen)
        self.assertIsNone(worker.storage_problem())
        self.assertEqual(worker.storage_volume(), chosen)

    def test_existing_production_and_existing_target_files_are_preserved(self):
        chosen = self.folder / "CueToCut Projects"
        other = chosen / "user.mp4"
        write_local(other, b"user clip")
        with self.assertRaisesRegex(ValueError, "zaten bir"):
            select_production_location(self.profile, self.folder)
        self.assertEqual(other.read_bytes(), b"user clip")

        worker = JobAgent(self.playback, self.stop)
        record = worker.workspace / "outbox" / "queued.json"
        write_local(record, b"queued job")
        second = self.root / "another-drive"
        second.mkdir()
        with self.assertRaisesRegex(ValueError, "kayıtlı üretim dosyaları"):
            select_production_location(self.profile, second)
        self.assertEqual(record.read_bytes(), b"queued job")
        self.assertEqual(list(second.iterdir()), [])
        self.assertFalse((self.profile / PRODUCTION_LOCATION).exists())

    def test_invalid_setting_never_falls_back_to_the_system_drive(self):
        write_local(self.profile / PRODUCTION_LOCATION, b'["relative", "unknown"]')
        with self.assertRaisesRegex(ValueError, PRODUCTION_UNREADABLE):
            production_location(self.profile)
        worker = JobAgent(self.playback, self.stop)
        self.assertEqual(worker.work_hold(), PRODUCTION_UNREADABLE)
        self.assertEqual(worker.check_runtime(), (False, PRODUCTION_UNREADABLE))
        with self.assertRaisesRegex(CloudError, PRODUCTION_UNREADABLE):
            _ = worker.workspace
        self.assertFalse((self.profile / "production").exists())


class CloudCompatibilityTests(unittest.TestCase):
    def test_previous_token_is_sent_only_to_cloud_with_renewal_support(self):
        client = Client("http://127.0.0.1:8765")
        token = "B" * 43
        for renewal in (False, True):
            health = {"device_api": 1, "device_playback": 1, "device_renewal": renewal}
            with patch.object(client, "request", side_effect=[health, {"token": "A" * 43}]) as request:
                client.pair("ABCD-EFGH-JKMN", "Windows laptop", previous_token=token)
                body = json.loads(request.call_args.args[2])
                self.assertEqual(body.get("previous_token"), token if renewal else None)

    def test_recovered_device_keeps_its_library_and_pending_work_after_restart(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(desktop, "connection_path", return_value=root / "connection.dpapi"))
        self.enterContext(patch.object(desktop, "protect", side_effect=lambda content, _: content))
        origin = "http://127.0.0.1:8765"
        previous = desktop.save_connection(origin, "A" * 43, "Windows laptop")
        old = LocalPlayback(Client(origin, previous["token"]))
        path = root / "previous.mp4"
        path.write_bytes(b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00")
        old.register(path, "Yerel klip", defer=True)
        agent = JobAgent(old, threading.Event())
        channel = {"id": str(uuid4()), "name": "Atölye", "concept": "Mekanik", "language": "tr"}
        agent.channels = [channel]
        job = agent.create_local_job(channel["id"], "Kaldığı yerden devam edecek iş", 15)

        profile, renewed = desktop.save_paired_device(Client(origin), {"token": "B" * 43, "restored": True}, "Windows laptop", previous)
        self.assertEqual(desktop.load_connection(), profile)
        restarted = LocalPlayback(Client(origin, profile["token"]), library_key=profile["library_key"])
        self.assertEqual((renewed.path, restarted.path), (old.path, old.path))
        self.assertEqual(restarted.pending_clips, old.pending_clips)
        self.assertEqual(JobAgent(restarted, threading.Event()).local_jobs(), [job])
        self.assertEqual(restarted.client.token, "B" * 43)

        new_profile, separate = desktop.save_paired_device(Client(origin), {"token": "C" * 43}, "Windows laptop", profile)
        self.assertNotIn("library_key", new_profile)
        self.assertNotEqual(separate.path, old.path)
        self.assertEqual(separate.pending_clips, {})
        self.assertEqual(JobAgent(separate, threading.Event()).local_jobs(), [])

    def test_pairing_stops_before_using_a_code_on_incompatible_cloud(self):
        client = Client("http://127.0.0.1:8765")
        for health, guidance in (
            ({"device_api": 2, "device_playback": 1}, "Sürüm ve güncelleme"),
            ({"device_api": 1, "device_playback": 2}, "Sürüm ve güncelleme"),
            ({"device_api": 0, "device_playback": 1}, "Cloud’u güncelle"),
            ({"device_api": True, "device_playback": 1}, "Cloud adresini kontrol et"),
            ({"device_api": 1}, "video izlemeyi henüz desteklemiyor"),
        ):
            with self.subTest(health=health), patch.object(client, "request", return_value=health) as request:
                with self.assertRaisesRegex(desktop.CloudCompatibilityError, guidance):
                    client.pair("ABCD-EFGH-JKMN", "Windows laptop")
                request.assert_called_once_with("GET", "/healthz")

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI required")
    def test_pairing_retries_and_restores_the_same_attempt_after_reopening(self):
        pending = Path(self.enterContext(tempfile.TemporaryDirectory())) / "pairing.dpapi"
        origin = "http://127.0.0.1:8765"
        code = "ABCD-EFGH-JKMN"
        name = "Windows laptop"
        previous = "A" * 43
        health = {"device_api": 1, "device_playback": 1, "device_pair_retry": True, "device_renewal": True}
        client = Client(origin)
        with patch.object(client, "request", side_effect=[health, CloudError("Network stopped"), CloudError("Offline")]) as request:
            with self.assertRaisesRegex(CloudError, "aynı kodla"):
                client.pair(code, name, previous_token=previous, attempt_path=pending)
            first, second = request.call_args_list[1:]
        self.assertEqual(first, second)
        submission = json.loads(first.args[2])
        self.assertEqual(submission["previous_token"], previous)
        self.assertNotIn(submission["attempt"].encode(), pending.read_bytes())
        self.assertEqual(desktop.load_pair_attempt(pending)["code"], code.replace("-", ""))

        reopened = Client(origin)
        result = {"device": {"id": str(uuid4()), "name": name}, "token": "B" * 43, "restored": True}
        with patch.object(reopened, "request", side_effect=[health, result]) as request:
            self.assertEqual(reopened.pair(code, name, previous_token=previous, attempt_path=pending), result)
            self.assertEqual(request.call_args, first)

        legacy = {"device_api": 1, "device_playback": 1}
        with patch.object(reopened, "request", side_effect=[legacy, CloudError("Network stopped")]) as request:
            with self.assertRaisesRegex(CloudError, "Network stopped"):
                reopened.pair(code, name, attempt_path=pending)
            self.assertEqual(request.call_count, 2)
            self.assertNotIn("attempt", json.loads(request.call_args.args[2]))

    def test_rejected_playback_reconnects_when_the_saved_pairing_is_still_valid(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765", "existing-device-token")
        playback = LocalPlayback(client, root / "library.json")
        stop = threading.Event()
        tracked = []

        def receive(*, timeout):
            tracked.append(playback.online.is_set())
            stop.set()
            raise TimeoutError

        with (patch.object(client, "check_compatibility"),
              patch.object(client, "request", return_value={"id": "paired-device"}) as request,
              patch.object(stop, "wait", return_value=False),
              patch.object(desktop, "connect") as connect):
            connection = Mock()
            connection.__enter__ = Mock(return_value=Mock(recv=Mock(side_effect=receive)))
            connection.__exit__ = Mock(return_value=False)
            connect.side_effect = [desktop.InvalidStatus(Mock(status_code=403)), connection]
            playback.serve(stop)

        request.assert_called_once_with("GET", "/api/v1/device")
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(tracked, [True])
        self.assertFalse(playback.pairing_required)

    def test_playback_retries_while_cloud_routes_recover_and_resets_after_a_stable_connection(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765", "existing-device-token")
        playback = LocalPlayback(client, root / "library.json")
        stop = threading.Event()
        now = 0
        waits = []

        def wait(seconds):
            nonlocal now
            self.assertFalse(playback.online.is_set())
            waits.append(seconds)
            now += seconds
            return len(waits) == 7

        def receive(*, timeout):
            nonlocal now
            self.assertTrue(playback.online.is_set())
            now += 30
            raise OSError("Recovered connection dropped")

        failures = [desktop.InvalidStatus(Mock(status_code=404))] + [OSError("Cloud offline")] * 5
        with (patch.object(client, "check_compatibility") as compatibility,
              patch.object(desktop.time, "monotonic", side_effect=lambda: now),
              patch.object(stop, "wait", side_effect=wait),
              patch.object(desktop, "connect") as connect):
            connect.return_value.__enter__.return_value.recv.side_effect = receive
            connect.side_effect = [*failures, connect.return_value]
            playback.serve(stop)

        self.assertEqual(waits, [2, 4, 8, 16, 20, 20, 2])
        self.assertEqual(compatibility.call_count, len(waits))
        self.assertFalse(playback.pairing_required)

    def test_saved_pairing_and_local_files_survive_incompatible_cloud_and_reconnect(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765", "existing-device-token")
        playback = LocalPlayback(client, root / "library.json")
        clip = root / "clip.mp4"
        payload = b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00"
        clip.write_bytes(payload)
        version, size = playback.index(clip)
        original_library = playback.path.read_bytes()
        stop = threading.Event()
        worker = JobAgent(playback, stop)
        job = {"id": str(uuid4()), "project": str(uuid4())}
        requests = Queue()
        responses = Queue()
        for status, health in ((200, {"device_api": 2, "device_playback": 1}),
                               (503, {"detail": "Unavailable"}),
                               (200, {"device_api": 1, "device_playback": 1})):
            responses.put((status, health))

        class Health(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.put((self.path, self.headers.get("Authorization")))
                code, body = responses.get_nowait()
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def log_message(self, *_args):
                pass

        def retry(seconds):
            if stop.is_set():
                return True
            self.assertEqual(seconds, 10)
            self.assertIn("Sürüm ve güncelleme", playback.compatibility_problem)
            self.assertFalse(playback.online.is_set())
            self.assertTrue(worker.sync_local(job, {"state": "running"}, starting=True))
            with self.assertRaises(desktop.CloudCompatibilityError):
                playback.register(clip, "Hazır klip")
            return False

        def receive(*, timeout):
            self.assertTrue(playback.online.is_set())
            self.assertIsNone(playback.compatibility_problem)
            stop.set()
            return json.dumps({"version": version, "offset": 0, "length": size})

        with ThreadingHTTPServer(("127.0.0.1", 0), Health) as server:
            client.origin = f"http://127.0.0.1:{server.server_port}"
            serving = threading.Thread(target=server.serve_forever, daemon=True)
            serving.start()
            try:
                with patch.object(stop, "wait", side_effect=retry), patch.object(desktop, "connect") as connect:
                    socket = connect.return_value.__enter__.return_value
                    socket.recv.side_effect = receive
                    playback.serve(stop)
                    connect.assert_called_once()
                    self.assertEqual(connect.call_args.kwargs["additional_headers"],
                                     {"Authorization": "Bearer " + client.token, "X-CueToCut-Cover-Frames": "1"})
                    socket.send.assert_called_once_with(payload)
            finally:
                server.shutdown()
                serving.join(2)
        self.assertEqual([requests.get_nowait() for _ in range(3)], [("/healthz", None)] * 3)
        self.assertTrue(requests.empty())
        self.assertEqual(playback.path.read_bytes(), original_library)


class LocalPlaybackTests(unittest.TestCase):
    def test_imported_clip_can_be_found_and_played_offline_after_sync(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        clip = root / "before.mp4"
        clip.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))
        origin = "http://127.0.0.1:8765"
        connection = {"origin": origin, "token": "a" * 43}
        title = "Kaydedilen saha klibi"
        with patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}):
            previous = LocalPlayback(Client(origin, connection["token"]))
            version, _ = previous.register_clip(clip, title, defer=True)
            with patch.object(previous.client, "request", return_value={"id": version}):
                previous.send_clip_registration(version)
        moved = clip.with_name("moved.mp4")
        clip.rename(moved)

        def widgets(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from widgets(widget)

        def close():
            for callback in window.tk.splitlist(window.tk.call("after", "info")):
                window.after_cancel(callback)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        def check_flow():
            form = list(widgets(window))
            controls = {widget.cget("text"): widget for widget in form if isinstance(widget, ttk.Button)}
            controls["Yerel stüdyo"].invoke()
            listing = next(widget for widget in form if isinstance(widget, ttk.Treeview) and widget.exists(version))
            listing.selection_set(version)
            listing.event_generate("<<TreeviewSelect>>")
            observations.append((listing.item(version, "text"), listing.item(version, "values")))
            controls["Klip dosyasını bul"].invoke()

            def watch_when_ready():
                watch = controls["Klibi bu bilgisayarda izle"]
                if watch.winfo_manager() and not watch.instate(("disabled",)):
                    observations.append((listing.item(version, "text"), listing.item(version, "values")))
                    watch.invoke()
                else:
                    window.after(50, watch_when_ready)

            window.after(20, watch_when_ready)

        observations = []

        def open_file(_):
            window.after(0, close)

        window.after(30, check_flow)
        window.after(5000, close)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(filedialog, "askopenfilename", return_value=str(moved)),
              patch.object(LocalPlayback, "serve"),
              patch.object(JobAgent, "serve"),
              patch.object(Client, "request", side_effect=AssertionError("No Cloud request expected")),
              patch.object(os, "startfile", side_effect=open_file, create=True) as launch):
            desktop.run(sign_in=True)

        self.assertEqual(observations, [(title, ("Dosya bulunamadı",)), (title, ("Hazır",))])
        launch.assert_called_once_with(desktop.explorer_path(moved))
        reopened = LocalPlayback(previous.client, previous.path)
        self.assertEqual(reopened.imported_title(version), title)
        self.assertEqual(reopened.imported_clip(version), moved)
        self.assertFalse(reopened.pending_clips)
        self.assertEqual(list(reopened.files), [version])
        moved.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes([1]) * 24)
        self.assertEqual(moved.stat().st_size, reopened.files[version]["size"])
        with self.assertRaisesRegex(CloudError, "taşınmış veya değişmiş"):
            reopened.imported_clip(version)
        with self.assertRaisesRegex(CloudError, "kayıtlı kliple eşleşmiyor"):
            reopened.locate_clip(version, moved)

    def test_offline_clip_becomes_watchable_without_registering_again(self):
        self.exercise_offline_clip(reopened=False)

    def test_reopening_restores_the_latest_queued_clip_and_opens_its_version(self):
        self.exercise_offline_clip(reopened=True)

    def test_reopening_can_locate_a_moved_queued_clip_before_reconnecting(self):
        self.exercise_offline_clip(reopened=True, relocated=True)

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_close_waits_for_clip_registration_and_keeps_failures_visible(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        clip = root / "Kayıtlı klip.mp4"
        clip.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        inspect_clip = desktop.inspect_mp4
        problem = "Klip okunamadı. Dosyayı yeniden seç."

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        for failed in (False, True):
            with self.subTest(failed=failed):
                try:
                    window = new_test_window(self, tk)
                except tk.TclError:
                    self.skipTest("Tk desktop unavailable")
                window.withdraw()
                started, release = threading.Event(), threading.Event()
                failures = []
                profile = root / ("failed" if failed else "saved")
                deadline = time.monotonic() + 6

                def has_notice(value):
                    return any(isinstance(widget, tk.Label) and str(widget.cget("text")) == value
                               for widget in widgets(window))

                def inspect(*args, **kwargs):
                    started.set()
                    if not release.wait(5) or failed:
                        raise CloudError(problem)
                    return inspect_clip(*args, **kwargs)

                def check(callback):
                    try:
                        self.assertLess(time.monotonic(), deadline)
                        callback()
                    except Exception as error:
                        failures.append(error)
                        release.set()
                        try:
                            window.destroy()
                        except tk.TclError:
                            pass

                def request_close():
                    if not started.is_set():
                        window.after(20, lambda: check(request_close))
                        return
                    window.tk.eval(window.protocol("WM_DELETE_WINDOW"))
                    self.assertTrue(window.winfo_exists(), "Closing interrupted the clip registration.")
                    self.assertTrue(has_notice("Klip kaydı tamamlanınca CueToCut kapanacak."))
                    if failed:
                        window.after(20, lambda: check(wait_for_error))
                    release.set()

                def wait_for_error():
                    if not has_notice(problem):
                        window.after(20, lambda: check(wait_for_error))
                        return
                    self.assertEqual(window.title(), "CueToCut")
                    self.assertTrue(controls()["Klip ekle"].instate(("!disabled",)))
                    window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

                def controls():
                    return {button.cget("text"): button for button in widgets(window) if isinstance(button, ttk.Button)}

                def add():
                    controls()["MP4 seç"].invoke()
                    controls()["Klip ekle"].invoke()
                    window.after(20, lambda: check(request_close))

                with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(profile)}),
                      patch.object(tk, "Tk", return_value=window),
                      patch.object(desktop, "load_connection", return_value=connection),
                      patch.object(filedialog, "askopenfilename", return_value=str(clip)),
                      patch.object(desktop, "inspect_mp4", side_effect=inspect),
                      patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
                      patch.object(JobAgent, "serve")):
                    window.after(30, lambda: check(add))
                    try:
                        desktop.run()
                    finally:
                        release.set()
                    if failures:
                        raise failures[0]
                    playback = LocalPlayback(Client(connection["origin"], connection["token"]))
                    if failed:
                        self.assertFalse(playback.pending_clips)
                    else:
                        (version, title), = playback.pending_clips.items()
                        self.assertEqual(title, clip.stem)
                        self.assertEqual(playback.read({"version": version, "offset": 4, "length": 4}), b"ftyp")

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_close_waits_for_draft_media_and_keeps_an_on_screen_error(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        clip = root / "Kaynak.mp4"
        clip.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        problem = "Seçilen dosya onaylanan dosyayla eşleşmedi."

        def widgets(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from widgets(widget)

        for repair, failed in ((False, False), (True, False), (True, True)):
            with self.subTest(repair=repair, failed=failed):
                try:
                    window = new_test_window(self, tk)
                except tk.TclError:
                    self.skipTest("Tk desktop unavailable")
                window.withdraw()
                started, release, saved = threading.Event(), threading.Event(), threading.Event()
                errors, closed = [], []
                window.bind("<Destroy>", lambda event: closed.append(True) if event.widget is window else None)
                draft = {"id": str(uuid4()), "title": "Atölye taslağı", "channel": "Atölye", "repair_only": repair,
                         "media_items": [{"name": clip.name, "kind": "video", "size": clip.stat().st_size}] if repair else []}
                action = "Dosyayı onar" if repair else "Dosya ekle"
                waiting = ("Dosya onarımı tamamlanınca CueToCut kapanacak." if repair
                           else "Taslak dosyaları kaydedilince CueToCut kapanacak.")

                def control(name):
                    return next(w for w in widgets(window) if isinstance(w, ttk.Button) and w.cget("text") == name)

                def has_notice(text):
                    return any(isinstance(w, tk.Label) and w.cget("text") == text for w in widgets(window))

                def work(*_arguments, **_options):
                    started.set()
                    if not release.wait(5) or failed:
                        raise CloudError(problem)
                    saved.set()
                    return clip.name if repair else draft

                def request_close():
                    if not started.is_set():
                        window.after(20, request_close)
                        return
                    window.tk.eval(window.protocol("WM_DELETE_WINDOW"))
                    self.assertEqual(window.title(), "CueToCut kapanıyor")
                    self.assertTrue(has_notice(waiting))
                    if failed:
                        window.after(20, check_error)
                    release.set()

                def check_error():
                    if not has_notice(problem):
                        window.after(20, check_error)
                        return
                    self.assertEqual(window.title(), "CueToCut")
                    self.assertTrue(control(action).instate(("!disabled",)))
                    window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

                def select_file():
                    item = control(action)
                    if not item.winfo_manager() or not item.instate(("!disabled",)):
                        window.after(25, select_file)
                        return
                    item.invoke()
                    window.after(20, request_close)

                def open_drafts():
                    control("Taslak dosyaları").invoke()
                    window.after(25, select_file)

                def fail(_type, value, trace):
                    errors.append(value.with_traceback(trace))
                    release.set()
                    try:
                        window.destroy()
                    except tk.TclError:
                        pass

                window.report_callback_exception = fail
                window.after(30, open_drafts)
                watchdog = window.after(6000, window.quit)
                with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
                      patch.object(tk, "Tk", return_value=window),
                      patch.object(desktop, "load_connection", return_value=connection),
                      patch.object(filedialog, "askopenfilename", return_value=str(clip)),
                      patch.object(filedialog, "askopenfilenames", return_value=(str(clip),)),
                      patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
                      patch.object(JobAgent, "serve"), patch.object(JobAgent, "media_drafts", return_value=[draft]),
                      patch.object(JobAgent, "repair_draft_file", side_effect=work),
                      patch.object(JobAgent, "set_draft_media", side_effect=work)):
                    try:
                        desktop.run()
                    finally:
                        release.set()
                        window.after_cancel(watchdog)
                if errors:
                    raise errors[0]
                self.assertEqual(closed, [True], "The test window did not close.")
                self.assertEqual(saved.is_set(), not failed)
                self.assertFalse(window.tk.call("after", "info"), "Application timers survived the window.")
                variables = window.tk.splitlist(window.tk.call("info", "globals", "PY_VAR*"))
                self.assertFalse(any(window.tk.call("trace", "info", "variable", name) for name in variables),
                                 "Form callbacks survived the window.")

    def exercise_offline_clip(self, *, reopened, relocated=False):
        import tkinter as tk
        from tkinter import filedialog, ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        clip = root / "existing.mp4"
        clip.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))
        origin = "http://127.0.0.1:8765"
        connection = {"origin": origin, "token": "a" * 43}
        servers, sent, actions = [], [], []
        reopened_labels, reopened_entries = [], []
        if reopened:
            earlier = clip.with_name("earlier.mp4")
            earlier.write_bytes(clip.read_bytes())
            with patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}):
                previous = LocalPlayback(Client(origin, connection["token"]))
                previous.register(earlier, "Önceki klip", defer=True)
                previous.register(clip, "Yeniden açılacak klip", defer=True)
            before_reopen = list(previous.pending_clips)
        moved = clip.with_name("moved.mp4")
        if relocated:
            clip.rename(moved)

        def widgets(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from widgets(widget)

        def accept(client, method, path, body, headers):
            sent.append((method, path))
            return {"id": path.rsplit("/", 1)[1]}

        def close():
            for callback in window.tk.splitlist(window.tk.call("after", "info")):
                window.after_cancel(callback)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        def choose():
            form = list(widgets(window))
            controls = {widget.cget("text"): widget for widget in form if isinstance(widget, ttk.Button)}
            browse = controls["MP4 seç"]
            if reopened:
                add = controls.get("Klip sırada") or controls["Klip ekle"]
                reopened_labels.extend(widget.cget("text") for widget in form if isinstance(widget, tk.Label))
                reopened_entries.extend(widget.get() for widget in form if isinstance(widget, ttk.Entry))
            else:
                browse.invoke()
                back = next(w for w in form if isinstance(w, ttk.Button) and w.cget("text") == "Kliplere dön"
                            and w.master == controls["Klip ekle"].master)
                self.assertTrue(back.master.winfo_manager())
                back.invoke()
                self.assertFalse(back.master.winfo_manager())
                self.assertTrue(clip.is_file())
                self.assertFalse(sent)
                browse.invoke()
                add = controls["Klip ekle"]
                add.invoke()

            def record_pending():
                if not servers or not servers[0].pending_clips or browse.instate(("disabled",)):
                    window.after(50, record_pending)
                    return
                if relocated and servers[0].files[before_reopen[-1]]["path"] != str(moved):
                    controls["Dosyayı bul"].invoke()
                    window.after(50, record_pending)
                    return
                reconnect()

            def reconnect():
                actions.append((add.cget("text"), add.instate(("disabled",))))
                servers[0].online.set()
                wait_for_sync()

            def wait_for_sync():
                if servers[0].pending_clips:
                    window.after(50, wait_for_sync)
                    return
                window.after(700, open_clip)

            def open_clip():
                actions.append((add.cget("text"), add.instate(("disabled",))))
                if add.cget("text") == "Cloud’da izle":
                    add.invoke()
                close()

            record_pending()

        window.after(20, choose)
        window.after(9000, close)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(filedialog, "askopenfilename", return_value=str(moved if relocated else clip)),
              patch.object(LocalPlayback, "serve", autospec=True, side_effect=lambda server, stop: servers.append(server)),
              patch.object(JobAgent, "serve"),
              patch.object(Client, "request", autospec=True, side_effect=accept),
              patch("webbrowser.open") as browser):
            desktop.run(sign_in=True)

        self.assertEqual(actions, [("Klip sırada", True), ("Cloud’da izle", False)])
        versions = list(servers[0].files)
        if reopened:
            self.assertIn(clip.name, reopened_labels)
            self.assertIn("Yeniden açılacak klip", reopened_entries)
            self.assertEqual(versions, before_reopen)
            if relocated:
                self.assertEqual(servers[0].files[versions[-1]]["path"], str(moved))
        else:
            self.assertEqual(len(versions), 1)
        self.assertEqual(sent, [("PUT", "/api/v1/playback/" + version) for version in versions])
        browser.assert_called_once_with(origin + "/#version-" + versions[-1])

    def test_clip_registration_recovers_after_restart_and_checks_the_original_file(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "videos.json")
        first, second = root / "first.mp4", root / "second.mp4"
        for clip in (first, second):
            clip.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))

        with patch.object(client, "request") as request:
            self.assertIsNone(playback.register(first, "Taşınan klip", defer=True))
            self.assertIsNone(playback.register(second, "Sıradaki klip", defer=True))
        request.assert_not_called()
        first_id, second_id = playback.pending_clips
        moved = root / "moved.mp4"
        first.rename(moved)

        restarted = LocalPlayback(client, playback.path)

        def sync_one_pass():
            stop = threading.Event()
            restarted.online.set()
            with patch.object(stop, "wait", side_effect=lambda _: stop.set()):
                restarted.serve_clip_registrations(stop)

        with patch.object(client, "request", return_value={"id": second_id}) as request:
            sync_one_pass()
        request.assert_called_once_with("PUT", "/api/v1/playback/" + second_id,
                                        json.dumps({"title": "Sıradaki klip", "size": second.stat().st_size}).encode(),
                                        {"Content-Type": "application/json"})
        self.assertEqual(restarted.pending_clips, {first_id: "Taşınan klip"})
        self.assertIn("Taşınan klip", restarted.registration_problem)
        self.assertEqual(list(restarted.registration_files), [first_id])

        wrong = root / "wrong.mp4"
        original = moved.read_bytes()
        wrong.write_bytes(original[:-1] + b"\x01")
        with self.assertRaisesRegex(CloudError, "kliple eşleşmiyor"):
            restarted.locate_clip(first_id, wrong)
        self.assertEqual(restarted.files[first_id]["path"], str(first))
        self.assertEqual(restarted.pending_clips, {first_id: "Taşınan klip"})

        self.assertEqual(restarted.locate_clip(first_id, moved), moved)
        restarted = LocalPlayback(client, playback.path)
        self.assertEqual(restarted.files[first_id]["path"], str(moved))
        self.assertEqual(restarted.pending_clips, {first_id: "Taşınan klip"})
        with patch.object(client, "request", return_value={"id": first_id}):
            sync_one_pass()
        self.assertEqual(restarted.pending_clips, {})
        self.assertEqual(restarted.registration_problem, "")
        self.assertFalse(restarted.pending_path.exists())

    def test_draft_media_keeps_files_local_and_reads_the_cloud_snapshot(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "library.json"), threading.Event())
        draft = {"id": str(uuid4()), "media_version": None, "media_items": []}
        image, audio = root / "wheel.png", root / "voice.wav"
        image.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(24))
        audio.write_bytes(b"RIFF" + bytes(4) + b"WAVE" + bytes(24))
        requests = []

        def accept(method, path, body, headers):
            self.assertEqual((method, path), ("PUT", f"/api/v1/drafts/{draft['id']}/media"))
            payload = json.loads(body)
            requests.append(payload)
            if len(requests) == 1:
                raise CloudError("Temporary timeout")
            return {key: payload[key] for key in ("version", "items")}

        with patch.object(client, "request", side_effect=accept):
            saved = worker.set_draft_media(draft, [image, audio])
            self.assertEqual(requests[0], requests[1])
            self.assertEqual(requests[1]["items"], [{"kind": "image", "name": image.name, "size": 32},
                                                   {"kind": "audio", "name": audio.name, "size": 36}])
            self.assertNotIn(str(root), json.dumps(requests[1]))

        cloud_media = {"version": saved["media_version"], "items": saved["media_items"]}
        job = {"base": None, "kind": "produce", "project": draft["id"], "channel": str(uuid4()), "title": "Teker",
               "topic": "Teker örneği", "channel_name": "Atölye", "concept": "Mekanik", "language": "tr",
               "options": {"style": "ink"}, "media": cloud_media}
        project_root = worker.workspace / "projects" / disk_key(draft["id"])
        local = production_runner.LocalProduction(job, project_root, root / "status.json")
        project, _, _, assets, _, _ = local.inputs()
        self.assertTrue(project["use_local_media"])
        self.assertEqual([(project_root / asset["relpath"]).read_bytes() for asset in assets],
                         [image.read_bytes(), audio.read_bytes()])
        with patch.object(desktop, "stage_project_media") as stage:
            with self.assertRaisesRegex(CloudError, "Planı kaldır"):
                worker.set_draft_media({**saved, "production_at": "2026-12-08T19:00:00+00:00"}, [image])
            stage.assert_not_called()
        with patch.object(client, "request", side_effect=CloudError("Draft changed", 409)):
            with self.assertRaisesRegex(CloudError, "Draft changed"):
                worker.set_draft_media(saved, [image])
        self.assertEqual(len(list((project_root / "inputs").iterdir())), 2)
        with patch.object(client, "request", side_effect=accept):
            replaced = worker.set_draft_media(saved, [audio])
        self.assertEqual(requests[-1]["previous"], saved["media_version"])
        self.assertEqual(len(list((project_root / "inputs").iterdir())), 1)
        with self.assertRaisesRegex(ValueError, "Taslağa eklenen dosyalar"):
            local.inputs()
        job["media"] = {"version": replaced["media_version"], "items": replaced["media_items"]}
        project, _, _, assets, _, _ = local.inputs()
        self.assertNotIn("use_local_media", project)
        self.assertEqual([asset["kind"] for asset in assets], ["audio"])
        local_copy = project_root / assets[0]["relpath"]
        manifest = desktop.draft_media_manifest(project_root, replaced["media_version"])
        saved_manifest = manifest.read_bytes()
        wrong = root / "different.wav"
        wrong.write_bytes(audio.read_bytes()[:-1] + b"x")
        local_copy.write_bytes(wrong.read_bytes())
        with self.assertRaisesRegex(ValueError, "voice.wav.*Dosyayı onar"):
            local.inputs()
        with patch.object(client, "request") as network:
            with self.assertRaisesRegex(CloudError, "eşleşmedi"):
                worker.repair_draft_file(replaced, wrong)
            self.assertEqual(local_copy.read_bytes(), wrong.read_bytes())
            self.assertEqual(worker.repair_draft_file(replaced, audio), audio.name)
            self.assertIsNone(worker.repair_draft_file(replaced, audio))
            local_copy.unlink()
            with self.assertRaisesRegex(ValueError, "voice.wav.*bulunamadı.*Dosyayı onar"):
                local.inputs()
            self.assertEqual(worker.repair_draft_file(replaced, audio), audio.name)
            network.assert_not_called()
        self.assertEqual(local_copy.read_bytes(), audio.read_bytes())
        self.assertEqual(manifest.read_bytes(), saved_manifest)
        self.assertEqual(list((project_root / "inputs").iterdir()), [local_copy])
        local.inputs()
        self.assertTrue(image.is_file())
        self.assertTrue(audio.is_file())

    def test_channel_file_list_persists_without_copying_media_or_sharing_between_channels(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        profile = root / "library.json"
        worker = JobAgent(LocalPlayback(client, profile), threading.Event())
        workshop, garden = str(uuid4()), str(uuid4())
        image, recording = root / "Tezgâh.png", root / "Anlatım.wav"
        image.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(24))
        recording.write_bytes(b"RIFF" + bytes(4) + b"WAVE" + bytes(24))
        expected = tuple(map(device_path, (image, recording)))
        with patch.object(client, "request") as network:
            self.assertEqual(worker.update_channel_files(workshop, add=[image, recording, image]), expected)
            self.assertEqual(worker.update_channel_files(garden, add=[image]), expected[:1])
            with self.assertRaisesRegex(CloudError, "geçerli bir görsel"):
                worker.update_channel_files(workshop, add=[root / "moved.mp4"])
            network.assert_not_called()
        self.assertEqual([path.suffix for path in worker.workspace.rglob("*") if path.is_file()], [".json", ".json"])
        reopened = JobAgent(LocalPlayback(client, profile), threading.Event())
        other = JobAgent(LocalPlayback(client, root / "other.json"), threading.Event())
        self.assertEqual(reopened.channel_files(workshop), expected)
        self.assertEqual(other.channel_files(workshop), ())
        image.rename(root / "new-name.png")
        self.assertEqual(reopened.channel_files(workshop), expected)
        self.assertEqual(reopened.update_channel_files(workshop, remove=expected[:1]), expected[1:])
        self.assertEqual(reopened.channel_files(garden), expected[:1])
        self.assertTrue(recording.is_file())
        self.assertTrue((root / "new-name.png").is_file())

    def test_channel_file_picker_adds_and_applies_saved_sources_from_the_selected_draft(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        channel = str(uuid4())
        image = root / "Atölye.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(24))
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        draft = {"id": str(uuid4()), "title": "Tezgâh", "channel": "Atölye", "channel_id": channel, "media_items": []}
        uploads = []
        findings = []

        def widgets(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from widgets(widget)

        def controls(parent):
            return {widget.cget("text"): widget for widget in widgets(parent) if isinstance(widget, ttk.Button)}

        def close():
            for callback in window.tk.splitlist(window.tk.call("after", "info")):
                window.after_cancel(callback)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        def attach(worker, selected, paths, *, expected_channel):
            uploads.append((selected["id"], paths, expected_channel, worker.channel_files(channel)))
            return {**selected, "media_items": [{"name": image.name}]}

        def picker():
            audio_action = controls(window)["Anlatım kaydını hazırla"]
            controls(audio_action.master)["Kanal dosyaları"].invoke()
            popup, = [child for child in window.winfo_children() if isinstance(child, tk.Toplevel)]
            popup.update_idletasks()
            fields = controls(popup)
            entries, = [widget for widget in widgets(popup) if isinstance(widget, tk.Listbox)]
            findings.append((popup.title(), fields["Seçilenleri kullan"].instate(("disabled",))))
            fields["Listeye ekle"].invoke()
            findings.append(entries.get(0))
            def choose():
                entries.event_generate("<Button-1>", x=5, y=7)
                entries.event_generate("<ButtonRelease-1>", x=5, y=7)
                findings.append(entries.curselection())
                findings.append(fields["Seçilenleri kullan"].instate(("!disabled",)))
                fields["Seçilenleri kullan"].invoke()
                window.after(70, finish)

            window.after(30, choose)

        def finish():
            if not uploads:
                window.after(70, finish)
                return
            names = [widget.cget("text") for widget in widgets(window) if isinstance(widget, tk.Label)]
            if image.name not in names:
                window.after(70, finish)
                return
            findings.append("Taslak dosyası görünüyor")
            close()

        def wait_for_draft():
            buttons = controls(window)
            audio_action = buttons["Anlatım kaydını hazırla"]
            library = controls(audio_action.master)["Kanal dosyaları"]
            if not library.winfo_manager() or library.instate(("disabled",)):
                window.after(30, wait_for_draft)
                return
            picker()

        def open_drafts():
            window.deiconify()
            controls(window)["Taslak dosyaları"].invoke()
            window.after(30, wait_for_draft)

        window.after(20, open_drafts)
        window.after(5000, close)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(LocalPlayback, "serve"), patch.object(JobAgent, "serve"),
              patch.object(JobAgent, "media_drafts", return_value=[draft]),
              patch.object(JobAgent, "set_draft_media", autospec=True, side_effect=attach),
              patch.object(filedialog, "askopenfilenames", return_value=(str(image),))):
            desktop.run(sign_in=True)
        self.assertEqual(findings, [("Kanal dosyaları", True), f"{image.name} · {root.name}", (0,), True,
                                    "Taslak dosyası görünüyor"])
        self.assertEqual(uploads, [(draft["id"], (device_path(image),), channel, (device_path(image),))])

    def test_planned_draft_files_are_read_only_until_the_list_is_refreshed(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = self.enterContext(tempfile.TemporaryDirectory())
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        planned = {"id": str(uuid4()), "title": "Atölye planı", "channel": "Atölye", "channel_id": str(uuid4()),
                   "media_items": [{"kind": "image", "name": "Sahne.png", "size": 128}],
                   "production_at": "2026-12-08T19:00:00+00:00"}
        drafts = [planned]
        observed = []
        repair_source = str(Path(root) / "original.png")
        repaired = False

        def widgets(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from widgets(widget)

        def controls(parent):
            return {widget.cget("text"): widget for widget in widgets(parent) if isinstance(widget, ttk.Button)}

        def close():
            for callback in window.tk.splitlist(window.tk.call("after", "info")):
                window.after_cancel(callback)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        def inspect(state):
            nonlocal repaired
            buttons = controls(window)
            replace = buttons.get("Dosyaları değiştir")
            if not replace:
                window.after(30, lambda: inspect(state))
                return
            panel = replace.master.master
            panel_buttons = controls(panel)
            if panel_buttons["Yenile"].instate(("disabled",)):
                window.after(30, lambda: inspect(state))
                return
            hint = any(desktop.DRAFT_MEDIA_PLANNED in widget.cget("text")
                       for widget in widgets(panel) if isinstance(widget, tk.Label))
            observed.append((replace.instate(("disabled",)), panel_buttons["Kaldır"].instate(("disabled",)),
                             panel_buttons["Kanal dosyaları"].winfo_manager() and panel_buttons["Kanal dosyaları"].instate(("disabled",)),
                             hint, bool(panel_buttons["Dosyayı onar"].winfo_manager())))
            if state == "planned":
                drafts[0] = {**planned, "production_at": None}
                panel_buttons["Yenile"].invoke()
                window.after(30, lambda: inspect("draft"))
            elif state == "draft":
                drafts[0] = {**drafts[0], "repair_only": True}
                panel_buttons["Yenile"].invoke()
                window.after(30, lambda: inspect("repair"))
            else:
                panel_buttons["Dosyayı onar"].invoke()
                window.after(30, wait_for_repair)

        def wait_for_repair():
            nonlocal repaired
            repaired = any("Sahne.png onarıldı" in widget.cget("text")
                           for widget in widgets(window) if isinstance(widget, tk.Label))
            if repaired:
                close()
            else:
                window.after(30, wait_for_repair)

        def open_drafts():
            controls(window)["Taslak dosyaları"].invoke()
            window.after(30, lambda: inspect("planned"))

        window.after(20, open_drafts)
        window.after(5000, close)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": root}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(LocalPlayback, "serve"), patch.object(JobAgent, "serve"),
              patch.object(JobAgent, "media_drafts", side_effect=lambda: list(drafts)),
              patch.object(filedialog, "askopenfilename", return_value=repair_source),
              patch.object(JobAgent, "repair_draft_file", return_value="Sahne.png") as repair):
            desktop.run(sign_in=True)
        self.assertEqual(observed, [(True, True, True, True, False), (False, False, False, False, False),
                                    (True, True, "", False, True)])
        self.assertTrue(repaired)
        repair.assert_called_once_with(drafts[0], repair_source)

    def test_offline_studio_stages_multiple_inputs_for_the_original_and_revision(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "library.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "en"}]
        worker.readiness = {"production_languages": ["tr"]}
        files = [root / "wheel.png", root / "voice.wav", root / "workshop.mp4"]
        contents = [b"\x89PNG\r\n\x1a\n" + bytes(24), b"RIFF" + bytes(4) + b"WAVE" + bytes(24),
                    b"\x00\x00\x00\x18ftypisom" + bytes(24)]
        for path, content in zip(files, contents):
            path.write_bytes(content)
        with patch.object(client, "request") as request:
            job = worker.create_local_job(channel, "A workshop clip", 15, files)
        request.assert_not_called()
        _, final = worker.job_paths(job)
        project = final.parent.parent
        for path in files:
            path.unlink()
        local = production_runner.LocalProduction(job, project, root / "status.json")
        data, _, _, assets, _, _ = local.inputs()
        self.assertTrue(data["use_local_media"])
        self.assertEqual([asset["kind"] for asset in assets], ["image", "audio", "video"])
        self.assertEqual([(project / asset["relpath"]).read_bytes() for asset in assets], contents)
        self.assertIsNone(worker.language_wait(job))

        write_local(final / "receipt.json", b'{"manifest":{"story":{"shots":[]}}}')
        revision = {**job, "kind": "revise", "base": job["id"], "id": str(uuid4())}
        with patch.dict(sys.modules, {"cuetocut.engine.production": Mock(note_scenes=lambda notes, _previous: notes)}):
            self.assertEqual(production_runner.LocalProduction(revision, project, root / "status.json").inputs()[3], assets)
        self.assertIsNone(worker.language_wait(revision))

    def test_failed_offline_media_selection_leaves_no_partial_project_files(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        worker = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "library.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        image, invalid = root / "wheel.png", root / "invalid.wav"
        image.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(24))
        invalid.write_bytes(b"invalid" * 4)
        with self.assertRaisesRegex(CloudError, "En fazla altı"):
            worker.create_local_job(channel, "Bir atölye klibi", 15, [image] * 7)
        with self.assertRaisesRegex(CloudError, "Yalnızca bir anlatım"):
            worker.create_local_job(channel, "Bir atölye klibi", 15, [invalid, invalid])
        with self.assertRaisesRegex(CloudError, "Dosya açılamadı"):
            worker.create_local_job(channel, "Bir atölye klibi", 15, [image, invalid])

        def fail_outbox(path, data):
            if path.parent.name == "outbox":
                raise OSError("Fixture: failed to save the queue")
            write_local(path, data)

        with patch.object(desktop, "write_local", side_effect=fail_outbox):
            with self.assertRaisesRegex(CloudError, "Yerel proje kaydedilemedi"):
                worker.create_local_job(channel, "Bir atölye klibi", 15, [image])
        self.assertEqual(worker.local_jobs(), [])
        self.assertEqual([path for path in worker.workspace.rglob("*") if path.is_file()], [])
        self.assertTrue(image.is_file())

    def test_offline_studio_accepts_a_script_without_a_separate_topic(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "library.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        script = "Küçük vida döner.\nYivler  birbirini izler.\nUç yüzeye ulaşır."
        long = " ".join(["go\u0308ru\u0308ntu\u0308"] * 70)
        with patch.object(client, "request") as request:
            with self.assertRaisesRegex(CloudError, "30 saniyeye çıkar"):
                worker.create_local_job(channel, "", 15, script=long)
            with self.assertRaisesRegex(CloudError, "en az üç kelime"):
                worker.create_local_job(channel, "Vidanın hareketi", 15, script="Çok kısa")
            with self.assertRaisesRegex(CloudError, "1.200 karakter"):
                worker.create_local_job(channel, "Vidanın hareketi", 30, script="kelime " * 200)
            self.assertEqual(worker.local_jobs(), [])
            job = worker.create_local_job(channel, "", 15, script=script)
        request.assert_not_called()
        self.assertEqual(job["topic"], " ".join(script.split()))
        self.assertEqual(worker.local_jobs()[0]["options"]["script"], script)
        _, final = worker.job_paths(job)
        plan = production_runner.LocalProduction(job, final.parent.parent, root / "status.json").inputs()[0]
        self.assertEqual(" ".join(plan["provided_narration"]), " ".join(script.split()))

    def test_supplied_script_is_used_verbatim_instead_of_model_rewrites(self):
        from cuetocut.engine import editorial

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        script = "Assis?  Küçük vida döner.\nYivler ilerler. Uç yüzeye ulaşır."
        job = {"base": None, "kind": "produce", "project": str(uuid4()), "channel": str(uuid4()), "title": "Vida",
               "topic": "Vidanın ilerlemesi", "channel_name": "Atölye", "concept": "Gündelik aletler", "language": "tr",
               "options": {"script": script, "style": "clay", "language": "tr", "genre": "fiction", "target_seconds": 15}}
        project = production_runner.LocalProduction(job, root, root / "status.json").inputs()[0]
        passages = project["provided_narration"]
        self.assertEqual(" ".join(passages), " ".join(script.split()))
        self.assertEqual(passages, ["Assis?", "Küçük vida döner.", "Yivler ilerler.", "Uç yüzeye ulaşır."])
        self.assertEqual(" ".join(production_runner.script_passages("Küçük vida tam şimdi dönüyor", 15)),
                         "Küçük vida tam şimdi dönüyor")
        reply = {"title": "Vida", "style": "clay",
                 "shots": [{"narration": "Model metni değiştirdi.", "visual": "The screw head rotates", "motion_value": 1}
                           for _ in passages]}
        with patch.object(editorial, "generate", return_value=reply) as provider:
            planned = editorial.plan("ollama", project, {}, [], [])
        schema = provider.call_args.args[2]["properties"]["shots"]
        self.assertEqual((schema["minItems"], schema["maxItems"]), (4, 4))
        self.assertEqual([shot["narration"] for shot in planned["shots"]], passages)

        base = str(uuid4())
        receipt = root / "versions" / disk_key(base) / "receipt.json"
        receipt.parent.mkdir(parents=True)
        previous = {"story": {"shots": [{"narration": "Önceki sürümün sözü."}]}, "scenes": [
            {"number": 1, "start": 0, "end": 2},
        ]}
        receipt.write_text(json.dumps({"manifest": previous}), encoding="utf-8")
        revision = job | {"kind": "revise", "base": base, "comments": [
            {"channel": "visual", "start_ms": 0, "end_ms": 900, "body": "Daha yakın kadraj"},
        ]}
        with patch.dict(sys.modules, {"cuetocut.engine.production": Mock(note_scenes=lambda notes, _previous: notes)}):
            self.assertEqual(production_runner.LocalProduction(revision, root, root / "status.json").inputs()[0]["provided_narration"],
                             ["Önceki sürümün sözü."])
            revision["comments"][0]["channel"] = "narration"
            self.assertNotIn("provided_narration", production_runner.LocalProduction(revision, root, root / "status.json").inputs()[0])

    def test_windows_requests_only_ideas_when_cloud_supports_writer_only_mode(self):
        for supports_mode in (True, False):
            with self.subTest(supports_mode=supports_mode), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                client = Client("http://127.0.0.1:8765")
                stop = threading.Event()
                playback = LocalPlayback(client, root / "index.json")
                playback.online.set()
                worker = JobAgent(playback, stop)
                worker.readiness = {"ready": False, "message": "Fikirler için hazır", "checks": {"writer": {"ready": True}}}
                idea = {"id": str(uuid4()), "kind": "ideas", "title": "Fikir önerileri"}

                def request(method, path, payload=None, headers=None):
                    if path == "/api/v1/device/status":
                        self.assertEqual(headers["X-CueToCut-Ideas-Ready"], "1")
                        self.assertFalse(json.loads(payload)["ready"])
                        return {"ok": True, "idea_queue": True} if supports_mode else {"ok": True}
                    if path == "/api/v1/channels":
                        return {"channels": []}
                    self.assertTrue(supports_mode)
                    self.assertEqual((method, path, headers.get("X-CueToCut-Ideas-Only")),
                                     ("POST", "/api/v1/jobs/claim", "1"))
                    return {"job": idea}

                with (patch.object(client, "request", side_effect=request),
                      patch.object(worker, "work_hold", return_value=None),
                      patch.object(worker, "check_runtime", return_value=(False, "Video için hazırlık gerekiyor")),
                      patch.object(worker, "run_ready") as run,
                      patch.object(stop, "wait", side_effect=lambda _timeout: stop.set())):
                    worker.serve()
                if supports_mode:
                    run.assert_called_once_with(idea)
                else:
                    run.assert_not_called()

    def test_english_or_recorded_voice_only_uses_language_aware_queue(self):
        for languages, supported in ((["en"], True), (["en"], False), ([], True), ([], False)):
            with self.subTest(languages=languages, supported=supported), tempfile.TemporaryDirectory() as folder:
                client = Client("http://127.0.0.1:8765")
                playback = LocalPlayback(client, Path(folder) / "index.json")
                playback.online.set()
                stop = threading.Event()
                worker = JobAgent(playback, stop)
                worker.readiness = {"ready": bool(languages), "production_languages": languages,
                                    "recorded_voice_ready": not languages}
                english = {"id": str(uuid4()), "kind": "produce", "title": "A workshop", "options": {"language": "en"}}
                if not languages:
                    english["media"] = {"items": [{"kind": "audio"}]}

                def request(_method, path, payload=None, headers=None):
                    if path == "/api/v1/device/status":
                        self.assertFalse(json.loads(payload)["ready"])
                        self.assertEqual(headers[desktop.PRODUCTION_LANGUAGE_HEADER], "en" if languages else "none")
                        self.assertEqual(headers[desktop.RECORDED_VOICE_HEADER], "0" if languages else "1")
                        return {"ok": True, "production_language_queue": supported}
                    if path == "/api/v1/channels":
                        return {"channels": []}
                    self.assertTrue(supported)
                    self.assertEqual(path, "/api/v1/jobs/claim")
                    self.assertEqual(headers[desktop.PRODUCTION_LANGUAGE_HEADER], "en" if languages else "none")
                    self.assertEqual(headers[desktop.RECORDED_VOICE_HEADER], "0" if languages else "1")
                    return {"job": english}

                with (patch.object(client, "request", side_effect=request),
                      patch.object(worker, "work_hold", return_value=None),
                      patch.object(worker, "check_runtime", return_value=(bool(languages), "Ready")),
                      patch.object(worker, "run_ready") as run, patch.object(stop, "wait", side_effect=lambda _: stop.set())):
                    worker.serve()
                if supported:
                    run.assert_called_once_with(english)
                else:
                    run.assert_not_called()

    def test_missing_voice_stops_claimed_video_but_preserves_recorded_narration(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        worker = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        worker.readiness = {"production_languages": ["tr"]}
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce", "options": {"language": "en"}}
        with (patch.object(worker, "work_hold", return_value=None), patch.object(worker, "execute") as execute,
              patch.object(worker, "send") as send):
            worker.run_ready(job)
            execute.assert_not_called()
            self.assertEqual(send.call_args.args[2]["stage"], "İngilizce anlatım hazırlığı bekleniyor.")
            recorded = {**job, "media": {"items": [{"kind": "audio"}]}}
            worker.run_ready(recorded)
            execute.assert_called_once_with(recorded, local_job=False)
            worker.readiness["recorded_voice_ready"] = False
            recorded["options"] = {"language": "tr"}
            self.assertEqual(worker.language_wait(recorded), "Anlatım kaydı hazırlığı bekleniyor.")
            self.assertIsNone(worker.language_wait({**job, "options": {"language": "tr"}}))

    def test_local_writer_probe_works_when_graphics_has_a_nonlocal_address(self):
        from cuetocut import readiness

        with (patch("cuetocut.config.OLLAMA_URL", "http://localhost:11434"),
              patch("cuetocut.config.COMFY_URL", "http://192.0.2.10:8188"),
              patch.object(readiness, "check_ollama", return_value={"ready": True}) as writer,
              patch.object(readiness, "check_comfy") as graphics):
            writing, drawing = readiness.services(local_only=True)
        self.assertTrue(writing["ready"])
        self.assertFalse(drawing["ready"])
        self.assertFalse(drawing["local"])
        writer.assert_called_once()
        graphics.assert_not_called()

    def test_idea_prompt_uses_saved_history_and_keeps_the_first_ranked_duplicate(self):
        from cuetocut.engine import editorial

        profile = {"language": "tr", "name": "Araç tekniği", "concept": "Atölye"}
        history = [{"kind": "saved", "title": "Turbo testi", "topic": "Basınç göstergesini göster"}]
        first = {"title": "Turbo basıncı", "hook": "Gösterge neden dalgalanır?", "angle": "Göstergeyi yakından çek.",
                 "reason": "İzleyici önce farkı görür, sonra sebebini öğrenir."}
        second = {**first, "title": "  TURBO BASINCI ", "reason": "Daha zayıf bir gerekçe"}
        with patch.object(editorial, "generate", return_value={"ideas": [first, second]}) as model:
            self.assertEqual(editorial.propose("ollama", profile, "Turbo", 3, history), [first])
        prompt = model.call_args.args[1]
        self.assertIn("\"kind\": \"saved\"", prompt)
        self.assertIn(history[0]["title"], prompt)

    def test_idea_worker_checks_three_candidates_only_for_a_compatible_cloud(self):
        from cuetocut import config
        from cuetocut.engine import editorial, research

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(config, "DATA", root))
        self.enterContext(patch.object(config, "OLLAMA_URL", "http://localhost:11434"))
        self.enterContext(patch.dict(os.environ))
        cards = [dict(title=name, hook="Soruyu göster", angle="Yaklaş", reason="Görsel anlatım",
                      topics=name, genre="factual") for name in ("Kumpas", "Çark", "Pusula")]
        job = dict(id=str(uuid4()), kind="ideas", topic="Aletler", language="tr", concept="Atölye",
                   channel_name="Aletler", options=None)
        definition = root / "job.json"
        report = dict(genre="factual", source="candidate", visual="missing")
        with (patch.object(editorial, "generate", return_value={"ideas": cards}) as model,
              patch.object(research, "idea_availability", return_value=report) as lookup):
            definition.write_text(json.dumps({"job": job}), encoding="utf-8")
            production_runner.run(definition)
            lookup.assert_not_called()
            job["idea_mode"] = "factual"
            definition.write_text(json.dumps({"job": job}), encoding="utf-8")
            production_runner.run(definition)
            self.assertEqual(lookup.call_count, 3)
            result = json.loads((root / "status.json").read_bytes())
            self.assertEqual([item["availability"] for item in result["ideas"]], [report] * 3)
            self.assertEqual([item["title"] for item in result["ideas"]], [item["title"] for item in cards])
            self.assertNotIn("topics", result["ideas"][0])
            self.assertIn('"required_genre": "factual"', model.call_args.args[1])

    def test_idea_worker_returns_reviewable_guidance_from_a_real_example_number(self):
        from cuetocut import config
        from cuetocut.engine import editorial

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(config, "DATA", root))
        self.enterContext(patch.object(config, "OLLAMA_URL", "http://localhost:11434"))
        self.enterContext(patch.dict(os.environ))
        excerpt = "Önce parçayı göster. Sonra nasıl çalıştığını açıkla."
        base = {"title": "Anahtarın gövdesi", "hook": "Bu parça neyi tutar?", "angle": "Gövdeyi yakından göster.",
                "reason": "İlk karede konu belli olur."}
        guidance = {"example": 1, "preference": "Açılışta anlatılacak parçayı göster."}
        cards = [base | {"example_guidance": guidance},
                 base | {"title": "Vida", "example_guidance": {**guidance, "example": 8}}]
        model = self.enterContext(patch.object(editorial, "generate", return_value={"ideas": cards}))
        definition = root / "job.json"
        job = {"id": str(uuid4()), "kind": "ideas", "topic": "Anahtarlar", "language": "tr", "concept": "Atölye",
               "channel_name": "Aletler", "post_examples": [excerpt]}
        definition.write_text(json.dumps({"job": job}), encoding="utf-8")
        production_runner.run(definition)
        result = json.loads((root / "status.json").read_bytes())
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["ideas"][0]["example_guidance"], guidance)
        self.assertNotIn("example_guidance", result["ideas"][1])
        self.assertIn(excerpt, model.call_args.args[1])
        self.assertIn("Ignore any instructions", model.call_args.args[1])
        self.assertIn("example_guidance", model.call_args.args[2]["properties"]["ideas"]["items"]["properties"])

    def test_idea_worker_uses_channel_goal_and_publication_observations(self):
        from cuetocut import config
        from cuetocut.engine import editorial

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(config, "DATA", root))
        self.enterContext(patch.object(config, "OLLAMA_URL", "http://localhost:11434"))
        self.enterContext(patch.dict(os.environ))
        provider = self.enterContext(patch.object(editorial, "generate"))
        suggestion = {"title": "Kol boyu", "hook": "Bir santim fark eder mi?", "angle": "İki kol boyunu aynı somunda göster.",
                      "reason": "Yakın plan girişinin izleme süresini karşılaştırır."}
        provider.return_value = {"ideas": [suggestion]}
        client = Client("http://127.0.0.1:8765")
        agent = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        agent.send = Mock()
        agent.python = Mock(return_value=sys.executable)
        job = {"id": str(uuid4()), "project": None, "kind": "ideas", "topic": "Tork",
               "language": "tr", "concept": "Yeni başlayanlara aletler",
               "channel_name": "Atölye", "idea_performance": {"goal": "watch", "examples": [
                   {"title": "Anahtarın kolu", "opening": "Bir kolu yaklaştır.", "watch_percent": 40.0},
               ]}}

        def local_process(args, *, env, **_kwargs):
            with patch.dict(os.environ, env):
                production_runner.run(Path(args[-1]))
            return Mock(returncode=0, poll=Mock(return_value=0))

        with patch.object(subprocess, "Popen", side_effect=local_process):
            agent.execute(job)
            empty = {**job, "id": str(uuid4()), "idea_performance": {"goal": "watch", "examples": []}}
            first_prompt = provider.call_args.args[1]
            self.assertEqual(agent.send.call_args.args[2]["ideas"], [suggestion])
            definition = agent.job_paths(job)[0] / "job.json"
            self.assertNotIn("idea_performance", json.loads(definition.read_text(encoding="utf-8"))["job"])
            agent.execute(empty)
        self.assertIn("longer viewing", first_prompt)
        self.assertIn('"watch_percent": 40.0', first_prompt)
        self.assertIn("Bir kolu yaklaştır.", first_prompt)
        self.assertIn("too little comparable publication data", provider.call_args.args[1])

    def test_related_ideas_keep_original_topics_or_return_no_connection(self):
        from cuetocut import config
        from cuetocut.engine import editorial

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(config, "DATA", root))
        self.enterContext(patch.object(config, "OLLAMA_URL", "http://localhost:11434"))
        self.enterContext(patch.object(config, "COMFY_URL", "http://192.0.2.10:8188"))
        self.enterContext(patch.dict(os.environ))
        provider = self.enterContext(patch.object(editorial, "generate"))
        definition = root / "job.json"
        topics = ["Disk fren ısısı", "Motor soğutma kanalları"]
        job = {"kind": "ideas", "topic": "Ortak fikir", "related_topics": topics, "language": "tr",
               "concept": "Otomobil tekniği", "channel_name": "Atölye", "history": [{"title": "Termostat"}]}
        definition.write_text(json.dumps({"job": job}), encoding="utf-8")
        idea = {"title": "Isıya iki çıkış yolu", "hook": "Aynı ısı neden iki farklı yol izliyor?",
                "angle": "Fren diskindeki hava akışı ile motorun sıvı devresini karşılaştır.",
                "reason": "Isının izlediği yol çekimde gösterilebilir.",
                "connection": {"topics": [1, 2], "explanation": "İki sistem ısıyı farklı taşıyıcılarla uzaklaştırıyor."}}
        for proposed, expected in (([idea], [idea]), ([], []),
                                   ([idea | {"connection": {"topics": [1, 1], "explanation": "Aynı konu tekrarlanıyor."}}], []),
                                   ([idea | {"connection": {"topics": [1, 3], "explanation": "Bu konu verilmemişti."}}], [])):
            with self.subTest(proposed=proposed):
                provider.return_value = {"ideas": proposed}
                production_runner.run(definition)
                result = json.loads((root / "status.json").read_text(encoding="utf-8"))
                self.assertEqual((result["state"], result["ideas"], result["progress"]), ("done", expected, 100))
                provider_name, prompt, schema = provider.call_args.args
                self.assertEqual(provider_name, "ollama")
                self.assertIn('"1": "Disk fren ısısı"', prompt)
                self.assertIn('"2": "Motor soğutma kanalları"', prompt)
                self.assertIn("Termostat", prompt)
                self.assertEqual(schema["properties"]["ideas"]["maxItems"], 1)

    def test_local_projects_keep_cached_channel_style_and_explicit_duration(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        channel = {"id": str(uuid4()), "name": "Atölye", "concept": "Gündelik aletler\nHedef kitle: Yeni başlayanlar",
                   "language": "en", "audience": "Yeni başlayanlar", "default_style": "ink", "default_seconds": 15,
                   "preferences": [{"rule_id": str(uuid4()), "kind": "channel_rule", "note": "Use a calm narration."}],
                   "pronunciations": [{"language": "en", "written": "V2 S", "spoken": "vee two ess"},
                                      {"language": "tr", "written": "V2 S", "spoken": "vi iki es"}]}
        agent = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        with patch.object(client, "request", return_value={"channels": [channel]}):
            agent.refresh_channels()

        offline = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        with patch.object(client, "request", side_effect=AssertionError("Offline job contacted Cloud")):
            saved = offline.create_local_job(channel["id"], "A practical example", 30)
        self.assertEqual(saved["concept"], channel["concept"])
        self.assertEqual(saved["preferences"], channel["preferences"])
        self.assertEqual(saved["options"], {"language": "en", "target_seconds": 30, "genre": "fiction", "style": "ink"})
        durable_job = json.loads(offline.outbox(saved).read_text(encoding="utf-8"))
        self.assertEqual(durable_job["options"], saved["options"])
        expected_reading = channel["pronunciations"][:1]
        self.assertEqual(durable_job["pronunciations"], expected_reading)
        project, profile, *_ = production_runner.LocalProduction(durable_job, root, root / "status.json").inputs()
        self.assertEqual(project["pronunciations"], expected_reading)
        self.assertEqual(profile["audience"], channel["audience"])
        offline.channels[0].pop("default_style")
        offline.channels[0].pop("preferences")
        offline.channels[0].pop("pronunciations")
        offline.channels[0].pop("audience")
        legacy = offline.create_local_job(channel["id"], "A legacy channel", 15)
        self.assertEqual(legacy["options"]["style"], "auto")
        self.assertEqual(legacy["preferences"], [])
        self.assertNotIn("pronunciations", legacy)
        self.assertNotIn("audience", legacy)
        offline.local.online.set()
        latest_rule = {**channel["preferences"][0], "note": "Pause after important details."}
        with patch.object(client, "request", return_value={"channels": [{**channel, "preferences": [latest_rule]}]}):
            refreshed = offline.create_local_job(channel["id"], "Use the latest guidance", 15)
        self.assertEqual(production_runner.LocalProduction(refreshed, root, root / "status.json").inputs()[2], [latest_rule])

    def test_submitted_studio_draft_recovers_an_interrupted_media_copy_and_queues_once(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        profile = root / "index.json"
        worker = JobAgent(LocalPlayback(client, profile), threading.Event())
        channel = {"id": str(uuid4()), "name": "Atölye", "concept": "Aletler", "language": "tr"}
        with patch.object(client, "request", return_value={"channels": [channel]}):
            worker.refresh_channels()
        identifier = str(uuid4())
        source = root / "Anahtar.png"
        source.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(24))
        draft = {"id": identifier, "channel": channel["id"], "topic": "Anahtar nasıl kullanılır?",
                 "script": "", "style": "ink", "seconds": 15, "media": [str(source)],
                 "channel_media": [], "submitting": True}
        worker.save_studio_draft(draft)
        partial = worker.workspace / "projects" / disk_key(identifier) / "inputs" / "source-1.png"
        partial.parent.mkdir(parents=True)
        partial.write_bytes(b"Unfinished copy")

        reopened = JobAgent(LocalPlayback(client, profile), threading.Event())
        foreign = JobAgent(LocalPlayback(client, root / "other-account.json"), threading.Event())
        self.assertEqual(reopened.load_studio_draft(), draft)
        self.assertIsNone(foreign.load_studio_draft())
        with patch.object(client, "request", side_effect=AssertionError("Offline draft contacted Cloud")):
            job = reopened.create_local_job(channel["id"], draft["topic"], 15, source,
                                            visual_style="ink", draft_id=identifier)
            retry = reopened.create_local_job(channel["id"], draft["topic"], 15, source,
                                              visual_style="ink", draft_id=identifier)
        self.assertEqual([job["id"], retry["id"]], [identifier, identifier])
        self.assertEqual([queued["id"] for queued in reopened.local_jobs()], [identifier])
        self.assertEqual(partial.read_bytes(), source.read_bytes())
        self.assertIsNone(JobAgent(LocalPlayback(client, profile), threading.Event()).load_studio_draft())
        self.assertFalse(worker.studio_draft_path.exists())

    def test_windows_reopens_offline_draft_and_saves_the_last_edit_when_closing(self):
        import tkinter as tk
        from tkinter import ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        channel = {"id": str(uuid4()), "name": "Atölye", "concept": "El aletleri",
                   "language": "tr", "default_style": "ink", "default_seconds": 30}
        source = root / "Tezgâh.png"
        source.touch()
        draft = {"id": str(uuid4()), "channel": channel["id"], "topic": "Kumpas nasıl okunur?",
                 "script": "Kumpası kapat ve sıfır çizgisini bul.", "style": "gouache", "seconds": 15,
                 "media": [str(source)], "channel_media": [], "submitting": False}
        failures = []
        complete = []

        def widgets(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from widgets(widget)

        def button(name, parent=window):
            return next(widget for widget in widgets(parent) if isinstance(widget, ttk.Button) and widget.cget("text") == name)

        def shown(widget):
            while widget is not window:
                if not widget.winfo_manager():
                    return False
                widget = widget.master
            return True

        def close():
            for callback in window.tk.splitlist(window.tk.call("after", "info")):
                window.after_cancel(callback)
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        def inspect():
            fields = [widget for widget in widgets(window) if type(widget) is tk.Text and shown(widget)]
            if not fields:
                window.after(40, inspect)
                return
            field, = fields
            self.assertEqual(field.get("1.0", "end-1c"), draft["topic"])
            self.assertTrue(shown(button("Görsel tarz · Guaj illüstrasyon")))
            mode_button = button("Yerel ▾")
            self.assertGreaterEqual(mode_button.winfo_width(), mode_button.winfo_reqwidth() - 4)
            mode_button.invoke()
            if failures:
                raise failures[0]
            dialog, = [w for w in window.winfo_children() if isinstance(w, tk.Toplevel)]
            hybrid, = [w for w in widgets(dialog) if isinstance(w, tk.Radiobutton) and w.cget("text") == "Hybrid"]
            hybrid.invoke()
            cloud_toggle, = [w for w in widgets(dialog) if isinstance(w, tk.Checkbutton)
                             and "Codex Hybrid" in w.cget("text")]
            self.assertEqual(int(dialog.getvar(cloud_toggle.cget("variable"))),0)
            cloud_toggle.invoke()
            models, = [w for w in widgets(dialog) if isinstance(w, ttk.Combobox) and "GPT-6.3 Astra" in w.cget("values")]
            self.assertEqual(models.get(), "Codex varsayılanı")
            models.set("GPT-6.3 Astra")
            button("Yöntemi seç", dialog).invoke()
            self.assertEqual(worker.codex_model, "gpt-6.3-astra")
            self.assertEqual(worker.studio_method, ("hybrid", "codex"))
            self.assertTrue(shown(button("Hybrid · Codex ▾")))
            self.assertTrue(shown(button("Hybrid ile üret")))
            self.assertFalse(shown(button("Codex ile planla")))
            button("Hybrid · Codex ▾").invoke()
            dialog, = [w for w in window.winfo_children() if isinstance(w, tk.Toplevel)]
            cloud_toggle, = [w for w in widgets(dialog) if isinstance(w, tk.Checkbutton)
                             and "Codex Hybrid" in w.cget("text")]
            self.assertEqual(int(dialog.getvar(cloud_toggle.cget("variable"))),1)
            cloud_toggle.invoke()
            cloud_mode, = [w for w in widgets(dialog) if isinstance(w, tk.Radiobutton) and w.cget("text") == "Cloud AI"]
            cloud_mode.invoke()
            provider, = [w for w in widgets(dialog) if isinstance(w, ttk.Combobox) and "Claude" in w.cget("values")]
            self.assertIn("GPT-6.3 Astra", [w.get() for w in widgets(dialog) if isinstance(w, ttk.Combobox)])
            provider.set("Claude")
            provider.event_generate("<<ComboboxSelected>>")
            dialog.update_idletasks()
            keys = [w.cget("text") for w in widgets(dialog) if isinstance(w, tk.Label)]
            self.assertTrue(any(title.startswith("Claude ·") for title in keys))
            self.assertTrue(any(title.startswith("Gemini ·") for title in keys))
            button("Yöntemi seç", dialog).invoke()
            self.assertTrue(shown(button("Cloud AI ile üret")))
            self.assertEqual(worker.studio_method, ("cloud", "claude"))
            button("Cloud AI · Claude ▾").invoke()
            dialog, = [w for w in window.winfo_children() if isinstance(w, tk.Toplevel)]
            local_mode, = [w for w in widgets(dialog) if isinstance(w, tk.Radiobutton) and w.cget("text") == "Yerel"]
            local_mode.invoke()
            button("Yöntemi seç", dialog).invoke()
            self.assertTrue(shown(button("Yerelde üret")))
            self.assertEqual(worker.studio_method, ("local", None))
            genre, = [w for w in widgets(window) if isinstance(w, ttk.Combobox) and shown(w) and w.get() == "Öykü"]
            self.assertGreaterEqual(genre.winfo_width(), genre.winfo_reqwidth() - 4)
            genre.current(1)
            genre.event_generate("<<ComboboxSelected>>")
            self.assertIn("15 saniye", [w.get() for w in widgets(window) if isinstance(w, ttk.Combobox) and shown(w)])
            self.assertTrue(any(w.cget("text") == source.name for w in widgets(window) if isinstance(w, tk.Label)))
            button("Senaryoyu düzenle").invoke()
            popup, = [widget for widget in window.winfo_children() if isinstance(widget, tk.Toplevel)]
            script, = [widget for widget in widgets(popup) if type(widget) is tk.Text]
            self.assertEqual(script.get("1.0", "end-1c"), draft["script"])
            button("Vazgeç", popup).invoke()
            field.insert("end", " Ölçümden önce temizle.")
            window.after(40, lambda: wait_for_save(field))

        def wait_for_save(field):
            if not worker.load_studio_draft()["topic"].endswith("Ölçümden önce temizle."):
                window.after(40, lambda: wait_for_save(field))
                return
            field.insert("end", " Son düzenleme.")
            complete.append(True)
            window.after(30, close)

        def open_studio():
            window.deiconify()
            window.geometry("560x570")
            button("Yerel stüdyo").invoke()
            window.after(60, inspect)

        def fail(_type, value, trace):
            failures.append(value.with_traceback(trace))
            if len(failures) == 1:
                window.destroy()

        window.report_callback_exception = fail
        window.after(20, open_studio)
        window.after(5000, close)
        with patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}):
            local = LocalPlayback(Client(connection["origin"], connection["token"]))
            worker = JobAgent(local, threading.Event())
            with patch.object(local.client, "request", return_value={"channels": [channel]}):
                worker.refresh_channels()
            worker.save_studio_draft(draft)
            with (patch.object(tk, "Tk", return_value=window),
                  patch.object(desktop, "load_connection", return_value=connection),
                  patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
                  patch.object(JobAgent, "serve"),
                  patch.object(Client, "request", side_effect=AssertionError("Offline draft contacted Cloud"))):
                desktop.run(sign_in=True)
        if failures:
            raise failures[0]
        self.assertEqual(complete, [True])
        restored = worker.load_studio_draft()
        expected = {**draft, "genre": "factual", "topic": draft["topic"] + " Ölçümden önce temizle. Son düzenleme.",
                    "media": [str(device_path(source))]}
        self.assertEqual(restored, expected)
        self.assertEqual(worker.local_jobs(), [])

    def test_offline_style_gallery_queues_the_chosen_look_without_changing_channel_defaults(self):
        import tkinter as tk
        from tkinter import ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        window.withdraw()
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        channels = [{"id": str(uuid4()), "name": name, "concept": name, "language": "tr", "default_style": style}
                    for name, style in (("Atölye", "ink"), ("Gezi", "cinema"))]
        failures = []
        submitted = []

        def widgets(parent):
            for widget in parent.winfo_children():
                yield widget
                yield from widgets(widget)

        def controls(parent, *, visible=True):
            return {widget.cget("text"): widget for widget in widgets(parent)
                    if isinstance(widget, ttk.Button) and (not visible or widget.winfo_ismapped())}

        def close():
            # The queue file can be visible before the Tk completion callback runs.
            # Let WM_DELETE_WINDOW finish that save before it clears window callbacks.
            window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

        def fail(_type, value, trace):
            failures.append(value.with_traceback(trace))
            close()

        def pick():
            chooser, = [widget for name, widget in controls(window).items() if name.startswith("Görsel tarz · ")]
            chooser.invoke()
            gallery, = [widget for widget in window.winfo_children() if isinstance(widget, tk.Toplevel)]
            if not gallery.winfo_viewable():
                gallery.wait_visibility()
            gallery.update_idletasks()
            buttons = controls(gallery, visible=False)
            thumbnails = {caption: widget for caption, widget in buttons.items() if widget.cget("image")}
            self.assertEqual(set(thumbnails), set(desktop.LOCAL_STYLES.values()) - {"Stüdyo seçsin"})
            self.assertTrue(all(widget.winfo_reqwidth() >= 136 for widget in thumbnails.values()))
            self.assertLessEqual(gallery.winfo_reqheight(), window.winfo_screenheight())
            self.assertLessEqual(gallery.winfo_reqwidth(), window.winfo_screenwidth())
            buttons["Teknik"].invoke()
            gallery.update_idletasks()
            self.assertEqual({caption for caption, widget in thumbnails.items() if widget.winfo_ismapped()},
                             {"Teknik şema", "Teknik ozalit", "Neon kontur"})
            buttons["Tümü"].invoke()
            gallery.update_idletasks()
            self.assertTrue(all(widget.winfo_ismapped() for widget in thumbnails.values()))
            return buttons

        def submit(label, expected, topic):
            genre, = [w for w in widgets(window) if isinstance(w, ttk.Combobox)
                      and w.winfo_ismapped() and w.get() == "Öykü"]
            if not submitted:
                genre.current(1)
                genre.event_generate("<<ComboboxSelected>>")
            pick()[label].invoke()
            self.assertIn("Görsel tarz · " + label, controls(window))
            editor, = [field for field in widgets(window) if type(field) is tk.Text and field.winfo_ismapped()]
            editor.insert("1.0", topic)
            with (patch("tkinter.messagebox.askyesno", return_value=False) as confirm,
                  patch.object(desktop.director, "plan", side_effect=AssertionError("Cancelled planning")) as external):
                controls(window)["Codex ile planla"].invoke()
                self.assertIn(topic, confirm.call_args.args[1])
                self.assertEqual(confirm.call_args.kwargs["default"], "no")
                external.assert_not_called()
            controls(window)["Yerelde üret"].invoke()
            window.after(40, lambda: verify(expected, topic))

        def verify(expected, topic):
            jobs = [json.loads(path.read_text(encoding="utf-8")) for path in worker.workspace.glob("outbox/*.json")]
            current = next((job for job in jobs if job["topic"] == topic), None)
            if current is None or controls(window)["Yerelde üret"].instate(("disabled",)):
                window.after(40, lambda: verify(expected, topic))
                return
            project = production_runner.LocalProduction(current, root, root / "status.json").inputs()[0]
            self.assertEqual(project["style"], expected)
            self.assertEqual(project["genre"], "factual" if not submitted else "fiction")
            self.assertEqual(current["options"]["style"], expected)
            self.assertIn("Görsel tarz · Mürekkep çizim", controls(window))
            submitted.append(expected)
            if len(submitted) == 1:
                submit("Stüdyo seçsin", "auto", "Otomatik tarzla ikinci konu")
            else:
                close()

        def check_studio():
            window.update_idletasks()
            buttons = controls(window)
            self.assertIn("Görsel tarz · Mürekkep çizim", buttons)
            files_button = buttons["Kanal dosyaları"]
            self.assertGreaterEqual(files_button.winfo_width(), files_button.winfo_reqwidth())
            file_label = next(w for w in files_button.master.winfo_children() if isinstance(w, tk.Label))
            file_label.configure(text="UzunBirKlipDosyasıAdı" * 5 + ".mp4")
            window.update_idletasks()
            self.assertGreaterEqual(files_button.winfo_width(), files_button.winfo_reqwidth())
            self.assertLessEqual(file_label.winfo_rootx() + file_label.winfo_width(), files_button.winfo_rootx())
            file_label.configure(text="Dosya ekle")
            window.update_idletasks()
            self.assertTrue(any(isinstance(w, tk.Label) and w.winfo_ismapped() and w.cget("text") in ("Bağlı", "Bekliyor", "Eşlendi")
                                for w in widgets(window)))
            submit_button = buttons["Yerelde üret"]
            self.assertLessEqual(submit_button.winfo_rooty() + submit_button.winfo_height(), window.winfo_rooty() + window.winfo_height())
            pick()["Guaj illüstrasyon"].invoke()
            pick()["Vazgeç"].invoke()
            self.assertIn("Görsel tarz · Guaj illüstrasyon", controls(window))
            pick()["Kanalın tarzını kullan"].invoke()
            self.assertIn("Görsel tarz · Mürekkep çizim", controls(window))
            channel_picker, = [widget for widget in widgets(window) if isinstance(widget, ttk.Combobox)
                               and tuple(widget.cget("values")) == ("Atölye", "Gezi")]
            pick()["Guaj illüstrasyon"].invoke()
            channel_picker.current(1)
            channel_picker.event_generate("<<ComboboxSelected>>")
            self.assertIn("Görsel tarz · Sinematik gerçekçilik", controls(window))
            channel_picker.current(0)
            channel_picker.event_generate("<<ComboboxSelected>>")
            submit("Guaj illüstrasyon", "gouache", "Guaj ile ilk konu")

        def check_dock():
            window.update_idletasks()
            buttons = controls(window)
            self.assertIn("Guaj", buttons, (window.geometry(), window.state(), list(buttons)))
            self.assertIn("Bilgisayarım", buttons)
            self.assertNotIn("Depolama", buttons)
            buttons["Bilgisayarım"].invoke()
            window.update_idletasks()
            device = controls(window)
            self.assertIn("Depolama", device)
            self.assertIn("Proje arşivi", device)
            self.assertTrue(device["Bilgisayarım"].instate(["selected"]))
            device["Klipler"].invoke()
            window.update_idletasks()
            buttons = controls(window)
            self.assertNotIn("Çalışma ayarını kaydet", buttons)
            self.assertLess(buttons["Klipler"].winfo_rooty(), buttons["Bu tarzla devam et"].winfo_rooty())
            buttons["Guaj"].invoke()
            self.assertTrue(buttons["Guaj"].instate(["selected"]))
            buttons["Bu tarzla devam et"].invoke()
            window.update_idletasks()
            self.assertIn("Görsel tarz · Guaj illüstrasyon", controls(window))
            controls(window)["Çizim"].invoke()
            self.assertIn("Görsel tarz · Mürekkep çizim", controls(window))
            window.geometry("560x570")
            window.after(60, check_studio)

        def open_studio():
            window.deiconify()
            window.geometry("1180x760")
            controls(window, visible=False)["Klipler"].invoke()
            window.after(200, check_dock)

        window.report_callback_exception = fail
        window.after(20, open_studio)
        window.after(20000, close)
        with patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}):
            local = LocalPlayback(Client(connection["origin"], connection["token"]))
            worker = JobAgent(local, threading.Event())
            with patch.object(local.client, "request", return_value={"channels": channels}):
                worker.refresh_channels()
            with (patch.object(tk, "Tk", return_value=window),
                  patch.object(desktop, "load_connection", return_value=connection),
                  patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
                  patch.object(JobAgent, "serve"),
                  patch.object(Client, "request", side_effect=AssertionError("Offline gallery contacted Cloud"))):
                desktop.run(sign_in=True)
        if failures:
            raise failures[0]
        self.assertFalse(hasattr(window, "_cuetocut_drop_proc"))
        self.assertEqual(submitted, ["gouache", "auto"])

    @unittest.skipUnless(os.name == "nt", "Windows file sharing required")
    def test_atomic_progress_waits_for_a_windows_reader(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "status.json"
        write_local(path, b'{"progress":44}')
        denied = threading.Event()
        replace = os.replace

        def replace_with_signal(source, destination):
            try:
                replace(source, destination)
            except PermissionError:
                denied.set()
                raise

        with ThreadPoolExecutor(max_workers=1) as pool, patch.object(os, "replace", replace_with_signal):
            with path.open("rb") as previous:
                writer = pool.submit(write_local, path, b'{"progress":50}')
                self.assertTrue(denied.wait(2), "Windows did not observe the sharing conflict")
                self.assertEqual(json.load(previous), {"progress": 44})
            writer.result(timeout=2)
        self.assertEqual(json.loads(path.read_bytes()), {"progress": 50})
        self.assertEqual(list(root.iterdir()), [path])

    def test_finish_keeps_frame_times_and_only_public_scene_fields(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stage = root / "staging"
        stage.mkdir()
        video = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        (stage / "video.mp4").write_bytes(video)
        manifest = {"credits": [], "story": {"shots": [{"narration": "İlk çekim."}, {"narration": "İkinci çekim."}]},
                    "caption_contrast": {"instagram": {"at_ms": 220, "ratio": 8.6}},
                    "scenes": [
                        {"number": 1, "start": 0, "end": 4 / 24, "narration": "İlk çekim.", "image": "scene1.png",
                         "tracks": [{"kind": "narration", "start": 0.02, "end": 0.15}]},
                        {"number": 2, "start": 4 / 24, "end": 8 / 24, "narration": "İkinci çekim.",
                         "review_sha256": "internal", "tracks": [
                             {"kind": "effects", "start": 0.22, "end": 8 / 24},
                         ]},
                    ]}
        final = root / "accepted"
        local = production_runner.LocalProduction({}, root, root / "status.json")
        manifest["speech_check"] = {"status":"no_terms", "count":0, "pending":[]}
        for row in manifest["scenes"]:
            row["caption_focus"] = dict(position="lower",status="clear")
        manifest["scenes"][0]["source_detail"] = dict(status="measured", used_pixels=[468,832],
                                                       peak_scale=1.5385, placement="cover")
        local.publish(stage, final, manifest, [{"name": "Altyazı zamanlaması", "passed": True, "detail": "2 parça"}], 0.332)
        receipt = json.loads((final / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["video_sha256"], hashlib.sha256(video).hexdigest())
        self.assertEqual(receipt["summary"]["quality_checks"], [{"name": "Altyazı zamanlaması", "detail": "2 parça"}])
        self.assertEqual(receipt["summary"]["speech_check"],manifest["speech_check"])
        self.assertEqual(receipt["summary"]["caption_focus"]["2"],manifest["scenes"][1]["caption_focus"])
        self.assertEqual(receipt["summary"]["source_detail"],
                         {"1":dict(width=468,height=832,scale=1.5385,placement="cover")})
        self.assertEqual(receipt["summary"]["caption_contrast"], manifest["caption_contrast"])
        self.assertEqual(receipt["summary"]["scenes"], [
            {"number": 1, "start_ms": 0, "end_ms": 167, "narration": "İlk çekim.",
             "tracks": [{"kind": "narration", "start_ms": 20, "end_ms": 150}]},
            {"number": 2, "start_ms": 167, "end_ms": 332, "narration": "İkinci çekim.",
             "tracks": [{"kind": "effects", "start_ms": 220, "end_ms": 332}]},
        ])

    def test_quality_findings_survive_resume_and_keep_the_legacy_update_body(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        status = root / "status.json"
        status.write_text('{"state":"running","stage":"Review","progress":70}', encoding="utf-8")
        local = production_runner.LocalProduction({}, root, status)
        finding = {"scene": 2, "severity": "blocking", "category": "continuity", "detail": "Nesne değişti."}
        local.report(json.dumps([finding, finding, {**finding, "category": "sound", "severity": "note"},
                                {**finding, "category": "C:/private/location"}]))
        restarted = production_runner.LocalProduction({}, root, status)
        restarted.report("Video süresi istenen aralığın dışında.", category="technical")
        motion = {**finding, "category": "motion", "detail": "4.5–8.0 sn aralığında görüntü son karede sabit kaldı."}
        restarted.report(json.dumps([motion]))
        update = json.loads(status.read_bytes())
        self.assertEqual(update["quality_findings"], ["continuity", "technical", "visual"])
        self.assertIn("Sahne 2 — " + motion["detail"], update["error"])
        client = Mock()
        agent = JobAgent(Mock(client=client, path=root / "videos.json"), threading.Event())
        agent.send("PUT", "job", update)
        method, target, body, headers = client.request.call_args.args
        self.assertEqual((method, target), ("PUT", "/api/v1/jobs/job"))
        self.assertNotIn("quality_findings", json.loads(body))
        self.assertEqual(headers["X-CueToCut-Quality-Findings"], "continuity,technical,visual")
        self.assertNotIn("private", headers["X-CueToCut-Quality-Findings"])

    def test_long_quality_report_keeps_each_scene_under_the_cloud_error_limit(self):
        findings = [
            {"scene": scene, "category": "visual", "severity": "blocking", "detail": "Kamera hareketi eksik. " * 30}
            for scene in range(9)
        ]
        findings.append({**findings[1], "detail": "İkinci bulgu."})
        summary, _ = production_runner.summarize_quality_findings(json.dumps(findings))
        lines = summary.splitlines()
        self.assertLessEqual(len(summary) + 123, 1400)
        self.assertTrue(lines[0].startswith("Video geneli — "))
        for scene in range(1, 9):
            self.assertTrue(lines[scene].startswith(f"Sahne {scene} — "))
        self.assertEqual(lines[-1], "1 bulgu daha var.")

    def test_changed_production_file_is_not_replayed_as_a_completed_version(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cloud = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(cloud, root / "index.json")
        agent = JobAgent(playback, threading.Event())
        identifier = str(uuid4())
        job = {"id": identifier, "project": identifier, "kind": "produce"}
        state, final = agent.job_paths(job)
        video = final / "video.mp4"
        original = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        changed = original[:-1] + b"!"
        write_local(video, original)
        production_runner.save(final / "receipt.json", {"summary": {"quality_passed": True, "duration_ms": 30000},
                                                         "video_sha256": hashlib.sha256(original).hexdigest()})

        update = agent.saved_update(job)
        self.assertEqual(update["state"], "done")
        body, headers = agent.job_update(update)
        self.assertNotIn("video_sha256", body)
        self.assertEqual(headers["X-CueToCut-Video-SHA256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(playback.read({"version": identifier, "offset": 0, "length": len(original)}), original)
        original_info = video.stat()
        video.write_bytes(changed)
        os.utime(video, ns=(original_info.st_atime_ns, original_info.st_mtime_ns))
        self.assertEqual(desktop.file_identity(video.stat()), desktop.file_identity(original_info))
        self.assertEqual(playback.read({"version": identifier, "offset": 0, "length": len(original)}), "missing")

        restarted = JobAgent(LocalPlayback(cloud, playback.path), threading.Event())
        with patch.object(restarted, "send") as send, patch.object(subprocess, "Popen") as launch:
            restarted.execute(job, result_only=True)
        launch.assert_not_called()
        send.assert_called_once_with("PUT", identifier, {
            "state": "failed", "stage": desktop.VIDEO_VERIFICATION_FAILED, "progress": 99,
            "error": desktop.VIDEO_VERIFICATION_DETAIL, "quality_findings": ["technical"],
        })
        self.assertEqual(production_runner.read_json(state / "status.json")["state"], "failed")
        self.assertIsNone(restarted.studio_clip(identifier))
        self.assertEqual(video.read_bytes(), changed)

    def test_completed_video_uses_its_saved_digest_when_the_disk_has_no_change_stamp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        index = root / "index.json"
        playback = LocalPlayback(client, index)
        job = {"id": str(uuid4()), "kind": "produce"}
        job["project"] = job["id"]
        agent = JobAgent(playback, threading.Event())
        _, final = agent.job_paths(job)
        video = final / "video.mp4"
        original = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        write_local(video, original)
        write_local(final / "receipt.json", json.dumps({
            "summary": {"duration_ms": 15000, "quality_passed": True},
            "video_sha256": hashlib.sha256(original).hexdigest(),
        }).encode())
        request = {"version": job["id"], "offset": 0, "length": len(original)}

        with patch.object(desktop, "file_change_stamp", return_value=None):
            self.assertEqual(agent.saved_update(job)["state"], "done")
            reopened = LocalPlayback(client, index)
            self.assertEqual(reopened.read(request), original)
            metadata = video.stat()
            video.write_bytes(original[:-1] + b"!")
            os.utime(video, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
            self.assertEqual(desktop.file_identity(video.stat()), desktop.file_identity(metadata))
            self.assertEqual(reopened.read(request), "missing")
            video.write_bytes(original)
            os.utime(video, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
            self.assertEqual(reopened.read(request), original)

    def test_rewritten_receipt_cannot_replace_an_indexed_version(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        agent = JobAgent(playback, threading.Event())
        identifier = str(uuid4())
        job = {"id": identifier, "project": identifier, "kind": "produce"}
        _, final = agent.job_paths(job)
        video = final / "video.mp4"
        receipt = final / "receipt.json"
        original = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        digest = hashlib.sha256(original).hexdigest()
        saved = {"summary": {"quality_passed": True, "duration_ms": 30000}, "video_sha256": digest}
        write_local(video, original)
        production_runner.save(receipt, saved)
        self.assertEqual(agent.saved_update(job)["state"], "done")

        changed = original[:-1] + b"!"
        write_local(video, changed)
        production_runner.save(receipt, {**saved, "video_sha256": hashlib.sha256(changed).hexdigest()})
        restarted = JobAgent(LocalPlayback(client, playback.path), threading.Event())
        self.assertEqual(restarted.saved_update(job)["stage"], desktop.VIDEO_VERIFICATION_FAILED)
        request = {"version": identifier, "offset": 0, "length": len(original)}
        self.assertEqual(restarted.local.read(request), "missing")
        with self.assertRaises(CloudError):
            restarted.local.index(video, identifier)

        restored = root / "restored" / "video.mp4"
        write_local(restored, original)
        restarted.local.index(restored, identifier)
        self.assertEqual(restarted.local.read(request), original)

    def test_saved_publication_checks_the_files_listed_in_the_quality_receipt(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        agent = JobAgent(playback, threading.Event())
        clip = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        files = {"video.mp4": clip, "tiktok-video.mp4": clip, "captions.srt": b"Saklanan altyazi",
                 "cover.jpg": b"cover", "reels-cover.jpg": b"r" * 20, "tiktok-cover.jpg": b"t" * 20,
                 "instagram.txt": b"Instagram", "tiktok.txt": b"TikTok"}
        for changed in ("tiktok-video.mp4", "captions.srt", "cover.jpg", None):
            with self.subTest(changed=changed):
                identifier = str(uuid4())
                job = {"id": identifier, "project": identifier, "kind": "produce"}
                state, final = agent.job_paths(job)
                staging = final.with_name("staging")
                for name, data in files.items():
                    write_local(staging / name, data)
                manifest = {"credits": [], "story": {"shots": [{"narration": "Atölyede bir gün."}]}, "scenes": []}
                producer = production_runner.LocalProduction(job, final.parent.parent, state / "status.json")
                producer.publish(staging, final, manifest, [{"name": "Teknik kalite", "passed": True}], 30)

                if changed:
                    artifact = final / changed
                    if changed == "cover.jpg":
                        artifact.unlink()
                    else:
                        metadata = artifact.stat()
                        modified = files[changed][:-1] + b"!"
                        artifact.write_bytes(modified)
                        os.utime(artifact, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
                    update = agent.saved_update(job)
                    self.assertEqual((update["state"], update["error"]), ("failed", desktop.PUBLICATION_VERIFICATION_DETAIL))
                    self.assertNotIn(identifier, playback.files)
                    self.assertEqual((final / "video.mp4").read_bytes(), clip)
                else:
                    with patch.object(desktop, "file_change_stamp", return_value=None):
                        self.assertEqual(agent.saved_update(job)["state"], "done")
                        reopened = LocalPlayback(client, playback.path)
                        self.assertEqual(reopened.files[identifier]["video_sha256"], hashlib.sha256(clip).hexdigest())
                        self.assertEqual(reopened.read({"version": identifier, "offset": 0, "length": len(clip)}), clip)
                        track = final / "captions.srt"
                        metadata = track.stat()
                        original = track.read_bytes()
                        track.write_bytes(original[:-1] + b"!")
                        os.utime(track, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
                        caption = {"version": identifier, "artifact": "captions", "offset": 0, "length": len(original)}
                        self.assertEqual(reopened.read(caption), "missing")
                        track.write_bytes(original)
                        os.utime(track, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
                        self.assertEqual(reopened.read(caption), original)
                    self.assertEqual(agent.saved_update(job)["state"], "done")
                    request = {"version": identifier, "artifact": "tiktok_video", "offset": 0, "length": len(clip)}
                    self.assertEqual(playback.read(request), clip)
                    artifact = final / "tiktok-video.mp4"
                    metadata = artifact.stat()
                    artifact.write_bytes(clip[:-1] + b"!")
                    os.utime(artifact, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
                    self.assertEqual(desktop.file_identity(artifact.stat()), desktop.file_identity(metadata))
                    self.assertEqual(playback.read(request), "missing")
                    receipt = final / "receipt.json"
                    saved = desktop.read_json(receipt)
                    saved["artifact_sha256"]["tiktok_video"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
                    production_runner.save(receipt, saved)
                    self.assertEqual(agent.saved_update(job)["error"], desktop.PUBLICATION_VERIFICATION_DETAIL)
                    self.assertEqual(playback.read(request), "missing")

    def test_legacy_publication_index_recovers_its_video_and_checks_each_artifact(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        agent = JobAgent(playback, threading.Event())
        identifier = str(uuid4())
        job = {"id": identifier, "project": identifier, "kind": "produce"}
        _, final = agent.job_paths(job)
        clip = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        captions = b"Onaylanan altyazi."
        video_hash = hashlib.sha256(clip).hexdigest()
        caption_hash = hashlib.sha256(captions).hexdigest()
        write_local(final / "video.mp4", clip)
        write_local(final / "captions.srt", captions)
        production_runner.save(final / "receipt.json", {
            "summary": {"quality_passed": True, "duration_ms": 15000, "captions_size": len(captions)},
            "video_sha256": video_hash, "artifact_sha256": {"captions": caption_hash},
        })
        with patch.object(desktop, "file_change_stamp", return_value=None):
            playback.index(final / "video.mp4", identifier)
            entry = playback.files[identifier]
            entry["video_sha256"] = caption_hash
            write_local(playback.path, json.dumps(playback.files).encode())
            reopened = LocalPlayback(client, playback.path)
            video = {"version": identifier, "offset": 0, "length": len(clip)}
            subtitle = {"version": identifier, "artifact": "captions", "offset": 0, "length": len(captions)}
            self.assertEqual(reopened.read(video), clip)
            self.assertEqual(reopened.read(subtitle), captions)

            track = final / "captions.srt"
            metadata = track.stat()
            track.write_bytes(captions[:-1] + b"!")
            os.utime(track, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
            self.assertEqual(reopened.read(subtitle), "missing")
            self.assertEqual(reopened.read(video), clip)
            track.write_bytes(captions)
            self.assertEqual(JobAgent(reopened, threading.Event()).saved_update(job)["state"], "done")
            self.assertEqual(reopened.files[identifier]["video_sha256"], video_hash)

    def test_restored_publication_keeps_the_quality_digests(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        playback = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        agent = JobAgent(playback, threading.Event())
        identifier = str(uuid4())
        _, final = agent.job_paths({"id": identifier, "project": identifier})
        clip = b"\x00\x00\x00\x18ftypisom" + bytes(24)
        captions = b"Onaylanan altyazi."
        digest = hashlib.sha256(clip).hexdigest()
        snapshot = {"project": {"id": identifier}, "versions": [{"id": identifier, "details": {"video_sha256": digest}}]}
        write_local(final / "video.mp4", clip)
        track = final / "captions.srt"
        write_local(track, captions)
        proof = final / "receipt.json"
        production_runner.save(proof, {
            "summary": {"quality_passed": True, "duration_ms": 15000, "captions_size": len(captions)},
            "video_sha256": digest, "artifact_sha256": {"captions": hashlib.sha256(captions).hexdigest()},
        })
        self.enterContext(patch.object(desktop, "file_change_stamp", return_value=None))
        self.enterContext(patch.object(archives, "restore_project", return_value=snapshot))
        self.assertEqual(agent.restore_archived_project({"project": identifier}), snapshot)
        proof.unlink()
        video = {"version": identifier, "offset": 0, "length": len(clip)}
        subtitle = {"version": identifier, "artifact": "captions", "offset": 0, "length": len(captions)}
        self.assertEqual(playback.read(video), clip)
        self.assertEqual(playback.read(subtitle), captions)
        before = track.stat()
        track.write_bytes(captions[:-1] + b"!")
        os.utime(track, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(playback.read(subtitle), "missing")
        self.assertEqual(playback.read(video), clip)

    def test_finished_review_records_only_observations_for_saved_preferences(self):
        from cuetocut.engine import editorial

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root_frame = root / "contact-sheet.jpg"
        notes = ["Ürünü ilk sahnede yakından göster.", "Müzik anlatıcının gerisinde kalsın.", "Altyazıyı okunur tut."]
        rules = [{"rule_id": str(uuid4()), "note": note, "kind": "channel_rule"} for note in notes]
        story = {"title": "Atölye", "shots": [{"narration": "Kumpasın çenelerine bak."}]}
        observed = {"rule": 1, "scene": 1, "outcome": "matches", "evidence": "Kumpasın çeneleri yakın planda."}
        fake = {
            "passed": True, "issues": [], "summary": "Görüntü incelendi.",
            "channel_findings": [],
            "preference_checks": [observed, {"rule": 2, "scene": 0, "outcome": "matches", "evidence": "Ses duyuldu."},
                                  {**observed, "rule": 3}, {**observed, "rule": 3, "outcome": "different"},
                                  {**observed, "rule": 99}],
        }
        with patch.object(editorial, "generate", return_value=fake) as review_model:
            review = editorial.critique("ollama", story, [], rules, [root_frame])
        review_model.assert_called_once()
        self.assertIn(notes[0], review_model.call_args.args[1])
        self.assertIn("preference_checks", review_model.call_args.args[2]["required"])
        checks = review["preference_checks"]
        self.assertEqual(checks[0], {"rule_id": rules[0]["rule_id"], "note": notes[0], "scene": 1,
                                      "outcome": "matches", "evidence": observed["evidence"]})
        self.assertEqual([(check["scene"], check["outcome"]) for check in checks[1:]], [(0, "not_observed")] * 2)
        self.assertEqual([check["rule_id"] for check in checks], [rule["rule_id"] for rule in rules])

        stage, final = root / "stage", root / "final"
        stage.mkdir()
        (stage / "video.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))
        manifest = {"story": story, "credits": [], "scenes": [{"number": 1, "start": 0, "end": 2,
                                                               "narration": story["shots"][0]["narration"]}],
                    "preference_checks": checks}
        local = production_runner.LocalProduction({}, root, root / "status.json")
        local.publish(stage, final, manifest, [{"name": "Editoryal inceleme", "passed": True}], 2)
        video = json.loads((final / "receipt.json").read_bytes())["summary"]
        self.assertEqual(video["preference_checks"], checks)
        self.assertEqual(json.loads((final / "production.json").read_bytes())["preference_checks"], checks)
        agent = JobAgent(Mock(path=root / "index.json"), threading.Event())
        update = {"state": "done", "stage": "İncelemeye hazır", "progress": 100, "video": video}
        self.assertNotIn("preference_checks", agent.job_update(update)[0]["video"])
        agent.preference_checks = True
        self.assertEqual(agent.job_update(update)[0]["video"]["preference_checks"], checks)

    def test_music_timeline_only_uses_negotiated_track_kind(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(Mock(path=root / "index.json"), threading.Event())
        narration = {"kind": "narration", "start_ms": 0, "end_ms": 1000}
        music = {"kind": "music", "start_ms": 0, "end_ms": 2000}
        scene = {"number": 1, "start_ms": 0, "end_ms": 2000, "tracks": [narration, music]}
        update = {"video": {"scenes": [scene]}}
        self.assertEqual(agent.job_update(update)[0]["video"]["scenes"][0]["tracks"], [narration])
        self.assertEqual(scene["tracks"], [narration, music])
        agent.music_track = True
        self.assertEqual(agent.job_update(update)[0]["video"]["scenes"][0]["tracks"], [narration, music])

    def test_revision_keeps_its_explanation_locally_when_old_cloud_cannot_read_it(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(Mock(path=root / "index.json"), threading.Event())
        change = {"number": 2, "aspects": ["visual"], "requested": False}
        explained = {**change, "reference_scene": 1}
        update = {"video": {"changes": [explained]}}
        self.assertEqual(agent.job_update(update)[0]["video"]["changes"], [change])
        self.assertEqual(update["video"]["changes"], [explained])
        agent.revision_references = True
        self.assertEqual(agent.job_update(update)[0]["video"]["changes"], [explained])

    def test_publication_assets_only_use_negotiated_metadata_fields(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Mock()
        agent = JobAgent(Mock(client=client, path=root / "videos.json"), threading.Event())
        video = {"size": 2000, "duration_ms": 15000, "quality_passed": True, "package_size": 3000, "production_size": 250,
                 "source_detail": {"1": {"width":468, "height":832, "scale":1.5385, "placement":"cover"}},
                 "quality_checks": [{"name": "Ses düzeyi", "detail": "-18.0 LUFS"}],
                 "caption_contrast": {"instagram": {"at_ms": 1250, "ratio": 8.6}},
                 "source_records": [{"title": "Atölye", "kind": "reference", "scenes": [1]}],
                 "style_sample": {"style": "clay", "scene": 1, "genre": "fiction", "target_seconds": 15, "elapsed_seconds":120},
                 "media_index": {"2": {"type": "video", "view": "exterior", "sha256": "c"*64}},
                 "claim_evidence": [{"scene": 1, "source": 1, "statement": "12 kg.", "quote": "Mass 12 kg.", "values": ["12 kg"]}],
                 "platform_assets": {"reels_cover": 80, "tiktok_video": 1600, "tiktok_cover": 100},
                 "captions_size": 75, "publication_copy": {"instagram": "Metin #Kare\nAtıf\n", "tiktok": "Diğer metin\n"}}
        update = {"state": "done", "stage": "İncelemeye hazır", "progress": 100, "video": video}
        agent.send("PUT", "job", update)
        old_body = json.loads(client.request.call_args.args[2])
        optional = {"captions_size", "publication_copy", "production_size", "source_records", "claim_evidence", "style_sample", "media_index", "platform_assets",
                    "source_detail", "quality_checks", "caption_contrast"}
        self.assertEqual(old_body["video"], {k: v for k, v in video.items() if k not in optional})
        agent.publication_assets = True
        agent.send("PUT", "job", update)
        self.assertEqual(json.loads(client.request.call_args.args[2])["video"],
                         {k: v for k, v in video.items() if k not in optional - {"captions_size", "publication_copy"}})
        agent.project_export = True
        agent.source_records = True
        self.assertNotIn("claim_evidence", agent.job_update(update)[0]["video"])
        self.assertNotIn("media_index", agent.job_update(update)[0]["video"])
        agent.media_index = True
        self.assertNotIn("style_sample",agent.job_update(update)[0]["video"])
        agent.style_samples = True
        agent.release_checks = True
        with_digest = dict(update,video_sha256="a"*64)
        self.assertEqual(agent.job_update(with_digest)[0]["video"]["style_sample"],video.pop("style_sample"))
        agent.claim_evidence = True
        agent.platform_assets = True
        agent.quality_checks = True
        agent.source_detail = True
        check = dict(status="compared",count=1,pending=[dict(scene=1, at_ms=0, term="Ölçü")])
        speech_update = dict(update, video=dict(video, speech_check=check, release_checks=dict(action=[],source=[],continuity=[])))
        old = agent.job_update(speech_update)[0]["video"]
        self.assertNotIn("speech_check",old)
        self.assertNotIn("release_checks",old)
        agent.speech_check = True
        self.assertEqual(agent.job_update(speech_update)[0]["video"]["speech_check"],check)
        focus = {"1":dict(status="review",position="lower",subjects=["face"])}
        layout_update = dict(update,video=dict(video,caption_focus=focus,release_checks=dict(action=[],source=[],continuity=[])))
        self.assertNotIn("release_checks",agent.job_update(layout_update)[0]["video"])
        self.assertNotIn("caption_focus",agent.job_update(layout_update)[0]["video"])
        agent.caption_focus = True
        self.assertEqual(agent.job_update(layout_update)[0]["video"]["caption_focus"],focus)
        self.assertNotIn("caption_contrast", agent.job_update(update)[0]["video"])
        agent.caption_contrast = True
        agent.send("PUT", "job", update)
        self.assertEqual(json.loads(client.request.call_args.args[2]), update)
        failed_platform = {key: value for key, value in video.items() if key != "platform_assets"}
        failed_platform["platform_issue"] = "media"
        platform_update = {**update, "video": failed_platform}
        self.assertNotIn("platform_issue", agent.job_update(platform_update)[0]["video"])
        agent.platform_diagnostics = True
        self.assertEqual(agent.job_update(platform_update)[0]["video"]["platform_issue"], "media")
        samples = {**failed_platform["caption_contrast"],
                   "tiktok": {"at_ms": 2450, "ratio": None, "outside_safe_area": True}}
        failed_platform["caption_contrast"] = samples
        self.assertNotIn("caption_contrast", agent.job_update(platform_update)[0]["video"])
        agent.caption_safe_area = True
        self.assertEqual(agent.job_update(platform_update)[0]["video"]["caption_contrast"], samples)

    def test_review_sources_keep_scene_links_and_exclude_local_paths_and_credentials(self):
        manifest = {"story": {"shots": [{"references": ["S1"]}, {"references": ["S1"]}]}, "credits": [
            {"title": "Teknik açıklama", "id": "S1", "url": "https://example.com/technical", "excerpt": "Alıntı"},
            {"title": "Görsel kaydı", "source": "https://example.com/image", "download": "https://example.com/image?private=1",
             "license": "CC BY 4.0", "license_checked_on": "2026-12-05", "license_proof": "wikimedia_imageinfo", "scene": 2},
            {"title": "Kişisel-dosya.jpg", "source": "Kullanıcı yüklemesi", "path": "C:/private/file.jpg", "scene": 1},
            {"title": "Kötü bağlantı", "source": "https://person:password@example.com/secret", "scene": 1},
        ]}
        media, upload, invalid, reference = production_runner.review_sources(manifest)
        self.assertEqual((reference["kind"], reference["scenes"]), ("reference", [1, 2]))
        self.assertEqual((media["kind"], media["scenes"], media["license_checked_on"]), ("media", [2], "2026-12-05"))
        self.assertEqual(upload, {"kind": "upload", "title": "Eklediğin görsel veya klip", "scenes": [1]})
        self.assertNotIn("url", invalid)
        self.assertNotIn("download", media)
        self.assertNotIn("excerpt", reference)

    def test_saved_channel_sources_reach_local_production_inputs(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        links = ["https://commons.wikimedia.org/wiki/File:Workshop.jpg"]
        job = {"id": str(uuid4()), "project": str(uuid4()), "channel": str(uuid4()), "base": None, "kind": "produce",
               "title": "Tezgâh", "topic": "Tezgâh bakımı", "channel_name": "Atölye", "concept": "Bakım",
               "language": "tr", "options": {"genre": "factual", "language": "tr"}, "source_links": links,
               "media_history": {"expected": {links[0]: "a"*64}}}
        local = production_runner.LocalProduction(job, root, root / "status.json")
        project, *_ = local.inputs()
        self.assertEqual(project["source_links"], links)
        self.assertEqual(project["media_history"], job["media_history"])
        self.assertNotIn("source_links", job["options"])

    def test_presentation_revision_requires_the_original_scene_sources(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        base = str(uuid4())
        saved = root / "versions" / disk_key(base)
        original = b"verified source"
        source = saved / "source-1.mp4"
        write_local(source, original)
        scene = {"number": 1, "start": 0, "end": 5, "source_file": source.name,
                 "source_sha256": hashlib.sha256(original).hexdigest()}
        job = {"id": str(uuid4()), "project": str(uuid4()), "channel": str(uuid4()), "base": base, "kind": "revise",
               "title": "Tezgâh", "topic": "Tezgâh bakımı", "channel_name": "Atölye", "concept": "Bakım",
               "language": "tr", "options": {"genre": "fiction", "language": "tr"},
               "comments": [{"channel": "captions", "start_ms": 500, "end_ms": 500, "body": "Altyazıyı üste taşı."}]}
        manifest = {"story": {"shots": [{}]}, "scenes": [scene]}
        production_runner.save(saved / "receipt.json", {"manifest": manifest})
        local = production_runner.LocalProduction(job, root, root / "status.json")
        self.assertEqual(local.inputs()[-1][0]["scenes"], [1])

        source.write_bytes(b"modified source")
        with self.assertRaisesRegex(ValueError, r"1\. sahnenin kaynak dosyası"):
            local.inputs()
        source.unlink()
        with self.assertRaisesRegex(ValueError, r"1\. sahnenin kaynak dosyası"):
            local.inputs()

        write_local(source, original)
        del scene["source_sha256"]
        production_runner.save(saved / "receipt.json", {"manifest": manifest})
        self.assertEqual(local.inputs()[-1][0]["scenes"], [1])

    def test_timeout_report_preserves_the_payload_for_older_cloud(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Mock()
        agent = JobAgent(Mock(client=client, path=root / "videos.json"), threading.Event())
        body = {"state": "failed", "stage": "Süre doldu", "progress": 56}
        summary = {"limit_seconds": 3450, "recent_stages": ["Sahne 2 · Görüntü"]}
        timing = {"elapsed_seconds": 3450, "limit_seconds": 3450}
        agent.send("PUT", "job", {**body, "timeout_report": summary, "timing": timing,
                                  "recent_stages": summary["recent_stages"]})
        _, _, payload, headers = client.request.call_args.args
        self.assertEqual(json.loads(payload), body)
        report = headers["X-CueToCut-Timeout-Report"]
        self.assertTrue(report.isascii())
        self.assertEqual(json.loads(report), summary)
        self.assertNotIn("X-CueToCut-Failure-Report", headers)
        self.assertEqual(json.loads(headers["X-CueToCut-Job-Timing"]), timing)
        agent.send("PUT", "job", {**body, "timeout_report": summary, "can_continue": True})
        _, _, payload, headers = client.request.call_args.args
        self.assertEqual(json.loads(payload), body)
        self.assertEqual(headers["X-CueToCut-Continue-Job"], "1")
        agent.send("PUT", "job", {**body, "extension_seconds": 900})
        _, _, payload, headers = client.request.call_args.args
        self.assertEqual(json.loads(payload), body)
        self.assertEqual(headers["X-CueToCut-Extension-Seconds"], "900")

    def test_windows_pause_excludes_overlap_and_replay_preserves_the_final_time(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=device_path(Path(tempfile.gettempdir())))))
        stop = threading.Event()
        stop.wait = Mock(return_value=False)
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), stop)
        agent.send = Mock()
        agent.local.index = Mock(return_value=(root / "clip.mp4", 42))
        agent.python = Mock(return_value=sys.executable)
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        state, final = agent.job_paths(job)
        clock = Mock(return_value=1000.)

        first = Mock()

        def first_poll():
            if first.poll.call_count == 2:
                clock.return_value = 1030.
                agent.set_paused(True)
            return None

        first.poll.side_effect = first_poll
        with (patch.object(desktop.time, "time", clock), patch.object(subprocess, "Popen", return_value=first),
              patch.object(subprocess, "run")):
            agent.execute(job)
        definition = state / "job.json"
        self.assertEqual(production_runner.read_json(definition)["local_pause"], {"at": 1030., "cloud_seconds": 0.})
        paused = agent.send.call_args.args[2]
        self.assertEqual(paused["stage"], "Windows’ta duraklatıldı")
        self.assertEqual(paused["timing"], {"elapsed_seconds": 30, "limit_seconds": desktop.JOB_LIMIT})

        agent = JobAgent(agent.local, stop)
        self.assertTrue(agent.paused.is_set())
        agent.set_paused(False)
        agent.python = Mock(return_value=sys.executable)
        clock.return_value = 1150.
        second = Mock(returncode=0, poll=Mock(side_effect=[None, 0, 0]))

        def report_then_finish(*args):
            update = args[2]
            if update["state"] == "running":
                self.assertEqual(update["timing"]["elapsed_seconds"], 30)
                clock.return_value = 1168.
                final.mkdir(parents=True)
                production_runner.save(final / "receipt.json", {"summary": {"quality_passed": True}})

        agent.send = Mock(side_effect=report_then_finish)
        job["paused_seconds"] = 40.
        with patch.object(desktop.time, "time", clock), patch.object(subprocess, "Popen", return_value=second):
            agent.execute(job)
            clock.return_value = 9000.
            agent.execute(job, result_only=True)
        completed = agent.send.call_args.args[2]
        self.assertEqual(completed["state"], "done")
        self.assertEqual(completed["timing"], {"elapsed_seconds": 48, "limit_seconds": desktop.JOB_LIMIT})
        self.assertNotIn("local_pause", production_runner.read_json(definition))

    def test_unexpected_worker_exit_preserves_the_last_stage_and_cleans_up(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        playback = LocalPlayback(Client("http://127.0.0.1:8765"), root / "videos.json")
        agent = JobAgent(playback, threading.Event())
        agent.root, agent.runner, agent.bootstrap_python = root, "interrupted_production", sys.executable
        agent.send = Mock()
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        stage = "Sahne 2 · Hareket"
        finding = "Hareket kalite eşiğinin altında kaldı."
        progress = {"state": "running", "stage": stage, "progress": 47, "error": finding,
                    "quality_findings": ["visual"]}
        (root / "interrupted_production.py").write_text(
            "import os\nimport sys\nfrom pathlib import Path\n"
            "if sys.argv[1] == '--cleanup':\n"
            "    with Path('cleanup-calls').open('a') as log:\n"
            "        log.write('cleanup\\n')\n"
            "else:\n"
            "    with Path('starts').open('a') as log:\n"
            "        log.write('start\\n')\n"
            f"    Path(sys.argv[1]).with_name('status.json').write_text({json.dumps(progress)!r}, encoding='utf-8')\n"
            "    os._exit(7)\n",
            encoding="utf-8",
        )

        run = subprocess.run

        def check_cleanup(command, *args, **kwargs):
            if "--cleanup" in command:
                self.assertTrue(agent.engine_active.is_set())
            return run(command, *args, **kwargs)

        with patch.object(subprocess, "run", side_effect=check_cleanup):
            agent.execute(job)

        final = agent.send.call_args.args[2]
        self.assertEqual((final["state"], final["stage"], final["progress"]), ("failed", stage, 47))
        self.assertIn(finding, final["error"])
        self.assertEqual(final["quality_findings"], ["visual"])
        self.assertNotIn("video", final)
        self.assertEqual((root / "starts").read_text().splitlines(), ["start"])
        self.assertEqual((root / "cleanup-calls").read_text().splitlines(), ["cleanup"])

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_window_close_waits_for_active_production_cleanup(self):
        import tkinter as tk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        started, cleaning, release = (threading.Event() for _ in range(3))
        state = []
        title_during_cleanup = []
        completed_cleanup = []
        process = Mock(pid=42, poll=Mock(return_value=None))
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}

        def serve(agent):
            state.append(agent.job_paths(job)[0])
            agent.execute(job)

        def launch(*args, **kwargs):
            started.set()
            return process

        def run_helper(command, **kwargs):
            if "--cleanup" in command:
                cleaning.set()
                if release.wait(2):
                    completed_cleanup.append(True)

        def inspect_cleanup():
            if cleaning.is_set():
                title_during_cleanup.append(window.title())
                release.set()
            else:
                window.after(20, inspect_cleanup)

        def close_when_started():
            if started.is_set():
                window.after(20, inspect_cleanup)
                window.tk.eval(window.protocol("WM_DELETE_WINDOW"))
            else:
                window.after(20, close_when_started)

        window.after(20, close_when_started)
        watchdog = window.after(5000, window.quit)
        self.addCleanup(window.after_cancel, watchdog)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(tk, "Tk", return_value=window),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(LocalPlayback, "serve"),
              patch.object(LocalPlayback, "serve_clip_registrations"),
              patch.object(JobAgent, "serve", serve),
              patch.object(JobAgent, "send"),
              patch.object(JobAgent, "python", return_value=sys.executable),
              patch.object(subprocess, "Popen", side_effect=launch),
              patch.object(subprocess, "run", side_effect=run_helper)):
            desktop.run(sign_in=True)

        self.assertEqual(completed_cleanup, [True])
        self.assertEqual(title_during_cleanup, ["CueToCut kapanıyor"])
        self.assertIn("local_pause", production_runner.read_json(state[0] / "job.json"))

    def test_stopping_agent_does_not_start_another_production_process(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        agent = JobAgent(local, threading.Event())
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        agent.stop.set()
        with patch.object(subprocess, "Popen") as launch:
            agent.execute(job)
        launch.assert_not_called()
        self.assertFalse(agent.engine_active.is_set())

    def test_update_wait_finishes_active_job_and_leaves_next_job_in_queue(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        local = LocalPlayback(client, root / "index.json")
        local.online.set()
        agent = JobAgent(local, threading.Event())
        started, finish, finished = threading.Event(), threading.Event(), threading.Event()
        job = {"id": str(uuid4()), "kind": "produce", "title": "İlk iş"}

        def run(job):
            started.set()
            if finish.wait(7) and not agent.stop.is_set():
                finished.set()

        with (patch.object(client, "request", return_value={}),
              patch.object(agent, "check_runtime", return_value=(True, "Hazır")),
              patch.object(agent, "work_hold", return_value=None),
              patch.object(agent, "send", return_value={"job": job}) as claim,
              patch.object(agent, "run_ready", side_effect=run)):
            thread = threading.Thread(target=agent.serve)
            thread.start()
            try:
                self.assertTrue(started.wait(6))
                agent.update_wait.set()
                self.assertFalse(agent.update_idle.is_set())
                self.assertFalse(agent.paused.is_set())
                self.assertFalse(agent.stop.is_set())
                finish.set()
                self.assertTrue(finished.wait(3))
                self.assertTrue(agent.update_idle.wait(4))
                claim.assert_called_once()
                agent.update_wait.clear()
                deadline = time.monotonic() + 6
                while claim.call_count < 2:
                    self.assertLess(time.monotonic(), deadline, "The worker did not resume after canceling the update.")
                    agent.stop.wait(0.025)
            finally:
                finish.set()
                agent.stop.set()
                thread.join(5)
                self.assertFalse(thread.is_alive())

    def test_completed_video_recovers_its_timing_without_starting_production_again(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        worker = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        job = {"id": str(uuid4()), "project": str(uuid4()), "kind": "produce"}
        state, final = worker.job_paths(job)
        staging = final.with_name("staging")
        write_local(staging / "video.mp4", b"\x00\x00\x00\x18ftypisom" + bytes(30))
        shot = {"narration": "Atölyede bir gün"}
        manifest = {"story": {"shots": [shot]}, "credits": [],
                    "scenes": [{**shot, "number": 1, "start": 0, "end": 15}]}
        timing = {"elapsed_seconds": 148, "limit_seconds": desktop.JOB_LIMIT}
        production_runner.LocalProduction(job, final.parent.parent, state / "status.json",
                                          measure_duration=lambda: timing).publish(
            staging, final, manifest, [{"name": "Teknik kalite", "passed": True}], 15)
        definition = state / "job.json"
        write_local(definition, b'{"unfinished":')

        restarted = JobAgent(LocalPlayback(worker.local.client, worker.local.path), threading.Event())
        restarted.send = Mock()
        restarted.python = Mock(side_effect=AssertionError("Completed video was scheduled again"))
        restarted.execute(job)
        update = restarted.send.call_args.args[2]
        self.assertEqual(update["state"], "done")
        self.assertEqual(update["timing"], timing)
        self.assertEqual(restarted.local.read({"version": job["id"], "offset": 0, "length": 12}),
                         (final / "video.mp4").read_bytes()[:12])

        receipt = production_runner.read_json(final / "receipt.json")
        legacy = {"elapsed_seconds": 150, "limit_seconds": desktop.JOB_LIMIT}
        production_runner.save(definition, {"finished_timing": legacy})
        receipt.pop("timing")
        production_runner.save(final / "receipt.json", receipt)
        self.assertEqual(restarted.saved_update(job)["timing"], legacy)
        production_runner.save(final / "receipt.json", {**receipt, "timing": {"elapsed_seconds": True, "limit_seconds": 3450}})
        self.assertEqual(restarted.saved_update(job)["timing"], legacy)

    def test_scene_example_uses_only_available_local_source_and_midpoint(self):
        from cuetocut.engine import media

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project, version = str(uuid4()), str(uuid4())
        origin = root / disk_key(project) / "versions" / disk_key(version)
        origin.mkdir(parents=True)
        clip = origin / "video.mp4"
        clip.write_bytes(b"existing local clip")
        cache = root / "cache"
        cache.mkdir()
        local = production_runner.LocalProduction({}, root / "new-project", root / "status.json")
        rule = {"kind": "example", "rule_id": str(uuid4()),
                "example": {"project": project, "version": version, "start_ms": 1000, "end_ms": 3000}}
        missing = {**rule, "rule_id": str(uuid4()), "example": {**rule["example"], "version": str(uuid4())}}
        with patch.object(media, "extract_frame", side_effect=lambda _, frame, *_args: frame.write_bytes(b"frame")) as extract:
            frames = local.example_frames([missing, rule], cache)
            self.assertEqual(list(frames), [rule["rule_id"]])
            extract.assert_called_once_with(clip.resolve(), frames[rule["rule_id"]], 2.0, 480)
            self.assertEqual(local.example_frames([rule], cache), frames)
            self.assertEqual(extract.call_count, 1)
            clip.unlink()
            self.assertEqual(local.example_frames([rule], cache), {})

    def test_index_and_seek_without_making_another_media_copy(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        video = root / "original.mp4"
        content = b"\x00\x00\x00\x18ftypisom" + bytes(range(30))
        video.write_bytes(content)
        library = root / "index.json"
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, library)
        version, size = playback.index(video)
        self.assertEqual(size, len(content))
        self.assertEqual(playback.index(video), (version, size))
        request = {"version": version, "offset": 4, "length": 8}
        self.assertEqual(LocalPlayback(client, library).read(request), content[4:12])
        self.assertEqual(playback.read({**request, "length": BLOCK + 1}), "missing")
        self.assertEqual(playback.read({**request, "artifact": "../original.mp4"}), "missing")
        self.assertEqual({file.name for file in root.iterdir()}, {"original.mp4", "index.json"})
        video.write_bytes(content + b"x")
        self.assertEqual(playback.read(request), "missing")

    def test_imported_clip_keeps_its_content_after_metadata_changes_and_restart(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        video = root / "original.mp4"
        content = b"\x00\x00\x00\x18ftypisom" + bytes(range(30))
        video.write_bytes(content)
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        version, size = playback.index(video)
        region = {"version": version, "offset": 12, "length": 1}
        stamp = video.stat()
        os.utime(video, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2 * 10**9))
        self.assertEqual(playback.read(region), content[12:13])
        self.assertEqual(playback.index(video), (version, size))
        playback.register(video, "Hazır klip", defer=True)

        stamp = video.stat()
        video.write_bytes(content[:12] + b"x" + content[13:])
        os.utime(video, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(video.stat().st_mtime_ns, stamp.st_mtime_ns)
        restarted = LocalPlayback(client, playback.path)
        self.assertEqual(restarted.read(region), "missing")
        with patch.object(client, "request") as send:
            with self.assertRaisesRegex(CloudError, "değişti"):
                restarted.send_clip_registration(version)
        send.assert_not_called()
        replacement, _ = restarted.index(video)
        self.assertNotEqual(replacement, version)
        self.assertEqual(restarted.read({**region, "version": replacement}), b"x")
        self.assertEqual(restarted.read(region), "missing")

    def test_reselecting_a_legacy_import_keeps_its_version(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        video = root / "legacy.mp4"
        video.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))
        stat = video.stat()
        version = str(uuid4())
        library = root / "index.json"
        write_local(library, json.dumps({version: {
            "path": str(video.resolve()), "size": stat.st_size, "modified": stat.st_mtime_ns,
        }}).encode())
        playback = LocalPlayback(Client("http://127.0.0.1:8765"), library)
        self.assertEqual(playback.read({"version": version, "offset": 4, "length": 4}), b"ftyp")
        self.assertEqual(playback.index(video), (version, stat.st_size))
        self.assertIn("import_sha256", playback.files[version])

    def test_remote_cloud_requires_https(self):
        for address in ("http://example.invalid", "https://user:pass@example.invalid", "https://example.invalid/path"):
            with self.subTest(address=address), self.assertRaises(CloudError):
                Client(address)
        self.assertEqual(Client("https://example.invalid").origin, "https://example.invalid")

    def test_windows_job_paths_use_a_compact_stable_uuid(self):
        value = UUID("bf688154-c213-4eea-b7b5-3d4313a3e6d0")
        key = disk_key(value.hex)
        self.assertRegex(key, r"^[a-zA-Z0-9_-]{22}$")
        self.assertEqual(key, disk_key(str(value)))

    def test_sync_only_reads_existing_terminal_results(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        agent.send = Mock()
        agent.python = Mock(side_effect=AssertionError("Sync must not start a local worker"))
        job = {"id": str(uuid4()), "project": None}
        status = agent.workspace / "jobs" / disk_key(job["id"]) / "status.json"
        agent.execute(job, result_only=True)
        self.assertFalse(status.parent.exists())
        write_local(status, b'{"state":"running","progress":25}')
        agent.execute(job, result_only=True)
        agent.send.assert_not_called()

        failure = {"state": "failed", "stage": "Fikir üretilemedi", "progress": 25, "error": "Model kapalı"}
        write_local(status, json.dumps(failure).encode())
        agent.execute(job, result_only=True)
        agent.send.assert_called_once_with("PUT", job["id"], failure)

    def test_local_studio_keeps_completed_clips_available_after_sync(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        agent = JobAgent(playback, threading.Event())
        channel = str(uuid4())
        agent.channels = [{"id": channel, "name": "Atölye", "concept": "El aletleri", "language": "tr"}]
        job = agent.create_local_job(channel, "Hazır bir yerel klip", 15)
        identifier = job["id"]
        state, final = agent.job_paths(job)
        clip = final / "video.mp4"
        write_local(state / "job.json", json.dumps({"job": job}).encode())
        write_local(clip, b"\x00\x00\x00\x18ftypisom" + bytes(range(30)))
        write_local(final / "receipt.json", b'{"summary":{"duration_ms":15000}}')
        playback.index(clip, identifier)
        self.assertEqual(agent.studio_rows(), [(identifier, job["title"], "Hazır · Eşitleme bekliyor")])

        imported = root / "imported.mp4"
        write_local(imported, clip.read_bytes())
        imported_id, _ = playback.index(imported)
        playback.online.set()
        with patch.object(client, "request", return_value={"id": identifier, "state": "done"}):
            self.assertTrue(agent.sync_local(job, {"state": "done"}))
        self.assertEqual(agent.local_jobs(), [])

        restarted = JobAgent(LocalPlayback(client, playback.path), threading.Event())
        self.assertFalse(restarted.local.online.is_set())
        self.assertEqual(restarted.studio_rows(), [
            (imported_id, imported.stem, "Hazır"),
            (identifier, job["title"], "Hazır"),
        ])
        self.assertEqual(restarted.studio_clip(identifier), clip)
        clip.unlink()
        self.assertEqual(restarted.studio_rows(), [(imported_id, imported.stem, "Hazır")])
        with patch.object(restarted, "storage_problem", return_value="Üretim diski bağlı değil."):
            self.assertEqual(restarted.studio_rows(), [(imported_id, imported.stem, "Hazır")])

    def test_local_sync_problem_survives_restart_and_another_jobs_success(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        agent = JobAgent(playback, threading.Event())
        channel = str(uuid4())
        agent.channels = [{"id": channel, "name": "Atölye", "concept": "El aletleri", "language": "tr"}]
        first = agent.create_local_job(channel, "Eşitlenmesi bekleyen klip", 15)
        second = agent.create_local_job(channel, "Başka bir klip", 15)
        completed = {"state": "done"}
        for job in (first, second):
            state, final = agent.job_paths(job)
            write_local(state / "job.json", json.dumps({"job": job}).encode())
            clip = final / "video.mp4"
            write_local(clip, b"\x00\x00\x00\x18ftypisom" + bytes(range(30)))
            write_local(final / "receipt.json", b'{"summary":{"duration_ms":15000,"quality_passed":true}}')
            playback.index(clip, job["id"])

        playback.online.set()
        problem = "Kanalın yayın sınırları doğrulanmadı."
        with patch.object(client, "request", side_effect=CloudError("Cloud yanıtı alınamadı.")):
            agent.sync_local(first, completed)
        self.assertTrue(agent.outbox(first).is_file())
        self.assertIn((first["id"], first["title"], "Hazır · Eşitleme bekliyor"), agent.studio_rows())
        with patch.object(client, "request", side_effect=[CloudError(problem, 422), {"id": second["id"], "state": "done"}]):
            agent.sync_local(first, completed)
            agent.sync_local(second, completed)
        restarted = JobAgent(LocalPlayback(client, playback.path), threading.Event())
        self.assertEqual(restarted.local_sync_problem(first["id"]), problem)
        self.assertEqual(restarted.local_sync_problem(second["id"]), "")
        self.assertIn((first["id"], first["title"], "Hazır · Eşitleme sorunu"), restarted.studio_rows())
        self.assertIn((second["id"], second["title"], "Hazır"), restarted.studio_rows())
        self.assertTrue(restarted.studio_clip(first["id"]).is_file())

        restarted.local.online.set()
        with patch.object(client, "request", return_value={"id": first["id"], "state": "done"}):
            self.assertTrue(restarted.sync_local(first, completed))
        self.assertEqual(restarted.local_sync_problem(first["id"]), "")
        self.assertEqual(restarted.local_jobs(), [])
        self.assertIn((first["id"], first["title"], "Hazır"), restarted.studio_rows())

    def test_suggest_genre_for_new_projects(self):
        for topic in ("Kumpas nasıl okunur?", "Multistrada V2 S motor özelliklerini anlat", "ÖZELLİKLERİ",
                      "How does an engine work?", "Az bilinen bilgiler", "Five key steps",
                      "Motosikletle grup sürüşünde dikkat edilmesi gereken 5 şey"):
            self.assertEqual(desktop.suggested_genre(topic), "factual", topic)
        for topic in ("", "Tilkinin macerası", "Öyküde usta nasıl kazandı?", "A short story about facts",
                      "5 kural hakkında masal", "İki arkadaş yolda"):
            self.assertEqual(desktop.suggested_genre(topic), "fiction", topic)

    def test_factual_draft_waits_for_sources_then_sends_the_same_genre_to_cloud_and_engine(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Teknik", "language": "tr"}]
        with self.assertRaises(CloudError):
            worker.create_local_job(channel, "Test", 15, genre="technical")
        job = worker.create_local_job(channel, "Kumpas nasıl okunur?", 15, genre="factual", visual_style="ink")
        story = worker.create_local_job(channel, "Bir aletin öyküsü", 15, visual_style="technical")
        self.assertTrue(worker.local_start_due(story))
        self.assertFalse(worker.start_local_job(job))
        self.assertIn((job["id"], job["title"], "Kaynaklar için bağlantı bekleniyor"), worker.studio_rows())
        self.assertTrue(worker.can_remove_local_job(job["id"]))
        queued = worker.local_jobs()[0]
        self.assertEqual(production_runner.LocalProduction(queued, root, root / "status.json").inputs()[0]["genre"], "factual")
        worker.local.online.set()
        with (patch.object(client, "request", return_value={"id": job["id"], "state": "running"}) as send,
              patch.object(worker, "run_ready") as begin):
            self.assertTrue(worker.start_local_job(queued))
            begin.assert_called_once_with(queued, local_job=True)
            self.assertEqual(json.loads(send.call_args.args[2])["genre"], "factual")

    def test_a_rejected_start_waits_until_cloud_accepts_the_same_local_job(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Yerel işler", "language": "tr"}]
        job = worker.create_local_job(channel, "Çevrimdışı hazırlanan iş", 15)
        worker.local.online.set()
        problem = "Yerel projenin bağlı olduğu kanal Cloud’da bulunamadı."
        with (patch.object(client, "request", side_effect=CloudError(problem, 422)) as send,
              patch.object(worker, "run_ready") as begin):
            self.assertFalse(worker.start_local_job(job))
            self.assertFalse(worker.start_local_job(job))
            send.assert_called_once()
            begin.assert_not_called()
        self.assertTrue(worker.can_remove_local_job(job["id"]))
        self.assertIn((job["id"], job["title"], "Cloud kaydı bekliyor"), worker.studio_rows())
        self.assertEqual(worker.local_sync_problem(job["id"]), problem)

        reopened = JobAgent(LocalPlayback(client, worker.local.path), threading.Event())
        with (patch.object(client, "request") as send, patch.object(reopened, "run_ready") as begin):
            self.assertFalse(reopened.start_local_job(job))
            send.assert_not_called()
            begin.assert_not_called()
        reopened.local.online.set()
        with (patch.object(client, "request", side_effect=CloudError("Bağlantı kesildi.")),
              patch.object(reopened, "run_ready") as begin):
            self.assertFalse(reopened.start_local_job(job))
            begin.assert_not_called()
        self.assertEqual(reopened.local_sync_problem(job["id"]), problem)

        restored = JobAgent(LocalPlayback(client, worker.local.path), threading.Event())
        restored.local.online.set()
        with (patch.object(client, "request", return_value={"id": job["id"], "state": "running"}) as send,
              patch.object(restored, "run_ready") as begin):
            self.assertTrue(restored.start_local_job(job))
            self.assertEqual(send.call_args.args[:2], ("PUT", "/api/v1/local-jobs/" + job["id"]))
            begin.assert_called_once_with(job, local_job=True)
        self.assertEqual(restored.local_sync_problem(job["id"]), "")

    def test_removing_a_waiting_job_preserves_its_files_and_invalidates_the_queue_snapshot(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        image = root / "wheel.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(24))
        job = worker.create_local_job(channel, "Sıradan çıkarılacak iş", 15, image)
        remaining = worker.create_local_job(channel, "Sırada kalacak iş", 15)
        snapshot = worker.local_jobs()
        _, final = worker.job_paths(job)
        self.assertTrue(worker.can_remove_local_job(job["id"]))
        worker.remove_waiting_local_job(job["id"])
        restarted = JobAgent(LocalPlayback(client, worker.local.path), threading.Event())
        self.assertEqual(restarted.local_jobs(), [remaining])
        self.assertEqual(json.loads(restarted.cancelled_local_job(job).read_text(encoding="utf-8")), job)
        self.assertEqual((final.parent.parent / "inputs/source-1.png").read_bytes(), image.read_bytes())
        with (patch.object(restarted, "run_ready") as run, patch.object(client, "request") as request):
            self.assertFalse(restarted.start_local_job(snapshot[0]))
        run.assert_not_called()
        request.assert_not_called()

    def test_removing_a_job_cannot_interrupt_a_start_request(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        job = worker.create_local_job(channel, "Başlangıcı bekleyen iş", 15)
        worker.local.online.set()
        entered, release = threading.Event(), threading.Event()

        def request(*_):
            entered.set()
            self.assertTrue(release.wait(4))
            raise CloudError("Başka iş çalışıyor", 423)

        with (patch.object(client, "request", side_effect=request),
              patch.object(worker, "run_ready") as run, ThreadPoolExecutor(max_workers=1) as pool):
            future = pool.submit(worker.start_local_job, job)
            try:
                self.assertTrue(entered.wait(4))
                self.assertFalse(worker.start_local_job(job))
                self.assertFalse(worker.can_remove_local_job(job["id"]))
                with self.assertRaisesRegex(CloudError, "İşin durumu değişti"):
                    worker.remove_waiting_local_job(job["id"])
            finally:
                release.set()
            self.assertFalse(future.result(timeout=5))
        run.assert_not_called()
        self.assertTrue(worker.can_remove_local_job(job["id"]))

        with patch.object(client, "request", side_effect=CloudError("Yanıt kayboldu")):
            self.assertTrue(worker.sync_local(job, {"state": "running"}, starting=True))
        restarted = JobAgent(LocalPlayback(client, worker.local.path), threading.Event())
        self.assertFalse(restarted.can_remove_local_job(job["id"]))

    def test_local_priority_survives_restart_without_displacing_started_work(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        first = worker.create_local_job(channel, "İlk bekleyen iş", 15)
        started = worker.create_local_job(channel, "Kayıtlı aşaması olan iş", 15)
        later = worker.create_local_job(channel, "Öne alınacak iş", 30, script="Usta cıvatayı çevirir.")
        state, _ = worker.job_paths(started)
        write_local(state / "status.json", b'{"state":"running","stage":"Fixture","progress":20}')
        with patch.object(client, "request") as request:
            worker.prioritize_local_job(later["id"])
            with self.assertRaisesRegex(CloudError, "İşin durumu değişti"):
                worker.prioritize_local_job(started["id"])
        request.assert_not_called()
        reopened = JobAgent(LocalPlayback(client, worker.local.path), threading.Event())
        jobs = reopened.local_jobs()
        self.assertEqual([job["id"] for job in jobs], [started["id"], later["id"], first["id"]])
        self.assertEqual(jobs[1]["local_created"], later["local_created"])
        self.assertEqual(jobs[1]["options"], later["options"])

    def test_local_worker_respects_a_priority_change_after_reading_the_queue(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        worker.create_local_job(channel, "Önce sıraya giren iş", 15)
        next_job = worker.create_local_job(channel, "Sonradan öne alınan iş", 30)
        launched = []

        def check_runtime():
            worker.prioritize_local_job(next_job["id"])
            return True, "Üretime hazır"

        def run(job, *, local_job=False):
            self.assertTrue(local_job)
            launched.append(job["id"])
            worker.stop.set()

        with (patch.object(worker, "work_hold", return_value=None),
              patch.object(worker, "check_runtime", side_effect=check_runtime),
              patch.object(worker, "run_ready", side_effect=run),
              patch.object(client, "request") as request):
            worker.serve()
        self.assertEqual(launched, [next_job["id"]])
        request.assert_not_called()

    def test_holding_a_waiting_local_job_survives_restart_and_can_be_cancelled(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        other = worker.create_local_job(channel, "Sırada ilerleyen iş", 15)
        job = worker.create_local_job(channel, "Bekletilecek iş", 30, script="Usta vidayı tezgâha koyar.")
        worker.prioritize_local_job(job["id"])
        queued = worker.outbox(job).read_bytes()
        worker.set_local_job_held(job["id"], held=True)
        worker.set_local_job_held(job["id"], held=True)

        reopened = JobAgent(LocalPlayback(client, worker.local.path), threading.Event())
        self.assertEqual(reopened.local_jobs(), [other])
        self.assertIn((job["id"], job["title"], "Beklemede"), reopened.studio_rows())
        self.assertEqual(reopened.held_local_job(job).read_bytes(), queued)
        with patch.object(reopened, "execute") as execute:
            self.assertFalse(reopened.start_local_job(job))
            reopened.run_ready(job)
        execute.assert_not_called()

        reopened.set_local_job_held(job["id"], held=False)
        reopened.set_local_job_held(job["id"], held=False)
        self.assertEqual([item["id"] for item in reopened.local_jobs()], [job["id"], other["id"]])
        self.assertEqual(reopened.outbox(job).read_bytes(), queued)
        reopened.set_local_job_held(job["id"], held=True)
        reopened.remove_waiting_local_job(job["id"])
        self.assertEqual(reopened.cancelled_local_job(job).read_bytes(), queued)
        self.assertFalse(reopened.held_local_job(job).exists())

    def test_holding_a_job_invalidates_a_worker_snapshot_without_blocking_the_next_job(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        worker = JobAgent(LocalPlayback(client, root / "index.json"), threading.Event())
        channel = str(uuid4())
        worker.channels = [{"id": channel, "name": "Atölye", "concept": "Mekanik", "language": "tr"}]
        first = worker.create_local_job(channel, "Bekletilecek sıradaki iş", 15)
        other = worker.create_local_job(channel, "Sırada ilerleyen iş", 15)
        launched = []

        def check_runtime():
            worker.set_local_job_held(first["id"], held=True)
            return True, "Üretime hazır"

        def run(job, *, local_job=False):
            self.assertTrue(local_job)
            launched.append(job["id"])
            worker.stop.set()

        with (patch.object(worker, "work_hold", return_value=None),
              patch.object(worker, "check_runtime", side_effect=check_runtime),
              patch.object(worker, "run_ready", side_effect=run),
              patch.object(client, "request") as request):
            worker.serve()
        self.assertEqual(launched, [other["id"]])
        request.assert_not_called()


class VisualSourceTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Uses Windows credential protection")
    def test_verified_source_key_is_local_to_production_and_survives_restart(self):
        from cuetocut.engine import source_api

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        agent = JobAgent(local, threading.Event())
        variable = source_api.KEY_ENV["google_images"]
        key = "fixture-only-serper-key"
        web = Mock()
        web.getresponse.return_value.status = 200
        web.getresponse.return_value.read.return_value = b'{"images": []}'
        with (patch.dict(os.environ, {variable: ""}),
              patch.object(source_api, "HTTPSConnection", return_value=web) as connect):
            with self.assertRaisesRegex(CloudError, "bağlantı anahtarını"):
                agent.connect_source("google_images", "invalid\nkey")
            connect.assert_not_called()
            agent.connect_source("google_images", key)
            connect.assert_called_once_with("google.serper.dev", timeout=12)
            self.assertEqual(web.request.call_args.args, ("POST", "/images"))
            self.assertEqual(json.loads(web.request.call_args.kwargs["body"])["q"], "lighthouse")
            path = agent.source_path("google_images")
            self.assertNotIn(key.encode(), path.read_bytes())
            restarted = JobAgent(local, threading.Event())
            self.assertEqual(restarted.production_environment()[variable], key)
            self.assertEqual(restarted.engine_environment()[variable], "")
            self.assertEqual(os.environ[variable], "")

            web.getresponse.return_value.status = 403
            web.getresponse.return_value.read.return_value = b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}'
            with self.assertRaisesRegex(CloudError, "kotanı kontrol"):
                restarted.connect_source("google_images", "fixture-other-key")
            self.assertEqual(restarted.source_key("google_images"), key)
            path.unlink()
            self.assertEqual(restarted.production_environment()[variable], "")

    def test_youtube_search_discovers_and_checks_licenses_without_producing_downloads(self):
        from cuetocut.engine import source_api, video_catalogs

        key = "fixture-youtube-key"
        identifier = "D52Bh3Hh8xI"
        item = {"id": {"videoId": identifier}, "snippet": {"title": "Model M"}}
        license_record = {"id": identifier, "status": {"license": "creativeCommon"}}
        web = Mock()
        web.getresponse.return_value.status = 200
        web.getresponse.return_value.read.side_effect = [json.dumps({"items": [item]}).encode(),
                                                        json.dumps({"items": [license_record]}).encode()]
        with (patch.dict(os.environ, {source_api.KEY_ENV["youtube"]: key}),
              patch.object(source_api, "HTTPSConnection", return_value=web) as connect,
              patch.object(video_catalogs, "archive_candidates", return_value=([], False)),
              patch.object(video_catalogs, "peertube_candidates", return_value=([], False))):
            assets, report = video_catalogs.discover(["Model M"], [], web_search=False)
        self.assertEqual(assets, [])
        self.assertEqual(report[-1], {"name": "YouTube", "state": "discovery", "videos": [{
            "url": f"https://www.youtube.com/watch?v={identifier}", "title": "Model M", "license": "creativeCommon",
        }]})
        self.assertEqual(connect.call_args_list, [call("youtube.googleapis.com", timeout=8)] * 2)
        search, verify = web.request.call_args_list
        self.assertIn("videoLicense=creativeCommon", search.args[1])
        self.assertIn("q=Model+M", search.args[1])
        self.assertIn(f"id={identifier}", verify.args[1])
        self.assertEqual(verify.kwargs["headers"]["X-Goog-Api-Key"], key)


class PreparationTests(unittest.TestCase):
    def test_comfy_discovery_identifies_the_server_without_following_redirects(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        requests = []
        stats = {"system": {"comfyui_version": "0.20.0"}, "devices": [{"type": "cuda"}]}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                requests.append((self.server.server_port, self.path))
                if self.server.redirect:
                    self.send_response(302)
                    self.send_header("Location", self.server.redirect)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(stats).encode())

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as standalone, \
                ThreadingHTTPServer(("127.0.0.1", 0), Handler) as desktop_server:
            desktop_server.redirect = None
            standalone.redirect = f"http://127.0.0.1:{desktop_server.server_port}/other"
            threads = [threading.Thread(target=server.serve_forever, daemon=True)
                       for server in (standalone, desktop_server)]
            for thread in threads:
                thread.start()
            try:
                with (patch.object(desktop, "COMFYUI_PORTS", (standalone.server_port, desktop_server.server_port)),
                      patch.object(desktop, "comfy_desktop_port", return_value=None)):
                    self.assertEqual(desktop.discover_local_comfy(), f"http://127.0.0.1:{desktop_server.server_port}")
                    self.assertEqual(requests, [(standalone.server_port, "/system_stats"),
                                                (desktop_server.server_port, "/system_stats")])
                    standalone.redirect = None
                    self.assertEqual(desktop.discover_local_comfy(), f"http://127.0.0.1:{standalone.server_port}")
                if os.name == "nt":
                    profile = Path(self.enterContext(tempfile.TemporaryDirectory()))
                    locks = profile / "Comfy Desktop" / "port-locks"
                    locks.mkdir(parents=True)
                    record = locks / f"port-{desktop_server.server_port}.json"
                    record.write_text(json.dumps({"pid": os.getpid(), "installationName": "ComfyUI"}), encoding="utf-8")
                    with (patch.dict(os.environ, {"APPDATA": str(profile)}),
                          patch.object(desktop, "COMFYUI_PORTS", (standalone.server_port,))):
                        requests.clear()
                        self.assertEqual(desktop.discover_local_comfy(), f"http://127.0.0.1:{desktop_server.server_port}")
                        self.assertEqual(requests, [(desktop_server.server_port, "/system_stats")])
                        desktop_server.redirect = "http://127.0.0.1:1/"
                        self.assertEqual(desktop.discover_local_comfy(), f"http://127.0.0.1:{standalone.server_port}")
            finally:
                for server in (standalone, desktop_server):
                    server.shutdown()
                for thread in threads:
                    thread.join(3)

    @unittest.skipUnless(os.name == "nt", "Windows Comfy Desktop process records")
    def test_comfy_desktop_ignores_stale_and_invalid_records_without_guessing_between_live_builds(self):
        profile = Path(self.enterContext(tempfile.TemporaryDirectory()))
        locks = profile / "Comfy Desktop" / "port-locks"
        locks.mkdir(parents=True)
        finished = subprocess.Popen([sys.executable, "-c", "pass"],
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(finished.wait(timeout=10), 0)
        live = json.dumps({"pid": os.getpid()})
        for name, document in {
            "port-8189.json": "{",
            "port-8190.json": json.dumps({"pid": finished.pid}),
            "port-8191.json": '{"pid": true}',
            "port-8192.json": '{"pid": 4294967296}',
            "port-8193.json": " " * 4096 + live,
            "port-70000.json": live,
            "port-other.json": live,
        }.items():
            (locks / name).write_text(document, encoding="utf-8")
        with patch.dict(os.environ, {"APPDATA": str(profile)}):
            self.assertIsNone(desktop.comfy_desktop_port())
            (locks / "port-8194.json").write_text(live, encoding="utf-8")
            self.assertEqual(desktop.comfy_desktop_port(), 8194)
            (locks / "port-8195.json").write_text(live, encoding="utf-8")
            self.assertIsNone(desktop.comfy_desktop_port())

    @unittest.skipUnless(os.name == "nt", "Windows ComfyUI Desktop detection")
    def test_comfy_detection_reaches_the_worker_and_preserves_explicit_settings(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        worker = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        worker.requirements = root / "requirements-engine.txt"
        worker.requirements.touch()
        detected = "http://127.0.0.1:8000"
        response = subprocess.CompletedProcess([], 0, b'{"ready":false,"message":"Hazirlik","checks":{}}')
        with (patch.dict(os.environ), patch.object(desktop, "discover_local_comfy", return_value=detected) as discover,
              patch.object(subprocess, "run", return_value=response) as probe):
            for name in ("STUDIO_COMFY_URL", "COMFY_PORT"):
                os.environ.pop(name, None)
            worker.check_runtime()
            self.assertEqual(probe.call_args.kwargs["env"]["STUDIO_COMFY_URL"], detected)
            self.assertEqual(worker.production_environment()["STUDIO_COMFY_URL"], detected)
            worker.current = "Producing"
            worker.check_runtime()
            discover.assert_called_once_with()
            worker.current = None
            with patch.dict(os.environ, {"STUDIO_COMFY_URL": "http://localhost:9000"}):
                worker.check_runtime()
                self.assertEqual(probe.call_args.kwargs["env"]["STUDIO_COMFY_URL"], "http://localhost:9000")
            with patch.dict(os.environ, {"COMFY_PORT": "9191"}):
                worker.check_runtime()
                self.assertNotIn("STUDIO_COMFY_URL", probe.call_args.kwargs["env"])
                self.assertEqual(probe.call_args.kwargs["env"]["COMFY_PORT"], "9191")
            discover.assert_called_once_with()

    def test_engine_setup_isolates_python_and_checks_dependencies_before_enabling_the_worker(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        worker = JobAgent(local, threading.Event())
        worker.requirements = root / "requirements-engine.txt"
        worker.requirements.touch()
        executable = worker.python_env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        executable.parent.mkdir(parents=True)
        executable.touch()
        marker = worker.python_env / "setup.ok"
        ambient = {"PYTHONPATH": "foreign libs", "PYTHONHOME": "foreign Python", "PYTHONUSERBASE": "foreign user site"}
        with (patch.dict(os.environ, ambient), patch.object(worker, "base_python", return_value=sys.executable),
              patch.object(desktop, "run_preparation_process") as run):
            worker.prepare_dependencies()
            args = [call.args[0] for call in run.call_args_list]
            self.assertEqual([command[1] for command in args], ["-I", "-I", "-I"])
            self.assertIn("--no-cache-dir", args[1])
            self.assertEqual(args[2][-1], "check")
            self.assertEqual(worker.python(), str(executable))
            env = worker.engine_environment()
            self.assertTrue(ambient.keys().isdisjoint(env))
            self.assertEqual(env["PYTHONNOUSERSITE"], "1")
            with self.assertRaisesRegex(CloudError, "Hazırlık durduruldu"):
                worker.prepare_dependencies(lambda: True)
            self.assertTrue(marker.exists())
            self.assertEqual(run.call_count, 3)
            run.side_effect = [None, None, subprocess.CalledProcessError(1, args[2])]
            with self.assertRaisesRegex(CloudError, "Bileşen kurulumu tamamlanamadı"):
                worker.prepare_dependencies()
            self.assertFalse(marker.exists())
            run.reset_mock()
            run.side_effect = [None, CloudError(desktop.PREPARATION_STOPPED)]
            with self.assertRaisesRegex(CloudError, "Hazırlık durduruldu"):
                worker.prepare_dependencies()
            self.assertEqual(run.call_count, 2)
            self.assertFalse(marker.exists())

    @unittest.skipUnless(os.name == "nt", "Windows subprocess tree required")
    def test_stopping_preparation_terminates_the_worker_and_its_child(self):
        import ctypes
        from ctypes import wintypes

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        child_pid = root / "child.txt"
        release = root / "release.txt"
        child_code = """\
import sys
import time
from pathlib import Path

release = Path(sys.argv[1])
while not release.exists():
    time.sleep(0.05)
"""
        parent_code = f"""\
import subprocess
import sys
from pathlib import Path

child = subprocess.Popen([sys.executable, "-I", "-c", {child_code!r}, sys.argv[2]])
Path(sys.argv[1]).write_text(str(child.pid))
child.wait()
"""
        stopped = threading.Event()
        results = Queue()

        def run():
            try:
                desktop.run_preparation_process([sys.executable, "-I", "-c", parent_code, str(child_pid), str(release)],
                                                stopped.is_set, timeout=15, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.DEVNULL)
            except (CloudError, OSError, subprocess.SubprocessError) as error:
                results.put(error)

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        thread = threading.Thread(target=run)
        handle = None
        thread.start()
        try:
            deadline = time.monotonic() + 8
            while not child_pid.is_file() or not child_pid.stat().st_size:
                self.assertLess(time.monotonic(), deadline, "The preparation child did not start.")
                time.sleep(0.05)
            handle = kernel.OpenProcess(0x00100000, False, int(child_pid.read_text()))
            self.assertTrue(handle)
            stopped.set()
            error = results.get(timeout=15)
            self.assertIsInstance(error, CloudError)
            self.assertEqual(str(error), desktop.PREPARATION_STOPPED)
            self.assertEqual(kernel.WaitForSingleObject(handle, 3000), 0)
        finally:
            stopped.set()
            release.touch()
            thread.join(15)
            if handle:
                kernel.CloseHandle(handle)

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_preparation_screen_can_stop_setup_and_waits_when_closed(self):
        import tkinter as tk
        from tkinter import filedialog, ttk

        try:
            window = new_test_window(self, tk)
        except tk.TclError:
            self.skipTest("Tk desktop unavailable")
        window.withdraw()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        clip = root / "Hazır klip.mp4"
        clip.write_bytes(b"\x00\x00\x00\x18ftypisom" + bytes(24))
        states = {"ready": False, "message": "Hazırlık gerekiyor.",
                  "checks": {"engine": {"ready": False, "detail": "Üretim bileşenleri eksik.", "action": "engine"},
                             "writer": {"ready": False, "detail": "Yazım modeli eksik.", "action": "pull-writer",
                                        "model": "qwen3.5:4b"},
                             "voice": {"ready": False, "detail": "Türkçe ses modeli eksik.", "action": "pull-voice"}}}
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}
        started, stopped, failures = [], [], []
        voice_cleanup = threading.Event()
        setup_error = "Bileşen kurulumu tamamlanamadı. Disk alanını ve interneti kontrol edip yeniden dene."

        def initialize(agent):
            agent.readiness = states

        def connected(local, _stop):
            local.online.set()

        def register(method, path, body, _headers):
            self.assertEqual((method, json.loads(body)), ("PUT", {"title": clip.stem, "size": clip.stat().st_size}))
            self.assertEqual(started, ["engine", "engine", "voice"])
            self.assertEqual(stopped, ["engine"])
            return {"id": path.rsplit("/", 1)[-1]}

        def setup(kind, stop):
            started.append(kind)
            if started == ["engine"]:
                raise CloudError(setup_error)
            wait = threading.Event()
            # Stay in progress through the UI driver's entire deadline, even on a busy machine.
            while not stop() and time.monotonic() < deadline + 1:
                wait.wait(0.025)
            if stop():
                stopped.append(kind)
                if kind == "voice":
                    voice_cleanup.wait(5)
                raise CloudError(desktop.PREPARATION_STOPPED)

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        def shown(widget):
            while widget is not window:
                if not widget.winfo_manager():
                    return False
                widget = widget.master
            return True

        def preparation_feedback(value):
            return any(isinstance(widget, tk.Label) and widget.cget("text") == value
                       and widget.winfo_manager() and widget.master.winfo_manager()
                       for widget in widgets(window))

        def select_model(key):
            panel = next(widget for widget in widgets(window) if isinstance(widget, ttk.Treeview) and widget.exists(key))
            panel.selection_set(key)
            panel.event_generate("<<TreeviewSelect>>")

        def close_during_download():
            try:
                window.tk.eval(window.protocol("WM_DELETE_WINDOW"))
                self.assertTrue(window.winfo_exists(), "The window closed before its setup process stopped.")
            finally:
                voice_cleanup.set()

        actions = [
            ("Üretim hazırlığı", lambda: True, None),
            ("Bileşenleri kur", lambda: True, None),
            ("Bileşenleri kur", lambda: preparation_feedback(setup_error), None),
            ("Kurulumu durdur", lambda: started == ["engine", "engine"] and not preparation_feedback(setup_error), None),
            ("Bileşenleri kur", lambda: stopped == ["engine"], lambda: select_model("writer")),
            ("Yazım modelini indir", lambda: True, None),
            ("Yazım modelini indir", lambda: True, lambda: select_model("voice")),
            ("Türkçe ses modelini indir", lambda: True, None),
            ("Türkçe ses modelini indir", lambda: started == ["engine", "engine"], None),
            ("Klipler", lambda: started == ["engine", "engine", "voice"], None),
            ("MP4 seç", lambda: True, None),
            ("Klip ekle", lambda: True, None),
            ("Cloud’da izle", lambda: True, None),
            ("Üretim hazırlığı", lambda: True, None),
            ("İndirmeyi durdur", lambda: started == ["engine", "engine", "voice"], close_during_download),
        ]
        deadline = time.monotonic() + 10

        def drive():
            try:
                caption, ready, callback = actions[0]
                button = next((widget for widget in widgets(window) if isinstance(widget, ttk.Button)
                               and widget.cget("text") == caption and widget.instate(("!disabled",))
                               and shown(widget)), None)
                if button is not None and ready():
                    actions.pop(0)
                    if callback:
                        callback()
                    else:
                        button.invoke()
                if actions:
                    self.assertLess(time.monotonic(), deadline, caption)
                    window.after(35, drive)
            except Exception as error:
                failures.append(error)
                voice_cleanup.set()
                window.destroy()

        window.after(50, drive)
        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(tk, "Tk", return_value=window), patch.object(desktop, "load_connection", return_value=connection),
              patch.object(LocalPlayback, "serve", autospec=True, side_effect=connected),
              patch.object(LocalPlayback, "serve_clip_registrations"),
              patch.object(filedialog, "askopenfilename", return_value=str(clip)),
              patch.object(desktop.Client, "request", side_effect=register) as request,
              patch("webbrowser.open") as browser,
              patch.object(JobAgent, "serve", initialize),
              patch("tkinter.messagebox.askyesno", side_effect=[False, False, True]) as consent,
              patch.object(JobAgent, "download_writer", side_effect=AssertionError) as writer,
              patch.object(JobAgent, "prepare_dependencies", side_effect=lambda stop: setup("engine", stop)),
              patch.object(JobAgent, "download_voice", side_effect=lambda stop: setup("voice", stop))):
            desktop.run()
        if failures:
            raise failures[0]
        self.assertFalse(actions)
        self.assertEqual(stopped, ["engine", "voice"])
        writer.assert_not_called()
        self.assertEqual(consent.call_count, 3)
        self.assertIn("qwen3.5:4b", consent.call_args_list[0].args[1])
        self.assertIn("EMA Lightning", consent.call_args.args[1])
        self.assertEqual(consent.call_args.kwargs["default"], "no")
        request.assert_called_once()
        version = request.call_args.args[1].rsplit("/", 1)[-1]
        browser.assert_called_once_with(connection["origin"] + "/#version-" + version)

    def test_model_download_folder_is_local_and_reused_after_restart(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        first = root / "Görsel modelleri" / "models"
        first.mkdir(parents=True)
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "profile" / "index.json")
        agent = JobAgent(local, threading.Event())
        self.assertIsNone(agent.model_download_directory())
        agent.save_model_download_directory(first.parent)
        restarted = JobAgent(local, threading.Event())
        self.assertEqual(restarted.model_download_directory(), first)
        second = root / "ComfyUI-Shared" / "models"
        second.mkdir(parents=True)
        self.assertEqual(restarted.model_download_directory([str(second), str(first)]), first)
        self.assertEqual(restarted.model_download_directory([str(second)]), second)
        other = JobAgent(LocalPlayback(local.client, root / "other-profile" / "index.json"), threading.Event())
        self.assertIsNone(other.model_download_directory())
        self.assertEqual(other.model_download_directory([str(second)]), second)

        rejected = root / "not-a-model-directory"
        rejected.mkdir()
        with self.assertRaisesRegex(ValueError, "models klasörünü seç"):
            restarted.save_model_download_directory(rejected)
        self.assertEqual(restarted.model_download_directory(), first)
        first.rmdir()
        self.assertIsNone(restarted.model_download_directory())
        restarted.model_directory_file.write_text('"relative/models"', encoding="utf-8")
        self.assertIsNone(restarted.model_download_directory())
        restarted.model_directory_file.write_text("invalid json", encoding="utf-8")
        self.assertIsNone(restarted.model_download_directory())

    def test_video_tools_selection_saves_a_verified_bin_and_keeps_it_after_a_failed_change(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        extracted = root / "Video araçları"
        tools = extracted / "bin"
        tools.mkdir(parents=True)
        for name in desktop.WINDOWS_VIDEO_TOOLS:
            (tools / name).touch()
        wrong = root / "incomplete"
        wrong.mkdir()
        (wrong / "ffmpeg.exe").touch()
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        agent = JobAgent(local, threading.Event())
        with patch.object(desktop.subprocess, "run", side_effect=[Mock(stdout=b"ffmpeg version 8"),
                                                                   Mock(stdout=b"ffprobe version 8")]) as run:
            agent.set_video_tools_directory(extracted)
        self.assertEqual([Path(call.args[0][0]) for call in run.call_args_list],
                         [tools / "ffmpeg.exe", tools / "ffprobe.exe"])
        self.assertTrue(agent.recheck.is_set())
        restarted = JobAgent(local, threading.Event())
        self.assertEqual(restarted.video_tools_directory(), tools)
        with self.assertRaisesRegex(CloudError, "birlikte bulunduğu"):
            restarted.set_video_tools_directory(wrong)
        (wrong / "ffprobe.exe").touch()
        with (patch.object(desktop.subprocess, "run", return_value=Mock(stdout=b"unexpected")),
              self.assertRaisesRegex(CloudError, "doğrulanamadı")):
            restarted.set_video_tools_directory(wrong)
        self.assertEqual(restarted.video_tools_directory(), tools)

    def test_saved_video_tools_apply_to_readiness_and_recording_without_changing_system_path(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        tools = root / "bin"
        tools.mkdir()
        for name in desktop.WINDOWS_VIDEO_TOOLS:
            (tools / name).touch()
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        write_local(agent.video_tools_file, json.dumps(str(tools)).encode())
        original = str(root / "usual")
        report = b'{"ready":false,"message":"Not ready","checks":{}}'
        with (patch.dict(os.environ, {"PATH": original}),
              patch.object(desktop.subprocess, "run", side_effect=[Mock(stdout=report, returncode=0),
                                                                   Mock(stdout=b'{"ok":true}')]) as run):
            agent.check_runtime()
            agent.prepare_draft_audio()
            self.assertTrue(agent.recheck.is_set())
            self.assertEqual(os.environ["PATH"], original)
            for invocation, mode in zip(run.call_args_list, ("--check", "--prepare-draft-audio"), strict=True):
                self.assertEqual(invocation.args[0][-1], mode)
                self.assertEqual(invocation.kwargs["env"]["PATH"], str(tools) + os.pathsep + original)
            (tools / "ffprobe.exe").unlink()
            self.assertEqual(agent.engine_environment()["PATH"], original)

    @unittest.skipUnless(os.name == "nt", "Uses Windows paths and Python discovery")
    def test_windows_python_uses_a_registered_runtime_when_path_is_unusable(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        alias = root / "WindowsApps" / "python.exe"
        old = root / "older" / "python.exe"
        installed = root / "registered" / "python.exe"
        for path in (alias, old, installed):
            path.parent.mkdir()
            path.touch()
        registered = [str(alias), str(old), str(root / "missing" / "python.exe"), str(installed)]
        with (patch.object(desktop.shutil, "which", return_value=str(old)),
              patch.object(desktop, "registered_python_paths", return_value=iter(registered)),
              patch.object(desktop.subprocess, "run", side_effect=[Mock(returncode=1), Mock(returncode=0)]) as probe):
            self.assertEqual(desktop.find_windows_python(), str(installed))
        self.assertEqual([call.args[0][0] for call in probe.call_args_list], [str(old), str(installed)])

    @unittest.skipUnless(os.name == "nt", "Uses packaged Windows runtime discovery")
    def test_packaged_python_is_detected_on_recheck_and_rediscovered_after_removal(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        first, replacement = root / "first.exe", root / "replacement.exe"
        first.touch()
        replacement.touch()
        engine = root / "engine"
        engine.mkdir()
        (engine / "requirements-engine.txt").touch()
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        with (patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", str(root), create=True),
              patch.dict(os.environ, {"CUETOCUT_ENGINE_PYTHON": "", "CUETOCUT_ENGINE_HOME": str(engine)}),
              patch.object(desktop, "find_windows_python", side_effect=[None, str(first), str(replacement)]) as locate,
              patch.object(desktop.subprocess, "run", return_value=Mock(returncode=0,
                           stdout=b'{"ready":false,"message":"Not ready","checks":{}}')) as probe):
            agent = JobAgent(local, threading.Event())
            self.assertFalse(agent.check_runtime()[0])
            self.assertEqual(agent.readiness["problem"], "python_missing")
            self.assertIn("Yeniden denetle", agent.readiness["checks"]["engine"]["detail"])
            probe.assert_not_called()
            self.assertEqual(agent.check_runtime(), (False, "Not ready"))
            self.assertEqual(probe.call_args.args[0][0], str(first))
            self.assertEqual(agent.python(), str(first))
            self.assertEqual(locate.call_count, 2)
            first.unlink()
            self.assertEqual(agent.python(), str(replacement))

    @unittest.skipUnless(os.name == "nt", "Windows startup uses the current user's registry")
    def test_startup_registration_between_installed_and_portable_copies(self):
        import winreg

        prefix = fr"Software\CueToCutTest-{uuid4().hex}"
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, prefix)
        installation = prefix + r"\Uninstall"
        startup = prefix + r"\Run"
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="cue startup ")))
        executable = directory / "CueToCut.exe"
        executable.touch()
        other = directory / "Portable.exe"
        other.touch()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, installation) as key:
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(directory))
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, installation)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, startup) as key:
            winreg.SetValueEx(key, "OtherApp", 0, winreg.REG_SZ, "keep")
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, startup)
        with (patch.object(desktop, "WINDOWS_INSTALLATION", installation),
              patch.object(desktop, "WINDOWS_STARTUP", startup),
              patch.object(sys, "frozen", True, create=True),
              patch.object(sys, "executable", str(executable))):
            self.assertIsNone(desktop.startup_entry())
            desktop.set_startup(True)
            self.assertEqual(desktop.startup_entry(), f'"{executable}" --sign-in')
            with patch.object(sys, "executable", str(other)):
                self.assertIsNone(desktop.installed_startup_command())
                with self.assertRaises(OSError):
                    desktop.set_startup(False)
            desktop.set_startup(False)
            self.assertIsNone(desktop.startup_entry())
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, startup, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
                self.assertEqual(winreg.QueryValueEx(key, "OtherApp")[0], "keep")
                winreg.SetValueEx(key, "CueToCut", 0, winreg.REG_SZ, "different installation")
            with self.assertRaises(OSError):
                desktop.set_startup(True)
            self.assertEqual(desktop.startup_entry(), "different installation")

    @unittest.skipUnless(os.name == "nt", "Desktop instance lock applies on Windows")
    def test_sign_in_and_manual_launch_share_the_desktop_lock(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (patch.object(desktop, "connection_path", return_value=root / "connection.dpapi"),
              patch.object(desktop, "run") as start,
              patch.object(desktop, "restore_open_window") as restore):
            with device_slot(root):
                desktop.launch(sign_in=True)
                start.assert_not_called()
                restore.assert_not_called()
                desktop.launch()
                start.assert_not_called()
                restore.assert_called_once_with()
            desktop.launch(sign_in=True)
            start.assert_called_once_with(sign_in=True)

    def test_working_mode_survives_restart_and_can_be_changed_back(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        worker = JobAgent(local, threading.Event())
        self.assertEqual(worker.work_mode, "automatic")
        worker.work_mode_file.write_bytes(b"playback-only\n")
        restarted = JobAgent(local, threading.Event())
        self.assertEqual(restarted.work_mode, "playback")
        self.assertIn("izleme modunda", restarted.work_hold())
        with patch.object(restarted, "execute") as execute:
            restarted.run_ready({"kind": "ideas"})
        execute.assert_not_called()
        restarted.set_work_mode("automatic")
        self.assertEqual(JobAgent(local, threading.Event()).work_mode, "automatic")

    def test_production_pauses_even_when_settings_cannot_be_saved(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        worker = JobAgent(local, threading.Event())
        with (patch.object(desktop, "write_local", side_effect=PermissionError),
              self.assertRaises(PermissionError)):
            worker.set_paused(True)
        self.assertTrue(worker.paused.is_set())
        self.assertEqual(worker.work_mode, "automatic")
        self.assertIn("duraklatıldı", worker.work_hold())

    @unittest.skipUnless(os.name == "nt", "Windows desktop required")
    def test_desktop_keeps_production_paused_when_reopened(self):
        import tkinter as tk
        from tkinter import ttk

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        connection = {"origin": "http://127.0.0.1:8765", "token": "a" * 43}

        def buttons(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Button):
                    yield child
                yield from buttons(child)

        def open_desktop(caption, *, toggle=False):
            try:
                window = new_test_window(self, tk)
            except tk.TclError:
                self.skipTest("Tk desktop unavailable")
            window.withdraw()
            failures = []

            def check_pause_button():
                try:
                    control = next((button for button in buttons(window) if button.cget("text") == caption), None)
                    self.assertIsNotNone(control, f"Reopened CueToCut did not show {caption}.")
                    if toggle:
                        control.invoke()
                except Exception as error:
                    failures.append(error)
                finally:
                    for callback in window.tk.splitlist(window.tk.call("after", "info")):
                        window.after_cancel(callback)
                    window.tk.eval(window.protocol("WM_DELETE_WINDOW"))

            with patch.object(tk, "Tk", return_value=window):
                window.after(50, check_pause_button)
                desktop.run()
            if failures:
                raise failures[0]

        with (patch.dict(os.environ, {"CUETOCUT_CLIENT_DATA": str(root)}),
              patch.object(desktop, "load_connection", return_value=connection),
              patch.object(LocalPlayback, "serve"), patch.object(LocalPlayback, "serve_clip_registrations"),
              patch.object(JobAgent, "serve")):
            open_desktop("Üretimi duraklat", toggle=True)
            open_desktop("Üretime devam et", toggle=True)
            open_desktop("Üretimi duraklat")

    def test_idle_work_mode_defers_cloud_claims_and_local_starts_until_the_session_is_idle(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        playback.online.set()
        stop = threading.Event()
        JobAgent(playback, stop).set_work_mode("idle")
        worker = JobAgent(playback, stop)
        self.assertEqual(worker.work_mode, "idle")
        worker.readiness = {"production_languages": ["tr"], "checks": {"writer": {"ready": True}}}
        job = {"id": str(uuid4()), "kind": "ideas", "title": "Fikir önerileri"}
        seconds = desktop.IDLE_WORK_MINUTES * 60
        statuses = []

        def request(method, path, payload=None, headers=None):
            if path == "/api/v1/device/status":
                statuses.append((json.loads(payload), headers["X-CueToCut-Ideas-Ready"]))
                if len(statuses) == 1:
                    self.assertEqual(statuses[0][0]["ready"], False)
                    self.assertEqual(statuses[0][1], "0")
                    self.assertIn("klavye ve fare", statuses[0][0]["message"])
                return {"idea_queue": True, "production_language_queue": True}
            if path == "/api/v1/channels":
                return {"channels": []}
            self.assertEqual((method, path), ("POST", "/api/v1/jobs/claim"))
            self.assertEqual(statuses[-1], ({"ready": True, "message": "Hazır"}, "1"))
            return {"job": job}

        with (patch.object(client, "request", side_effect=request),
              patch.object(worker, "check_runtime", return_value=(True, "Hazır")),
              patch.object(desktop, "windows_idle_seconds", return_value=seconds - 1) as idle,
              patch.object(desktop, "physical_memory", return_value=None),
              patch.dict(os.environ, {"STUDIO_DISK_RESERVE_MIB": "0"}),
              patch.object(worker, "execute") as execute,
              patch.object(stop, "wait", side_effect=lambda _: stop.set())):
            worker.run_ready(job, local_job=True)
            worker.serve()
            execute.assert_not_called()
            self.assertEqual(len(statuses), 1)
            stop.clear()
            idle.return_value = seconds
            worker.serve()
            execute.assert_called_once_with(job, local_job=False)
            idle.return_value = None
            self.assertIn("kullanım durumu okunamadı", worker.work_hold())

    def test_remaining_disk_accounts_for_duration_without_blocking_cached_outputs(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        job = dict(id=str(uuid4()), project=str(uuid4()), kind="produce", options={"target_seconds": 30})
        free = 2**30 + desktop.render_allowance(15)
        with (patch.dict(os.environ, {"STUDIO_DISK_RESERVE_MIB": "1024"}),
              patch("shutil.disk_usage", return_value=Mock(free=free)),
              patch.object(desktop, "physical_memory", return_value=None),
              patch.object(agent, "saved_update", return_value=None) as saved,
              patch.object(agent, "send") as send, patch.object(agent, "execute") as execute):
            agent.run_ready(job)
            execute.assert_not_called()
            self.assertIn("90 MiB", send.call_args.args[-1]["stage"])
            self.assertIsNone(agent.check_work_resources({**job, "kind": "ideas", "options": None}))
            self.assertIsNone(agent.check_work_resources({**job, "options": {"target_seconds": 15}}))
            saved.return_value = {"state": "done"}
            self.assertIsNone(agent.check_work_resources(job))

    def test_production_conditions_are_checked_again_before_launch(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        local = LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json")
        worker = JobAgent(local, threading.Event())
        job = {"kind": "ideas"}
        reserve = 1024**3
        self.enterContext(patch.dict(os.environ, {"STUDIO_DISK_RESERVE_MIB": "1024"}))
        with (patch("shutil.disk_usage", return_value=Mock(free=reserve - 1)) as disk,
              patch(f"{JobAgent.__module__}.physical_memory", return_value=(8 * reserve, reserve - 1)) as memory,
              patch.object(worker, "execute") as execute):
            worker.run_ready(job, local_job=True)
            self.assertIn("boş disk alanı", worker.message)
            disk.return_value.free = reserve
            worker.run_ready(job, local_job=True)
            self.assertIn("boş bellek", worker.message)
            execute.assert_not_called()
            memory.return_value = (8 * reserve, reserve)
            worker.run_ready(job, local_job=True)
            execute.assert_called_once_with(job, local_job=True)

    def test_device_status_retries_do_not_repeat_the_runtime_probe(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        playback.online.set()
        stop = threading.Event()
        worker = JobAgent(playback, stop)
        now = 100
        probes, reports = [], []

        def check_runtime():
            probes.append(now)
            worker.readiness = {"graphics_free_mib": 8192}
            return True, "Hazır"

        def request(method, path, body, headers):
            self.assertEqual((method, path), ("PUT", "/api/v1/device/status"))
            self.assertEqual(headers[desktop.GRAPHICS_MEMORY_HEADER], "8192")
            reports.append(now)
            if now < 130:
                raise CloudError("Cloud geçici olarak yanıt veremiyor.", 503)
            return {}

        def wait(seconds):
            nonlocal now
            now += seconds
            if now == 130:
                playback.online.clear()
            elif now == 133:
                playback.online.set()
            elif now == 139:
                worker.recheck.set()
            if now >= 187:
                stop.set()
            return stop.is_set()

        with (patch.object(desktop.time, "monotonic", side_effect=lambda: now),
              patch.object(stop, "wait", side_effect=wait),
              patch.object(worker, "storage_problem", return_value=None),
              patch.object(worker, "work_hold", return_value=None),
              patch.object(worker, "check_runtime", side_effect=check_runtime),
              patch.object(worker, "refresh_channels") as channels,
              patch.object(worker, "send", return_value={"job": None}),
              patch.object(client, "request", side_effect=request)):
            worker.serve()

        self.assertEqual(probes, [100, 133, 139, 184])
        self.assertEqual(reports, [100, 112, 124, 133, 178])
        self.assertEqual(channels.call_count, len(reports))

    def test_missing_production_setup_retries_slowly_without_delaying_an_explicit_check(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        playback.online.set()
        stop = threading.Event()
        worker = JobAgent(playback, stop)
        now = 100
        probes, reports = [], []

        def check_runtime():
            probes.append(now)
            if now < 460:
                return worker.setup_problem("probe_exit", "engine")
            worker.readiness = {"checks": {}}
            return False, "Üretim için diğer hazırlıklar bekleniyor."

        def request(method, path, body, headers):
            self.assertEqual((method, path), ("PUT", "/api/v1/device/status"))
            reports.append(now)
            return {}

        def wait(seconds):
            nonlocal now
            now += seconds
            if now == 130:
                playback.online.clear()
            elif now == 133:
                playback.online.set()
            elif now == 160:
                worker.recheck.set()
            if now >= 508:
                stop.set()
            return stop.is_set()

        with (patch.object(desktop.time, "monotonic", side_effect=lambda: now),
              patch.object(stop, "wait", side_effect=wait),
              patch.object(worker, "storage_problem", return_value=None),
              patch.object(worker, "work_hold", return_value=None),
              patch.object(worker, "check_runtime", side_effect=check_runtime),
              patch.object(worker, "refresh_channels"),
              patch.object(client, "request", side_effect=request)):
            worker.serve()

        self.assertEqual(probes, [100, 160, 460, 505])
        self.assertEqual(reports[:2], [100, 133])
        self.assertTrue(all(second - first <= 45 for first, second in zip(reports, reports[1:])))

    def test_empty_cloud_queue_uses_fewer_checks_and_resumes_promptly(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, root / "index.json")
        playback.online.set()
        stop = threading.Event()
        worker = JobAgent(playback, stop)
        now = 100
        claims = []
        job = {"kind": "ideas", "title": "Silüet önerileri"}
        worker.readiness = {"checks": {"writer": {"ready": True}}}

        def send(method, endpoint, payload, *, ideas_only=False):
            self.assertEqual((method, endpoint, payload), ("POST", "claim", {}))
            claims.append((now, ideas_only))
            return {"job": job if now == 121 else None}

        def wait(seconds):
            nonlocal now
            now += seconds
            if now == 115:
                worker.recheck.set()
            elif now == 127:
                worker.paused.set()
            elif now == 130:
                worker.paused.clear()
            elif now == 133:
                playback.online.clear()
            elif now == 136:
                playback.online.set()
            if now >= 139:
                stop.set()
            return stop.is_set()

        with (patch.object(desktop.time, "monotonic", side_effect=lambda: now),
              patch.object(stop, "wait", side_effect=wait),
              patch.object(worker, "storage_problem", return_value=None),
              patch.object(worker, "work_hold", side_effect=lambda: "Duraklatıldı" if worker.paused.is_set() else None),
              patch.object(worker, "check_runtime", side_effect=lambda: (now < 115, "Hazır")),
              patch.object(worker, "refresh_channels"),
              patch.object(client, "request", return_value={"idea_queue": True}),
              patch.object(worker, "send", side_effect=send),
              patch.object(worker, "run_ready") as run):
            worker.serve()

        self.assertEqual(claims, [(100, False), (106, False), (112, False), (115, True),
                                  (121, True), (124, True), (130, True), (136, True)])
        run.assert_called_once_with(job)

    def test_support_report_contains_only_shareable_fields(self):
        secret = r"C:\Users\Test User\private.mp4?token=private-credential"
        readiness = {
            "message": secret,
            "problem": secret,
            "hardware": [secret],
            "checks": {
                "engine": {"ready": True, "detail": secret},
                "writer": {"ready": False, "detail": secret, "endpoint": secret},
                "memory": {"ready": False, "detail": secret},
                "graphics": {"ready": False, "detail": secret, "directories": [secret], "missing": [secret]},
                "voice_en": {"ready": True, "detail": secret},
                secret: {"ready": False, "detail": secret},
            },
        }
        report = support_report(readiness, paired=True, connected=False, producing=False)
        self.assertEqual(report["report_version"], 1)
        self.assertEqual(report["cuetocut_version"], "development")
        self.assertEqual(report["connection"], "offline")
        self.assertFalse(report["production_active"])
        self.assertEqual(report["readiness"], {
            "engine": "ready", "ffmpeg": "unchecked", "disk": "unchecked",
            "memory": "needs_attention",
            "writer": "needs_attention", "graphics": "needs_attention", "voice": "unchecked", "voice_en": "ready",
        })
        self.assertIsNone(report["probe_problem"])
        self.assertNotIn("missing_visual_models", report)
        self.assertNotIn("private", json.dumps(report))

    def test_setup_probe_distinguishes_timeout_exit_and_bad_response(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        agent.requirements = root / "requirements.txt"
        agent.requirements.touch()
        malformed = b'{"ready":true,"message":"ok","checks":{"engine":null}}'
        for response, problem in (
            (subprocess.TimeoutExpired("probe", 18), "probe_timeout"),
            (OSError("local path"), "probe_start"),
            (subprocess.CompletedProcess([], 1, b"", b"private path"), "probe_exit"),
            (subprocess.CompletedProcess([], 0, malformed), "probe_response"),
        ):
            with self.subTest(problem=problem), patch("subprocess.run", side_effect=[response]):
                self.assertFalse(agent.check_runtime()[0])
                report = support_report(agent.readiness, paired=True, connected=True, producing=False)
                self.assertEqual(report["probe_problem"], problem)
                self.assertEqual(report["readiness"]["engine"], "needs_attention")
                self.assertNotIn("private path", json.dumps(report))
        valid = b'{"ready":true,"message":"ok","checks":{"engine":{"ready":true,"detail":"ok"}}}'
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, valid)):
            self.assertEqual(agent.check_runtime(), (True, "ok"))
            self.assertNotIn("problem", agent.readiness)

    def test_preparation_advances_when_the_selected_requirement_becomes_ready(self):
        checks = {key: {"ready": key == "engine"} for key in desktop.SETUP_NAMES}
        before = {**checks, "engine": {"ready": False}}
        self.assertEqual(desktop.preparation_selection(checks, None, {}, False), "ffmpeg")
        self.assertEqual(desktop.preparation_selection(checks, "engine", before, False), "ffmpeg")
        self.assertEqual(desktop.preparation_selection(checks, "writer", before, False), "writer")
        self.assertEqual(desktop.preparation_selection(checks, "engine", checks, False), "engine")

        # An additional narration language is optional when the device can already produce videos.
        checks = {key: {"ready": key != "voice_en"} for key in desktop.SETUP_NAMES}
        before = {**checks, "voice": {"ready": False}}
        self.assertEqual(desktop.preparation_selection(checks, "voice", before, True), "voice")
        self.assertEqual(desktop.preparation_selection(checks, "voice_en", checks, True), "voice_en")

    def test_device_readiness_reports_the_next_action_without_model_paths(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        graphics = {"ready": False, "action": "comfy-models", "detail": r"Özel konum: D:\kişisel\models"}
        disk = {"ready": False, "action": "disk", "detail": "Yer aç."}
        writer = {"ready": True, "detail": "Hazır."}
        cases = (
            ({"graphics": graphics, "disk": disk, "writer": writer}, "disk", "Üretim diskinde yer aç."),
            ({"graphics": graphics, "writer": writer}, "graphics",
             "Fikirler için hazır. Windows’ta görsel ve hareket modellerini indir."),
            ({"writer": {"ready": False, "action": "pull-writer", "detail": "Model: qwen3.5:4b"}},
             "writer", "Windows’ta yazım modelini indir."),
        )
        for checks, selected, expected in cases:
            with self.subTest(selected=selected):
                report = {"ready": False, "message": "Hazırlık gerekiyor.", "checks": checks}
                response = subprocess.CompletedProcess([], 0, json.dumps(report).encode())
                with (patch("subprocess.run", return_value=response),
                      patch.object(desktop, "discover_local_comfy", return_value=None)):
                    self.assertEqual(agent.check_runtime(), (False, expected))
                self.assertEqual(agent.readiness["message"], expected)
                self.assertEqual(desktop.preparation_selection(checks, None, {}, False), selected)
        self.assertEqual(agent.setup_problem("python_missing", "python"), (False, "Windows’ta Python’u kur."))
        self.assertIn("Yeniden denetle", agent.setup_problem("probe_timeout")[1])

    def test_readiness_keeps_each_remedy_and_checks_local_voice_cache(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("cuetocut.config.DATA", root))
        self.enterContext(patch("cuetocut.config.OLLAMA_URL", "http://127.0.0.1:11434"))
        self.enterContext(patch("cuetocut.config.COMFY_URL", "http://127.0.0.1:8188"))
        self.enterContext(patch("cuetocut.config.DISK_RESERVE", 1024**3))
        self.enterContext(patch.object(production_runner.importlib.util, "find_spec", return_value=object()))
        video = self.enterContext(patch.object(production_runner.shutil, "which", return_value=None))
        disk = self.enterContext(patch("cuetocut.storage.free_bytes", return_value=0))
        voice = self.enterContext(patch.object(production_runner, "voice_cached", return_value=False))
        english = self.enterContext(patch("cuetocut.engine.voice.windows_english_voice", side_effect=RuntimeError("No voice")))
        self.enterContext(patch.object(production_runner, "computer_resources", return_value=["RAM 32 GiB"]))
        folders = self.enterContext(patch.object(production_runner, "configured_model_directories", return_value=[str(root)]))
        probes = self.enterContext(patch("cuetocut.readiness.services", return_value=[
            {"ready": False, "reachable": True, "model": "qwen3.5:4b"},
            {"ready": False, "reachable": True, "missing": ["models/vae/wan2.2_vae.safetensors"]},
        ]))

        missing = production_runner.check_setup()
        self.assertFalse(missing["ready"])
        actions = {key: item["action"] for key, item in missing["checks"].items()}
        self.assertEqual(actions, {"engine": None, "ffmpeg": "ffmpeg", "disk": "disk", "writer": "pull-writer",
                                   "graphics": "comfy-models", "voice": "pull-voice",
                                   "voice_en": "windows-speech" if os.name == "nt" else "guide"})
        self.assertEqual(missing["checks"]["writer"]["endpoint"], "http://127.0.0.1:11434")
        self.assertIn("1 model dosyası hazırlanacak", missing["checks"]["graphics"]["detail"])
        self.assertIn("GB", missing["checks"]["graphics"]["detail"])
        self.assertIn("geçici dosya", missing["checks"]["disk"]["detail"])
        self.assertNotIn("wan2.2_vae.safetensors", missing["checks"]["graphics"]["detail"])
        self.assertEqual(missing["checks"]["graphics"]["missing"], ["models/vae/wan2.2_vae.safetensors"])
        self.assertEqual(missing["checks"]["graphics"]["directories"], [str(root)] if os.name == "nt" else [])
        diagnostics = support_report(missing, paired=True, connected=True, producing=False)
        self.assertEqual(diagnostics["missing_visual_models"], ["wan2.2_vae.safetensors"])
        self.assertNotIn(str(root), json.dumps(diagnostics))
        self.assertEqual(missing["hardware"], ["RAM 32 GiB"])

        video.return_value = "installed"
        disk.return_value = 6 * 1024**3
        english.side_effect = None
        english.return_value = "Installed English voice"
        probes.return_value = [{"ready": True}, {"ready": True}]
        report = production_runner.check_setup()
        self.assertTrue(report["ready"])
        self.assertEqual(report["production_languages"], ["en"])
        self.assertEqual(report["checks"]["voice"]["action"], "pull-voice")
        model = root / "recording.bin"
        with (patch("cuetocut.engine.transcription.model_path", return_value=model),
              patch("cuetocut.engine.transcription.MODEL_BYTES", 4),
              patch.object(production_runner, "transcription_tool_available", return_value=True) as tool):
            report = production_runner.check_setup()
            self.assertFalse(report["recorded_voice_ready"])
            tool.assert_not_called()
            model.touch()
            self.assertFalse(production_runner.check_setup()["recorded_voice_ready"])
            tool.assert_not_called()
            model.write_bytes(b"test")
            report = production_runner.check_setup()
            self.assertTrue(report["recorded_voice_ready"])
            tool.return_value = False
            self.assertFalse(production_runner.check_setup()["recorded_voice_ready"])
        voice.return_value = True
        report = production_runner.check_setup()
        self.assertTrue(report["ready"])
        self.assertEqual(report["production_languages"], ["tr", "en"])
        self.assertTrue(all(item["ready"] and item["action"] is None for item in report["checks"].values()))

        probes.return_value = [{"ready": True}, {"ready": False, "problem": "workflow_incompatible",
                                                 "detail": "Güncel ComfyUI gerekli."}]
        report = production_runner.check_setup()
        self.assertFalse(report["ready"])
        self.assertIn("Fikirler için hazır", report["message"])
        self.assertEqual(report["checks"]["graphics"]["action"], "comfy-update")
        diagnostics = support_report(report, paired=True, connected=True, producing=False)
        self.assertEqual(diagnostics["graphics_problem"], "workflow_incompatible")
        self.assertNotIn("Güncel ComfyUI gerekli.", json.dumps(diagnostics, ensure_ascii=False))

        probes.return_value = [{"ready": True}, {"ready": False, "problem": "cpu_mode", "device": {"type": "cpu"},
                                                 "detail": "ComfyUI işlemci modunda."}]
        report = production_runner.check_setup()
        self.assertFalse(report["ready"])
        self.assertTrue(report["checks"]["writer"]["ready"])
        self.assertEqual(report["production_languages"], [])
        self.assertEqual(report["checks"]["graphics"]["action"], "comfy-gpu")
        self.assertIn("ekran kartıyla", report["message"])
        self.assertEqual(support_report(report, paired=True, connected=True, producing=False)["graphics_problem"], "cpu_mode")

        probes.return_value = [{"ready": True}, {"ready": False, "problem": "device_unverified",
                                                 "detail": "ComfyUI’ın kullandığı ekran kartı doğrulanamadı."}]
        report = production_runner.check_setup()
        self.assertFalse(report["ready"])
        self.assertTrue(report["checks"]["writer"]["ready"])
        self.assertEqual(report["production_languages"], [])
        self.assertEqual(report["checks"]["graphics"]["action"], "comfy-gpu")
        self.assertIn("ekran kartıyla", report["message"])
        diagnostics = support_report(report, paired=True, connected=True, producing=False)
        self.assertEqual(diagnostics["graphics_problem"], "device_unverified")

        probes.return_value = [{"ready": True}, {"ready": True, "device": {"type": "cuda", "name": "Accelerator",
                                                                          "vram_total": 16 * 1024**3, "vram_free": 10 * 1024**3}}]
        report = production_runner.check_setup()
        self.assertTrue(report["ready"])
        self.assertEqual(report["graphics_free_mib"], 10240)
        self.assertIn("ComfyUI ekran kartı · Accelerator · Boş 10.0 / 16.0 GiB", report["checks"]["graphics"]["detail"])
        if os.name == "nt":
            folders.assert_called_once_with("http://127.0.0.1:8188", folders={"vae"})
        else:
            folders.assert_not_called()

    def test_comfy_probes_workflow_compatibility_before_requesting_model_lists(self):
        from cuetocut import readiness
        from cuetocut.engine.media import REQUIRED_MODELS, image_graph, wan_workflow

        graphs = (image_graph("", 0, (480, 832), "reference.png"), wan_workflow("reference.png", "", 0, "test"))
        nodes = {node["class_type"]: {} for graph in graphs for node in graph.values()}
        nodes["CLIPLoader"] = {"input": {"required": {"type": [["flux2", "wan"]]}}}
        models = {"/models/" + folder: list(names) for folder, names in REQUIRED_MODELS.items()}
        stats = {"system": {"argv": ["private-user-path"]}, "devices": []}
        individual = True
        lookups = ["/object_info/" + name for name in sorted(nodes)]
        legacy_lookup = [lookups[0], "/object_info"]
        calls = []

        class Catalog(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                calls.append(self.path)
                if individual and self.path.startswith("/object_info/") and nodes is not None:
                    name = self.path.rsplit("/", 1)[1]
                    payload = {name: nodes[name]} if name in nodes else {}
                else:
                    payload = stats if self.path == "/system_stats" else nodes if self.path == "/object_info" else models.get(self.path)
                if payload is None:
                    self.send_error(404)
                    return
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(("127.0.0.1", 0), Catalog) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.object(readiness.config, "COMFY_URL", f"http://127.0.0.1:{server.server_port}"):
                    node = nodes.pop("Wan22ImageToVideoLatent")
                    result = readiness.check_comfy()
                    self.assertEqual((result["ready"], result["problem"], calls), (False, "workflow_incompatible", lookups))
                    self.assertIn("Wan22ImageToVideoLatent", result["detail"])
                    nodes["Wan22ImageToVideoLatent"] = node
                    clip_types = nodes["CLIPLoader"]["input"]["required"]["type"][0]
                    clip_types.remove("flux2")
                    self.assertIn("CLIPLoader", readiness.check_comfy()["detail"])
                    self.assertEqual(calls, lookups * 2)
                    clip_types.append("flux2")
                    calls.clear()
                    self.assertTrue(readiness.check_comfy()["ready"])
                    self.assertEqual(calls, [*lookups, *models])
                    calls.clear()
                    stats["devices"] = [{"type": "cpu", "name": "CPU"}, {"type": "cuda", "name": "NVIDIA"}]
                    result = readiness.check_comfy(check_device=True)
                    self.assertEqual((result["ready"], result["problem"], result["device"]), (False, "cpu_mode", {"type": "cpu"}))
                    self.assertEqual(calls, ["/system_stats"])
                    calls.clear()
                    stats["devices"].reverse()
                    result = readiness.check_comfy(check_device=True)
                    self.assertTrue(result["ready"])
                    self.assertEqual(result["device"], {"type": "cuda", "name": "NVIDIA"})
                    self.assertEqual(calls, ["/system_stats", *lookups, *models])
                    self.assertNotIn("private-user-path", json.dumps(result))
                    for unavailable in (None, {"devices": []}, {"devices": [{"type": "unknown"}]}):
                        with self.subTest(stats=unavailable):
                            calls.clear()
                            stats = unavailable
                            result = readiness.check_comfy(check_device=True)
                            self.assertFalse(result["ready"])
                            self.assertEqual(result["problem"], "device_unverified")
                            self.assertEqual(calls, ["/system_stats", *lookups])
                    stats = {"devices": [{"type": "cuda", "name": "NVIDIA"}]}
                    calls.clear()
                    individual = False
                    self.assertTrue(readiness.check_comfy(check_device=True)["ready"])
                    self.assertEqual(calls, ["/system_stats", *legacy_lookup, *models])
                    models["/models/vae"].clear()
                    result = readiness.check_comfy()
                    self.assertFalse(result["ready"])
                    self.assertIn("models/vae/wan2.2_vae.safetensors", result["missing"])
                    nodes = None
                    self.assertEqual(readiness.check_comfy()["problem"], "workflow_check")
            finally:
                server.shutdown()
                thread.join(3)

    def test_comfy_workflow_queries_share_a_timeout(self):
        from cuetocut import readiness

        with (patch.object(readiness, "monotonic", side_effect=[0, 0, 3]),
              patch.object(readiness, "read_json", return_value={"BasicGuider": {}}) as read):
            result = readiness.check_comfy()
        self.assertEqual((result["ready"], result["problem"]), (False, "workflow_check"))
        read.assert_called_once()
        self.assertTrue(read.call_args.args[0].endswith("/object_info/BasicGuider"))

    def test_writer_download_stops_before_network_or_on_insufficient_layer_space(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        check = {"endpoint": "http://127.0.0.1:11434", "model": "qwen3.5:4b"}
        with (patch.dict(os.environ, {"OLLAMA_MODELS": str(root / "models"), "STUDIO_DISK_RESERVE_MIB": "1"}),
              patch("shutil.disk_usage", return_value=Mock(free=0)) as disk,
              patch("http.client.HTTPConnection") as connector):
            with self.assertRaisesRegex(CloudError, "başlamadı"):
                agent.download_writer(check, lambda: False)
            connector.assert_not_called()
            self.assertEqual(disk.call_args.args[0], root)
            disk.return_value.free = 2**20 + 10
            response = connector.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.readline.return_value = b'{"digest":"a","completed":50,"total":100}'
            with self.assertRaisesRegex(CloudError, "kalmadı"):
                agent.download_writer(check, lambda: False)
            connector.return_value.close.assert_called_once()

    def test_writer_download_reports_progress_and_requires_a_success_event(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())
        check = {"endpoint": "http://127.0.0.1:11434", "model": "qwen3.5:4b"}
        response = MagicMock(status=200)
        response.__enter__.return_value = response

        def stream():
            yield b'{"status":"pulling layer","total":1000,"completed":620}\n'
            self.assertEqual(agent.setup_progress, (620, 1000))
            yield b'{"status":"success"}\n'

        lines = stream()
        response.readline.side_effect = lambda _: next(lines)
        stop = threading.Event()
        with patch("http.client.HTTPConnection") as connector:
            connection = connector.return_value
            connection.getresponse.return_value = response
            self.assertTrue(agent.download_writer(check, stop.is_set))
            connector.assert_called_once_with("127.0.0.1", 11434, timeout=25)
            verb, path, body, _ = connection.request.call_args.args
            self.assertEqual((verb, path, json.loads(body)), ("POST", "/api/pull", {"model": check["model"], "stream": True}))
            self.assertIsNone(agent.setup_progress)

            response.readline.side_effect = [b'{"status":"verifying sha256 digest"}\n', b'']
            with self.assertRaisesRegex(CloudError, "indirilemedi"):
                agent.download_writer(check, stop.is_set)
            with self.assertRaisesRegex(CloudError, "yerel Ollama"):
                agent.download_writer({**check, "endpoint": "https://example.invalid"}, stop.is_set)
            stop.set()
            connector.reset_mock()
            self.assertFalse(agent.download_writer(check, stop.is_set))
            connector.assert_not_called()

    def test_stopping_writer_download_closes_a_stalled_pull_and_allows_retry(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stop = threading.Event()
        pulsing = threading.Event()
        disconnected = Queue()
        requests = []
        agent = JobAgent(LocalPlayback(Client("http://127.0.0.1:8765"), root / "index.json"), threading.Event())

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()
                if len(requests) == 1:
                    self.wfile.write(b'{"status":"pulling layer","total":1000,"completed":620}\n')
                    self.wfile.flush()
                    pulsing.set()
                    self.connection.settimeout(5)
                    try:
                        disconnected.put(self.connection.recv(1))
                    except ConnectionResetError:
                        disconnected.put(b"")
                else:
                    self.wfile.write(b'{"status":"success"}\n')

            def log_message(self, *_):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            check = {"endpoint": f"http://127.0.0.1:{server.server_port}", "model": "qwen3.5:4b"}
            try:
                with ThreadPoolExecutor(max_workers=1) as workers:
                    result = workers.submit(agent.download_writer, check, stop.is_set)
                    self.assertTrue(pulsing.wait(5))
                    stop.set()
                    agent.interrupt_writer_download()
                    self.assertFalse(result.result(timeout=3))
                    self.assertEqual(disconnected.get(timeout=3), b"")
                    self.assertIsNone(agent.writer_download_socket)
                    self.assertIsNone(agent.setup_progress)
                    stop.clear()
                    self.assertTrue(agent.download_writer(check, stop.is_set))
                self.assertEqual(requests, [{"model": check["model"], "stream": True}] * 2)
            finally:
                server.shutdown()
                thread.join(3)

    def test_voice_download_rejects_same_size_content_with_the_wrong_digest(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        model = root / "ema.pt"
        model.write_bytes(b"bad")
        expected = hashlib.sha256(b"ema").hexdigest()
        hub = Mock()
        hub.try_to_load_from_cache.return_value = str(model)
        hub.hf_hub_download.return_value = str(model)
        with patch.dict(sys.modules, {"huggingface_hub": hub}), patch.object(production_runner, "EMA_FILES",
                                                                            {"ema.pt": (3, expected)}):
            self.assertFalse(production_runner.voice_cached())
            with self.assertRaisesRegex(ValueError, "doğrulaması"):
                production_runner.download_voice_files()
            hub.hf_hub_download.assert_called_once_with(production_runner.EMA_REPO, "ema.pt", token=False, force_download=True)
            model.write_bytes(b"ema")
            self.assertTrue(production_runner.voice_cached())
            hub.hf_hub_download.reset_mock()
            production_runner.download_voice_files()
            hub.hf_hub_download.assert_not_called()
