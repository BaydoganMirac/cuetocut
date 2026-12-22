import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cuetocut_client as client
from cuetocut.engine import graphics_check, hyperframes as hf, remotion, spatial, web_scene


class GraphicsSetup(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ))
        for name in (hf.ENV, remotion.ENV, "CUETOCUT_BLENDER"):
            os.environ.pop(name, None)
        self.enterContext(patch.object(client, "protect", side_effect=lambda data, encrypt: data))
        self.local = SimpleNamespace(path=self.temp / "profile" / "index.json")
        self.agent = client.JobAgent(self.local, threading.Event())

    def project(self):
        root = self.temp / "grafik aracı"
        root.mkdir()
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(web_scene.HOST.parent / name, root / name)
        packages = json.loads((root / "package-lock.json").read_bytes())["packages"]
        for name in ("hyperframes", "puppeteer-core", "acorn"):
            folder = root / "node_modules" / name
            folder.mkdir(parents=True)
            (folder / "package.json").write_text(json.dumps(packages["node_modules/" + name]))
        for path in (hf.ENTRY, hf.GSAP):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).touch()
        return root

    def test_restart_verifies_external_project_without_install_or_marker(self):
        root = self.project()
        with patch.object(hf, "install") as npm, patch.object(hf, "install_three") as three:
            self.agent.graphics_switch(True, existing=root)
            npm.assert_not_called()
            three.assert_not_called()
        worker = client.JobAgent(self.local, threading.Event())
        self.assertEqual(worker.production_environment()[hf.ENV], str(root))
        self.assertNotIn(hf.ENV, worker.engine_environment())
        self.assertFalse((root / ".enabled").exists())
        with self.assertRaises(client.CloudError):
            worker.graphics_switch(True, existing=root.parent)
        self.assertEqual(worker.graphics_runtime(), root)
        (root / "node_modules/acorn/package.json").write_text("{}")
        self.assertNotIn(hf.ENV, worker.production_environment())
        (root / ".enabled").touch()
        worker.graphics_switch(False)
        self.assertFalse(worker.graphics_enabled())
        self.assertTrue((root / ".enabled").is_file())

    def test_modified_lock_rejected_and_failed_three_install_keeps_previous_selection(self):
        root = self.project()
        self.agent.graphics_switch(True, existing=root)
        with (patch.object(hf, "install"), patch.object(hf, "install_three", side_effect=ValueError("Three.js")),
              self.assertRaises(client.CloudError)):
            self.agent.graphics_switch(True, three=True)
        self.assertEqual(self.agent.graphics_runtime(), root)
        (root / "package-lock.json").write_text("{}")
        with self.assertRaises(client.CloudError):
            self.agent.graphics_switch(True, existing=root)
        self.assertFalse(self.agent.graphics_enabled())

    def test_blender_version_before_save_and_same_binary_for_probe_and_production(self):
        path = self.temp / "blender.exe"
        path.touch()
        with patch.object(subprocess, "run") as run:
            with self.assertRaises(client.CloudError):
                self.agent.select_blender(self.temp / "other.exe")
            run.assert_not_called()
            run.return_value.stdout = b"Invalid"
            with self.assertRaises(client.CloudError):
                self.agent.select_blender(path)
            self.assertIsNone(self.agent.linked_tool("blender"))
            run.return_value.stdout = b"Blender 4.5.16 LTS"
            self.agent.select_blender(path)
        worker = client.JobAgent(self.local, threading.Event())
        self.assertEqual(worker.engine_environment()["CUETOCUT_BLENDER"], str(path))
        self.assertEqual(worker.production_environment()["CUETOCUT_BLENDER"], str(path))
        worker.select_blender(None)
        self.assertNotIn("CUETOCUT_BLENDER", worker.engine_environment())
        self.assertTrue(path.exists())

    def test_one_failure_does_not_mask_or_substitute_other_renderers(self):
        with (patch.dict(os.environ, {hf.ENV: str(self.temp), remotion.ENV: str(self.temp)}),
              patch.object(shutil, "which", return_value="tool"), patch.object(hf, "browser", return_value="chrome"),
              patch.object(hf, "render") as hf_render, patch.object(hf, "three_ready", return_value=False),
              patch.object(remotion, "render", side_effect=RuntimeError("private path")),
              patch.object(web_scene, "render"), patch.object(web_scene, "capture") as capture,
              patch.object(spatial, "executable", return_value=None)):
            results = graphics_check.check(self.temp)
        hf_render.assert_called_once()
        capture.assert_called_once()
        self.assertIn("Başarısız", results["Remotion"])
        self.assertNotIn("private path", str(results))
        self.assertIn("doğrulandı", results["WebGL 2"])
        self.assertIn("eksik", results["Three.js"])
        self.assertEqual(results["Blender"], "Bulunamadı")

    def test_probe_uses_graphics_environment_and_cleans_up_on_stop(self):
        self.agent.graphics_switch(True, existing=self.project())
        variable = next(iter(client.source_api.KEY_ENV.values()))
        def stop(command, stopped, **options):
            self.assertEqual(options["env"][hf.ENV], str(self.agent.graphics_runtime()))
            self.assertNotIn(variable, options["env"])
            self.assertTrue(Path(command[-1]).is_dir())
            raise client.CloudError("stop")
        with (patch.dict(os.environ, {variable: "not-for-renderer"}),
              patch.object(self.agent, "check_work_resources", return_value=None),
              patch.object(client, "device_slot"), patch.object(client, "run_preparation_process", side_effect=stop) as run,
              self.assertRaisesRegex(client.CloudError, "stop")):
            self.agent.check_graphics(lambda: True)
        self.assertFalse(Path(run.call_args.args[0][-1]).exists())
