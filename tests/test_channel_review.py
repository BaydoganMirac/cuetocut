"""Exercise audience review and channel boundaries without running an AI model."""

import unittest
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine import editorial
from cuetocut.engine.providers import ProviderUnavailable


class ChannelReviewTests(unittest.TestCase):
    def test_audience_evidence_reaches_the_draft_and_final_quality_checks(self):
        story = {"title": "Orman", "shots": [{"narration": "Kapının arkasından bir ses geldi."}]}
        audience = "Okul öncesi çocuklar"
        rule = {"kind": "channel_rule", "rule_id": "rule", "note": "Korkutucu görüntüler kullanma."}
        issue = {"scene": 1, "category": "audience", "severity": "blocking",
                 "detail": "Yüzü tehditkâr gösteren yakın kadrajı aydınlık bir kapı görüntüsüyle değiştir."}
        for preview in ((), [Path("edit.jpg")]):
            with self.subTest(rendered=bool(preview)):
                response = {"passed": True, "issues": [], "summary": "Kanal sınırı aşıldı.",
                            "channel_findings": [{key: value for key, value in issue.items() if key != "category"}]}
                with patch.object(editorial, "generate", return_value=response) as model:
                    review = editorial.critique("ollama", story, [], [rule], preview, audience=audience)
                _, prompt, schema, pictures = model.call_args.args
                self.assertIn(audience, prompt)
                self.assertIn(rule["note"], prompt)
                self.assertIn("channel_findings", schema["required"])
                self.assertEqual(list(pictures), list(preview))
                self.assertFalse(review["passed"])
                self.assertEqual(review["issues"], [{**issue, "detail": "Kanal ve hedef kitle · " + issue["detail"]}])
                self.assertEqual("channel_summary" in review, bool(preview))

        generic = {"scene": 1, "severity": "blocking", "category": "narration", "detail": "Son cümle girişle çelişiyor."}
        confirmation = {"decisions": [{"finding": 2, "confirmed": False, "sound_only": False,
                                        "explanation": "Cümleler aynı olayı anlatıyor."}]}
        earlier_review = {**review, "issues": [*review["issues"], generic]}
        with patch.object(editorial, "generate", return_value=confirmation) as model:
            checked = editorial.verify_fiction_plan("ollama", earlier_review, story, "Orman")
        available = model.call_args.args[2]["properties"]["decisions"]["items"]["properties"]["finding"]["enum"]
        self.assertEqual(available, [2])
        self.assertEqual(checked["issues"], review["issues"])
        self.assertFalse(checked["passed"])

    def test_a_boundary_requires_a_result_even_without_a_named_audience(self):
        story = {"title": "Atölye", "shots": [{"narration": "Şimdi kapağı açıyoruz."}]}
        accepted = {"passed": True, "issues": [], "summary": "Uygun."}
        preference = {"kind": "channel_rule", "rule_id": "test", "note": "Bu kanalda marka tanıtımı yapma."}
        with patch.object(editorial, "generate", return_value=accepted) as model:
            self.assertTrue(editorial.critique("ollama", story, [], [preference])["passed"])
        self.assertNotIn("channel_findings", model.call_args.args[2]["required"])

        boundary = {**preference, "is_boundary": True}
        with patch.object(editorial, "generate", return_value={"checks": []}):
            with self.assertRaisesRegex(ProviderUnavailable, "Yayın sınırı doğrulanamadı"):
                editorial.critique("ollama", story, [], [boundary])
        for outcome, passed in (("VIOLATION", False), ("COMPLIANT", True)):
            with self.subTest(outcome=outcome):
                check = {"rule": 1, "scene": 1, "outcome": outcome, "evidence": "Giriş sahnesi incelendi."}
                responses = [{"checks": [check]}, accepted] if passed else [{"checks": [check]}]
                with patch.object(editorial, "generate", side_effect=responses):
                    result = editorial.critique("ollama", story, [], [boundary], [Path("edit.jpg")])
                self.assertEqual(result["passed"], passed)
                if passed:
                    self.assertEqual(result["preference_checks"][0]["outcome"], "matches")
                else:
                    self.assertIn("Yayın sınırı karşılanmadı", result["issues"][0]["detail"])

    def test_a_missing_channel_review_does_not_clear_the_gate(self):
        story = {"title": "Atölye", "shots": [{"narration": "Şimdi kapağı açıyoruz."}]}
        without_channel_review = {"passed": True, "issues": [], "summary": "Uygun."}
        with patch.object(editorial, "generate", return_value=without_channel_review) as model:
            with self.assertRaises(ProviderUnavailable):
                editorial.critique("ollama", story, [], [], audience="Yeni başlayanlar")
        self.assertEqual(model.call_count, 2)
