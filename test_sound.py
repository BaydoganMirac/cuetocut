"""Check soundtrack timing, revision scope and the rendered narration mix."""

import math
import shutil
import subprocess
import tempfile
import unittest
import wave
from array import array
from pathlib import Path
from unittest.mock import patch

from production_runner import review_sources, revision_changes
from sahnevi.engine.cut import assemble
from sahnevi.engine.editorial import presentation_edit
from sahnevi.engine.sound import music_credits, read_mono, write_mono, write_music


class SoundRevisionTests(unittest.TestCase):
    def test_music_feedback_preserves_footage_and_existing_effect(self):
        original = {"shots": [{"narration": "Bir damla düştü.", "visual": "Water", "sound": "water", "music": "calm"},
                              {"narration": "Sessizce bekledi.", "music": "calm"}]}
        notes = [{"channel": "sound", "text": "Bu sahneden arka plan müziğini kaldır.", "scenes": [1]}]
        with patch("sahnevi.engine.editorial.generate", return_value={"scene_1": {"music": "none", "sound": "water"}}):
            updated = presentation_edit("ollama", original, notes)
        self.assertEqual(updated["shots"], [{**original["shots"][0], "music": "none"}, original["shots"][1]])
        self.assertEqual(original["shots"][0]["music"], "calm")
        scenes = [{"number": 1, "start": 0, "end": 2}, {"number": 2, "start": 2, "end": 4}]
        self.assertEqual(revision_changes({"story": updated, "scenes": scenes}, {"story": original, "scenes": scenes}, notes),
                         [{"number": 1, "aspects": ["sound"], "requested": True}])
        records = review_sources({"story": updated, "credits": music_credits(updated)})
        self.assertEqual([(x["artist"], x["license"]) for x in records], [("Another Page Studio", "CC0 1.0")])
        self.assertEqual(records[0]["license_checked_on"], "2026-12-07")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
class MusicMixTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_music_keeps_playing_through_cuts_and_fades_to_silence(self):
        path = self.work / "music.wav"
        scenes = [{"end": 1}, {"end": 2}, {"end": 3}, {"end": 4}]
        self.assertEqual(write_music(path, {"shots": [{} for _ in scenes]}, scenes), [])
        self.assertFalse(path.exists())
        story = {"shots": [{"music": cue} for cue in ("calm", "calm", "none", "reveal")]}
        extents = write_music(path, story, scenes)
        with wave.open(str(path), "rb") as mix:
            rate = mix.getframerate()
            pcm = array("h", mix.readframes(mix.getnframes()))
        self.assertEqual(len(pcm), 4 * rate)
        self.assertEqual([(i, span["start"], span["end"]) for i, span in extents], [(0, 0, 1), (1, 1, 2), (3, 3, 4)])
        calm = read_mono("music-calm.ogg", rate)
        self.assertEqual(pcm[rate - 30:rate + 30], array("h", (round(n * .18) for n in calm[rate - 30:rate + 30])))
        self.assertEqual(pcm[2 * rate:3 * rate], array("h", [0]) * rate)
        self.assertTrue(any(pcm[3 * rate:4 * rate]))
        self.assertEqual((pcm[0], pcm[2 * rate - 1], pcm[3 * rate], pcm[-1]), (0, 0, 0, 0))

    def test_render_keeps_voice_above_music_and_reports_both_tracks(self):
        image = self.work / "fixture.png"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x426581:s=180x320",
                        "-frames:v", "1", str(image)], check=True, timeout=15)
        narration = self.work / "voice.wav"
        rate = 16000
        tone = array("h", (round(5200 * math.sin(2 * math.pi * 660 * i / rate)) for i in range(2 * rate)))
        tone.extend(array("h", [0]) * (2 * rate))
        write_mono(narration, tone, rate)
        story = {"title": "Müzik sınaması",
                 "shots": [{"narration": "Önce anlatım gelir.", "sound": "none", "music": "reveal", "motion_value": 0}]}
        recorded = {"duration": 4, "groups": [[{"text": "Önce anlatım gelir.", "start": .2, "end": 1.5}]]}
        out = self.work / "out"
        scene, = assemble(story, [{"path": image, "video": False}], out, self.work, "tr",
                          narration, lambda *_: None, recorded)
        self.assertEqual({track["kind"] for track in scene["tracks"]}, {"narration", "captions", "music"})
        pcm = array("h", subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(out / "video.mp4"),
                                                  "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]))

        def rms(start, end):
            window = pcm[int(start * rate):int(end * rate)]
            return math.sqrt(sum(n * n for n in window) / len(window))

        music_volume, voice_volume = rms(2.5, 3.5), rms(.5, 1.5)
        self.assertGreater(music_volume, 20)
        self.assertGreater(voice_volume / music_volume, 4)
        self.assertAlmostEqual(len(pcm) / rate, 4, delta=.04)
