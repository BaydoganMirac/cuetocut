"""Source geometry only. No image or video encoding."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from production_runner import portable_production_record
from cuetocut.engine import footage, source_detail


def info(width, height, **extra):
    return {"streams": [{"codec_type":"audio"},
                        dict(codec_type="video", width=width, height=height, **extra)],
            "format": {"duration": "18"}}


class DetailTests(unittest.TestCase):
    def test_vertical_crop_reports_effective_pixels_and_keeps_audit_record(self):
        raw = source_detail.measure(info(480,832), dict(video=True), {})
        self.assertEqual(raw["used_pixels"], [468,832])
        self.assertAlmostEqual(raw["peak_scale"], 1280/832, places=4)
        self.assertAlmostEqual(raw["scale_at_1080"], 1920/832, places=4)
        full = source_detail.measure(info(1080,1920), dict(video=True), {}, output_width=1080)
        self.assertEqual(full["peak_scale"], 1)
        self.assertFalse(full["upscaled"])
        mixed = source_detail.measure(info(720,1280), dict(video=True), {}, output_width=1080)
        self.assertEqual(mixed["peak_scale"], 1.5)
        self.assertTrue(mixed["upscaled"])
        manifest = dict(story=dict(shots=[{}]), credits=[], scenes=[dict(number=1,source_detail=raw)])
        self.assertEqual(portable_production_record({}, manifest)["scenes"][0]["source_detail"], raw)
        self.assertEqual(source_detail.report(manifest["scenes"])["1"]["width"],468)

    def test_landscape_and_phone_rotation(self):
        crop = source_detail.measure(info(1920,1080), dict(video=True), {})
        self.assertEqual(crop["used_pixels"], [607,1080])
        self.assertTrue(crop["upscaled"])
        for tag in [dict(side_data_list=[dict(rotation=-90)]), dict(tags=dict(rotate="270"))]:
            rotated = source_detail.measure(info(1920,1080,**tag), dict(video=True), {})
            self.assertEqual(rotated["source_size"], [1080,1920])
            self.assertEqual(rotated["scale_at_1080"], 1)
            self.assertFalse(rotated["upscaled"])

    def test_cached_selections_keep_the_real_original_size(self):
        clip = Path("existing.mp4")
        saved = {"original":"abc", "start":1, "end":8, "center":0.5}
        shot = dict(narration="",visual="",motion="")
        with (patch.object(footage,"probe",return_value=info(1280,720)),
              patch.object(footage,"digest",return_value="abc"),
              patch.object(footage,"timeline_sheet",return_value=(Path("sheet.jpg"),[])),
              patch.object(Path,"is_file",return_value=True),
              patch.object(Path,"read_text",return_value=json.dumps(saved)),
              patch.object(footage,"ff",side_effect=AssertionError("no encoding"))):
            _, excerpt = footage.choose_excerpt("ollama",clip,shot,Path("."),[])
            item = source_detail.measure(info(720,1280),dict(video=True,excerpt=excerpt),shot)
            self.assertEqual(item["used_pixels"],[404,720])
            self.assertTrue(item["upscaled"])

    def test_upload_cache_key_changes_only_when_more_detail_can_be_saved(self):
        def key(w,h):
            with (patch.object(footage,"probe",return_value=info(w,h)), patch.object(Path,"is_file",return_value=True),
                  patch.object(footage,"ff",side_effect=AssertionError("no encoding"))):
                return footage.upload_section(Path("existing.mp4"),"abc",Path("."),1,3,15,4)
        old, _ = key(1280,720)
        self.assertEqual(key(720,1280)[0],old)
        path, meta = key(1920,1080)
        self.assertNotEqual(path,old)
        self.assertEqual(meta["source_size"],[1920,1080])

    def test_unknown_and_nonsquare_inputs_do_not_supply_native_pixel_claims(self):
        for metadata, excerpt in [(info(720,1280), {"start":3}), ({}, None),
                                  (info(720,1280,sample_aspect_ratio="4:3"), None),
                                  (info(720,1280,disposition=dict(attached_pic=1)), None)]:
            row = source_detail.measure(metadata, dict(video=True,excerpt=excerpt), {})
            self.assertEqual(row, {"status":"unknown"})
            self.assertEqual(source_detail.report([dict(number=1,source_detail=row)]), {})

    def test_crop_movement_and_fit_have_different_scaling(self):
        photo = dict(video=False,documentary=True)
        region = dict(detail_crop=True,detail_region=[0.1,0.1,0.6,0.6],caption_position="above_artwork")
        fitted = source_detail.measure(info(800,2000),photo,region)
        self.assertEqual(fitted["placement"],"fit")
        self.assertEqual(fitted["used_pixels"],[400,1000])
        self.assertAlmostEqual(fitted["peak_scale"],0.81*1.09,places=4)
        moved = source_detail.measure(info(720,1280),dict(video=False),{},36,0)
        self.assertAlmostEqual(moved["peak_scale"],1.09*1.1,places=4)
        locked = source_detail.measure(info(720,1280),dict(video=False),dict(kind="diagram",motion_value=0))
        self.assertEqual(locked["peak_scale"],1)
