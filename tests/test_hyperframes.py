import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cuetocut.engine import hyperframes as hf, measured_diagram, schematic


def example():
    return measured_diagram.design("comparison", [
        dict(value=10, label="10 mm", tag="A"), dict(value=25, label="25 mm", tag="B")], "tr", True)


class HyperFramesTests(unittest.TestCase):
    def test_render_selection_cache_and_still_fallback(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {hf.ENV:temp}):
            folder = Path(temp)
            def create(root, design, palette, target, fps):
                target.write_bytes(b"fixture")
            with patch.object(hf, "render", side_effect=create) as browser, patch.object(schematic, "render") as native:
                first = schematic.measured_take(example(), folder, True)
                self.assertEqual(first, schematic.measured_take(example(), folder, True))
                schematic.measured_take(example(), folder, False)
                self.assertEqual(browser.call_count, 1)
                self.assertEqual(native.call_count, 1)
                os.environ.pop(hf.ENV)
                self.assertNotEqual(schematic.measured_take(example(), folder, True), first)
                self.assertEqual(native.call_count, 2)

    def test_toggling_rendering_keeps_installed_package(self):
        import cuetocut_client as client
        with tempfile.TemporaryDirectory() as temp, patch.object(hf, "installed", return_value=True):
            worker = client.JobAgent.__new__(client.JobAgent)
            worker.root = worker.tools_root = Path(temp)
            worker.local = SimpleNamespace(path=Path(temp) / "settings")
            worker.storage_problem = lambda: None
            worker.graphics_runtime().mkdir()
            worker.graphics_switch(True)
            self.assertTrue(worker.graphics_enabled())
            worker.graphics_switch(False)
            self.assertFalse(worker.graphics_enabled())
            self.assertTrue(worker.graphics_runtime().exists())

    def test_only_data_reaches_the_template(self):
        design = example()
        design["layers"][0]["text"] = "</script><script>steal()</script>"
        page = hf.composition(design, schematic.PALETTE)
        self.assertNotIn("<script>steal", page)
        self.assertNotIn("https://", page)
        with patch.dict(os.environ, {"GITHUB_TOKEN": "hidden", "OPENAI_API_KEY": "hidden", "NODE_OPTIONS": "unsafe"}):
            self.assertNotIn("hidden", hf.environment().values())
            self.assertNotIn("NODE_OPTIONS", hf.environment())

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_HYPERFRAMES"), "Optional graphics runtime")
    def test_actual_render_and_visible_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "result.mp4"
            hf.render(Path(os.environ["CUETOCUT_TEST_HYPERFRAMES"]), example(), schematic.PALETTE, target, 24)
            def frame(t):
                return subprocess.check_output(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(target),
                                                "-frames:v", "1", "-vf", "scale=180:320", "-pix_fmt", "gray",
                                                "-f", "rawvideo", "pipe:1"])
            first, last = frame(.1), frame(3.8)
            self.assertEqual(len(first), 180*320)
            self.assertGreater(sum(abs(x-y) > 20 for x,y in zip(first,last)), 15)
            self.assertGreater(max(first)-min(first),100)
