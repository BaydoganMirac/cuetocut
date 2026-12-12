"""Regression tests using archived shot descriptions and measured timelines. No model or render."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuetocut_client import latest_measurements
from production_runner import release_checks, save
from sahnevi.engine import editorial, metrics, quality
from sahnevi.engine.providers import ProviderUnavailable


class EvidenceTests(unittest.TestCase):
    def test_unprompted_observer_flags_the_change_from_miniature_to_full_size(self):
        rows = {
            "1": dict(subject="Tezgahta insan elinden küçük figür", before="Teker hareket ediyor",
                      after="Teker kenarda", actor_scale="miniature", risk="none"),
            "2": dict(subject="Aynı usta insan boyunda", before="Aynı masa", after="Usta gülümsüyor", actor_scale="person", risk="none"),
        }
        with patch.object(editorial, "generate", side_effect=list(rows.values())) as generate:
            evidence = editorial.observe_cut("ollama", Path("clean"), 2)
        args = generate.call_args.args
        self.assertEqual(args[3], [Path("clean/shot-2.jpg")])
        self.assertEqual([call.kwargs["keep_alive"] for call in generate.call_args_list], [30, 0])
        self.assertNotIn("usta", args[1].lower())
        review = {"passed": True, "issues": []}
        editorial.apply_observations(review, evidence, [{"show_character": True}] * 2)
        self.assertFalse(review["passed"])
        self.assertEqual(review["issues"][0]["category"], "continuity")
        self.assertEqual(review["issues"][0]["scene"], 2)
        separate = {"passed": True, "issues": []}
        editorial.apply_observations(separate, evidence, [{"show_character": True}, {"show_character": False}])
        self.assertTrue(separate["passed"])

    def test_missing_or_malformed_observation_cannot_approve_a_shot(self):
        for response in (None, {}, {"1": {"risk": "none"}}, {"2": None}):
            with self.subTest(response=response), patch.object(editorial, "generate", return_value=response):
                with self.assertRaises(ProviderUnavailable):
                    editorial.observe_cut("ollama", Path("clean"), 1)

    def test_unclear_contact_needs_evidence_when_the_script_requires_an_action(self):
        result = dict(passed=True, issues=[])
        row = dict(subject="El", before="Teker yuvarlanıyor", after="Teker görünmüyor", risk="unclear")
        editorial.apply_observations(result, {"1": row, "2": row}, [{}, {"action_cue": "yakaladı"}])
        self.assertEqual([item["scene"] for item in result["issues"]], [2])
        self.assertFalse(result["passed"])

    def test_three_second_hold_in_five_seconds_is_not_a_continuous_opening_action(self):
        source = {"video": True, "can_retake_motion": True}
        for measurement in ({"tail_hold": 3}, {"internal_hold": (1, 4)}, {"initial_hold": 2}):
            with self.subTest(measurement=measurement), patch.object(
                quality, "picture_motion", return_value={"changed_frames": 18, "tail_hold": 0, **measurement}
            ):
                with self.assertRaises(quality.MotionRetake) as raised:
                    quality.check_edited_motion({"kind": "illustration"}, source, None, 1, 0, 5)
                self.assertTrue(json.loads(str(raised.exception))[0]["retake_motion"])
                self.assertIsNotNone(quality.check_edited_motion({"kind": "diagram"}, source, None, 1, 0, 5))
                self.assertIsNone(quality.check_edited_motion({"motion_value": 0}, source, None, 1, 0, 5))

    def test_mid_film_action_has_a_stricter_limit_than_a_deliberate_pause(self):
        with patch.object(quality, "picture_motion", return_value={"changed_frames": 20, "tail_hold": 3}):
            source = {"video": True}
            self.assertIsNotNone(quality.check_edited_motion({}, source, None, 2, 5, 5))
            with self.assertRaises(quality.QualityFailure):
                quality.check_edited_motion({"action_cue": "yakaladı"}, source, None, 2, 5, 5)

    def test_archive_scale_uncertainty_needs_cross_shot_evidence(self):
        observations = {str(i): dict(subject="Usta", before="Masa", after="Tezgâh",
                        actor_scale="miniature" if i == 1 else "unknown", risk="none") for i in range(1, 5)}
        shots = [dict(show_character=True, narration="Usta çalışıyor.") for _ in range(4)]
        review = dict(passed=True, issues=[], summary="İlk değerlendirme")
        editorial.apply_observations(review, observations, shots)
        self.assertFalse(review["passed"])
        self.assertEqual([issue["scene"] for issue in review["issues"]], [2, 3, 4])
        manifest = dict(visual_observations=observations, story=dict(shots=shots), credits=[],
                        scenes=[dict(number=i) for i in range(1, 5)])
        self.assertEqual(release_checks(manifest)["continuity"], [2, 3, 4])
        decision = dict(finding=1, first=1, last=8, first_observation="Masada", last_observation="Ayakta",
                        resolved=True)
        for row, remaining in ((None, 3), (3, 3), (1, 2)):
            if row:
                decision.update(reference_row=row, reference_object="Masanın altında", current_object="Masanın altında")
            with patch.object(editorial, "generate", return_value={"decisions": [decision]}):
                checked = editorial.verify_visual_findings("ollama", review, {"shots": shots}, "", "sheet", {2: "grid"})
            self.assertEqual(len(checked["issues"]), remaining)

    def test_release_separates_source_action_and_identity(self):
        observation = {"risk": "none", "actor_scale": "person"}
        scene = dict(number=1, action={"state": "uncertain"}, source_method="catalog")
        manifest = dict(scenes=[scene], story=dict(shots=[dict(action_cue="temas")]),
                        credits=[dict(scene=1, license="CC0", source="https://example.org", role="sound")])
        self.assertEqual(release_checks(manifest), dict(action=[1], continuity=[1], source=[1]))
        manifest["visual_observations"] = {"1": observation}
        manifest["credits"][0]["role"] = "visual"
        scene["action"]["state"] = "visible"
        self.assertEqual(release_checks(manifest), dict(action=[], continuity=[], source=[]))
        scene["source_method"] = "generated_video"
        manifest["original_required"] = [0]
        self.assertEqual(release_checks(manifest)["source"], [1])

    def test_five_distinct_frames_include_edges_and_bracket_the_event(self):
        for at in (0, 2, 4, None):
            scene = dict(start=12, end=16, action={"target_seconds": at})
            with patch.object(quality, "ff") as ff:
                quality.observation_sheets(["silent.mp4"], [scene], Path("."))
            args = ff.call_args.args
            frames = list(map(int, re.findall(r"eq\(n,(\d+)\)", args[args.index("-vf") + 1])))
            self.assertEqual(len(frames), 5)
            self.assertEqual(frames, sorted(set(frames)))
            self.assertEqual((frames[0], frames[-1]), (0, 4 * quality.FPS - 1))
            if at == 2:
                self.assertEqual(frames[2], 2 * quality.FPS)
        with self.assertRaises(quality.QualityFailure):
            quality.observation_sheets(["silent.mp4"], [dict(start=0, end=.01)], Path("."))


class MetricsTests(unittest.TestCase):
    def test_last_local_report_survives_interruption_without_leaking_into_next_run(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(metrics, "sample_resources", return_value={}):
            root = Path(tmp)
            folder = root / "jobs" / "attempt"
            folder.mkdir(parents=True)
            self.assertFalse(latest_measurements(root))
            measurement = metrics.Measurements(folder, None, save)
            with self.assertRaisesRegex(RuntimeError, "interrupt"), measurement.track():
                measurement.stage("Gözlem")
                metrics.record(ollama=1.5, load_duration=.25)
                raise RuntimeError("interrupt")
            metrics.record(ollama=100)
            self.assertIsNone(metrics.active.get())
            report = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(report["tools_ms"], dict(ollama=1500, load_duration=250))
            self.assertEqual(report["state"], "stopped")
            summary = " ".join(latest_measurements(root))
            self.assertIn("durdu", summary)
            self.assertIn("1.5 sn", summary)
            with metrics.Measurements(folder, None, save).track():
                pass
            self.assertIn("tamamlandı", " ".join(latest_measurements(root)))
            self.assertNotIn("Yerel dil ve görüntü", " ".join(latest_measurements(root)))

    def test_retries_and_stage_deltas_do_not_double_count_model_calls(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(metrics, "sample_resources", return_value={}):
            folder = Path(tmp) / "jobs" / "attempt"
            folder.mkdir(parents=True)
            m = metrics.Measurements(folder, None, save)
            with m.track():
                m.begin_attempt()
                m.stage("İlk gözlem")
                metrics.record(ollama=2, file_write=.125)
                m.begin_attempt()
                m.stage("Tekrar")
                metrics.record(ollama=3, archive_write=1)
            self.assertEqual(m.totals["ollama"], 5000)
            self.assertEqual(m.stages[1]["tools_ms"], {"ollama": 2000, "file_write": 125})
            self.assertEqual(m.stages[2]["tools_ms"], {"ollama": 3000, "archive_write": 1000})
            self.assertEqual([s["attempt"] for s in m.stages], [0, 1, 2])
            self.assertIn("Tekrar denemeleri · 1 kez", " ".join(latest_measurements(Path(tmp))))

    def test_diagnostics_write_failure_is_not_a_production_failure(self):
        def unavailable(*args):
            raise OSError("unavailable")
        with patch.object(metrics, "sample_resources", return_value={}):
            with metrics.Measurements(Path("."), None, unavailable).track():
                with metrics.measure("ffmpeg"):
                    pass
        self.assertIsNone(metrics.active.get())
