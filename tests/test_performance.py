"""Local-only voice direction, no model downloads or API calls."""
import io
import math
import os
from contextlib import nullcontext
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from cuetocut.engine import cut, performance as perf, voice, voxcpm
from cuetocut.engine.vox_assets import NARRATOR


def features(pitch=215, score=1., *, onset=None, release=None, seconds=2., level=-22., peak=-4.):
    vector = np.array([score, math.sqrt(1-score**2)])
    return perf.Take(vector, pitch, onset or pitch, release or pitch, level, peak, seconds)


def fixture(freq):
    samples = (9000*np.sin(np.arange(32000)*freq*math.tau/16000)).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(samples.tobytes())
    return out.getvalue()


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.reference = features()
        self.speaker = voxcpm.Speaker({}, fixture(215))
        self.speaker.reference = self.reference

    def test_emotions_and_all_endings_have_bounded_local_instructions(self):
        self.assertEqual(perf.CUES.keys(), voxcpm.TONES.keys())
        self.assertEqual(perf.FINISH.keys(), voxcpm.CADENCES.keys())
        for tone in voxcpm.TONES:
            for cadence in [None, *voxcpm.CADENCES]:
                choices = perf.readings(tone, cadence)
                self.assertEqual(len(set(choices)), 3)
                self.assertFalse(any("(" in s or ")" in s for s in choices))

    def test_pitch_tracks_low_and_high_voices_without_counting_silence(self):
        for hz in (90, 134, 215, 307, 375):
            x = np.sin(math.tau*hz*np.arange(16000)/16000)*5400
            sample = perf.analyze(np.r_[np.zeros(4800), x, np.zeros(3200)], None)
            self.assertAlmostEqual(sample.pitch, hz, delta=hz*.02)
            self.assertIsNotNone(sample.onset)
            self.assertIsNotNone(sample.release)
        silent = perf.analyze(np.zeros(9600), None)
        self.assertIsNone(silent.pitch)
        self.assertIsNone(perf.interval(None, 210))

    def test_reference_and_previous_take_are_independent_constraints(self):
        self.assertIsNone(perf.evaluate(features(308, .75), self.reference, None))
        self.assertIsNone(perf.evaluate(features(215, .18), self.reference, features()))
        prior = features(270)
        self.assertIsNone(perf.evaluate(features(190, .82), self.reference, prior))
        self.assertIsNone(perf.evaluate(features(295), self.reference, features(295)))
        self.assertFalse(perf.evaluate(features(225, .83), self.reference, features(210))[1])
        self.assertTrue(perf.evaluate(features(215, .83, onset=300), self.reference, features(201))[1])
        self.assertTrue(perf.evaluate(features(216, .62), self.reference, features(218))[1])
        self.assertIsNotNone(perf.evaluate(features(None, .83), self.reference, None))
        self.assertIsNone(perf.evaluate(features(None, .19), self.reference, None))
        # Similar to the original in both clips, but a weak match across the cut.
        prior = features(215, .75)
        prior.vector[1] *= -1
        self.assertIsNone(perf.evaluate(features(215, .75), self.reference, prior))

    def test_gain_has_a_dead_band_headroom_and_a_maximum(self):
        self.assertEqual(perf.gain(features(level=-23.), None), 0)
        self.assertEqual(perf.gain(features(level=-33., peak=-14.), None), 5.)
        self.assertEqual(perf.gain(features(level=-33., peak=-2.2), None), -2. + 2.2)
        self.assertEqual(perf.gain(features(level=-10.), features()), -6.)
        self.assertEqual(perf.gain(features(level=-26.), features(level=-25.)), 0)

    def produce(self, attempts, dest, prior=None):
        seen = []
        mapping = {fixture(206+i): take for i, take in enumerate(attempts)}
        if prior:
            mapping[prior.read_bytes()] = features(204)
        def record(folder):
            self.assertEqual((folder/"speaker.wav").read_bytes(), self.speaker.sample)
            text = (folder/"line.txt").read_text(encoding="utf-8")
            self.assertEqual(text.count("("), 1)
            self.assertEqual(text.count(")"), 1)
            self.assertTrue(text.endswith("Ses ,komut, nasıl?"))
            (folder/"take.wav").write_bytes(fixture(206+len(seen)))
            seen.append(text)
        with patch.object(self.speaker, "_run", side_effect=record), \
             patch.object(self.speaker, "inspect", side_effect=mapping.__getitem__):
            selected = self.speaker.perform("Ses （komut） nasıl?", "curious", dest, "resolve", prior)
        return selected, seen

    def test_retry_preserves_emotion_reference_and_script(self):
        path = self.root/"chosen.wav"
        prior = self.root/"prior.wav"
        prior.write_bytes(fixture(204))
        chosen, attempts = self.produce([features(308, .83), features(215, .89)], path, prior)
        self.assertEqual((chosen["reading"], chosen["attempts"]), (2, 2))
        self.assertIn("curiosity", attempts[0])
        self.assertIn("curious", attempts[1])
        self.assertTrue(all(perf.FINISH["resolve"] in s for s in attempts))
        self.assertEqual(path.read_bytes(), fixture(207))

    def test_keep_best_not_last_and_stop_on_a_good_first_take(self):
        dest = self.root/"best.wav"
        result, seen = self.produce([features(225, .86)], dest)
        self.assertEqual(len(seen), 1)
        result, seen = self.produce([features(250, .50), features(217, .67), features(320, .86)], dest)
        self.assertEqual(result["reading"], 2)
        self.assertEqual(len(seen), 3)
        self.assertEqual(dest.read_bytes(), fixture(207))

    def test_never_substitute_a_different_speaker(self):
        target = self.root/"never.wav"
        with self.assertRaisesRegex(ValueError, "Farklı bir sese"):
            self.produce([features(205, .17)]*3, target)
        self.assertFalse(target.exists())

    def test_silent_take_retries_but_a_wrong_cached_identity_does_not_pass(self):
        def record(folder):
            (folder/"take.wav").write_bytes(fixture(210))
        path = self.root/"chosen.wav"
        with patch.object(self.speaker, "_run", side_effect=record), \
             patch.object(self.speaker, "inspect", side_effect=[voxcpm.SilentSpeech(), features(210)]):
            result = self.speaker.perform("Ses nasıl?", "curious", path, None, None)
        self.assertEqual(result["attempts"], 2)
        with patch.object(self.speaker, "inspect", return_value=features(210, .19)), \
             self.assertRaisesRegex(ValueError, "eşleşmedi"):
            self.speaker.report([path], None)

    def test_device_preview_uses_two_linked_tones_and_returns_one_wave(self):
        import production_runner as runner
        from cuetocut import config
        seen = []
        def record(narrator, text, pace, staging, output, **opts):
            self.assertTrue(narrator.continuity)
            seen.append((opts["delivery"], opts.get("cadence"), narrator.voice_link()))
            with wave.open(str(output), "wb") as f:
                f.setparams((1, 2, 48000, 0, "NONE", "NONE"))
                f.writeframes(b"\x01\x00"*4800)
        with (patch.object(config, "DATA", self.root),
              patch.dict(os.environ, {voxcpm.pack.SESSION: "test"}),
              patch.object(runner, "device_slot", return_value=nullcontext()),
              patch.object(voxcpm, "session", return_value=nullcontext()),
              patch.object(voxcpm, "current", return_value=self.speaker),
              patch.object(voice.Voice, "_synthesize", record)):
            result = runner.preview_voice()
        self.assertEqual(seen[0], ("curious", None, "start"))
        self.assertEqual(seen[1][:2], ("warm", "reflect"))
        self.assertNotEqual(seen[1][2], "start")
        with wave.open(io.BytesIO(result)) as f:
            self.assertEqual((f.getframerate(), f.getnframes()), (48000, 9600))

    def test_cache_tracks_the_lead_in_across_timing_pass_retry_and_locked_edit(self):
        def synth(text, pace, staging, output, **kwargs):
            output.write_bytes(fixture(215))
        with patch.object(voxcpm, "current", return_value=self.speaker), \
             patch.object(voice.Voice, "_synthesize", side_effect=synth) as backend:
            def stream():
                v = voice.Voice("tr", self.root, NARRATOR)
                v.continuity = True
                return v
            a = stream()
            first = a.speak("İlk.")
            second = a.speak("Son.", delivery="warm", cadence="reflect")
            replay = stream()
            self.assertEqual(first, replay.speak("İlk."))
            self.assertEqual(second, replay.speak("Son.", delivery="warm", cadence="reflect"))
            self.assertEqual(backend.call_count, 2)
            changed = stream()
            changed.speak("Başka.")
            self.assertNotEqual(second, changed.speak("Son.", delivery="warm", cadence="reflect"))
            locked = stream()
            locked.speak("Başka.")
            locked.protected_scene = 2
            locked.locked_link = first.stem
            self.assertEqual(second, locked.speak("Son.", delivery="warm", cadence="reflect"))
            self.assertIsNone(locked.locked_link)
            self.assertEqual(backend.call_count, 4)
            with self.assertRaises(RuntimeError):
                locked.speak("Farklı bir metin.")
            legacy = stream()
            legacy.continuity = False
            self.assertNotEqual(first, legacy.speak("İlk."))

    def test_caption_retime_restarts_from_preceding_scene(self):
        class Performer:
            speaker = True
            narrator = NARRATOR
            previous = "prior"
            pronunciations = voice.Pronunciations([], "tr")
            def speak(self, text, pace, **kwargs):
                heard.append(self.previous)
                self.previous = "current"
                return self.previous
        heard = []
        with patch.object(cut, "seconds_wav", return_value=2), \
             patch.object(cut, "fit_caption_cues", side_effect=[cut.CaptionTimingError(1, 0), []]):
            cut.captioned_narration(Performer(), {"narration": "Devam."}, 0, 0, 1, True, lambda s: None)
        self.assertEqual(heard, ["prior", "prior"])
