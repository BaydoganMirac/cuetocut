import hashlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from cuetocut.engine import bench_spec, branding, channel_studio, cut, editorial, mechanical_audio, render
from cuetocut.engine.quality import QualityFailure


class MechanicalFinish(TestCase):
    def test_extended_windows_runtime_uses_only_identical_package_directory(self):
        plain = r"C:\engine\Lib\site-packages"
        long_path = "\\\\?\\" + plain
        with patch("os.path.basename", return_value="site-packages"), patch("os.path.samefile") as same:
            same.return_value = True
            self.assertEqual(channel_studio.runtime_import_path(long_path), plain)
            same.assert_called_once_with(plain, long_path)
            same.return_value = False
            self.assertEqual(channel_studio.runtime_import_path(long_path), long_path)
            self.assertEqual(channel_studio.runtime_import_path(r"\\?\UNC\share\site-packages"),
                             r"\\?\UNC\share\site-packages")
            self.assertEqual(channel_studio.runtime_import_path(plain), plain)

    def test_timing_keeps_voice_and_hits_exact_duration(self):
        self.assertEqual(cut.time_assembly([240, 218], 20), [240, 240])
        self.assertEqual(sum(cut.time_assembly([87, 149, 92, 100, 81, 107, 170, 92], 45)), 1080)
        for seconds in (45, 60):
            durations = [seconds * 3 - 10] * 8
            fitted = cut.time_assembly(durations, seconds)
            self.assertEqual(sum(fitted), seconds * 24)
            self.assertTrue(all(a <= b <= 240 for a, b in zip(durations, fitted)))
        for bad in ([135] * 7 + [136], [50] * 8, [250] * 4):
            with self.assertRaises(QualityFailure):
                cut.time_assembly(bad, 45)

    def test_wheel_closeup_only_for_turbo_bike(self):
        take = dict(scene=1, view="wheel_reveal", yaw=0, pitch=0, scale=100, frames=150)
        plan = dict(paint="red", turbo=True, takes=[take])
        self.assertEqual(bench_spec.validate(plan, 1), plan)
        with self.assertRaises(ValueError):
            bench_spec.validate(dict(plan, turbo=False), 1)
        self.assertEqual(bench_spec.TIMES[5:8], (.47, .5, .53))

    @skipUnless(importlib.util.find_spec("numpy"), "audio runtime")
    def test_spark_matches_piston_and_silence_is_respected(self):
        self.assertIsNone(mechanical_audio.effect("shaft", "none", 4, 12000))
        self.assertIsNone(mechanical_audio.effect("other", "wind", 4, 12000))
        sound = mechanical_audio.effect("combustion", "impact", 4, 12000)
        self.assertEqual(len(sound), 48000)
        # The first sample past 49.4% of frames 0..95 is frame 47.
        self.assertFalse(any(sound[:23500]))
        self.assertTrue(any(sound[23500:24000]))
        self.assertEqual(len(mechanical_audio.groove(46801, 12000)), 46801)

    def test_labels_are_bounded_and_not_in_srt(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            for platform in (True, "tiktok"):
                for band in ("upper", "lower"):
                    render.write_captions(work, [(0, 72, "Fresh air")], "", (720, 1280),
                                          columns=24, styles=[(39, band)], social=platform,
                                          diagrams=[dict(start=0, end=3, assembly="compressor")])
                    ass = (work / "baslik-ve-altyazi.ass").read_text(encoding="utf8")
                    srt = (work / "captions.srt").read_text(encoding="utf8")
                    self.assertIn("Fresh air", srt)
                    self.assertNotIn("COMPRESSOR", srt)
                    self.assertIn("FFE382", ass)
                    self.assertEqual("COMPRESSOR" in ass, band == "lower")


@skipUnless(importlib.util.find_spec("cv2"), "visual review runtime")
class ArtworkBoundary(TestCase):
    def setUp(self):
        import cv2
        import numpy as np
        self.mark = dict(note="Use the original artwork.", is_boundary=True)
        self.other = dict(note="No text advertising.", is_boundary=True)
        self.story = dict(title="Example", shots=[dict(narration="Example")])
        logo = np.full((40, 140, 4), 255, np.uint8)
        logo[:, :20] = 0
        original = cv2.imencode(".png", logo)[1].tobytes()
        data = dict(logo=original, wordmark_sha256=hashlib.sha256(original).hexdigest(),
                    wordmark_rule_sha256=hashlib.sha256(self.mark["note"].encode()).hexdigest())
        self.addCleanup(channel_studio.CURRENT.reset, channel_studio.CURRENT.set(data))

    def test_only_the_bound_rule_waits_until_render(self):
        changed = dict(self.mark, note="Use the original artwork. No voice.")
        with patch.object(editorial, "review_boundaries", side_effect=RuntimeError("stop")) as check:
            with self.assertRaisesRegex(RuntimeError, "stop"):
                editorial.critique("codex", self.story, [], [self.mark, self.other, changed])
            self.assertEqual(check.call_args.args[2], [self.other, changed])
        channel_studio.CURRENT.get()["logo"] = b"changed"
        with self.assertRaisesRegex(ValueError, "logo"):
            editorial.critique("codex", self.story, [], [self.mark])

    def test_completed_review_keeps_every_rule_and_removes_temp_reference(self):
        import cv2
        import numpy as np
        with TemporaryDirectory() as tmp:
            preview = Path(tmp) / "grid.jpg"
            original = cv2.imencode(".jpg", np.zeros((180, 720, 3), np.uint8))[1].tobytes()
            preview.write_bytes(original)

            def audit(provider, story, rules, frames):
                self.assertEqual(rules, [self.mark, self.other])
                self.assertGreater(frames[0].stat().st_size, len(original))
                raise RuntimeError("stop")

            with patch.object(editorial, "review_boundaries", side_effect=audit):
                with self.assertRaisesRegex(RuntimeError, "stop"):
                    editorial.critique("codex", self.story, [], [self.mark, self.other], preview=[preview])
            self.assertEqual(list(Path(tmp).iterdir()), [preview])
            self.assertEqual(preview.read_bytes(), original)

    def test_blank_encoded_frame_fails_closed(self):
        info = dict(streams=[dict(codec_type="video", width=720, nb_frames="1")])
        w, _, _, _ = channel_studio.placement(720)
        with patch.object(branding, "probe", return_value=info), patch.object(
                branding, "ff", return_value=bytes(w * 48 * 3)):
            with self.assertRaisesRegex(QualityFailure, "eşleşmiyor"):
                branding.verify_overlay("test.mp4", [dict(start=0, end=1)])
