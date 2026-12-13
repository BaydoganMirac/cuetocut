import unittest

import comfy_models as models
from cuetocut_client import setup_route


class PackageTests(unittest.TestCase):
    def test_hardware_is_a_recommendation_not_readiness(self):
        for kind, gb, ram, expected in (
            ("cpu", 0, 16, "edit"), ("mps", 32, 32, "edit"), ("hip", 12, 32, "edit"),
            ("cuda", 0, 16, "edit"), ("cuda", 6, 32, "edit"), ("cuda", 8, 16, "image"),
            ("cuda", 16, 8, "edit"), ("cuda", 12, 32, "full"), ("cuda", 24, 32, "full"),
        ):
            with self.subTest(kind=kind, gb=gb, ram=ram):
                device = {"type": kind, "vram_total": gb << 30}
                self.assertEqual(models.device_plan(device, (ram << 30, 1 << 30))[0], expected)

    def route(self, missing, choice="auto", recommended="image"):
        graphics = dict(ready=False, missing=["models/"+m.path for m in missing],
                        action="comfy-models", recommended=recommended, recommendation="Test", detail="GPU")
        report = dict(checks=dict(graphics=graphics, writer=dict(ready=True), voice=dict(ready=True)),
                      edit_languages=["tr"], production_languages=[])
        profile = setup_route(report, False, choice)
        self.assertFalse(profile["ready"])
        self.assertIs(graphics, report["checks"]["graphics"])
        self.assertTrue(setup_route(report, True)["ready"])
        return profile["checks"]["graphics"], profile["size"]

    def test_auto_stages_images_then_motion_and_deduplicates(self):
        for missing, package, amount in [
            (models.MODELS*2, "image", "12.45"), (models.PACKAGES["motion"], "motion", "18.14")
        ]:
            selected, size = self.route(missing)
            self.assertEqual(models.missing_models(selected["missing"]), models.PACKAGES[package])
            self.assertIn(amount, size)
        selected, size = self.route(models.MODELS, recommended="full")
        self.assertIn("30.60", size)
        self.assertEqual(len(selected["missing"]), 6)

    def test_explicit_selection_excludes_other_group(self):
        selected, _ = self.route(models.PACKAGES["motion"], "image")
        self.assertTrue(selected["ready"])
        self.assertIsNone(selected["action"])
        selected, _ = self.route(models.MODELS, "motion")
        self.assertEqual(models.missing_models(selected["missing"]), models.PACKAGES["motion"])
        selected, _ = self.route(models.MODELS, recommended="edit")
        self.assertFalse(selected["missing"])
        self.assertIsNone(selected["action"])
