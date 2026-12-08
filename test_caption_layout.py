"""Check caption timing and styles without running production."""

import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sahnevi.engine.captions import CaptionTimingError, caption_contrast, fast_caption_starts, fit_caption_cues
from sahnevi.engine.action import spoken_time
from sahnevi.engine.cut import readable_cues, spoken_audio
from sahnevi.engine.voice import Pronunciations, Voice, caption_starts, spoken_measurements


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
    def test_spoken_measurements_set_language_and_preserve_unrelated_text(self):
        self.assertEqual(
            spoken_measurements("Ducati V2 S, 200 N · m, 7000RPM, 115 hp; 25 °C, 5 kW · h ve 45 km/h.", "tr"),
            "Ducati V2 S, 200 newton metre, dakikada 7000 devir, 115 beygir gücü; 25 santigrat derece, "
            "5 kilovat saat ve saatte 45 kilometre.",
        )
        self.assertEqual(
            spoken_measurements("Torque is −1.0 N m; 2 kWh at 60 km/h. A 5 nm particle and 2 N/m are separate.", "en"),
            "Torque is −1.0 newton meter; 2 kilowatt hours at 60 kilometers per hour. "
            "A 5 nm particle and 2 N/m are separate.",
        )
        self.assertEqual(spoken_measurements("1,6 Multijet ve 2024 HP Workstation", "tr"),
                         "1,6 Multijet ve 2024 HP Workstation")

    def test_local_voice_caches_the_text_it_actually_reads(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))

        def synthesize(text, pace, staging, output):
            output.write_bytes(b"voice fixture")

        for language, written, spoken in (("tr", "200 N·m", "200 newton metre"), ("en", "2 kW", "2 kilowatts")):
            with self.subTest(language=language):
                voice = Voice(language, work, "ema")
                with patch("sahnevi.engine.voice.windows_english_voice", return_value="Test voice"), \
                        patch.object(voice, "_synthesize", side_effect=synthesize) as backend:
                    self.assertEqual(voice.speak(written), voice.speak(spoken))
                self.assertEqual(backend.call_count, 1)
                self.assertEqual(backend.call_args.args[:2], (spoken, 1.0))

    def test_subtitle_cards_keep_the_written_value_and_unit_together(self):
        narration = "Bu değer, motorun düşük devirde üretebildiği 200 N·m torku gösterir."
        for phrases in ((), (narration.split(" N·m")[0], "N·m torku gösterir.")):
            with self.subTest(phrases=phrases):
                cues = readable_cues([(0, 120, narration)], phrases)
                self.assertEqual(" ".join(text for _, _, text in cues), narration)
                self.assertTrue(any("200 N·m" in text for _, _, text in cues))

    def test_written_turkish_units_align_with_the_expanded_ema_words(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        wav = work / "speech.wav"
        marks = [("Motor", 0.0), ("iki", .25), ("yüz", .35), ("newton", .55), ("metre", .75),
                 ("tork", 1.0), ("üretir", 1.2), ("Ardından", 1.7), ("durur", 2.1)]
        wav.with_suffix(".words.json").write_text(json.dumps(marks), encoding="utf-8")
        normalizer = SimpleNamespace(normalize=lambda text, **_: SimpleNamespace(normalized_text=text.replace("200", "iki yüz")))
        module = SimpleNamespace(Normalizer=lambda: normalizer, NormalizationError=ValueError)
        with patch.dict(sys.modules, {"normalizer_tr": module}):
            self.assertEqual(caption_starts(wav, ["Motor 200 N · m tork üretir.", "Ardından durur."]), [0.0, 1.7])

    def test_channel_pronunciations_apply_to_complete_terms_in_the_selected_language(self):
        entries = [
            {"language": "tr", "written": "V2", "spoken": "ve iki"},
            {"language": "tr", "written": "V2 S", "spoken": "vi iki es"},
            {"language": "en", "written": "V2 S", "spoken": "vee two ess"},
            {"language": "tr", "written": "Dr. Ada", "spoken": "Doktor Ada"},
        ]
        self.assertEqual(Pronunciations(entries, "en").reading("V2 S and 2 kW."), "vee two ess and 2 kilowatts.")
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        voice = Voice("tr", work, "ema", entries)
        with patch.object(voice, "_synthesize") as backend:
            lines = [line for line, _ in spoken_audio(voice, {"narration": "Dr. Ada v2 S dedi. XV2 farklı."})]
            self.assertEqual(lines, ["Dr. Ada v2 S dedi.", "XV2 farklı."])
            self.assertEqual([call.args[0] for call in backend.call_args_list], ["Doktor Ada vi iki es dedi.", "XV2 farklı."])

    def test_channel_pronunciations_keep_the_written_term_and_cue_timing(self):
        pronunciation = Pronunciations([{"language": "tr", "written": "V2 S", "spoken": "vi iki es"}], "tr")
        written = "Yeni model V2 S. Hızlanıyor."
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        wav = work / "speech.wav"
        marks = [("Yeni", 0.0), ("model", .25), ("vi", .55), ("iki", .65), ("es", .75), ("Hızlanıyor", 1.2)]
        wav.with_suffix(".words.json").write_text(json.dumps(marks), encoding="utf-8")
        normalizer = SimpleNamespace(normalize=lambda text, **_: SimpleNamespace(normalized_text=text))
        module = SimpleNamespace(Normalizer=lambda: normalizer, NormalizationError=ValueError)
        speech = [(0, 60, written)]
        with patch.dict(sys.modules, {"normalizer_tr": module}):
            cards = readable_cues(speech, ["Yeni model V2", "S.", "Hızlanıyor."], {0: wav}, pronunciation)
            self.assertEqual(cards, [(0, 29, "Yeni model V2 S."), (29, 60, "Hızlanıyor.")])
            self.assertAlmostEqual(spoken_time("Hızlanıyor", speech, 0, {0: wav}, pronunciation), 1.2)
            self.assertIsNone(spoken_time("S", speech, 0, {0: wav}, pronunciation))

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
    def test_rendered_caption_contrast_checks_expected_letters_and_background(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        script = work / "baslik-ve-altyazi.ass"

        def frame(name, filter_name=None):
            destination = work / f"{name}.png"
            filters = ["-vf", f"ass={filter_name}"] if filter_name else []
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=white:s=720x1280",
                *filters, "-frames:v", "1", "-threads", "1", destination.name,
            ], cwd=work, timeout=20, check=True)
            return destination

        blank = frame("blank")
        for profile in (True, "tiktok"):
            with self.subTest(profile=profile):
                write_style(work, social=profile, band="lower", title="Atölye")
                readable = frame(f"caption-{profile}", script.name)
                platform = "tiktok" if profile == "tiktok" else "instagram"
                passed = caption_contrast(readable, script, [(0, 1)], platform=platform)
                self.assertTrue(passed["passed"], passed)
                self.assertEqual(passed["measurement"]["at_ms"], 0)
                self.assertGreaterEqual(passed["measurement"]["ratio"], 4.5)
                self.assertFalse(caption_contrast(blank, script, [(0, 1)], platform=platform)["passed"])
        css = script.read_text(encoding="utf-8")
        dim = work / "dim.ass"
        dim.write_text(css.replace("&H00F7FCFF", "&H00909090").replace("&H00251D19", "&H006A6A6A"), encoding="utf-8")
        darkened = frame("dim-caption", dim.name)
        failed = caption_contrast(darkened, dim, [(0, 1)], platform="tiktok")
        self.assertFalse(failed["passed"])
        self.assertLess(failed["measurement"]["ratio"], 4.5)
        self.assertRegex(failed["detail"], r"En düşük kontrast .* [12]\.\d{2}:1")

        for platform in ("instagram", "tiktok"):
            with self.subTest(platform=platform):
                css = write_style(work, social=True if platform == "instagram" else "tiktok", band="lower")
                shifted = work / f"shifted-{platform}.ass"
                shifted.write_text(css.replace(r"{\fs43}", r"{\fs43\pos(324,1040)}"), encoding="utf-8")
                outside = frame(f"outside-{platform}", shifted.name)
                rejected = caption_contrast(outside, shifted, [(0, 1)], platform=platform)
                self.assertFalse(rejected["passed"], rejected)
                self.assertEqual(rejected["measurement"], {"at_ms": 0, "ratio": None, "outside_safe_area": True})
                self.assertIn("güvenli alanın dışına", rejected["detail"])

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
