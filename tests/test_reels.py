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


def preview(draft):
    lines = [s["narration"] for s in draft["shots"]]
    return dict(draft, arc=dict(promise=lines[0], turn=lines[1], answer=lines[-1],
                                last_image=draft["shots"][-1]["opening"], ending="resolve"))


class ReelsTests(unittest.TestCase):
    def paired(self):
        hooks = [dict(angle="contrast", line="Bu kapı hep açık.", next_line="Yine de içeri kimse giremiyor."),
                 dict(angle="story", line="Anahtarı kim aldı?", next_line="Kilit hâlâ yerinde."),
                 dict(angle="puzzle", line="Kapı mı, ayna mı?", next_line="Kola biraz yaklaş.")]
        lines = [hooks[0]["line"], hooks[0]["next_line"], "Yerdeki gölgeye bak.", "Kapı duvara çizilmiş."]
        return dict(hooks=hooks, shots=[dict(narration=line,opening="Door",action="A hand moves.",
                                            method="diagram") for line in lines])

    def test_spoken_setup_guides_both_turkish_hook_calls_except_lists_and_fiction(self):
        for topic,genre,expected in (("Kapı nasıl açılır?", "factual", True),
                                     ("Üç ipucu", "factual", False), ("Kapı", "fiction", False)):
            with patch.object(director,"codex_json",side_effect=[dict(hooks=self.paired()["hooks"]),
                                                                 dict(shots=self.paired()["shots"])]) as ask:
                director.plan(ROOT,topic,15,genre,"tr","auto")
            self.assertEqual("ilk iki cümlede duyur" in ask.call_args_list[0].args[0],expected)
            self.assertEqual("olası son anı" in ask.call_args_list[1].args[0],expected)

    def test_turkish_skill_and_schema_are_scoped_to_the_language(self):
        for lang in ("tr", "tr-TR", "TR-cy"):
            payloads = [dict(hooks=self.paired()["hooks"]), dict(shots=self.paired()["shots"])]
            with patch.object(director, "codex_json", side_effect=payloads) as ask:
                shots = director.plan(ROOT, "Kapı", 15, "fiction", lang, "auto")
            self.assertEqual(shots, self.paired()["shots"])
            text, spec = ask.call_args_list[0].args
            self.assertIn(storytelling.guidance(storytelling.TURKISH, ROOT), text)
            self.assertIn("next_line", spec["properties"]["hooks"]["items"]["required"])
            self.assertNotIn("hooks", ask.call_args.args[1]["properties"])
            self.assertTrue(all("next_line" not in s for s in shots))
        self.assertNotIn("İlk nefeste", storytelling.directions("en"))
        self.assertNotIn("İlk nefeste", storytelling.directions("ar-EG"))

    def test_pairs_are_copied_together_and_alternatives_are_checked(self):
        for text in ("Tek başına başka söz.", " ", self.paired()["hooks"][0]["line"], "http://a", None):
            data = self.paired()
            data["hooks"][0]["next_line"] = text
            with self.assertRaises(ValueError):
                reels.choices(data, "tr")
        data = self.paired()
        data["hooks"][2]["next_line"] = "<script>"
        with self.assertRaises(ValueError):
            reels.choices(data, "tr")
        self.assertEqual(reels.choices(self.paired(), "tr"), self.paired()["hooks"])

    def test_turkish_listener_demands_evidence_from_the_second_line(self):
        project = dict(brief="Kapı",language="tr",genre="fiction")
        shots = self.paired()["shots"]
        ok = verdict(opening="kapı hep açık",change="kimse giremiyor",payoff="duvara çizilmiş")
        with patch.object(providers,"generate",return_value=ok) as ask:
            stamp = storytelling.review("codex",project,shots)
            self.assertNotIn("Anahtarı kim aldı?",ask.call_args.args[1])
            self.assertIn("tahmini hece",ask.call_args.args[1])
            shots[1],shots[2] = shots[2],shots[1]
            with self.assertRaises(QualityFailure) as failure:
                storytelling.review("codex",project,shots,stamp)
            self.assertTrue(json.loads(str(failure.exception))[0]["rewrite_hook"])

    def test_first_breath_is_an_estimate_not_a_word_limit(self):
        self.assertEqual(reels.first_breath("İki ışık! Peki nasıl?"),4)
        self.assertEqual(reels.first_breath("Bu yanardağın ağzını soğuyup katılaşan lav tıkıyor."),19)
        self.assertEqual(reels.first_breath("Kâğıt suda."),4)

    def test_failed_pair_rewrites_both_scenes_in_preview(self):
        end = dict(final_quote="Kapı duvara çizilmiş.", final_role="answer", middle_scene=3,
                   middle_quote="Yerdeki gölgeye bak.", link="Gölge çizimi ele veriyor.", landing="new_understanding")
        bad = verdict(verdict="missing_link", scene=2, reason="İkinci söz ilkini unutuyor.", **end)
        ok = verdict(opening="kapı hep açık",change="kimse giremiyor",payoff="duvara çizilmiş", **end)
        responses = [dict(hooks=self.paired()["hooks"]),preview(dict(shots=self.paired()["shots"]))]
        with patch.object(director,"codex_json",side_effect=[*responses,bad,*responses,ok]) as ask:
            draft = director.reel_script(ROOT, "Kapı", 15, "fiction", "tr")
        self.assertIn(bad["reason"], ask.call_args_list[3].args[0])
        self.assertEqual(draft["hooks"][0]["next_line"],draft["shots"][1]["narration"])

    def test_author_order_and_angle_labels_are_hidden_from_selector(self):
        hooks = self.paired()["hooks"]
        def propose(rows):
            return reels.propose_pairs(lambda text, spec: {"hooks":rows}, {"language":"tr"}, "")
        candidates = propose(hooks)
        self.assertEqual(candidates,propose(hooks[::-1]))
        prompt = reels.pair_prompt(candidates)
        for hook in hooks:
            self.assertIn(hook["line"], prompt)
            self.assertNotIn(hook["angle"], prompt)
        other = self.paired()["shots"]
        other[0]["narration"] = hooks[1]["line"]
        with self.assertRaises(ValueError):
            reels.selected_pairs(candidates, dict(shots=other))
        other[1]["narration"] = hooks[1]["next_line"]
        self.assertEqual(reels.selected_pairs(candidates,dict(shots=other))[0],hooks[1])

    def test_turkish_case_preserves_dotted_and_dotless_vowels(self):
        lines = ["İçeride ne var?", "Işık sızıyor.", "İki delik var."]
        self.assertEqual(reels.evidence(verdict(opening="içeride", change="ışık", payoff="iki"),lines,"tr"),3)
        self.assertIsNone(reels.evidence(verdict(opening="içeride", change="işık", payoff="iki"),lines,"tr"))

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
        end = dict(final_quote=LINES[-1], final_role="answer", middle_scene=3, middle_quote=LINES[2],
                   link="Boşluklar yoğunluğu düşürüyor.", landing="result",
                   bridges=[dict(quote=line, effect="Boşluklar yoğunluğu düşürüyor.", role="advances")
                            for line in LINES[1:-1]])
        rejects = verdict(verdict="weak_hook", reason="Açılışta buz yok.", **end)
        proof = dict(first=3, evidence=LINES[2:], verdict="explicit", reason=end["link"])
        replies = [preview(answer()), rejects, preview(answer()), verdict(**end), proof]
        with patch.object(director,"codex_json",side_effect=replies) as ask:
            result = director.reel_script(ROOT, "Ice", 15, "factual", "ja", model="gpt-6.3-astra")
        self.assertEqual(result["arc"]["answer"], LINES[-1])
        self.assertNotIn("last_image", ask.call_args_list[1].args[0])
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
