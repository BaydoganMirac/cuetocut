"""Shot progression and repeat detection with text and scene hashes only."""
import json
import unittest
from unittest.mock import patch

from production_runner import portable_production_record
from cuetocut.engine import sequence
from cuetocut.engine.quality import QualityFailure
from cuetocut.engine.providers import ProviderUnavailable


class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.shots = [dict(visual="Kettle",narration="Su neden ses çıkarır?"),
                      dict(visual="Bubbles",narration="Kabarcıklar oluşur."),
                      dict(visual="Collapse",narration="Soğuk suya değince sönerler.")]
        self.rows = {"1":dict(role="question",distance="wide",link="new_view",reason="Soru kurulur."),
                     "2":dict(role="evidence",distance="close",link="new_view",reason="Kabarcıklar belirir."),
                     "3":dict(role="answer",distance="close",link="continued_action",reason="Kabarcıklar söner.")}

    def test_same_distance_with_a_visible_result_is_accepted_and_exported(self):
        with patch.object(sequence,"generate",return_value=self.rows):
            plan = sequence.review_plan("ollama",self.shots,"factual")
        self.assertEqual(sequence.describe(plan),"1. Soru → 2. Kanıt → 3. Sonuç")
        manifest = dict(story=dict(shots=self.shots),scenes=[{}]*3,credits=[],sequence_review={"plan":plan,"cut":plan})
        record = portable_production_record({},manifest)
        self.assertEqual(record["sequence_review"]["cut"][2]["reason"],"Kabarcıklar söner.")

    def test_paraphrase_over_same_view_returns_only_the_affected_scene(self):
        for edit in (dict(link="redundant"),dict(role="repeat"),dict(role="overload")):
            with patch.object(sequence,"generate",return_value={**self.rows,"3":dict(self.rows["3"],**edit)}):
                with self.assertRaises(QualityFailure) as failed:
                    sequence.review_plan("ollama",self.shots,"factual")
            findings = json.loads(str(failed.exception))
            self.assertEqual([(r["scene"],r["category"]) for r in findings], [(3,"pacing")])

    def test_duplicate_picture_cannot_be_hidden_by_new_caption_or_by_reviewer(self):
        decisions = list(self.rows.values())
        scenes = [dict(picture_sha256=a,review_sha256=b) for a,b in zip("abb","123")]
        self.assertEqual(sequence.findings(decisions,self.shots,scenes)[0]["scene"],3)
        self.assertFalse(sequence.findings(decisions,self.shots,[{}]*3))
        self.shots[-1]=dict(self.shots[1])
        self.assertEqual(sequence.findings(decisions,self.shots)[0]["scene"],3)

    def test_final_review_uses_observed_distance_instead_of_planned_image(self):
        observations = {str(n):dict(subject="Tezgâh",distance="medium",change="Kol sabit.") for n in range(1,4)}
        with patch.object(sequence,"generate",return_value=self.rows) as model:
            result = sequence.audit("ollama",self.shots,"fiction",observations)
            self.assertEqual((result[2]["observed"],result[2]["distance"]),("Kol sabit.","medium"))
            prompt = model.call_args.args[1]
            self.assertIn("Tezgâh",prompt)
            self.assertIn("medium",prompt)
            self.assertNotIn("Kettle",prompt)
            self.assertNotIn("Kabarcıklar oluşur.",prompt)
            del observations["2"]
            with self.assertRaises(ProviderUnavailable):
                sequence.audit("ollama",self.shots,"fiction",observations)
            model.assert_called_once()

    def test_linked_strokes_require_distinct_pictures_and_a_measured_turn_at_the_cut(self):
        shots = [dict(kind="diagram", piston_view=view, narration=view)
                 for view in ("intake", "compression", "power", "exhaust")]
        scenes = [dict(picture_sha256=str(i), measured_motion=dict(
            centres=[(.604,y) for y in heights], region="gold piston crown in right-hand detail"))
            for i, heights in enumerate(((.347,.439,.500),(.500,.434,.347),(.347,.434,.500),(.500,.431,.347)))]
        def check(rows, role="repeat"):
            decisions = [self.rows["1"].copy()]
            decisions.extend(dict(self.rows["2"], role=role, link="redundant") for _ in range(3))
            sequence.verify_stroke_links(decisions, shots, rows)
            return sequence.findings(decisions, shots, rows)
        self.assertEqual(check(scenes), [])
        self.assertTrue(check(scenes, "overload"))
        for bad in (dict(picture_sha256="0"), dict(measured_motion=None)):
            self.assertTrue(check([scenes[0],dict(scenes[1], **bad),*scenes[2:]]))
        for ys in ((.500,.500,.500), (.347,.440,.500), (.405,.372,.342), (.500,.310,.347)):
            changed = dict(scenes[1]["measured_motion"], centres=[(.604,y) for y in ys])
            self.assertTrue(check([scenes[0],dict(scenes[1], measured_motion=changed),*scenes[2:]]))
        shots[2]["piston_view"] = "intake"
        self.assertTrue(check(scenes))

    def test_conflicting_story_link_requires_both_exact_end_states(self):
        self.shots[1].update(motion="Bubbles rise", visible_result="Bubbles visible")
        self.shots[2].update(motion="Bubbles burst", visible_result="No bubbles")
        self.rows["3"]["link"] = "redundant"
        evidence = dict(before="Bubbles visible", after="No bubbles", reason="Kabarcıklar söndü.", outcome="new_state")
        for answer in (None, dict(evidence, before="Other"), dict(evidence, outcome="same_state"), dict(evidence, outcome="unclear"),
                       dict(evidence, before=evidence["after"], after=evidence["before"])):
            with patch.object(sequence,"generate", side_effect=[self.rows, answer]), self.assertRaises(QualityFailure):
                sequence.review_plan("ollama", self.shots, "fiction")
        with patch.object(sequence,"generate", side_effect=[self.rows, evidence]) as check:
            decision = sequence.review_plan("ollama", self.shots, "fiction")[-1]
        self.assertNotIn('"visual"', check.call_args.args[1])
        self.assertEqual(check.call_args.args[2]["properties"]["after"]["enum"], ["Bubbles visible", "No bubbles"])
        self.assertEqual(decision["link"], "continued_action")
        self.rows["3"]["role"] = "repeat"
        with patch.object(sequence,"generate", side_effect=[self.rows, evidence]):
            result = sequence.review_plan("ollama", self.shots, "fiction")
        self.assertEqual(result[-1]["role"], "change")

    def test_missing_or_malformed_decision_cannot_be_treated_as_pass(self):
        for response in ({"1":self.rows["1"]}, None, {**self.rows,"2":None},
                         {**self.rows,"2":dict(self.rows["2"],reason=" ")},
                         {**self.rows,"2":dict(self.rows["2"],link="ok")}):
            with patch.object(sequence,"generate",return_value=response), self.assertRaises(ProviderUnavailable):
                sequence.review_plan("ollama",self.shots,"fiction")
