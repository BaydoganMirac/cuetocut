import os
import tempfile
import unittest
import wave
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine import cut, performance, voice, voice_review, voxcpm, whole_voice as full


class PassageTests(unittest.TestCase):
    def test_orthography_and_boundary_variants(self):
        words = [["Şu", 0, .2, 1], ["mı", .2, .3, 1], ["sıra", .3, .6, 1], ["bak", .6, 1, 1]]
        self.assertEqual(full.align(full.terms("Şu mısıra bak!"), words, 1), ([0, .2, .6], 1.))
        self.assertEqual(full.terms("HÂLÂ SARI"), full.terms("hala sarı"))

    def test_reject_missing_short_word_added_instruction_and_invalid_timing(self):
        heard = [["mısır", 0, .3, 1], ["patladı", .4, .9, 1], ["kabuğu", 1, 1.4, 1], ["sarı", 1.5, 2, 1]]
        script = full.terms("Mısır patladı kabuğu sarı")
        self.assertIsNone(full.align(["o"] + script, heard, 2))
        self.assertIsNone(full.align(script, [["sakin", 0, .1, 1]] + heard, 2))
        self.assertIsNone(full.align(script, list(reversed(heard)), 2))
        self.assertIsNone(full.align(script, heard, 1.1))
        self.assertIsNone(full.align(script, [], 2))

    def test_paragraph_budget_and_locks(self):
        line = dict(text="bir iki üç " * 5)
        self.assertEqual(list(full.groups([line]*4 + [None, line])), [[0, 1, 2], [3], [5]])
        self.assertEqual(list(full.groups([None, None])), [])

    def test_disabled(self):
        with patch.dict(os.environ, {full.SETTING: ""}), patch.object(full, "service") as service:
            full.prepare(object(), [])
        service.assert_not_called()

    def test_desktop_can_import_without_torch(self):
        from cuetocut.engine import vox_service
        self.assertTrue(callable(vox_service.serve))


class LocalEditTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("engine numpy not installed")
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {full.SETTING: str(self.folder)}))
        self.audio = full.pcm(np.arange(full.RATE*4) % 2000, 0)
        self.speaker = voxcpm.Speaker({}, b"reference")
        ref = performance.Take(np.array([1., 0.]), 165, 170, 165, -22, -10, 4)
        self.speaker.reference = ref
        self.speaker.inspect = lambda data: ref
        self.enterContext(patch.object(voxcpm, "current", return_value=self.speaker))
        self.voice = voice.Voice("tr", self.folder, "voxcpm2")
        self.shots = [dict(narration="Şu mısıra bak.", delivery="curious"),
                      dict(narration="Kabuğu hâlâ sarı.", delivery="warm", cadence="resolve")]
        self.story = dict(shots=self.shots, narrator="voxcpm2")
        self.heard = [[w, s, s+.32, .9] for w, s in
                      zip("Şu mısıra bak kabuğu hala sarı".split(), [0, .46, 1.1, 2., 2.6, 3.2])]
        self.requests = []

        @contextmanager
        def local(root, sample):
            self.assertEqual(sample, b"reference")
            def read(req):
                self.requests.append(req)
                return self.audio, self.heard if req["mode"] == "combined" else self.heard[1:]
            yield read
        self.enterContext(patch.object(full, "service", local))

    def test_one_reading_reassembles_sample_accurately_and_reuses_cache(self):
        full.prepare(self.voice, self.shots)
        self.assertIn("meraklı", self.requests[0]["text"])
        self.assertEqual(self.requests[1]["text"], "Şu mısıra bak. Kabuğu hâlâ sarı.")
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(cut.opening_duration(self.story, self.folder, "tr"), 2.)
        result = b""
        for scene, path in self.voice.passages.items():
            with wave.open(str(path)) as w:
                result += w.readframes(w.getnframes())
            self.assertEqual(self.speaker.selections[path.name]["mode"], "combined")
        self.assertEqual(result, full.unpack(self.audio).tobytes())
        wav = self.voice.passages[2]
        self.assertEqual(voice.caption_starts(wav, ["Kabuğu", "hâlâ sarı."]), [0, .6])
        self.assertEqual(voice_review.measure(wav, self.shots[1]["narration"],
                                               self.voice.pronunciations)["word_source"], "whisper")
        _, _, _, frames = cut.captioned_narration(self.voice, self.shots[0], 0, 0, 1, False, print)
        self.assertEqual(frames, 2*cut.FPS)
        full.prepare(self.voice, [dict(s, visual="blue") for s in self.shots])
        self.assertEqual(len(self.requests), 2)
        wav.write_bytes(b"damaged")
        full.prepare(self.voice, self.shots)
        self.assertEqual(len(self.requests), 4)

    def test_locked_recordings_are_never_regenerated(self):
        full.prepare(self.voice, self.shots)
        old = [dict(voice_files=cut.voice_fingerprints({0:p})) for p in self.voice.passages.values()]
        locks = {"1":"sound","2":"both"}
        full.prepare(self.voice, self.shots, locks, old)
        self.voice.passages[1].with_suffix(".words.json").write_text("[]")
        with self.assertRaisesRegex(RuntimeError, "korunan"):
            full.prepare(self.voice, self.shots, locks, old)
        self.assertEqual(len(self.requests), 2)

    def test_bad_takes_do_not_replace_the_voice(self):
        self.heard = []
        with self.assertRaisesRegex(ValueError, "doğrulanamadı"):
            full.prepare(self.voice, self.shots)
        self.assertEqual(len(self.requests), 3)
        self.assertFalse(list(self.voice.cache.glob("*.wav")))

    def test_cache_key_tracks_script_direction_and_profile(self):
        full.prepare(self.voice, self.shots)
        self.shots[0]["delivery"] = "sad"
        full.prepare(self.voice, self.shots)
        self.speaker.pin = "another"
        full.prepare(self.voice, self.shots)
        self.assertEqual(len(self.requests), 6)
