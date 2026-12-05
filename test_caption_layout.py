"""Check the caption styles sent to libass without running production."""

import importlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


def write_style(work, *, social, band, title="", narration="Yağmur bahçeye ulaştı ve yaprakları ıslattı."):
    project = Path(__file__).resolve().parent
    pilot = project / "yerel-masal-pilot"
    if not pilot.is_dir():
        pilot = project.parent / "yerel-masal-pilot"
    with patch.object(sys, "path", [str(pilot), *sys.path]):
        render = importlib.import_module("render")
        render.write_captions(work, [(0, render.FPS, narration)], title, (720, 1280), columns=24,
                              styles=[(43, band)], margins=(65, 108, 220), social=social)
    return (work / "baslik-ve-altyazi.ass").read_text(encoding="utf-8")


class CaptionLayoutTests(unittest.TestCase):
    def test_social_margins_and_opaque_background_preserve_srt(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        previous = write_style(work, social=False, band="upper", title="Yağmur")
        previous_srt = (work / "masal.srt").read_bytes()
        self.assertIn(r"\pos(338,333)", previous)
        self.assertIn("1,2.5,1,2,65,108,220,1", previous)
        self.assertIn("Başlık,,0,0,0,,", previous)
        updated = write_style(work, social=True, band="upper", title="Yağmur")
        self.assertIn(r"\pos(324,333)", updated)
        self.assertIn("3,4,0,2,64,136,456,1", updated)
        self.assertNotIn("Başlık,,0,0,0,,", updated)
        self.assertEqual((work / "masal.srt").read_bytes(), previous_srt)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg with libass is not available")
    def test_caption_pixels_fit_both_guides(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for band, minimum, maximum in (("lower", 550, 832), ("upper", 180, 365)):
            with self.subTest(band=band):
                write_style(work, social=True, band=band)
                pixels = subprocess.check_output([
                    "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=white:s=720x1280",
                    "-vf", "ass=baslik-ve-altyazi.ass,format=gray", "-frames:v", "1", "-f", "rawvideo", "-",
                ], cwd=work, timeout=25)
                caption = [i for i, shade in enumerate(pixels) if shade < 100]
                self.assertGreater(len(caption), 1_500)
                x = [i % 720 for i in caption]
                self.assertGreaterEqual(min(x), 58)
                self.assertLess(max(x), 590)
                top, bottom = caption[0] // 720, caption[-1] // 720
                self.assertGreaterEqual(top, minimum)
                self.assertLess(bottom, maximum)
