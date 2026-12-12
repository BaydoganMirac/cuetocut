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

    def test_missing_or_malformed_decision_cannot_be_treated_as_pass(self):
        for response in ({"1":self.rows["1"]}, None, {**self.rows,"2":None},
                         {**self.rows,"2":dict(self.rows["2"],reason=" ")},
                         {**self.rows,"2":dict(self.rows["2"],link="ok")}):
            with patch.object(sequence,"generate",return_value=response), self.assertRaises(ProviderUnavailable):
                sequence.review_plan("ollama",self.shots,"fiction")
