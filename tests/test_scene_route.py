import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cuetocut.engine import production, scene_route, spatial, blender_scene


class SceneRoutingTests(unittest.TestCase):
    def setUp(self):
        self.project = dict(genre="factual", motion=1, language="tr", brief="Bir ölçüm", sources_only=True)
        self.shot = dict(kind="diagram", visual="Comparison bars", references=["A"], motion="Grow bars",
                         narration="Ölçüm", motion_value=2)
        self.story = dict(style="technical", shots=[self.shot])
        self.job = dict(id="1", kind="produce", provider="ollama")

    def test_protected_and_local_media_win_over_generation(self):
        for fields, route in [
            (dict(kind="documentary"), "catalog"), (dict(required_media="video"), "catalog"),
            (dict(asset_number=1), "upload"), (dict(piston_view="v_model"), "mechanism"),
            (dict(kind="illustration"), "measured"), (dict(visual="details"), "schematic"),
            (dict(kind="illustration", visual="car"), "catalog")
        ]:
            with self.subTest(fields=fields):
                self.assertEqual(scene_route.choose(self.project, self.story, {**self.shot, **fields}), route)

    def test_native_motion_and_footage_do_not_consume_the_paid_in_time_slot(self):
        routes = ["catalog", "upload", "measured", "illustration", "illustration", "mechanism"]
        story = {"shots": [dict(motion_value=n, asset_number=1) for n in (3, 3, 2, 1, 2, 0)]}
        self.assertEqual(scene_route.moving(story, routes, 1, [{"kind":"video"}]), {2, 4})
        self.assertEqual(scene_route.moving(story, routes, 0, []), set())

    def test_rejected_generated_drawing_gets_one_local_retake_before_replanning(self):
        gfx = Mock(project=dict(genre="fiction", device_draft=True), cache=Path("."), story=dict(style="ink"))
        job = dict(kind="produce", id="job", provider="ollama")
        with (patch.object(production.action, "inspect_starting_frame",
                           return_value=dict(state="contradicted", detail="Wrong material")),
              patch.object(production, "remove_printed_border", return_value=None),
              patch.object(production.action, "drawing_edit", return_value=None),
              patch.object(production, "extract_frame"), patch.object(production, "keep_review_frame")):
            with self.assertRaises(production.DrawingRetake) as retake:
                production.checked_drawing(job, gfx, 2, {}, Path("image.png"))
            self.assertEqual(retake.exception.scene, 2)
            for shot in (dict(drawing_take=1), dict(asset_number=1), dict(cutout={"plate":"Wall"})):
                with self.assertRaises(production.QualityFailure) as error:
                    production.checked_drawing(job, gfx, 2, shot, Path("image.png"))
                self.assertNotIsInstance(error.exception, production.DrawingRetake)

    def test_measured_scene_reaches_local_renderer_without_comfy(self):
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(production, "Graphics") as graphics,
              patch.object(production.measured_diagram, "plan", return_value=("comparison", {})),
              patch.object(production.schematic, "measured_take", return_value=Path("chart.mp4")) as render,
              patch.object(production, "reference_frame"), patch.object(production, "checked_drawing"),
              patch.object(production.action, "inspect_action", return_value={"state":"visible"})):
            root = Path(folder)
            media, _ = production.make_media(self.job, self.project, self.story, root, root, [], None, notify=Mock())
            render.assert_called_once_with({}, root, True)
            self.assertEqual(media[0]["source_method"], "schematic")
            graphics.return_value.animate.assert_not_called()
            graphics.return_value.draw.assert_not_called()

    @patch.object(spatial, "executable", return_value="blender")
    def test_spatial_direction_uses_verified_action_not_topic(self, _binary):
        self.project["brief"] = "An unrelated title"
        for view in (*spatial.ACTIONS, *spatial.STROKES):
            key = "spatial_view" if view in spatial.ACTIONS else "piston_view"
            shot = dict(self.shot, **{key: view}, motion="contact between moving parts")
            story = dict(self.story, shots=[shot, shot])
            with (self.subTest(view=view), tempfile.TemporaryDirectory() as folder,
                  patch.object(production, "Graphics") as graphics,
                  patch.object(spatial, "render", return_value=Path("model.mp4")) as render,
                  patch.object(production.action, "inspect_action", return_value={"state":"visible"}) as inspect):
                root = Path(folder)
                media, _ = production.make_media(self.job, self.project, story, root, root, [], None, notify=Mock())
                plan = dict(action=view, focus="contact", side=1)
                blender_scene.validate(plan)
                self.assertEqual(render.call_args_list[0].args, (root, plan))
                self.assertEqual(render.call_args_list[1].args, (root, dict(plan, side=-1)))
                self.assertEqual(media[0]["camera"], plan)
                self.assertEqual(media[0]["source_method"], "blender")
                self.assertFalse(inspect.call_args.kwargs["cylinder"])
                self.assertFalse(inspect.call_args_list[0].kwargs["follow_up"])
                graphics.return_value.animate.assert_not_called()

    def test_spatial_never_overrides_evidence_or_executes_generated_code(self):
        shot = dict(self.shot, spatial_view="pendulum")
        with patch.object(spatial, "executable", return_value=None):
            self.assertIsNone(spatial.direct(self.project, self.story, shot, 0))
        with patch.object(spatial, "executable", return_value="blender"):
            for change in (dict(required_media="video"), dict(asset_number=1), dict(motion_value=0),
                           dict(original_constraints={"model":"Exact"}), dict(references=[]),
                           dict(kind="documentary"), dict(spatial_view="../script.py")):
                self.assertIsNone(spatial.direct(self.project, self.story, {**shot, **change}, 0))
            plan = spatial.direct(self.project, self.story, shot, 0)
            retry = spatial.direct(self.project, self.story, dict(shot, motion_take=1), 0)
            self.assertEqual(plan["action"], retry["action"])
            self.assertNotEqual(plan["focus"], retry["focus"])
            self.assertNotEqual(plan["side"], retry["side"])
            with self.assertRaises(ValueError):
                spatial.render(Path("."), dict(plan, python="untrusted"))

    def test_crank_and_rod_stay_connected_over_two_revolutions(self):
        import math
        for degree in range(721):
            x, z, top = blender_scene.linkage(math.radians(degree))
            self.assertAlmostEqual(math.hypot(x,z), .85)
            self.assertAlmostEqual(math.hypot(x,top-z), 2.75)
            self.assertLess(top+.544, 4.3)

    def test_only_matching_forward_motion_can_support_the_cut(self):
        frames = [bytes([(i*21)%255])*576 for i in range(11)]
        self.assertEqual(len(spatial.compare_order(frames, frames)), 8)
        self.assertFalse(spatial.compare_order(frames, frames[::-1]))
        self.assertFalse(spatial.compare_order(frames, [frames[3]]*11))
        self.assertFalse(spatial.compare_order([frames[0]]*11, frames))

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_BLENDER") == "1", "Local Blender integration")
    def test_real_blender_draws_other_mechanisms_in_motion(self):
        binary = spatial.executable()
        self.assertTrue(binary)
        for view in spatial.ACTIONS:
            with self.subTest(view=view), tempfile.TemporaryDirectory() as work:
                plan = spatial.direct(self.project, self.story, dict(self.shot, spatial_view=view), 0)
                subprocess.run([binary, "--background", "--factory-startup", "--disable-autoexec",
                                "--python-exit-code", "1", "--python", str(spatial.SCRIPT.resolve()),
                                "--", json.dumps([plan, 3])], cwd=work, check=True, timeout=120,
                               stdout=subprocess.DEVNULL)
                frames = sorted(Path(work).glob("*.jpg"))
                self.assertEqual(len(frames), 3)
                self.assertNotEqual(frames[0].read_bytes(), frames[1].read_bytes())
                stream = spatial.probe(frames[1])["streams"][0]
                self.assertEqual((stream["width"], stream["height"]), (720,1280))

    def test_unavailable_technical_drawing_cannot_be_invented(self):
        self.shot.update(visual="cross section")
        with (patch.object(production, "Graphics") as graphics,
              patch.object(production.schematic, "take", return_value=None),
              self.assertRaises(production.QualityFailure)):
            production.make_media(self.job, self.project, self.story, Path("."), Path("."), [], None, notify=Mock())
        graphics.return_value.draw.assert_not_called()

    def test_sources_only_is_limited_to_supported_projects(self):
        for genre, style, ok in (("fiction","auto",False), ("factual","technical",True),
                                 ("factual","documentary",True), ("factual","clay",False)):
            job = dict(kind="produce",options=dict(genre=genre,style=style))
            self.assertEqual(scene_route.supports_sources(job),ok)
            self.assertFalse(scene_route.supports_sources(dict(job,kind="revise")))
