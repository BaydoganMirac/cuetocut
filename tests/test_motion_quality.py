"""Exercise the edited-picture gate with small FFmpeg fixtures."""

import json
import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine.cut import assemble
from cuetocut.engine.quality import MotionRetake, QualityFailure, check_edited_motion, picture_motion, technical


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
class PictureMotionTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def take(self, name, *, motion_starts=()):
        width, height = 180, 320
        base = bytes([90]) * (width * height)
        frames = []
        for index in range(96):
            frame = bytearray(base)
            motion_start = next((start for start in motion_starts if start <= index < start + 10), None)
            if motion_start is not None:
                x = 75 + index - motion_start
                for y in range(95, 100):
                    offset = y * width + x
                    frame[offset:offset + 5] = bytes([210]) * 5
            frames.append(frame)
        output = self.work / name
        subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pixel_format", "gray",
            "-video_size", f"{width}x{height}", "-framerate", "24", "-i", "pipe:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(output),
        ], input=b"".join(frames), capture_output=True, timeout=25, check=True)
        return output

    def test_a_small_late_movement_survives_a_long_setup_hold(self):
        video = self.take("local-change.mp4", motion_starts=(72,))
        measurement = check_edited_motion({"motion_value": 1}, {"video": True}, video, 3, 8, 4)
        self.assertGreater(measurement["changed_frames"], 0)
        self.assertGreaterEqual(measurement["longest_hold"], 2.9)
        self.assertLess(measurement["tail_hold"], 1)

    def test_a_brief_moving_opening_does_not_hide_a_long_frozen_tail(self):
        video = self.take("early-change.mp4", motion_starts=(3,))
        measurement = picture_motion(video, 4)
        self.assertGreater(measurement["changed_frames"], 0)
        self.assertGreater(measurement["tail_hold"], 3)
        with self.assertRaises(MotionRetake) as error:
            check_edited_motion({"motion_value": 2}, {"video": True, "can_retake_motion": True}, video, 2, 4, 4)
        finding, = json.loads(str(error.exception))
        self.assertEqual((error.exception.scene, finding["category"], finding["retake_motion"]), (2, "motion", True))
        self.assertIn("son karede sabit kaldı", finding["detail"])
        self.assertIn("–8.0 sn", finding["detail"])

    def test_motion_on_both_sides_does_not_hide_a_long_internal_freeze(self):
        video = self.take("internal-freeze.mp4", motion_starts=(2, 82))
        measurement = picture_motion(video, 4)
        self.assertGreater(measurement["changed_frames"], 1)
        self.assertGreater(measurement["longest_hold"], 2.6)
        self.assertLess(measurement["tail_hold"], 1)
        with self.assertRaises(MotionRetake) as error:
            check_edited_motion({"motion_value": 2}, {"video": True, "can_retake_motion": True}, video, 3, 8, 4)
        finding, = json.loads(str(error.exception))
        self.assertEqual((finding["scene"], finding["category"], finding["retake_motion"]), (3, "motion", True))
        self.assertIn("8.5–11.4 sn", finding["detail"])

    def test_motion_before_and_after_a_short_pause_is_accepted(self):
        video = self.take("short-pause.mp4", motion_starts=(2, 53))
        measurement = check_edited_motion({"motion_value": 2}, {"video": True}, video, 3, 8, 4)
        self.assertGreater(measurement["changed_frames"], 1)
        self.assertLess(measurement["longest_hold"], 2.6)

    def test_a_camera_take_with_no_motion_is_rejected_before_any_subtitle_overlay(self):
        video = self.take("static.mp4")
        self.assertEqual(picture_motion(video, 4), {"changed_frames": 0, "initial_hold": 4, "longest_hold": 4, "tail_hold": 4})
        audio = self.work / "voice.wav"
        with wave.open(str(audio), "wb") as recording:
            recording.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            recording.writeframes(bytes(4 * 16000 * 2))
        story = {"title": "Fixture", "shots": [{"narration": "Önce bekle. Sonra bak.", "motion_value": 2}]}
        recorded = {"duration": 4, "groups": [[{"start": 0, "end": 1.5, "text": "Önce bekle."},
                                               {"start": 1.5, "end": 3, "text": "Sonra bak."}]]}
        output = self.work / "out"
        source = {"video": True, "path": video, "can_retake_motion": True}
        with patch("cuetocut.engine.cut.write_captions") as captions, self.assertRaises(MotionRetake) as error:
            assemble(story, [source], output, self.work, "tr", audio, lambda *_: None, recorded,
                     inspect_motion=check_edited_motion)
        captions.assert_not_called()
        finding, = json.loads(str(error.exception))
        self.assertEqual((error.exception.scene, finding["category"], finding["retake_motion"]), (1, "motion", True))
        self.assertIn("0.0–4.0 sn", finding["detail"])
        self.assertFalse((output / "video.mp4").exists())


class MotionPolicyTests(unittest.TestCase):
    def test_quality_report_uses_pre_caption_measurement_and_preserves_legacy_checks(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        captions = work / "captions.srt"
        captions.write_text("1\n00:00:00,000 --> 00:00:02,000\nKısa yorum\n", encoding="utf-8")
        meta = {"format": {"duration": "4"}, "streams": [
            {"codec_type": "video", "codec_name": "h264", "duration": "4", "width": 720, "height": 1280},
            {"codec_type": "audio", "codec_name": "aac", "duration": "4"},
        ]}
        scene = {"number": 1, "start": 0, "end": 4, "animated": True}
        result = subprocess.CompletedProcess([], 0, stderr=b"I: -18 LUFS\nPeak: -2 dBFS\nfreeze_start: 0\n")
        with (patch("cuetocut.engine.quality.probe", return_value=meta),
              patch("cuetocut.engine.quality.subprocess.run", return_value=result)):
            legacy, _ = technical(work / "video.mp4", captions, [scene], "Kısa yorum")
            measured, _ = technical(work / "video.mp4", captions, [scene | {
                "picture_motion": {"changed_frames": 12, "longest_hold": 3}}], "Kısa yorum")
        self.assertFalse(next(check for check in legacy if check["name"] == "Görüntü kaynakları")["passed"])
        self.assertTrue(all(check["passed"] for check in measured))
        motion = next(check for check in measured if check["name"] == "Altyazı öncesi hareket")
        self.assertIn("1. sahne 3 sn", motion["detail"])

    def test_intentional_holds_and_unchanged_revision_sources_keep_their_edit(self):
        with patch("cuetocut.engine.quality.picture_motion") as scan:
            self.assertIsNone(check_edited_motion({"motion_value": 0}, {"video": True}, None, 1, 0, 4))
            self.assertIsNone(check_edited_motion({"motion_value": 2}, {"video": False}, None, 1, 0, 4))
            self.assertIsNone(check_edited_motion({"motion_value": 2}, {"video": True, "reused_source": True}, None, 1, 0, 4))
        scan.assert_not_called()

    def test_frozen_external_source_is_reported_without_requesting_a_generated_retake(self):
        with (patch("cuetocut.engine.quality.picture_motion",
                    return_value={"changed_frames": 0, "longest_hold": 4, "tail_hold": 4}),
              self.assertRaises(QualityFailure) as error):
            check_edited_motion({"motion_value": 2}, {"video": True}, None, 2, 4, 4)
        self.assertNotIsInstance(error.exception, MotionRetake)
        result, = json.loads(str(error.exception))
        self.assertEqual((result["scene"], result["retake_motion"]), (2, False))
