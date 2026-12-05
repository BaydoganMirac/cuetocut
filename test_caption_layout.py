"""Check caption timing and styles without running production."""

import importlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sahnevi.engine.captions import CaptionTimingError, fast_caption_starts, fit_caption_cues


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
    def test_short_cue_uses_the_gap_and_preserves_the_spoken_text(self):
        cues = [(10, 19, "Yağmur yine başladı."), (30, 59, "Gökyüzü açıldı.")]
        fitted = fit_caption_cues(cues, scene_end=65, scene=1, fps=24)
        self.assertEqual(fitted, [(10, 34, cues[0][2]), (34, 59, cues[1][2])])
        self.assertEqual(fit_caption_cues(fitted, 65, 1, 24), fitted)

    def test_retained_speed_still_has_to_fit_the_scene_and_the_spoken_starts(self):
        with self.assertRaisesRegex(CaptionTimingError, "Sahne 2, 00:05"):
            fit_caption_cues([(120, 125, "Yağmur yine başladı.")], 140, 2, 24)
        with self.assertRaisesRegex(CaptionTimingError, "Sahne 3, 00:05"):
            fit_caption_cues([(120, 124, "Yağmur yine başladı."), (126, 170, "Sonra durdu.")], 180, 3, 24)

    def test_caption_speed_uses_the_written_letters_and_millisecond_duration(self):
        self.assertEqual(fast_caption_starts([
            {"text": "go\u0308l!", "start": 15.25, "end": 15.45},
            {"text": "göl!", "start": 22.125, "end": 22.324},
        ]), [22.125])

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
        tiktok = write_style(work, social="tiktok", band="upper", title="Yağmur")
        self.assertIn("3,4,0,2,64,136,418,1", tiktok)
        self.assertIn(r"\pos(324,333)", tiktok)
        self.assertEqual((work / "masal.srt").read_bytes(), previous_srt)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg with libass is not available")
    def test_caption_pixels_fit_both_guides(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for band, profile, minimum, maximum in (("lower", True, 550, 832), ("upper", True, 180, 365),
                                                 ("lower", "tiktok", 590, 870)):
            with self.subTest(band=band, profile=profile):
                write_style(work, social=profile, band=band)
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
