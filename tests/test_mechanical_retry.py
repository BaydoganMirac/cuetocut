import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from cuetocut.engine import mechanical_retry as retry, metrics, workshop
from cuetocut.engine.production import AssemblyRetake
from production_runner import LocalProduction


class MechanicalRetryTests(TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(TemporaryDirectory()))
        self.job = dict(id="one", project="film", topic="Turbo", preferences=[{"note": "rule"}])

    def test_identity_changes_on_edits_but_not_job_id(self):
        def key(**changes):
            return retry.identity(dict(self.job, **changes), "codex", "1", "profile")
        self.assertEqual(key(), key(id="two"))
        for change in (dict(topic="New"), dict(project="other"), dict(preferences=[])):
            self.assertNotEqual(key(), key(**change))
        self.assertNotEqual(key(), retry.identity(self.job, "codex", "1", "new profile"))

    def test_progress_only_moves_back_on_explicit_repair_and_clears_old_error(self):
        status = self.cache / "status.json"
        worker = LocalProduction({}, self.cache, status)
        with patch("cuetocut.storage.require_space"):
            worker.notify("Sahne 1 · Hareket ve anlatım kontrolü", 36)
            worker.notify("Sahne 2 · Blender ile özgün 3B çekim", 35)
            self.assertEqual(json.loads(status.read_text("utf8"))["progress"], 36)
            worker.report("Sahne 2", category="visual")
            worker.notify("Yalnızca eksik çekimler yenileniyor", 24, retry=True)
            self.assertEqual(json.loads(status.read_text("utf8"))["progress"], 24)
            worker.notify("Sahne 2", 35)
            result = json.loads(status.read_text("utf8"))
            self.assertIsNone(result["error"])
            self.assertIn("visual", result["quality_findings"])

    def test_mid_shot_failure_keeps_the_reviewed_assembly(self):
        problem = AssemblyRetake(3, "The shaft is obscured.", "f" * 24)
        self.assertEqual(problem.target, dict(model="f" * 24, scenes=[3]))

    def test_resume_layout_after_interruption_only_measures_missing_or_changed_shots(self):
        from cuetocut.engine import editorial
        region = dict(label="none", top=0, bottom=0)
        row = dict(subject="wheel", actor_scale="other", distance="close", before="still",
                   after="moving", risk="none", missing_sample=0,
                   focus=dict.fromkeys(("face", "part", "graphic", "front", "rear"), region))
        first, second = [self.cache / f"shot-{i}.jpg" for i in (1, 2)]
        first.write_bytes(b"first")
        second.write_bytes(b"second")
        progress = []
        def inspect():
            return editorial.observe_cut("codex", self.cache, 2, protect_text=True, layout_cache=self.cache,
                                         progress=lambda n, total, cached: progress.append((n, cached)))
        with (patch.object(workshop.director, "codex_model", return_value="test"),
              patch.object(editorial, "generate", side_effect=[row, RuntimeError("stopped"), row, row, row]) as call):
            with self.assertRaisesRegex(RuntimeError, "stopped"):
                inspect()
            self.assertEqual(inspect(), {"1": row, "2": row})
            self.assertEqual(progress[-2:], [(1, True), (2, False)])
            first.write_bytes(b"different")
            inspect()
            self.assertEqual(progress[-2:], [(1, False), (2, True)])
            (self.cache / "mechanical-layout-2.json").write_text("broken")
            inspect()
            self.assertEqual(progress[-2:], [(1, True), (2, False)])
            self.assertEqual(call.call_count, 5)

    def test_recovery_checks_every_file(self):
        for kind in ("sources", "plan"):
            (self.cache / f"old-{kind}.json").write_text("{}")
        retry.remember(self.cache, "key", "old", [{"action": "move"}])
        self.assertEqual(retry.load(self.cache, "key")["id"], "old")
        self.assertIsNone(retry.load(self.cache, "other"))
        (self.cache / "old-plan.json").write_text('{"changed":true}')
        self.assertIsNone(retry.load(self.cache, "key"))

    def test_only_visual_blocks_on_one_verified_model(self):
        key = "b" * 24
        media = [dict(camera=dict(scene_id=key, assembly="bike", index=i)) for i in range(8)]
        issues = [dict(scene=n, category="visual", severity="blocking") for n in (4, 1)]
        self.assertEqual(retry.requested(media, issues), dict(model=key, scenes=[1, 4]))
        for change in (dict(category="audience"), dict(scene=0), dict(scene=10), dict(category="sound")):
            self.assertIsNone(retry.requested(media, issues+[dict(issues[0], **change)]))
        self.assertIsNone(retry.requested(media, [dict(issues[0], scene=i) for i in range(1, 9)]))
        media[1]["camera"]["scene_id"] = "../other"
        self.assertIsNone(retry.requested(media, issues))

    def test_estimate_counts_selected_renders_and_whole_edit(self):
        labels = [("Senaryo ve çekim planı", 72), ("Mekanik çekim", 124),
                  ("Sahne 1 · Blender", 161), ("Sahne 1 · Hareket", 23), ("Sahne 2 · Blender", 185),
                  ("Sahne 4 · Blender", 131), ("Sahne 4 · Hareket", 26),
                  ("Ses ve kurgu", 81), ("Teknik ve görsel kalite kontrolü", 52)]
        tracker = Mock(attempts=[{}], since=0)
        tracker.stages = [dict(stage=label, attempt=1, elapsed_ms=seconds*1000) for label,seconds in labels]
        self.assertEqual(metrics.Measurements.retry_seconds(tracker, [1,4]), 598)

    def test_retake_reuses_six_approved_takes_and_still_screens_the_entire_cut(self):
        views = "wheel_reveal turbine shaft compressor lag intake combustion return".split()
        takes = [dict(scene=i+1, view=v, yaw=0, pitch=0, scale=100) for i, v in enumerate(views)]
        original = dict(use=True, paint="red", turbo=True, takes=takes)
        score = [dict(frames=120, narration="A bike.") for _ in takes]
        previous = workshop.plan_from(original, score)
        model = "a"*24
        sheet = self.cache / f"assembly-{model}.jpg"
        sheet.write_bytes(b"shot proof")
        passed = dict(approved=True, repair="none", scenes=[], reason="All visible")
        receipt = dict(selection=original, review=passed, digest=workshop.digest(previous, sheet))
        sheet.with_suffix(".json").write_text(json.dumps(receipt))
        project = dict(construct_scene=True, brief="motorcycle turbo", mechanical_retake=dict(model=model, scenes=[1,4]))
        changes = dict(original, paint="blue", takes=[dict(take, yaw=7) for take in takes])
        with (patch.object(workshop.director, "codex_model", return_value="test"),
              patch.object(workshop.director, "codex_json", side_effect=[changes, passed]) as director,
              patch.object(workshop, "preview", side_effect=lambda cache, plan, path: path.write_bytes(b"new"))):
            graph, _ = workshop.build(self.cache, project, score, [], Mock(), "show inlet")
            self.assertEqual(director.call_count, 2)
            self.assertEqual(graph["assembly"]["paint"], "red")
            new = graph["assembly"]["takes"]
            self.assertEqual([i+1 for i, pair in enumerate(zip(new, previous["takes"])) if pair[0] != pair[1]], [1, 4])
            def encode(*args, cwd):
                (cwd / "take.mp4").write_bytes(b"take")
            metadata = dict(streams=[dict(width=1080, height=1920, nb_frames="120")])
            with (patch.object(workshop, "shoot") as shoot,
                  patch.object(workshop, "ff", side_effect=encode),
                  patch.object(workshop, "probe", return_value=metadata)):
                for i in range(8):
                    workshop.render(self.cache, previous, i, 120)
                self.assertEqual(shoot.call_count, 8)
                shoot.reset_mock()
                for i in range(8):
                    workshop.render(self.cache, graph["assembly"], i, 120)
                self.assertEqual([call.args[2] for call in shoot.call_args_list], [[0], [3]])
            sheet.write_bytes(b"corrupt")
            with self.assertRaises(RuntimeError):
                workshop.build(self.cache, project, score, [], Mock(), "show inlet")
