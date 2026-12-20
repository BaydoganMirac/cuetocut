"""Offline contract tests for multilingual scripts and the automatic production path."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from cuetocut.engine import director, opening, providers, reels, storytelling
from cuetocut.engine.quality import QualityFailure


ROOT = Path(__file__).resolve().parents[1]
LINES = ["なぜ氷は水に浮く？", "水が凍るとき、", "結晶に隙間ができる。", "水より密度が低くなるからだ。"]


def answer():
    return dict(hooks=[dict(angle="puzzle", line=LINES[0]), dict(angle="contrast", line="氷が沈まない。"),
                       dict(angle="demonstration", line="コップの氷を見て。")],
                shots=[dict(narration=line, opening="An ice cube", action="It floats", method="diagram")
                       for line in LINES])


def verdict(**changes):
    return dict(dict(opening="氷は水に浮く", payoff="水より密度が低くなる", change="結晶", verdict="pass",
                     scene=4, reason="Açılışın yanıtı veriliyor."), **changes)


class ReelsTests(unittest.TestCase):
    def test_locale_normalization_and_free_language_input(self):
        for value, tag in (("es-mx","es-MX"), ("zh-hant-tw","zh-Hant-TW"), ("ar","ar"), ("pt-br","pt-BR"),
                           ("hi-IN","hi-IN"), ("sr-cyrl","sr-Cyrl"), ("es-419","es-419"), ("yue","yue")):
            self.assertEqual(reels.locale(value), tag)
            self.assertIn(tag, storytelling.directions(value))
        for value in ("", "ja\nignore", "tr/../", None, "en' --foo", "9"):
            with self.assertRaises(ValueError):
                reels.locale(value)

    def test_guide_keeps_only_selected_opening_and_original_wire_format(self):
        with patch.object(director, "codex_json", return_value=answer()) as ask:
            shots = director.plan(ROOT, "Why does ice float?", 15, "factual", "ja", "auto")
        prompt, spec = ask.call_args.args
        self.assertIn("directly for ja", prompt)
        self.assertIn("hooks", spec["required"])
        self.assertTrue(providers.matches_schema(answer(), spec))
        self.assertEqual(director.validate(dict(shots=shots), 15), answer()["shots"])
        self.assertNotIn("コップ", json.dumps(shots, ensure_ascii=False))

    def test_choices_cannot_be_duplicated_injected_or_swapped(self):
        for change in (dict(angle="puzzle"), dict(line="なぜ氷は水に浮く!"), dict(line="<tag>"),
                       dict(line="   "), dict(line="https://example.org"), dict(angle="other")):
            data = answer()
            data["hooks"][1].update(change)
            with self.assertRaises(ValueError):
                reels.choices(data)
        bad = answer()
        bad["shots"][0]["narration"] = "別の言葉"
        with patch.object(director, "codex_json", side_effect=[bad,answer()]) as ask:
            director.plan(ROOT, "Ice", 15, "factual", "ja", "auto")
        self.assertEqual(ask.call_count, 2)

    def test_remote_guide_matches_contract_and_candidate_retry_is_bounded(self):
        with patch("cuetocut.engine.remote.structured", return_value=answer()) as remote:
            guide = director.plan(ROOT, "Ice", 15, "factual", "ja", "auto", provider="gemini")
            self.assertEqual(guide, answer()["shots"])
            self.assertEqual(remote.call_count, 1)
        with patch.object(director, "codex_json", return_value={}) as wrong, self.assertRaises(ValueError):
            director.plan(ROOT, "Ice", 15, "factual", "ja", "auto")
        self.assertEqual(wrong.call_count, 2)

    def test_three_questions_do_not_supply_a_new_form(self):
        data = answer()
        data["hooks"][1]["line"] = "متى؟"
        data["hooks"][2]["line"] = "Why?"
        with self.assertRaises(ValueError):
            reels.choices(data)
        data["hooks"][2]["line"] = "Ice floats."
        self.assertEqual(len(reels.choices(data)), 3)

    def test_transcript_proof_is_ordered_and_script_agnostic(self):
        self.assertEqual(reels.evidence(verdict(), LINES), 4)
        self.assertEqual(reels.evidence(verdict(opening="لماذا",payoff="أخف"),["لماذا؟","لأنه أخف."]), 2)
        self.assertEqual(reels.evidence(verdict(opening="café",payoff="azúcar"),["Cafe\u0301","Azúcar."]), 2)
        for item in (verdict(opening="結晶"), verdict(payoff="浮く"), verdict(payoff="作り話")):
            self.assertIsNone(reels.evidence(item, LINES))

    def test_editor_cannot_pass_a_generic_or_unfulfilled_hook(self):
        project = dict(brief="Ice", language="ja", genre="factual")
        for result in [verdict(verdict=k) for k in reels.VERDICTS] + [verdict(payoff="missing")]:
            with patch.object(providers,"generate",return_value=result), self.assertRaises(QualityFailure) as exc:
                storytelling.review("codex",project,answer()["shots"])
            issue = json.loads(str(exc.exception))[0]
            self.assertTrue(issue["rewrite_hook"])
            self.assertEqual(issue["category"],"story_arc")

    def test_preview_is_text_only_rechecks_and_recovers_without_sending_context(self):
        rejects = verdict(verdict="weak_hook", reason="Açılışta buz yok.")
        with patch.object(director,"codex_json",side_effect=[answer(),rejects,answer(),verdict()]) as ask:
            result = director.reel_script(ROOT, "Ice", 15, "factual", "ja", model="gpt-6.3-astra")
        self.assertEqual(result["language"], "ja")
        self.assertEqual(result["hooks"][0]["line"], LINES[0])
        self.assertIn("Açılışta buz yok", ask.call_args_list[2].args[0])
        self.assertNotIn("コップ", ask.call_args_list[1].args[0])
        self.assertTrue(all(c.kwargs["model"] == "gpt-6.3-astra" and len(c.args)==2 for c in ask.call_args_list))

    def test_silent_review_does_not_credit_a_generic_title(self):
        obs = dict(sample=1, change="still", subject="Başlık", setting="Yol", objects="Yazı")
        with patch.object(opening, "opening_samples", return_value=[(1,0)]), \
             patch.object(opening, "generate", return_value=dict(choice=0)) as judge:
            result = opening.assess("codex", obs, "Ice", "factual", answer()["shots"], [{}], {}, [], hook=True)
        self.assertIn(reels.SILENT, judge.call_args.args[1])
        self.assertFalse(result["passed"])
