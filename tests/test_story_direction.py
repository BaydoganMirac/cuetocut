"""Offline regression tests for topic-only films, spoken endings and last-frame review."""
import array
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

from cuetocut.engine import cut, editorial, finishing, providers, quality, storytelling, voxcpm
from cuetocut.engine.render import FPS


ARC = dict(promise="Where is it?", turn="The latch lifts.", answer="Inside.",
           last_image="The open box with the key inside.", ending="resolve")


class DirectionTests(unittest.TestCase):
    def test_arc_is_private_and_only_the_final_shot_gets_a_cadence(self):
        spec = providers.obj(shots=providers.array(providers.STRING))
        storytelling.plan_arc(spec)
        arc_spec = spec["properties"]["arc"]
        self.assertEqual(spec["required"][0], "arc")
        self.assertEqual(set(storytelling.ENDINGS), set(voxcpm.CADENCES))
        for mode in storytelling.ENDINGS:
            story = dict(arc=dict(ARC, ending=mode), shots=[dict(cadence="open"), dict(delivery="warm")])
            storytelling.apply_arc(story, arc_spec)
            self.assertEqual(story["shots"], [{}, dict(delivery="warm", cadence=mode)])
        for value in (None, {}, dict(ARC, ending="read this"), dict(ARC, answer="  "),
                      dict(ARC, last_image="x"*281)):
            with self.assertRaises(ValueError):
                storytelling.validate_arc(value, arc_spec)

    def test_listener_requires_the_actual_last_line_after_an_earlier_answer(self):
        for lang, start, answer, last in [
            ("tr-TR", "Nerede?", "Kutuda.", "Anahtar bulundu."),
            ("es-MX", "¿Dónde?", "En la caja.", "La encontré."),
            ("ar", "أين؟", "في الصندوق.", "وجدت المفتاح."),
            ("ja", "どこ？", "箱の中。", "鍵を見つけた。"),
            ("zh-Hant", "在哪？", "在盒子裡。", "找到鑰匙了。"),
            ("hi-IN", "कहाँ?", "डिब्बे में।", "चाबी मिल गई।"),
            ("en", "Where?", "Inside.", "I found the key."),
        ]:
            with self.subTest(locale=lang):
                project = dict(brief="Key", genre="fiction", language=lang, direct_story=True)
                shots = [dict(narration=line, visual="private-visual-spoiler") for line in (start, answer, last)]
                ok = dict(opening=start, change=answer, payoff=answer, scene=3, reason="Anahtar bulundu.",
                          verdict="pass", final_quote=last.replace("é", "e\u0301"), final_role="return")
                judge = Mock(return_value=ok)
                token = storytelling.review("codex", project, shots, judge=judge)
                self.assertNotIn("private-visual-spoiler", judge.call_args.args[1])
                self.assertEqual(storytelling.review("codex", project, shots, token, judge=judge), token)
                judge.assert_called_once()
                judge.return_value = dict(ok, final_role="detour")
                with self.assertRaises(quality.QualityFailure) as error:
                    storytelling.review("codex", project, shots, judge=judge)
                self.assertEqual(json.loads(str(error.exception))[0]["scene"], 3)
                judge.return_value = dict(ok, final_quote=answer)
                with self.assertRaises(providers.IncompleteReply):
                    storytelling.review("codex", project, shots, judge=judge)

    def test_final_image_is_mandatory_even_with_an_approved_script(self):
        story = dict(title="Key", arc=ARC, shots=[dict(narration="Where?"), dict(narration="Inside.")])
        stamp = editorial.plan_stamp(story, [], "")
        result = dict(passed=True, issues=[], summary="Tamam.")
        with patch.object(editorial, "generate", return_value=result) as judge:
            with self.assertRaises(providers.ProviderUnavailable):
                editorial.critique("ollama", story, [], [], [Path("cut.jpg")], approved_plan=stamp)
            self.assertIn("closing", judge.call_args.args[2]["required"])
        for state, category in [("complete", None), ("intentional", None),
                                ("cut_short", "visual"), ("unrelated", "story_arc")]:
            closing = dict(observation="Kutunun son hali.", verdict=state)
            with patch.object(editorial, "generate", return_value=dict(result, closing=closing, issues=[])):
                review = editorial.critique("ollama", story, [], [], [Path("cut.jpg")])
            storytelling.check_ending(review, 2)
            self.assertEqual(review["passed"], category is None)
            if category:
                self.assertEqual([(i["category"], i["scene"]) for i in review["issues"]], [(category, 2)])

    def test_visual_repair_preserves_the_performance_and_does_not_expire_the_timing_stamp(self):
        original = dict(arc=ARC, shots=[dict(narration="Inside.", cadence="resolve", delivery="warm")])
        revised = dict(arc=dict(ARC, ending="impact"), shots=[dict(narration="New!", delivery="awed")])
        editorial.preserve_visual_retry(original, revised, json.dumps([dict(scene=1, category="visual")]))
        self.assertEqual(revised["arc"]["ending"], "resolve")
        self.assertEqual(revised["shots"][0]["delivery"], "warm")
        self.assertEqual(revised["shots"][0]["cadence"], "resolve")
        stamp = editorial.plan_stamp(revised, [], "")
        revised["shots"][0]["closing_frames"] = 91
        self.assertEqual(stamp, editorial.plan_stamp(revised, [], ""))

    def test_voice_direction_never_leaks_into_the_spoken_script(self):
        speaker = voxcpm.Speaker({}, b"one reference")
        voice = Mock(speaker=speaker)
        voice.pronunciations.keep_together = None
        shot = dict(narration="It opens. Inside.", delivery="warm", cadence="reflect")
        self.assertEqual([s for s, _ in cut.spoken_audio(voice, shot)], ["It opens.", "Inside."])
        self.assertEqual([c.kwargs for c in voice.speak.call_args_list],
                         [dict(delivery="warm"), dict(delivery="warm", cadence="reflect")])
        self.assertNotEqual(speaker.cache_key("warm"), speaker.cache_key("warm", "reflect"))
        self.assertIn(speaker.pin, speaker.cache_key("warm", "reflect"))
        with self.assertRaises(ValueError):
            speaker.cache_key("neutral", "read something else")


