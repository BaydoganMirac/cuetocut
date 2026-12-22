import os
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine import cut, finishing, performance, voice, voice_director as director, vox_assets, voxcpm, whole_voice as full


class DirectionTests(unittest.TestCase):
    def test_turkish_digits_with_suffix_are_exact_and_keep_word_times(self):
        def align(script, words):
            rows = [(word, i*.25, (i+1)*.25, .95) for i, word in enumerate(words.split())]
            return full.align(full.terms(script), rows, 4, "tr")
        self.assertEqual(align("Sekizin ortası", "8 'in ortası"), ([0, .5], 1.0))
        self.assertEqual(align("Sıfırdan dokuza", "0’dan 9'a"), ([0, .25], 1.0))
        self.assertEqual(align("Dördün sağında", "4'ün sağında"), ([0, .25], 1.0))
        self.assertIsNone(align("Sekizin tam ortasındaki ışık", "7 'in tam ortasındaki ışık"))
        self.assertIsNone(align("Yirmiden geriye doğru saymaya başladı", "20'de geriye doğru saymaya başladı"))
        self.assertIsNone(align("Sıfırdan dokuza", "0'dan 09'a"))

    def test_peak_control_does_not_extend_mix_or_shift_the_first_sample(self):
        graph = finishing.mix_graph(["[0:a]", "[1:a]"], 48000, extra_headroom=True)
        self.assertIn("alimiter=limit=0.66", graph)
        self.assertIn("level=0:latency=1", graph)
        self.assertIn("atrim=end_sample=48000", graph)
        self.assertNotIn("alimiter", finishing.mix_graph(["[0:a]", "[1:a]"], 48000))

    def test_beats_change_delivery_without_touching_speech(self):
        shots = [director.plan(dict(text=t, tone="warm", end=None), [], i, 4, 3)
                 for i, t in enumerate(("Nereye?", "Biraz ileride.", "Burada.", "Gördün mü?"), 1)]
        self.assertEqual([s["beat"] for s in shots], ["question", "explain", "reveal", "question"])
        self.assertEqual(list(director.groups(shots)), [[0, 1], [2, 3]])
        self.assertEqual(list(director.groups([shots[0], None, *shots[2:]])), [[0], [2, 3]])
        reads = list(director.requests(shots[:2], "tr"))
        self.assertEqual({r["text"] for r in reads}, {"Nereye? Biraz ileride."})
        self.assertEqual(len({r["seed"] for r in reads}), 3)
        self.assertGreater(reads[0]["exaggeration"], next(director.requests(shots[1:2], "tr"))["exaggeration"])

    def test_shared_runtime_and_missing_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "chatterbox-v3"
            self.assertTrue(vox_assets.is_chatterbox(root))
            self.assertEqual(vox_assets.runtime(root), root.parent / "vox-full")
            self.assertFalse(vox_assets.service_ready(root))
            self.assertFalse(vox_assets.is_chatterbox(root.parent / "vox-full"))

    def test_export_credits_follow_recordings(self):
        a = dict(engine="chatterbox-v3")
        b = dict(engine="voxcpm2-full")
        self.assertEqual([c["artist"] for c in voxcpm.credits([a, a])], ["Resemble AI"])
        self.assertEqual([c["artist"] for c in voxcpm.credits([a, b])], ["Resemble AI", "OpenBMB"])
        self.assertEqual(list(voxcpm.credits([])), [voxcpm.CREDIT])


class RecordingTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("engine numpy not installed")
        self.np = np
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {full.SETTING: str(folder / "chatterbox-v3")}))
        self.ref = performance.Take(np.array([1., 0.]), 165, 170, 165, -22, -10, 4, 4.8)
        self.actor = voxcpm.Speaker({}, b"reference")
        self.actor.reference = self.ref
        self.actor.inspect = lambda raw: self.ref
        self.enterContext(patch.object(voxcpm, "current", return_value=self.actor))
        self.v = voice.Voice("tr", folder, vox_assets.NARRATOR)
        self.shots = [dict(narration="Renk nerede?", delivery="curious", action_cue="nerede"),
                      dict(narration="Tam burada.", delivery="warm", cadence="resolve")]
        self.requests = []
        self.reject_pair = False

        @contextmanager
        def service(root, sample):
            def read(req):
                self.requests.append(req)
                words = req["text"].split()
                audio = full.pcm(np.full(len(words)*full.RATE, 1800), 0)
                if len(words) == 4:
                    if self.reject_pair:
                        return None
                    if req["mode"] == "expressive":
                        words[-1] = "burada!"
                        words[0] = "Renkk"
                return audio, [[word, i, i+.6, .9] for i, word in enumerate(words)]
            yield read
        self.enterContext(patch.object(full, "service", service))

    def test_continuity_checks_every_scene_and_the_join(self):
        np = self.np
        drift = replace(self.ref, vector=np.array([.5, .866]))
        self.assertIsNone(director.continuity([self.ref, drift], self.ref, None))
        left = replace(self.ref, vector=np.array([.7, .714]))
        right = replace(self.ref, vector=np.array([.7, -.714]))
        self.assertIsNone(director.continuity([right], self.ref, left))
        self.assertLess(director.continuity([self.ref], self.ref, self.ref),
                        director.continuity([left], self.ref, self.ref))

    def test_colour_match_is_bounded_and_preserves_the_sample_clock(self):
        np = self.np
        rate = full.RATE
        t = np.arange(rate*2)/rate
        def sample(factor):
            return sum((factor if i > 1 else 1)*1800*np.sin(2*np.pi*f*t)
                       for i, f in enumerate([220, 650, 1290, 2460, 4820]))
        def measure(signal):
            return performance.analyze(signal[::3], self.ref.vector)
        original = sample(1)
        reference = measure(original)
        raw = sample(2)
        shifted = measure(raw)
        corrected, eq = director.match_colour(raw, shifted, reference, rate)
        self.assertLess(director.distance(measure(corrected), reference), director.distance(shifted, reference))
        self.assertLessEqual(max(map(abs, eq)), 2)
        self.assertEqual(len(corrected), len(raw))
        self.assertEqual(np.argmax(np.correlate(corrected[:6000], raw[:6000], "full")), 5999)
        self.assertEqual(director.match_colour(raw, replace(shifted, seconds=1.), reference, rate)[1], [])
        self.assertEqual(director.match_colour(raw, reference, reference, rate)[1], [])
        self.assertLess(director.distance(measure(2*original), reference), .001)

    def test_old_director_audio_is_not_reused_after_voice_change(self):
        with patch.object(director, "EDITION", "director-1"):
            full.prepare(self.v, self.shots)
        original = self.v.passages[1]
        full.prepare(self.v, self.shots)
        self.assertNotEqual(self.v.passages[1], original)
        self.assertEqual(len(self.requests), 6)

    def test_exact_words_win_and_cache_tracks_focus_and_engine(self):
        full.prepare(self.v, self.shots)
        first = self.v.passages[1]
        meta = self.actor.selections[first.name]
        self.assertEqual(meta["agreement"], 1.)
        self.assertEqual(meta["mode"], "clear")
        self.assertEqual(meta["direction"]["beat"], "question")
        full.prepare(self.v, self.shots)
        self.assertEqual(len(self.requests), 3)
        self.shots[0]["accent"] = "Renk"
        full.prepare(self.v, self.shots)
        self.assertNotEqual(first, self.v.passages[1])
        self.assertEqual(len(self.requests), 6)
        with patch.dict(os.environ, {full.SETTING: str(self.v.cache / "vox-full")}):
            full.prepare(self.v, self.shots)
            self.assertEqual(self.actor.selections[self.v.passages[1].name]["engine"], "voxcpm2-full")

    def test_retry_only_failed_block_and_reuse_verified_slices(self):
        self.reject_pair = True
        full.prepare(self.v, self.shots)
        self.assertEqual(len(self.requests), 9)
        self.assertEqual([r["text"] for r in self.requests[3::3]], [s["narration"] for s in self.shots])
        full.prepare(self.v, self.shots)
        self.assertEqual(len(self.requests), 9)
        old = [dict(voice_files=cut.voice_fingerprints({0: p}), performance=[self.actor.selections[p.name]])
               for p in self.v.passages.values()]
        full.prepare(self.v, self.shots, {"1":"sound", "2":"both"}, old)
        self.assertEqual(len(self.requests), 9)
        self.assertEqual(self.actor.selections[self.v.passages[1].name], dict(engine="chatterbox-v3", locked=True))

    def test_unverified_speech_and_service_failure_never_switch_engines(self):
        with patch.object(full, "select", side_effect=full.NoMatchingTake("missing")) as select:
            with self.assertRaises(full.NoMatchingTake):
                full.prepare(self.v, self.shots)
            self.assertEqual(select.call_count, 2)
        with patch.object(full, "select", side_effect=ValueError("cuda")) as select:
            with self.assertRaisesRegex(ValueError, "cuda"):
                full.prepare(self.v, self.shots)
            self.assertEqual(select.call_count, 1)
        self.assertFalse(list(self.v.cache.glob("*.wav")))

    def test_pause_keeps_timeline_and_never_splits_voiced_samples(self):
        np = self.np
        a = np.full(full.RATE, 2000, dtype=np.int16)
        b = a.copy()
        lines = [dict(beat=beat, tone="warm", focus=["renk"], end=None) for beat in ("question", "closing")]
        def review():
            return director.review(lines, [(a, [["renk", 0]]), (b, [["tam", 0]])], [self.ref]*2, full.RATE, full.STEP)
        self.assertEqual(len(review()[0][0][0]), len(a))
        a[-1920:] = 0
        b[:1920] = 0
        clips, notes, _ = review()
        self.assertGreater(notes[0]["gap_ms"], 290)
        self.assertEqual(len(clips[0][0]) % full.STEP, 0)
        np.testing.assert_array_equal(clips[0][0][:len(a)], a)
        np.testing.assert_array_equal(clips[1][0], b)
