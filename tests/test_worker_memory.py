import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import production_runner as runner
from cuetocut.engine import voice


class MemoryTests(unittest.TestCase):
    def test_isolated_codex_speech_requires_available_ram_and_commit(self):
        small = Mock(available=2500<<20, commit_free=4<<30)
        low = Mock(available=1536<<20, commit_free=7<<30)
        room = Mock(available=2500<<20, commit_free=7<<30)
        with (patch.dict(os.environ,CUETOCUT_EXTERNAL_EDITOR="codex"),
              patch.object(runner, "memory_status", side_effect=[small,low,room]),
              patch.object(runner.time,"sleep") as wait):
            runner.check_writer_memory(speech=True)
            self.assertEqual(wait.call_count,2)

    def test_speech_waits_for_writer_allocation_to_be_returned(self):
        small = Mock(available=5<<30, commit_free=3<<30)
        room = Mock(available=5<<30, commit_free=8<<30)
        with (patch.object(runner,"memory_status",side_effect=[small,room]),
              patch("cuetocut.readiness.read_json") as fetch, patch.object(runner.time,"sleep") as wait):
            runner.check_writer_memory(speech=True)
            fetch.assert_not_called()
            wait.assert_called_once_with(2)

    def test_recovered_commit_and_resident_model(self):
        small = Mock(available=5<<30, commit_free=3<<30)
        room = Mock(available=5<<30, commit_free=8<<30)
        with (patch.object(runner, "memory_status", side_effect=[small, room, small]),
              patch("cuetocut.readiness.read_json", side_effect=[{"models":[]}, {"models":[{"name":"model"}]}]),
              patch.dict(os.environ, STUDIO_OLLAMA_MODEL="model"), patch.object(runner.time, "sleep") as wait):
            runner.check_writer_memory()
            runner.check_writer_memory()
            wait.assert_called_once_with(2)

    def test_pressure_returns_to_the_queue_without_loading_a_model(self):
        with (patch.object(runner, "memory_status", return_value=Mock(available=1<<30, commit_free=9<<30)),
              patch.object(runner.time, "sleep") as wait, self.assertRaises(runner.DeviceBusy)):
            runner.check_writer_memory()
        self.assertEqual(wait.call_count, 10)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_only_compute_competes_across_libraries(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCALAPPDATA=temp):
            root = Path(temp)
            for name in ("library1", "library2"):
                (root / name).mkdir()
            with runner.device_slot(root), runner.device_slot(root / "library1", compute=True):
                with self.assertRaises(runner.DeviceBusy), runner.device_slot(root / "library2", compute=True):
                    self.fail()
            with runner.device_slot(root / "library2", compute=True):
                pass

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_narration_worker_exits_before_inspection_and_after_failure(self):
        with patch.dict(os.environ, CUETOCUT_DEVICE_RUNTIME="1"):
            with voice.speech_batch():
                worker = voice._speech_worker.get()
                self.assertNotEqual(worker.submit(os.getpid).result(timeout=25), os.getpid())
                voice.finish_speech()
                self.assertIsNone(voice._speech_worker.get())
                with self.assertRaises(RuntimeError):
                    worker.submit(os.getpid)
            with self.assertRaises(ValueError), voice.speech_batch():
                raise ValueError("failed")
            self.assertIsNone(voice._speech_worker.get())