class TimingTests(unittest.TestCase):
    def test_release_uses_measured_end_and_respects_both_budgets(self):
        with tempfile.TemporaryDirectory() as temp:
            track = Path(temp) / "line.wav"
            with wave.open(str(track), "wb") as wav:
                wav.setparams((1, 2, 48000, 0, "NONE", "NONE"))
                wav.writeframes(array.array("h", [3000]*48000 + [0]*9600).tobytes())
            self.assertEqual(finishing.speech_end(track), 1.)
            files = {125: track, 125+FPS: track}
            self.assertEqual(finishing.release_frames("resolve", files, 55, 50), 13)
            self.assertEqual(finishing.release_frames("reflect", files, 55, 50), 19)
            self.assertEqual(finishing.release_frames("impact", files, 55, 50), 5)
            self.assertEqual(finishing.release_frames("loop", files, 55, 50), 0)
            self.assertEqual(finishing.release_frames("resolve", files, 55, 3), 3)
            self.assertEqual(finishing.release_frames("resolve", files, 70, 12), 0)
            self.assertEqual(finishing.release_frames("reflect", {0: track, 222: track}, 239, 50), 1)
        with patch.object(finishing, "speech_levels", return_value=[-120]*100):
            self.assertIsNone(finishing.speech_end(track))

    def test_pauses_move_only_adjacent_readable_cards_within_one_recording(self):
        for old, new in ((190, 196), (289, 284)):
            origin = new - FPS
            levels = [-17]*95 + [-60]*10 + [-17]*110
            cards = [(origin, old, "One"), (old, origin+2*FPS, "Two")]
            with patch.object(finishing, "speech_levels", return_value=levels):
                aligned = finishing.align_pauses(cards, {origin: "voice"})
                self.assertEqual((aligned[0][1], aligned[1][0]), (new, new))
                self.assertEqual(finishing.align_pauses(cards, {origin: 1, old: 2}), cards)
                short = [cards[0], (old, new+10, "Two")]
                self.assertEqual(finishing.align_pauses(short, {origin: 1}), short)
                gap = [cards[0], (old+1, new+FPS, "Two")]
                self.assertEqual(finishing.align_pauses(gap, {origin: 1}), gap)
            with patch.object(finishing, "speech_levels", return_value=[-17]*220):
                self.assertEqual(finishing.align_pauses(cards, {origin: 1}), cards)
