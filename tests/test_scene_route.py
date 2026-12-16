import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cuetocut.engine import production, scene_route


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
