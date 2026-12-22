import json
from unittest import TestCase
from unittest.mock import Mock, patch

from cuetocut.engine import editorial, finishing, providers, quality, storytelling, studio


class NarrativeTests(TestCase):
    def setUp(self):
        self.project = dict(brief="İlk satranç dersi", genre="fiction", language="tr", direct_story=True)
        self.shots = [dict(narration=line, visual="hidden direction", motion="Move", references=[])
                      for line in ("Tahtada tek taş yoktu.", "Altmış dört kare saydım.",
                                   "Dedem büyük bir kare çizdi.", "Diğer boyları da saydım.",
                                   "İki yüz dört kare vardı.", "İlk hamlemden önce bir daha baktım.")]
        self.verdict = dict(opening="tek taş yoktu", change="Altmış dört", payoff="İki yüz dört",
                            verdict="pass", scene=6, final_role="consequence", reason="İlk tahmin değişti.",
                            middle_scene=3, middle_quote=self.shots[2]["narration"],
                            final_quote=self.shots[-1]["narration"], landing="changed_action",
                            link="Çocuk ilk tahminine güvenmeyip hamlesini düşünüyor.")

    def test_listening_review_quotes_and_caches_real_text_without_visual_spoilers(self):
        narrative = {}
        judge = Mock(return_value=self.verdict)
        token = storytelling.review("codex", self.project, self.shots, judge=judge, narrative=narrative)
        self.assertEqual((narrative["turn"], narrative["payoff"]), (3,5))
        self.assertNotIn("hidden direction", judge.call_args.args[1])
        self.assertIn("middle_quote", judge.call_args.args[2]["required"])
        storytelling.review("codex", self.project, self.shots, token, judge=judge, narrative=narrative)
        judge.assert_called_once()
        draft = dict(shots=self.shots, narrative=narrative)
        text = storytelling.preview_text(draft)
        self.assertEqual(text.splitlines()[0], "Giriş")
        self.assertIn("Gelişme\nDedem", text)
        self.assertIn("Sonuç\nİki yüz dört", text)
        self.assertNotIn(narrative["link"], text)
        self.assertNotIn("Giriş", self.shots[0]["narration"])
        self.shots[2]["narration"] = "Tahtada başka bir kare belirdi."
        with self.assertRaises(providers.IncompleteReply):
            storytelling.review("codex", self.project, self.shots, token, judge=judge, narrative=narrative)

    def test_pass_is_not_enough_for_an_unfinished_story(self):
        for change, scene in [(dict(landing="unfinished"),6), (dict(landing="bare_reveal"),6),
                              (dict(link="absent"),3), (dict(final_role="detour"),6)]:
            with self.subTest(change=change), self.assertRaises(quality.QualityFailure) as error:
                storytelling.review("codex", self.project, self.shots, narrative={},
                                    judge=Mock(return_value=dict(self.verdict, **change)))
            issue = json.loads(str(error.exception))[0]
            self.assertEqual((issue["category"], issue["scene"], issue["rebuild_story"]),
                             ("story_arc", scene, True))

    def test_a_number_or_cut_off_clause_needs_a_consequence_but_respect_a_requested_ending(self):
        for last in ("Tam iki yüz dört!", "204", "Bu yüzden tahtaya baktım ve"):
            self.shots[-1]["narration"] = last
            verdict = dict(self.verdict, final_quote=last, landing="result")
            with self.assertRaises(quality.QualityFailure):
                storytelling.review("codex", self.project, self.shots, narrative={}, judge=Mock(return_value=verdict))
            requested = dict(self.project, brief="Şu sözle bitir " + last)
            storytelling.review("codex", requested, self.shots, narrative={},
                                judge=Mock(return_value=dict(verdict, landing="requested")))

    def test_no_invented_middle_or_claimed_ending(self):
        for changes in (dict(middle_scene=1),dict(middle_scene=6),dict(middle_scene=True),
                        dict(middle_quote="Bunu hiç söylemedim."),dict(final_quote="Başka cümle.")):
            with self.subTest(changes=changes), self.assertRaises(providers.IncompleteReply):
                storytelling.review("codex", self.project, self.shots, narrative={},
                                    judge=Mock(return_value=dict(self.verdict, **changes)))

    def test_stage_roles_and_image_retry_keep_the_approved_performance(self):
        arc = dict(turn="Bir kare daha", ending="reflect", last_image="Piyon")
        original = dict(shots=self.shots, arc=arc, narrative=dict(turn=3,payoff=5))
        changed = dict(shots=[dict(s) for s in self.shots], arc=dict(arc))
        editorial.preserve_visual_retry(original, changed, json.dumps([dict(scene=2, category="visual")]))
        with patch.object(studio.scene_route, "choose", return_value="catalog"):
            score = studio.plan(self.project, changed)
        self.assertEqual([b["story_stage"] for b in score], ["Giriş"]*2 + ["Gelişme"]*2 + ["Sonuç"]*2)
        self.assertEqual(score[2]["turn"], arc["turn"])
        self.assertEqual(score[-1]["closing"]["last_image"], "Piyon")
        self.assertEqual(storytelling.stages(3,dict(turn=2,payoff=2)),["Giriş","Gelişme","Sonuç"])

    def test_program_error_preserves_reviewed_speech_only_for_picture_failures(self):
        original = dict(shots=self.shots)
        stamp = editorial.plan_stamp(original, [], "")
        self.shots[0].update(motion_take=1, drawing_review="retry")
        self.assertEqual(stamp,editorial.plan_stamp(original, [], ""))
        for issue in ("webgl · error", "three_code · error", None, "plan_duration"):
            changed = dict(shots=[dict(s, narration="") for s in self.shots])
            editorial.preserve_visual_retry(original, changed, issue)
            self.assertEqual(bool(changed["shots"][0]["narration"]), issue in ("webgl · error", "three_code · error"))

    def test_release_uses_real_speech_and_respects_deliberate_loops(self):
        with patch.object(finishing, "speech_end", return_value=2):
            self.assertEqual(finishing.release_frames("reflect", {0:"voice"}, 55, 60, narrative=True),28)
            self.assertEqual(finishing.release_frames("reflect", {0:"voice"}, 55, 6, narrative=True),6)
            self.assertEqual(finishing.release_frames("loop", {0:"voice"}, 55, 60, narrative=True),0)

    def test_writing_brief_fits_the_format_and_duration(self):
        self.assertIn("last sentence", storytelling.narrative_brief(15,"fiction","Kayıp yüzük"))
        self.assertIn("Never invent", storytelling.narrative_brief(30,"factual","Işık"))
        self.assertIn("requested count", storytelling.narrative_brief(30,"factual","Üç ipucu"))

    def test_explanation_checks_every_middle_line_and_rechecks_incomplete_cache(self):
        project = dict(self.project, genre="factual")
        rows = [dict(quote=s["narration"], effect=self.verdict["link"], role="advances")
                for s in self.shots[1:-1]]
        proof = dict(first=3, evidence=[s["narration"] for s in self.shots[2:4]],
                     reason=self.verdict["link"], verdict="explicit")
        def evaluate(provider, prompt, schema, **kwargs):
            return proof if "evidence" in schema["properties"] else judge.return_value
        judge = Mock(side_effect=evaluate, return_value=dict(self.verdict, bridges=rows))
        trace = {}
        def listen(stamp=None):
            return storytelling.review("codex", project, self.shots, stamp, judge=judge, narrative=trace)
        stamp = listen()
        self.assertEqual(trace["bridges"], rows)
        with patch.object(studio.scene_route, "choose", return_value="catalog"):
            score = studio.plan(project, dict(shots=self.shots, narrative=trace,
                                arc=dict(turn="other", ending="resolve", last_image="end")))
        self.assertEqual(score[2]["turn"], trace["link"])
        self.assertEqual(score[4]["effect"], rows[-1]["effect"])
        self.assertNotIn("effect", score[0])
        self.assertNotIn("effect", score[-1])
        self.assertEqual(stamp, listen(stamp))
        self.assertEqual(judge.call_count, 2)
        self.assertNotIn("hidden direction",judge.call_args.args[1])
        trace.pop("bridges")
        self.assertEqual(stamp, listen(stamp))
        self.assertEqual(judge.call_count, 4)
        trace.pop("explanation")
        self.assertEqual(stamp, listen(stamp))
        self.assertEqual(judge.call_count, 6)
        for decision in ("inferred","tangent"):
            proof["verdict"] = decision
            with self.assertRaises(quality.QualityFailure) as failure:
                listen()
            issue = json.loads(str(failure.exception))[0]
            self.assertTrue(issue["rebuild_story"])
            self.assertEqual(issue["scene"],3)
        proof.update(verdict="explicit", evidence=[self.shots[i]["narration"] for i in (2,4)])
        with self.assertRaises(providers.IncompleteReply):
            listen()
        proof.update(verdict="not_applicable", evidence=[self.shots[2]["narration"]])
        listen()
        for bad in [rows[:-1], rows[::-1], [dict(rows[0], effect=" "), *rows[1:]]]:
            judge.return_value = dict(self.verdict, bridges=bad)
            with self.assertRaises(providers.IncompleteReply):
                listen()
        for role in ("gap", "repeat", "detour"):
            judge.return_value = dict(self.verdict, bridges=[*rows[:-1],dict(rows[-1], role=role)])
            with self.assertRaises(quality.QualityFailure) as failure:
                listen()
            issue = json.loads(str(failure.exception))[0]
            self.assertEqual(issue["scene"], 5)
            self.assertEqual(bool(issue.get("rebuild_story")), role == "detour")

    def test_explicit_list_may_have_independent_items(self):
        judge = Mock(return_value=self.verdict)
        project = dict(self.project, genre="factual", brief="Üç ipucu")
        storytelling.review("codex", project, self.shots, judge=judge, narrative={})
        self.assertNotIn("bridges", judge.call_args.args[2]["properties"])
