import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine import director, editorial, providers, storytelling
from cuetocut.engine.quality import QualityFailure


class StoryTests(unittest.TestCase):
    def setUp(self):
        self.project = dict(brief="Bir buluş", language="tr", genre="factual", channel="private-profile")
        self.shots = [dict(narration=t, visual="hidden-spoiler", references=["secret"])
                      for t in ("Neden?", "İp gerildi.", "Düğüm çözüldü.", "Kapı açıldı.")]
        self.ok = dict(opening="Neden?", change="İp gerildi.", payoff="Kapı", verdict="pass", scene=4, reason="Bağ açık.")

    def test_installed_skills_are_required_and_used_in_planning(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "paketi"):
            storytelling.directions("en", Path(tmp))
        shots = [dict(s, opening="A door", action="It opens", method="diagram")
                 for s in self.shots]
        for shot in shots:
            del shot["visual"], shot["references"]
        hooks = [dict(angle="puzzle", line="Neden?", next_line="İp gerildi."),
                 dict(angle="story", line="Kilit nerede?", next_line="İp koptu."),
                 dict(angle="contrast", line="İp gevşek.", next_line="Düğüm yine de duruyor.")]
        with patch.object(director, "codex_json", side_effect=[{"hooks":hooks},{"shots":shots}]) as ask:
            director.plan(root, "Bir buluş", 15, "factual", "tr", "auto")
        prompt = ask.call_args.args[0]
        for name in storytelling.WRITING + storytelling.VISUALS:
            self.assertIn(storytelling.guidance([name]).strip(), prompt)
        self.assertNotIn("Doğal Türkçe", storytelling.directions("en"))
        self.assertEqual(storytelling.directions("tr"), storytelling.directions("tr", root))

    def test_editor_hears_no_visual_spoilers_or_profile_and_rechecks_changed_copy(self):
        with patch.object(providers, "generate", return_value=self.ok) as ask:
            run = lambda stamp: storytelling.review("codex", self.project, self.shots, stamp)
            stamp = run(None)
            self.assertEqual(stamp, run(stamp))
            ask.assert_called_once()
            prompt = ask.call_args.args[1]
            for private in ("hidden-spoiler", "secret", "private-profile"):
                self.assertNotIn(private, prompt)
            self.shots.reverse()
            ask.return_value = dict(self.ok, opening="Kapı", change="Düğüm", payoff="Neden?")
            self.assertNotEqual(stamp, run(stamp))
            self.assertEqual(ask.call_count, 2)

    def test_bad_verdict_or_absent_evidence_never_passes(self):
        for changes in (dict(verdict="repeat"), dict(verdict="missing_link"), dict(payoff="absent")):
            with patch.object(providers, "generate", return_value=dict(self.ok, **changes)), self.assertRaises(QualityFailure) as failure:
                storytelling.review("ollama", self.project, self.shots)
            issue = json.loads(str(failure.exception))[0]
            self.assertEqual((issue["scene"], issue["category"]), (4, "story_arc"))
        for changes in (dict(scene=True), dict(scene=5), dict(reason=" "), dict(verdict="unknown")):
            with patch.object(providers, "generate", return_value=dict(self.ok, **changes)), self.assertRaises(providers.IncompleteReply):
                storytelling.review("gemini", self.project, self.shots)

    def test_repeated_sentence_blocks_without_network(self):
        self.shots[1]["narration"] = "Suyun içinde bir taş vardı."
        self.shots[2]["narration"] = "Suyun içinde bir taş vardı!"
        with patch.object(providers, "generate", side_effect=AssertionError), self.assertRaises(QualityFailure) as error:
            storytelling.review("claude", self.project, self.shots)
        self.assertEqual(json.loads(str(error.exception))[0]["scene"], 3)

    def test_whole_script_repair_can_replace_a_rejected_guide(self):
        project = dict(self.project, genre="fiction", style="gouache", device_draft=True,
                       target_seconds=15, motion=8, scene_guide=self.shots)
        fresh = dict(title="Kilit", style="gouache", shots=[
            dict(visual="Key", motion="It turns", visible_result="Open", action_cue="", narration="Yeni söz.",
                 reference_shot=0, motion_value=2, transition="cut", sound="none") for _ in self.shots])
        issues = [json.dumps([dict(category="story_arc", scene=2, detail="Bağ eksik")])]
        with patch.object(editorial, "generate", return_value=fresh) as writer:
            rejected = dict(fresh, subject="A brass lock",
                            shots=[dict(s, narration="Eski söz.") for s in fresh["shots"]])
            result = editorial.plan("ollama", project, {}, [], [], failures=issues, candidate=rejected)
        self.assertIn("Rewrite the whole passage", writer.call_args.args[1])
        self.assertEqual(result["shots"][0]["narration"], "Yeni söz.")

    def test_worker_sends_a_broken_story_back_before_synthesis_and_protects_supplied_lines(self):
        from cuetocut.engine import production
        from production_runner import LocalProduction
        for fixed in (False, True):
            with self.subTest(fixed=fixed), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                job = dict(kind="produce", id="job", workspace="test", project_id="project", provider="ollama",
                           elapsed=0, started=time.time())
                local = LocalProduction(job, root, root / "status.json")
                project = dict(self.project, genre="fiction", device_draft=True, motion=0)
                if fixed:
                    project["provided_narration"] = [s["narration"] for s in self.shots]
                local.inputs = lambda: (project, {}, [], [], None, [])
                rejected = dict(self.ok, verdict="missing_link", reason="Kilit nereden geldi?")
                with (patch.object(production.config, "project_dir", return_value=root),
                      patch("cuetocut.storage.require_space"),
                      patch.object(production, "turkish_narrator", return_value="ema"),
                      patch.object(editorial, "plan", side_effect=[dict(shots=self.shots), StopIteration]) as write,
                      patch.object(editorial, "complete_scene_motion", return_value=False),
                      patch.object(editorial, "repair_shot_directions", return_value=False),
                      patch.object(editorial, "repair_narration_language", return_value=False),
                      patch.object(providers, "generate", return_value=rejected) as judge,
                      patch.object(editorial, "critique", side_effect=StopIteration) as critique,
                      patch.object(production, "make_media", side_effect=AssertionError) as render,
                      self.assertRaises(StopIteration)):
                    production.produce(job, local)
                render.assert_not_called()
                if fixed:
                    judge.assert_not_called()
                    critique.assert_called_once()
                    write.assert_called_once()
                else:
                    judge.assert_called_once()
                    critique.assert_not_called()
                    self.assertEqual(write.call_count, 2)
                    self.assertIn("Kilit nereden geldi?", write.call_args.args[7][-1])
