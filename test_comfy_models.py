import hashlib
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import comfy_models as setup
else:
    import comfy_models as setup


class ComfyModelTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.models = self.root / "models"
        (self.models / "vae").mkdir(parents=True)
        self.content = b"weights" * 100
        self.model = setup.Model("vae/fixture.safetensors", "fixture", len(self.content),
                                 hashlib.sha256(self.content).hexdigest())
        self.target, self.part, _ = setup.model_files(self.models, self.model)
        self.ranges = []
        self.progress = []
        self.stopped = threading.Event()

    def serve(self, body, *, interrupt_at=None, range_start=None):
        ranges = self.ranges

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                ranges.append(self.headers.get("Range"))
                payload = body[range_start:] if range_start is not None else body
                self.send_response(200 if range_start is None else 206)
                self.send_header("Content-Length", str(len(payload)))
                if range_start is not None:
                    self.send_header("Content-Range", f"bytes {range_start}-{len(body) - 1}/{len(body)}")
                self.end_headers()
                self.wfile.write(payload[:interrupt_at])

            def log_message(self, *_):
                pass

        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.shutdown)
        return patch.object(setup, "MODEL_ORIGIN", f"http://127.0.0.1:{server.server_port}/")

    def install(self):
        setup.install_models(self.models, [self.model], lambda *values: self.progress.append(values), self.stopped.is_set)

    def test_manifest_matches_engine_and_default_comfy_folder(self):
        from sahnevi.engine.media import REQUIRED_MODELS

        paths = [f"models/{folder}/{name}" for folder, names in REQUIRED_MODELS.items() for name in names]
        self.assertEqual(set(setup.missing_models(paths)), set(setup.MODELS))
        self.assertEqual(setup.models_directory(self.root), self.models)
        with self.assertRaises(setup.ModelSetupError):
            setup.missing_models(["models/../some-other-file"])

    def test_picker_uses_shared_directories_reported_by_the_running_comfyui(self):
        first = self.root / "Ortak modeller"
        second = self.root / "Seçili modeller"
        separate = self.root / "Sadece görsel"
        folders = {}
        for category in setup.FOLDERS:
            for root in (first, second):
                (root / category).mkdir(parents=True)
            folders[category] = [str(root / category) for root in (second, first)]
        (separate / "diffusion_models").mkdir(parents=True)
        folders["diffusion_models"][:0] = [str(separate / "diffusion_models"), "relative/diffusion_models"]
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                self.send_response(self.server.status)
                self.send_header("Location", "/unrelated")
                self.end_headers()
                self.wfile.write(json.dumps(folders).encode())

            def log_message(self, *_):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.status = 200
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}"
                self.assertEqual(setup.configured_model_directories(endpoint), [str(second), str(first)])
                folders["text_encoders"] = [str(second / "text_encoders")]
                self.assertEqual(setup.configured_model_directories(endpoint), [str(second)])
                folders["vae"] = [str(first / "vae")]
                self.assertEqual(setup.configured_model_directories(endpoint), [])
                self.assertEqual(setup.configured_model_directories(endpoint, folders={"diffusion_models"}),
                                 [str(separate), str(second), str(first)])
                self.assertEqual(setup.configured_model_directories(endpoint, folders={"vae"}), [str(first)])
                server.status = 302
                self.assertEqual(setup.configured_model_directories(endpoint), [])
                self.assertEqual(setup.configured_model_directories("http://example.invalid"), [])
                self.assertEqual(requests, ["/internal/folder_paths"] * 6)
            finally:
                server.shutdown()
                worker.join(3)

    def test_interrupted_download_resumes_then_atomically_publishes(self):
        with self.serve(self.content, interrupt_at=125):
            with self.assertRaisesRegex(setup.ModelSetupError, "yeniden dene"):
                self.install()
        self.assertFalse(self.target.exists())
        self.assertEqual(self.part.read_bytes(), self.content[:125])
        self.assertEqual(setup.download_size(self.models, [self.model]), len(self.content) - 125)
        with self.serve(self.content, range_start=125):
            self.install()
        self.assertEqual(self.ranges, [None, "bytes=125-"])
        self.assertEqual(self.progress[-1], (len(self.content), len(self.content), True))
        self.assertEqual(self.target.read_bytes(), self.content)
        self.assertFalse(self.part.exists())

    def test_server_that_ignores_range_restarts_partial(self):
        self.part.write_bytes(self.content[:2])
        with self.serve(self.content):
            self.install()
        self.assertEqual(self.ranges, ["bytes=2-"])
        self.assertEqual(self.target.read_bytes(), self.content)

    def test_bad_range_keeps_partial(self):
        self.part.write_bytes(self.content[:5])
        with self.serve(self.content, range_start=6):
            with self.assertRaisesRegex(setup.ModelSetupError, "beklenmeyen"):
                self.install()
        self.assertEqual(self.part.read_bytes(), self.content[:5])

    def test_same_size_bad_content_is_never_published(self):
        with self.serve(self.content[::-1]):
            with self.assertRaisesRegex(setup.ModelSetupError, "doğrulanamadı"):
                self.install()
        self.assertFalse(self.target.exists())
        self.assertFalse(self.part.exists())

    def test_resuming_a_batch_reuses_verified_files_and_requests_only_missing_bytes(self):
        other = setup.Model("vae/other.safetensors", "other", self.model.size, self.model.sha256)
        other_target, other_part, _ = setup.model_files(self.models, other)
        self.target.write_bytes(self.content)
        other_part.write_bytes(self.content[:125])
        models = [self.model, other]
        needed = len(self.content) - 125
        with patch.object(setup.shutil, "disk_usage", return_value=SimpleNamespace(free=needed)):
            self.assertEqual(setup.download_size(self.models, models), needed)
            with self.assertRaisesRegex(setup.ModelSetupError, "korunmalı"):
                setup.download_size(self.models, models, reserve=1)
            with self.assertRaisesRegex(setup.ModelSetupError, "korunmalı"):
                setup.install_models(self.models, models, self.fail, self.stopped.is_set, reserve=1)
            with self.serve(self.content, range_start=125):
                setup.install_models(self.models, models, lambda *values: self.progress.append(values), self.stopped.is_set)
        self.assertEqual(self.ranges, ["bytes=125-"])
        self.assertEqual(self.progress[0], (len(self.content), len(self.content) * 2, True))
        self.assertEqual(self.target.read_bytes(), self.content)
        self.assertEqual(other_target.read_bytes(), self.content)
        self.assertFalse(other_part.exists())

    def test_existing_file_with_right_size_but_wrong_hash_is_preserved(self):
        self.target.write_bytes(self.content[::-1])
        with patch.object(setup, "urlopen") as network:
            with self.assertRaisesRegex(setup.ModelSetupError, "Mevcut dosyayı kontrol et"):
                self.install()
            network.assert_not_called()
        self.assertEqual(self.target.read_bytes(), self.content[::-1])

    def test_stop_during_verification_keeps_the_completed_partial(self):
        self.part.write_bytes(self.content)
        checks = iter([False, False, True])
        with self.assertRaisesRegex(setup.ModelSetupError, "İndirme durduruldu"):
            setup.install_models(self.models, [self.model], lambda *values: self.progress.append(values), lambda: next(checks))
        self.assertEqual(self.progress, [(len(self.content), len(self.content), True)])
        self.assertEqual(self.part.read_bytes(), self.content)
        self.assertFalse(self.target.exists())
        self.install()
        self.assertEqual(self.target.read_bytes(), self.content)

    def test_low_disk_and_existing_model_never_request_network(self):
        with patch.object(setup, "urlopen") as network:
            with patch.object(setup.shutil, "disk_usage", return_value=SimpleNamespace(free=1)):
                with self.assertRaisesRegex(setup.ModelSetupError, "boş"):
                    self.install()
            self.target.write_bytes(b"preexisting")
            with self.assertRaisesRegex(setup.ModelSetupError, "zaten var"):
                self.install()
            network.assert_not_called()
        self.assertEqual(self.target.read_bytes(), b"preexisting")

    def test_stopping_preserves_partial_and_another_instance_waits(self):
        self.part.write_bytes(self.content[:9])
        with patch.object(setup, "urlopen") as network:
            with (self.models / ".cuetocut-download.lock").open("a+b") as lock:
                lock.seek(0)
                setup.lock_directory(lock)
                with self.assertRaisesRegex(setup.ModelSetupError, "bir model indirmesi sürüyor"):
                    self.install()
            self.stopped.set()
            with self.assertRaisesRegex(setup.ModelSetupError, "İndirme durduruldu"):
                self.install()
            network.assert_not_called()
        self.assertEqual(self.part.read_bytes(), self.content[:9])

    def test_cleanup_removes_only_confirmed_cuetocut_downloads(self):
        self.target.write_bytes(self.content)
        self.part.write_bytes(self.content[:125])
        unrelated = self.part.with_name(self.part.name + ".old")
        unrelated.write_bytes(b"unrelated")
        with patch.object(setup, "MODELS", (self.model,)):
            snapshot = setup.model_partials(self.models)
            self.assertEqual(list(snapshot), [self.part])
            self.assertEqual(snapshot[self.part][0], 125)
            self.assertEqual(setup.clean_model_partials(self.models, snapshot), (125, 0))
            self.assertEqual(setup.model_partials(self.models), {})
        self.assertEqual(self.target.read_bytes(), self.content)
        self.assertEqual(unrelated.read_bytes(), b"unrelated")

    def test_cleanup_waits_for_installer_and_rejects_a_changed_partial(self):
        self.part.write_bytes(self.content[:125])
        with patch.object(setup, "MODELS", (self.model,)):
            snapshot = setup.model_partials(self.models)
            with setup.model_download_lock(self.models):
                with self.assertRaisesRegex(setup.ModelSetupError, "bir model indirmesi sürüyor"):
                    setup.clean_model_partials(self.models, snapshot)
            self.part.write_bytes(self.content[:150])
            with self.assertRaisesRegex(setup.ModelSetupError, "Yarım indirmeler değişti"):
                setup.clean_model_partials(self.models, snapshot)
            self.assertEqual(self.part.read_bytes(), self.content[:150])

    def test_cleanup_ignores_partials_linked_to_other_files(self):
        self.target.write_bytes(self.content)
        self.part.hardlink_to(self.target)
        with patch.object(setup, "MODELS", (self.model,)):
            self.assertEqual(setup.model_partials(self.models), {})
        self.assertEqual(self.part.read_bytes(), self.content)


if __name__ == "__main__":
    unittest.main()
