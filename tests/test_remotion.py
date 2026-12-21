import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cuetocut.engine import hyperframes, measured_diagram, remotion, schematic


def example():
    return measured_diagram.design("comparison", [
        dict(value=10, label="10 mm", tag="A"), dict(value=25, label="25 mm", tag="B")], "tr", True)


class RemotionTests(unittest.TestCase):
    def test_selection_cache_and_disabled_paths(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {remotion.ENV:tmp, hyperframes.ENV:tmp}):
            folder = Path(tmp)
            def create(root, design, palette, output, fps):
                output.write_bytes(b"fixture")
            with (patch.object(remotion, "render", side_effect=create) as render,
                  patch.object(hyperframes, "render", side_effect=create) as other,
                  patch.object(schematic, "render") as native):
                path = schematic.measured_take(example(), folder, True)
                self.assertIn(remotion.CACHE_TAG, path.name)
                self.assertEqual(path, schematic.measured_take(example(), folder, True))
                self.assertEqual(schematic.measured_take(example(), folder, False).suffix, ".png")
                render.assert_called_once()
                native.assert_called_once()
                other.assert_not_called()
                os.environ.pop(remotion.ENV)
                self.assertNotEqual(path, schematic.measured_take(example(), folder, True))
                other.assert_called_once()

    def test_failed_render_falls_back_without_polluting_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {remotion.ENV:tmp}):
            os.environ.pop(hyperframes.ENV, None)
            with (patch.object(remotion, "render", side_effect=RuntimeError("failed")),
                  patch.object(schematic, "render") as native, self.assertLogs(schematic.__name__)):
                result = schematic.measured_take(example(), Path(tmp), True)
            native.assert_called_once()
            self.assertNotIn("remotion", result.name)
            self.assertFalse(list(result.parent.glob("*remotion*")))

    def test_props_carry_only_graphics_data(self):
        scene = example()
        scene["jsx"] = "not allowed"
        scene["layers"][0].update(onLoad="not allowed", text="<script>literal</script>")
        props = remotion.props(scene, schematic.PALETTE, 24)
        self.assertNotIn("not allowed", json.dumps(props))
        self.assertEqual(props["design"]["layers"][0]["text"], "<script>literal</script>")
        self.assertEqual(props["frames"], 96)
        with self.assertRaises(ValueError):
            remotion.props(scene, dict(schematic.PALETTE, ink="url(https://example.org)"), 24)
        with patch.dict(os.environ, {"NODE_OPTIONS":"secret", "OPENAI_API_KEY":"secret"}):
            self.assertNotIn("secret", remotion.environment().values())

    def test_desktop_verifies_local_project_and_disable_keeps_it(self):
        import cuetocut_client as client
        with tempfile.TemporaryDirectory() as tmp, patch.object(client, "protect", side_effect=lambda b, _: b):
            agent = client.JobAgent.__new__(client.JobAgent)
            agent.root = remotion.BUNDLED.parents[3]
            agent.local = SimpleNamespace(path=Path(tmp) / "settings")
            root = Path(tmp) / "project"
            shutil.copytree(remotion.BUNDLED, root, ignore=shutil.ignore_patterns("node_modules"))
            for package, version in json.loads((root / "package.json").read_bytes())["dependencies"].items():
                module = root / "node_modules" / package
                module.mkdir(parents=True)
                (module / "package.json").write_text(json.dumps(dict(version=version)))
            self.assertFalse(agent.remotion_runtime())
            agent.remotion_switch(True, root)
            self.assertEqual(agent.remotion_runtime(), root.resolve())
            with (patch.object(agent, "engine_environment", return_value={}),
                  patch.object(agent, "graphics_enabled", return_value=False),
                  patch.object(agent, "source_key", return_value="")):
                self.assertEqual(agent.production_environment()[remotion.ENV], str(root.resolve()))
            agent.remotion_switch(False)
            self.assertFalse(agent.remotion_runtime())
            self.assertTrue((root / "run.cjs").exists())
            (root / "run.cjs").write_text("untrusted")
            with self.assertRaises(client.CloudError):
                agent.remotion_switch(True, root)

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_REMOTION"), "Optional React renderer")
    def test_actual_moving_diagram(self):
        root = os.environ["CUETOCUT_TEST_REMOTION"]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {remotion.ENV: root}):
            path = schematic.measured_take(example(), Path(tmp), True)
            self.assertTrue(path.stem.endswith(remotion.CACHE_TAG))
            self.assertGreater(path.stat().st_size, 1000)
