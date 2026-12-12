import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine.quality import package, platform_exports


class PlatformQualityTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.work = self.folder / "platform-render"
        self.work.mkdir()
        for name in ("picture.mp4", "tiktok.ass"):
            (self.work / name).write_text("fixture", encoding="utf-8")
        self.assets = ("tiktok-video.mp4", "tiktok-cover.jpg", "reels-cover.jpg")

    def probe(self, path):
        if path.name.endswith(".jpg"):
            return {"streams": [{"codec_name": "mjpeg", "width": 720,
                                 "height": 960 if path.name == "reels-cover.jpg" else 1280}]}
        return {"format": {"duration": "15"}, "streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 720, "height": 1280},
            {"codec_type": "audio", "codec_name": "aac"},
        ]}

    def test_metadata_alone_does_not_admit_a_video_that_fails_to_decode(self):
        with (patch("cuetocut.engine.quality.probe", side_effect=self.probe),
              patch("cuetocut.engine.quality.ff", side_effect=[None, RuntimeError("bad packet")]) as ff,
              patch("cuetocut.engine.quality.extract_frame") as cover,
              self.assertLogs("cuetocut.engine.quality", level="WARNING")):
            self.assertEqual(platform_exports(self.folder), "media")
        ff.assert_called_with("-xerror", "-abort_on", "empty_output_stream", "-i", self.work / self.assets[0],
                              "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")
        cover.assert_not_called()
        self.assertFalse(any((self.folder / name).exists() for name in self.assets))
        self.assertFalse(self.work.exists())

    def test_wrong_cover_shape_rejects_the_variant_after_the_video_passes(self):
        probe = self.probe

        def bad_cover(path):
            result = probe(path)
            if path.name == "reels-cover.jpg":
                result["streams"][0]["height"] = 720
            return result

        with (patch("cuetocut.engine.quality.probe", side_effect=bad_cover),
              patch("cuetocut.engine.quality.ff"),
              patch("cuetocut.engine.quality.extract_frame"),
              self.assertLogs("cuetocut.engine.quality", level="WARNING")):
            self.assertEqual(platform_exports(self.folder), "covers")
        self.assertFalse(any((self.folder / name).exists() for name in self.assets))

    def test_failed_preparation_keeps_the_main_package_and_records_the_reason(self):
        for item in self.work.iterdir():
            item.unlink()
        self.work.rmdir()
        for name in ("video.mp4", "cover.jpg", "captions.srt"):
            (self.folder / name).write_text("fixture", encoding="utf-8")
        self.assertEqual(package(self.folder, {"instagram": "Metin", "tiktok": "Metin"}, [], expect_platforms=True),
                         "preparation")
        self.assertTrue((self.folder / "publish.zip").is_file())

    def test_tiktok_caption_outside_safe_area_keeps_the_main_package(self):
        (self.folder / "captions.srt").write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nBir altyazı.\n", encoding="utf-8",
        )
        for name in ("video.mp4", "cover.jpg"):
            (self.folder / name).write_text("fixture", encoding="utf-8")
        checks = []
        report = {"instagram": {"at_ms": 800, "ratio": 7.3}}
        with (patch("cuetocut.engine.quality.probe", side_effect=self.probe),
              patch("cuetocut.engine.quality.ff"),
              patch("cuetocut.engine.quality.caption_contrast",
                    return_value={"passed": False, "detail": "Altyazı güvenli alanın dışına taşıyor.",
                                  "measurement": {"at_ms": 500, "ratio": None, "outside_safe_area": True}}) as contrast,
              patch("cuetocut.engine.quality.extract_frame") as cover,
              self.assertLogs("cuetocut.engine.quality", level="WARNING")):
            result = package(self.folder, {"instagram": "Metin", "tiktok": "Metin"}, [],
                             expect_platforms=True, caption_checks=checks, caption_report=report)
        self.assertEqual(result, "media")
        contrast.assert_called_once_with(self.work / self.assets[0], self.work / "tiktok.ass", [(0, 24)],
                                         name="TikTok altyazı kontrastı", platform="tiktok")
        cover.assert_not_called()
        self.assertEqual(checks, [])
        self.assertEqual(report["tiktok"], {"at_ms": 500, "ratio": None, "outside_safe_area": True})
        self.assertTrue((self.folder / "publish.zip").is_file())
        self.assertFalse(any((self.folder / name).exists() for name in self.assets))
        self.assertFalse(self.work.exists())
