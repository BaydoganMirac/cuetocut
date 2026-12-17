"""Regression tests using archived shot descriptions and measured timelines. No model or render."""
import json
import math
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cuetocut_client import latest_measurements
from production_runner import release_checks, save
from cuetocut.engine import editorial, metrics, quality, research
from cuetocut.engine.providers import ProviderUnavailable


class EvidenceTests(unittest.TestCase):
    def test_fiction_rechecks_stills_separately_without_script_or_prior_description(self):
        row = dict(subject="Hareketli figür", before="Ayakta", after="Ayakta", actor_scale="miniature",
                   wardrobe="mavi", setting="masa", prop="teker", grip="yok", change="belirsiz", risk="none")
        initial = dict(subject="Figure", scale="miniature", face="absent")
        final = dict(subject="Hands", scale="hands_only", face="absent")
        with patch("cuetocut.engine.media.ff") as frame, patch.object(
                editorial, "generate", side_effect=[row, initial, final, initial]) as model:
            evidence = editorial.observe_cut("ollama", Path("frames"), 1, track_story=True, protect_text=True)
        self.assertEqual(frame.call_count, 3)
        for call, name in zip(model.call_args_list[1:], ("first", "last", "middle"), strict=True):
            self.assertEqual(call.args[3], [Path("frames") / f"edge-1-{name}.jpg"])
            self.assertNotIn(row["subject"], call.args[1])
            self.assertNotIn("teker", call.args[1])
        review = dict(passed=True, issues=[])
        editorial.apply_observations(review, evidence, [{"show_character":True}])
        self.assertFalse(review["passed"])
        issue, = review["issues"]
        self.assertTrue(issue["end_check"])
        self.assertEqual(issue["interval"], "late")
        self.assertIsNone(quality.isolated_motion_retake([issue], [{"can_retake_motion":True}]))
        optional = dict(passed=True,issues=[])
        editorial.apply_observations(optional, evidence, [{}])
        self.assertTrue(optional["passed"])

    def test_an_exit_needs_late_frames_and_an_explanation(self):
        issue = dict(scene=1, end_check=True, interval="early", category="continuity")
        scene = dict(number=1,start=8,end=10)
        with tempfile.TemporaryDirectory() as tmp, patch.object(quality, "extract_frames") as extract, patch.object(quality, "ff"):
            quality.scene_grid(Path("old.mp4"), scene, Path(tmp), [issue])
        times = extract.call_args.args[1]
        self.assertEqual(len(set(times)),9)
        self.assertEqual(times[0],8)
        self.assertEqual(round((10 - times[-1])*quality.FPS),1)
        self.assertEqual(sum(t < 9 for t in times),7)
        data = dict(findings={1:issue}, requests=[], measured_centres={})
        decision = dict(finding=1,first=2,last=7,first_observation="Ayakta",last_observation="Kadrajdan çıktı",resolved=True)
        with patch.object(editorial,"generate",return_value={"decisions":[decision]}):
            def check():
                return editorial.inspect_visual_scene("ollama",data,"grid","sheet",None)[0]
            self.assertFalse(check())
            decision.update(first=6,last=9,ending_explained=False)
            self.assertFalse(check())
            decision.update(ending_explained=True,initial_visible=False)
            self.assertFalse(check())
            decision.update(first=3,initial_visible=True)
            self.assertIn(1,check())

    def test_endpoint_grid_covers_the_cut_without_duplicate_or_adjacent_shot_frames(self):
        for count in (9,10,24,115):
            for interval in ("early","late","whole"):
                for target in (0,1,15):
                    scene = dict(number=1,start=8,end=8+count/quality.FPS,action={"target_seconds":target})
                    issue = dict(scene=1,end_check=True,interval=interval)
                    with tempfile.TemporaryDirectory() as tmp, patch.object(quality,"extract_frames") as extract, patch.object(quality,"ff"):
                        quality.scene_grid(Path("old.mp4"),scene,Path(tmp),[issue])
                    frames = [round((t - 8) * quality.FPS) for t in extract.call_args.args[1]]
                    self.assertEqual((len(set(frames)),frames[0],frames[-1]),(9,0,count-1))
                    self.assertEqual(sorted(frames),frames)

    def test_hand_detail_needs_agreement_before_discarding_a_scale_change(self):
        hand = dict(subject="Hands", scale="hands_only", face="absent")
        for middle, scale in ((hand,"partial"), (dict(hand,scale="fullsize"),"person"), (dict(hand,face="small"),"person")):
            row = {"actor_scale":"person"}
            with patch("cuetocut.engine.media.ff"), patch.object(editorial,"generate",side_effect=[hand,hand,middle]):
                editorial.inspect_endpoints(Path("frames"), 1, row)
            self.assertEqual(row["actor_scale"],scale)

    def test_unknown_scale_requires_endpoint_agreement_and_complete_response(self):
        person = dict(subject="Person", scale="fullsize", face="small")
        row = {"actor_scale":"unknown"}
        with patch("cuetocut.engine.media.ff"), patch.object(editorial,"generate",return_value=person):
            editorial.inspect_endpoints(Path("frames"), 1, row)
        self.assertEqual(row["actor_scale"],"person")
        with patch("cuetocut.engine.media.ff"), patch.object(editorial,"generate",return_value={}):
            with self.assertRaises(ProviderUnavailable):
                editorial.inspect_endpoints(Path("frames"), 1, row)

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

    def test_only_consecutive_plan_checks_share_a_loaded_model(self):
        story = {"title": "Atölye", "shots": [{"narration": "Usta tezgâha döndü."}]}
        accepted = dict(passed=True, issues=[], summary="Anlatım açık.")
        with patch.object(editorial, "generate", return_value=accepted) as model:
            for follow_up, preview, expected in ((True, (), 30), (False, (), 0), (True, [Path("edit.jpg")], 0)):
                editorial.critique("ollama", story, [], [], preview, follow_up=follow_up)
                self.assertEqual(model.call_args.kwargs["keep_alive"], expected)
            model.return_value = {"findings": []}
            editorial.changed_story_details("ollama", story, "Usta tezgâha döner.")
            self.assertEqual(model.call_args.kwargs.get("keep_alive", 0), 0)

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

    def test_only_the_missing_object_interval_triggers_an_isolated_motion_retry(self):
        scene = dict(number=2, start=7, end=12, action={"target_seconds": 2})
        row = dict(subject="Teker", before="Teker masada", after="Teker masada", actor_scale="other",
                   risk="disappears", missing_sample=3)
        review = dict(passed=True, issues=[])
        with patch.object(editorial, "generate", return_value=row):
            observations = editorial.observe_cut("ollama", Path("clean"), 1)
        editorial.apply_observations(review, {"2": observations["1"]}, [{}, {}])
        issue, = review["issues"]
        with tempfile.TemporaryDirectory() as tmp, patch.object(quality, "extract_frames") as extract, patch.object(quality, "ff"):
            quality.scene_grid(Path("old.mp4"), scene, Path(tmp), review["issues"])
        times = extract.call_args.args[1]
        self.assertEqual(len(times), 9)
        self.assertAlmostEqual(times[-1] - times[0], 8 / quality.FPS)
        self.assertEqual(issue["focus_frame"], 5)
        self.assertAlmostEqual(times[4], 9)
        media = [{}, {"source_method": "generated_video", "can_retake_motion": True}]
        retake = quality.isolated_motion_retake([issue], media)
        self.assertIsInstance(retake, quality.MotionRetake)
        self.assertEqual(retake.scene, 2)
        self.assertTrue(json.loads(str(retake))[0]["retake_motion"])
        self.assertIsNone(quality.isolated_motion_retake([issue, issue], media))
        for method in ("upload", "catalog", "animated_upload"):
            media[1]["source_method"] = method
            self.assertIsNone(quality.isolated_motion_retake([issue], media))
        decision = dict(finding=1, first=1, last=4, first_observation="Masada", last_observation="Kenarda",
                        focus_visible=True, focus_observation="Yarı görünür", resolved=True)
        data = dict(findings={1: issue}, requests=[], measured_centres={})
        with patch.object(editorial, "generate", return_value={"decisions": [decision]}):
            def check():
                return editorial.inspect_visual_scene("ollama", data, "grid", "sheet", None)[0]
            self.assertFalse(check())
            decision.update(last=9, focus_visible=False)
            self.assertFalse(check())
            decision.update(focus_visible=True)
            self.assertIn(1, check())

    def test_gap_and_scale_uncertainty_are_distinct_findings(self):
        row = dict(subject="Figür", before="Masada", after="Kenarda", actor_scale="unknown",
                   risk="disappears", missing_sample=4)
        review = dict(passed=True, issues=[])
        editorial.apply_observations(review, {"1": dict(row, actor_scale="miniature", risk="none"), "2": row},
                                     [dict(show_character=True)] * 2)
        self.assertEqual([issue["category"] for issue in review["issues"]], ["visual", "continuity"])
        for sample in (1, 5, True, "3"):
            with patch.object(editorial, "generate", return_value={**row, "missing_sample": sample}):
                with self.assertRaises(ProviderUnavailable):
                    editorial.observe_cut("ollama", Path("clean"), 1)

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
        credit = manifest["credits"][0]
        credit["role"] = "visual"
        scene["action"]["state"] = "visible"
        self.assertEqual(release_checks(manifest)["action"], [1])
        scene["action"]["visible_interval"] = {"start": 0, "end": .5, "step": .25}
        self.assertEqual(release_checks(manifest)["source"], [1])
        scene["source_sha256"] = "a" * 64
        credit.update(license_checked_on="2026-01-01", license_proof="wikimedia_imageinfo",
                      license_url="https://creativecommons.org/publicdomain/zero/1.0/", sha256="a" * 64)
        self.assertEqual(release_checks(manifest), dict(action=[], continuity=[], source=[]))
        for field, invalid in (("license", "CC BY 4.0"), ("license_checked_on", "unknown"),
                               ("license_proof", "sound"), ("sha256", "b" * 64), ("role", "sound")):
            with patch.dict(credit, {field: invalid}):
                self.assertEqual(release_checks(manifest)["source"], [1])
        with patch.dict(credit, dict(license="CC BY 4.0", license_url="https://creativecommons.org/licenses/by/4.0/")):
            self.assertEqual(release_checks(manifest)["source"], [1])
            credit["artist"] = "Fotoğrafçı"
            self.assertEqual(release_checks(manifest)["source"], [])
        with patch.dict(credit, dict(license="Public domain", license_url="")):
            self.assertEqual(release_checks(manifest)["source"], [])
        with patch.dict(credit, dict(footage_range="1–4", sha256="b" * 64)):
            self.assertEqual(release_checks(manifest)["source"], [1])
            credit["excerpt_sha256"] = scene["source_sha256"]
            self.assertEqual(release_checks(manifest)["source"], [])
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


class PackageTests(unittest.TestCase):
    def test_budget_is_checked_on_the_output_disk_before_opening_the_archive(self):
        folder = Path("release")
        with (patch.object(Path, "stat", return_value=Mock(st_size=1_000_000)),
              patch.object(quality.storage, "require_space", side_effect=quality.storage.LowSpace("full")) as check,
              patch.object(quality.zipfile, "ZipFile") as archive):
            with self.assertRaises(quality.storage.LowSpace):
                quality.write_publication_zip(folder)
            self.assertEqual(check.call_args.kwargs["path"], folder)
            self.assertGreater(check.call_args.args[0], 7_000_000)
            archive.assert_not_called()
            check.side_effect = None
            quality.write_publication_zip(folder)
            self.assertEqual(archive.return_value.__enter__.return_value.write.call_count, 7)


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


class IdeaAvailabilityTests(unittest.TestCase):
    idea = dict(title="Multistrada V2 S", topics="Multistrada V2 S", angle="Motor özellikleri")

    @staticmethod
    def image(title, license_name="CC0"):
        return dict(title="File:" + title, imageinfo=[dict(
            mime="image/jpeg", thumburl="https://upload.wikimedia.org/sample.jpg",
            descriptionurl="https://commons.wikimedia.org/wiki/File:" + title.replace(" ", "_"),
            extmetadata=dict(LicenseShortName={"value": license_name},
                             LicenseUrl={"value": "https://creativecommons.org/publicdomain/zero/1.0/"}))])

    def test_factual_candidates_require_relevant_text_and_reusable_media_for_the_exact_variant(self):
        page = dict(title="Multistrada V2 S", extract="Teknik bilgiler " * 12, fullurl="https://example.org")
        for photo, expected in ((self.image("Multistrada V2 S.jpg"), "candidate"),
                                (self.image("Multistrada V2.jpg"), "missing"),
                                (self.image("Multistrada V2 S.jpg", "CC BY-NC"), "missing")):
            with patch.object(research, "query", side_effect=[[page], [photo]]) as query:
                result = research.idea_availability(self.idea, "tr", "factual")
            self.assertEqual(result, dict(genre="factual", source="candidate", visual=expected))
            self.assertEqual([call.args[0] for call in query.call_args_list], ["tr.wikipedia.org", "commons.wikimedia.org"])

    def test_alternate_title_requires_the_same_page_and_cannot_drop_a_variant(self):
        idea = dict(title="Kumpas", topics="Kumpas", angle="Ölçüm")
        page = dict(title="Kumpas", extract="Teknik bilgiler " * 12, fullurl="https://example.org",
                    langlinks=[dict(lang="en", title="Calipers")])
        with patch.object(research, "query", side_effect=[[page], [], [self.image("Calipers.jpg")]]) as query:
            self.assertEqual(research.idea_availability(idea, "tr", "factual")["visual"], "candidate")
        self.assertEqual([call.kwargs["gsrsearch"] for call in query.call_args_list], ["Kumpas", "Kumpas", "Calipers"])
        for topic, title in ((idea, "Kumpas yıldızları"), (self.idea, self.idea["title"])):
            with patch.object(research, "query", side_effect=[[{**page, "title": title}], []]) as query:
                self.assertEqual(research.idea_availability(topic, "tr", "factual")["visual"], "missing")
                self.assertEqual(query.call_count, 2)

    def test_outage_is_not_no_match_and_local_fiction_does_not_search(self):
        with patch.object(research, "query", side_effect=[[], [], OSError("offline")]):
            report = research.idea_availability(self.idea, "tr", "factual")
        self.assertEqual(report["source"], "missing")
        self.assertEqual(report["visual"], "unavailable")
        with patch.object(research, "query") as search:
            self.assertEqual(research.idea_availability(self.idea, "tr", "fiction")["visual"], "local")
            for bad in ("Multistrada", "https://unrelated", "hidden@example.org", "555555555"):
                self.assertEqual(research.idea_availability({**self.idea, "topics": bad}, "en", "factual")["visual"],
                                 "unavailable")
            search.assert_not_called()


class DocumentaryTypeTests(unittest.TestCase):
    def test_explicit_type_and_scene_scopes_survive_a_revision(self):
        from cuetocut.engine import brief
        for text in ("Bir video hazırla", "Sürüş çekimi istemiyorum", "Gerçek fotoğraf veya sürüş çekimi"):
            self.assertIsNone(brief.required_media(text))
        self.assertEqual(brief.required_media("Gerçek fotoğraflar kullan"), "photo")
        self.assertEqual(brief.required_media("Real footage of the event"), "video")
        self.assertEqual(brief.media_requests("2. sahnede sürüş çekimi kullan.", []), {"2":"video"})
        self.assertFalse(brief.fits_source({"title":"2024 Multistrada V2 S", "description":"posted in 2025"},
                                           {"year":"2025", "model":"V2 S"}))
        story = dict(shots=[dict(narration="A", kind="diagram"), dict(narration="B", kind="documentary")])
        notes = [dict(channel="visual", text="Buraya sürüş çekimi ekle.", scenes=[2])]
        brief.bind_media(story, {"brief":"Motoru anlat"}, None, notes)
        self.assertNotIn("required_media", story["shots"][0])
        self.assertEqual(brief.check({}, story), [2])
        scenes = [dict(source_method="diagram"), dict(source_method="catalog", video=False)]
        with self.assertRaisesRegex(ValueError, "kaynak türü"):
            brief.check({}, story, scenes, [dict(scene=2, media_type="photo")])
        scenes[1]["video"] = True
        self.assertEqual(brief.check({}, story, scenes, [dict(scene=2, media_type="video")]), [2])
        previous = dict(shots=[dict(s) for s in story["shots"]])
        brief.bind_media(story, {"brief":"Motoru anlat"}, previous, [dict(channel="captions", text="Üste", scenes=[2])])
        self.assertEqual(story["shots"][1]["required_media"], "video")

    def test_search_rejects_a_photo_and_a_wrong_year_before_selecting_the_clip(self):
        from cuetocut.engine import brief, wikidata
        text = "2025 Multistrada V2 S sürüş çekimi kullan"
        project = dict(title="Motor", brief=text, language="tr", brief_rules=brief.collect(text))
        plan = dict(queries=["Multistrada"], visual_query="Multistrada V2 S")
        article = dict(title="Teknik katalog", url="https://publisher.example", excerpt="2025 Multistrada V2 S")
        clip = dict(source="https://catalog.example/clip", title="2025 Multistrada V2 S", media_type="video", license="CC0")
        photo = dict(clip, source="https://catalog.example/photo", media_type="photo")
        old = dict(clip, source="https://catalog.example/old", title="2023 Multistrada V2 S")
        with (tempfile.TemporaryDirectory() as tmp, patch.object(research,"evidence",return_value=[article]),
              patch.object(research.primary_sources, "discover", return_value=[]) as directory,
              patch.object(research,"commons_candidates",return_value=[photo, old]),
              patch.object(wikidata,"discover",return_value=[clip]),
              patch("cuetocut.engine.providers.generate",side_effect=[plan, {"ids":["S1"]}, {"indices":[0]}])):
            _, assets = research.project_evidence(project, "ollama", Path(tmp) / "sources.json")
        self.assertEqual(directory.call_args.kwargs["rules"]["year"], "2025")
        self.assertEqual([item["source"] for item in assets], [clip["source"]])
        details = project["footage_search"]
        self.assertEqual(details["counts"]["commons"], dict(candidates=2, wrong_model=1, wrong_type=1))
        self.assertNotIn("ready",details["counts"]["wikidata"])
        self.assertEqual(details["requested_types"], {"0":"video"})

    def test_mislabeled_or_frozen_files_cannot_pass_motion_or_publication(self):
        shot = dict(required_media="video", motion_value=0, original_constraints=dict(model="V2 S", year="2025"))
        source = dict(video=True, reused_source=True)
        with patch.object(quality, "picture_motion", return_value={"changed_frames":0}):
            with self.assertRaises(quality.QualityFailure):
                quality.check_edited_motion(shot, source, Path("unused"), 1, 0, 3)
        scene = dict(number=1, animated=True, source_method="catalog", source_sha256="a"*64)
        credit = dict(scene=1, media_type="video", title="2025 Multistrada V2 S", source="https://catalog.example/clip",
                      license="CC0", license_checked_on="2026-01-01", license_proof="wikimedia_imageinfo",
                      license_url="https://creativecommons.org/publicdomain/zero/1.0/", sha256="a"*64)
        manifest = dict(scenes=[scene], credits=[credit], story={"shots":[shot]})
        self.assertEqual(release_checks(manifest)["source"], [])
        for field, wrong in (("title","2024 Multistrada V2 S"), ("media_type","photo")):
            with patch.dict(credit, {field:wrong}):
                self.assertEqual(release_checks(manifest)["source"], [1])
        scene["animated"] = False
        self.assertEqual(release_checks(manifest)["source"], [1])

    def test_watch_links_never_turn_into_ready_clips(self):
        search = dict(video_catalogs=[dict(name="YouTube",state="discovery",
                      videos=[dict(license="creativeCommon"), dict(license="unverified")])])
        counts = research.MissingOriginal(1, search).source_report["counts"]
        self.assertEqual(counts, {"youtube":dict(pages=2,no_file=2,unknown_license=1)})


class BriefTests(unittest.TestCase):
    text = "2025 Multistrada V2 S, gerçek dış görünüş şart, teknik çizim yalnızca iç mekanizmada."

    def test_plan_and_cut_use_the_same_mixed_media_rules(self):
        from cuetocut.engine import brief, production
        rules = brief.collect(self.text)
        self.assertEqual(set(rules), {"model", "year", "family", "exterior", "internal_only"})
        self.assertIn("Multistrada", brief.describe(rules))
        shots = [dict(narration="2025 Multistrada V2 S", subject_view="exterior", kind="documentary"),
                 dict(narration="Piston hareket eder.", subject_view="mechanism", kind="diagram")]
        story = dict(shots=shots)
        self.assertEqual(brief.check(rules, story), [1])
        scenes = [dict(source_method="catalog"), dict(source_method="diagram")]
        match = dict(scene=1, title="File:Ducati_Multistrada_V2S_2025.jpg")
        self.assertEqual(brief.check(rules, story, scenes, [match]), [1])
        for title in ("2025 Multistrada V2", "2024 Multistrada V2 S", "2025 Panigale V2 S", "2025 Multistrada V2 SX"):
            with self.subTest(title=title):
                credit = dict(scene=1, title=title)
                with self.assertRaisesRegex(ValueError, "model ve yıl"):
                    brief.check(rules, story, scenes, [credit])
                with patch.object(production, "generate") as select:
                    with self.assertRaises(quality.QualityFailure):
                        production.choose_photo("ollama", {"original_constraints": rules}, [credit])
                    select.assert_not_called()
        with patch.dict(shots[0], narration="2025 Multistrada V2"):
            with self.assertRaisesRegex(ValueError, "V2 S"):
                brief.check(rules, story)
        with patch.dict(shots[0], kind="diagram"):
            with self.assertRaisesRegex(ValueError, "gerçek görüntü"):
                brief.check(rules, story)
        with patch.dict(shots[1], subject_view="other"):
            with self.assertRaisesRegex(ValueError, "çizim kullanılamaz"):
                brief.check(rules, story)
        with patch.dict(scenes[0], source_method="generated_video"):
            with self.assertRaisesRegex(ValueError, "gerçek görüntü"):
                brief.check(rules, story, scenes, [match])

    def test_mixed_search_rejects_a_different_model_before_candidate_selection(self):
        from cuetocut.engine import brief, wikidata
        project = dict(title="Multistrada", brief=self.text, language="tr", brief_rules=brief.collect(self.text))
        source = dict(title="Multistrada V2 S", url="https://example.org", excerpt="Technical notes.")
        terms = dict(queries=["Multistrada"], visual_query="Multistrada", original_request="gerçek dış görünüş şart")
        credit = dict(title="2025 Multistrada V2 S", source="https://example.org/photo", license="CC0")
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(research, "evidence", return_value=[source]),
              patch.object(research.primary_sources, "discover", return_value=[]),
              patch.object(research, "commons_candidates", return_value=[{**credit, "title": "2025 Multistrada V2"}]),
              patch.object(wikidata, "discover", return_value=[credit]) as linked,
              patch("cuetocut.engine.providers.generate", side_effect=[terms, {"ids": ["S1"]}, {"indices": [0]}])):
            _, assets = research.project_evidence(project, "ollama", Path(tmp) / "sources.json")
        self.assertEqual(assets[0]["title"], credit["title"])
        self.assertTrue(project["footage_search"]["exterior_required"])
        self.assertNotIn(0, project["footage_search"].get("requested_scenes", []))
        linked.assert_called_once_with("Multistrada V2 S 2025", "tr")

    def test_voice_with_spoken_digits_keeps_identifier_in_title(self):
        from cuetocut.engine import brief
        rules = brief.collect("2025 Multistrada V2 S")
        voice = "İki bin yirmi beş Multistrada ve iki es."
        story = dict(title="Multistrada V2 S 2025", shots=[dict(narration=voice)])
        self.assertEqual(brief.check(rules, story, fixed_voice=True), [])
        self.assertEqual(story["shots"][0]["narration"], voice)
        with self.assertRaisesRegex(ValueError, "başlıkta"):
            brief.check(rules, {**story, "title": "2025 Multistrada V2"}, fixed_voice=True)
        with self.assertRaisesRegex(ValueError, "anlatımda"):
            brief.check(rules, story)

    def test_do_not_invent_a_required_model_or_view(self):
        from cuetocut.engine import brief
        for text in ("V2 S yerine V4", "Gerçek dış çekim istemiyorum", "Gerçek dış görünüş şart değil",
                     "2018 ve 2025 karşılaştırması", "V2 S ve V4 S modellerini karşılaştır"):
            self.assertEqual(brief.collect(text), {}, text)
        self.assertEqual(brief.check({}, {"shots": []}), [])
        rules = brief.collect("Gerçek dış görünüş şart")
        with self.assertRaisesRegex(ValueError, "en az bir gerçek"):
            brief.check(rules, dict(shots=[dict(subject_view="mechanism", kind="diagram")]))
        with self.assertRaisesRegex(ValueError, "ayrımı"):
            brief.check(rules, dict(shots=[dict(kind="diagram")]))

    def test_exterior_condition_is_sent_to_planning_and_final_review(self):
        from cuetocut.engine import brief
        rules = brief.collect(self.text)
        project = dict(title="Multistrada", brief=self.text, language="tr", style="documentary", genre="factual",
                       target_seconds=15, motion=8, brief_rules=rules, device_draft=True)
        reply = {"title": "Konu", "style": "documentary", "shots": [
            dict(narration="2025 Multistrada V2 S", visual="A full view", kind="documentary", subject_view="exterior",
                 references=["S1"], motion_value=1, query="Multistrada V2 S") for _ in range(4)]}
        sources = [dict(id="S1", title="Katalog", url="https://example.org", excerpt="Multistrada V2 S 2025")]
        with patch.object(editorial, "generate", return_value=reply) as model:
            planned = editorial.plan("ollama", project, {}, sources, [])
            self.assertIn("subject_view", model.call_args.args[2]["properties"]["shots"]["items"]["required"])
            self.assertIn("V2 S", model.call_args.args[1])
            self.assertEqual(brief.check(rules, planned), [1, 2, 3, 4])
            model.return_value = dict(passed=True, issues=[], summary="Tamam.")
            editorial.critique("ollama", planned, sources, [], [Path("edit.jpg")], brief_rules=rules)
            self.assertIn("internal_only", model.call_args.args[1])


class StoryTimingTests(unittest.TestCase):
    def draft(self, seconds=15):
        return dict(brief="Bir tekerleği düşmeden yakalayan usta", genre="fiction", language="tr",
                    target_seconds=seconds, style="clay", device_draft=True, motion=8)

    def story(self, count):
        return dict(title="Usta", subject="A miniature watchmaker", style="clay",
                    shots=[dict(narration=f"İşlem {i}", visual="A wheel rolls", motion_value=2, kind="illustration")
                           for i in range(count)])

    def test_local_story_chooses_detail_shots_but_respects_selected_duration(self):
        for target, bounds in [(15, (4, 5)), (30, (6, 8))]:
            for count in range(3, 9):
                with self.subTest(target=target, count=count), patch.object(
                        editorial, "generate", return_value=self.story(count)) as writer:
                    if bounds[0] <= count <= bounds[1]:
                        editorial.plan("ollama", self.draft(target), {}, [], [])
                    else:
                        with self.assertRaisesRegex(ValueError, "sahne gerekli"):
                            editorial.plan("ollama", self.draft(target), {}, [], [])
                    shots = writer.call_args.args[2]["properties"]["shots"]
                    self.assertEqual((shots["minItems"], shots["maxItems"]), bounds)
                    self.assertIn("visible_result", shots["items"]["required"])

    def test_overlong_spoken_line_replanned_without_replacing_the_shot_or_neighbors(self):
        from cuetocut.engine import cut
        story = self.story(4)
        with (patch.object(cut, "Voice"), patch.object(cut, "captioned_narration",
              side_effect=[([], {}, [], n) for n in [79, 120, 91, 82]]),
              self.assertRaises(quality.QualityFailure) as failure):
            cut.check_story_timing(story, None, self.draft(), range(4), Mock())
        report = str(failure.exception)
        self.assertEqual([i["scene"] for i in json.loads(report)], [2])
        replacement = self.story(4)
        for shot in replacement["shots"]:
            shot.update(narration="Tuttu.", visual="A different wheel", action_cue="Tuttu")
        with patch.object(editorial, "generate", return_value=replacement) as writer:
            plan = editorial.plan("ollama", self.draft(), {}, [], [], candidate=story, failures=[report])
        schema = writer.call_args.args[2]["properties"]["shots"]
        self.assertEqual((schema["minItems"], schema["maxItems"]), (4, 4))
        self.assertEqual([s["narration"] for s in plan["shots"]], ["İşlem 0", "Tuttu.", "İşlem 2", "İşlem 3"])
        self.assertEqual({s["visual"] for s in plan["shots"]}, {"A wheel rolls"})
        self.assertEqual(plan["shots"][1]["action_cue"], "Tuttu")

    def test_short_story_lines_leave_time_for_the_action(self):
        from cuetocut.engine import cut
        def speak(voice, shot, cursor, minimum, *args, **kwargs):
            return [], {}, [], max(minimum, 65)
        with patch.object(cut, "Voice"), patch.object(cut, "captioned_narration", side_effect=speak) as speech:
            cut.check_story_timing(self.story(4), None, self.draft(), range(4), Mock())
        full = round(cut.TAKE_SECONDS * cut.FPS)
        self.assertEqual([c.args[3] for c in speech.call_args_list], [full] * 4)
        self.assertEqual(cut.take_floor(cut.TAKE_SECONDS, "generated_video"), full)
        self.assertLess(cut.take_floor(cut.TAKE_SECONDS, "upload"), full)

    def test_preflight_uses_actual_length_of_animated_diagrams_only(self):
        from cuetocut.engine import cut
        story = self.story(4)
        for shot in story["shots"]:
            shot.update(kind="diagram", piston_view="compression")
        story["shots"][1]["asset_number"] = 1
        story["shots"][2]["piston_view"] = "v_model"
        with (patch.object(cut, "Voice"),
              patch.object(cut, "captioned_narration", return_value=([], {}, [], 91)) as speech):
            cut.check_story_timing(story, None, self.draft(), [0, 1, 2], Mock())
        self.assertEqual([c.args[3] for c in speech.call_args_list],
                         [math.ceil(cut.piston.FRAMES / 1.35), 0, 0, 0])

    def test_still_and_explicit_slow_motion_are_exempt_but_total_edit_is_checked(self):
        from cuetocut.engine import cut
        with (patch.object(cut, "Voice"), patch.object(cut, "captioned_narration",
              side_effect=[([], {}, [], n) for n in [79, 120, 91, 82]*2 + [65]*6])):
            cut.check_story_timing(self.story(4), None, self.draft(), [0, 2, 3], Mock())
            cut.check_story_timing(self.story(4), None, {**self.draft(), "brief": "Ağır çekim"}, range(4), Mock())
            with self.assertRaisesRegex(quality.QualityFailure, "detay çekiminde") as failure:
                cut.check_story_timing(self.story(6), None, self.draft(30), range(6), Mock())
        with patch.object(editorial, "generate", return_value=self.story(8)):
            plan = editorial.plan("ollama", self.draft(30), {}, [], [], candidate=self.story(6),
                                  failures=[str(failure.exception)])
        self.assertEqual(len(plan["shots"]), 8)

    def test_observed_span_needs_two_distinct_samples_and_a_consistent_result(self):
        from cuetocut.engine import action, cut
        times = [i / 4 for i in range(9)]
        seen = dict(state="visible", start_sample=2, end_sample=6, sample=6)
        for edits in [dict(state="uncertain"), dict(start_sample=True), dict(end_sample=10),
                      dict(sample=1), dict(start_sample=6), dict(start_sample=7)]:
            self.assertIsNone(action.visible_interval({**seen, **edits}, times, "Tuttu"))
        interval = action.visible_interval(seen, times, "Tuttu")
        self.assertEqual(interval, dict(start=.25, end=1.25, step=.25))
        timing = cut.scene_timing([], 65, 3.375, True, dict(state="visible", visible_interval=interval))
        self.assertEqual(timing["observed_action_seconds"], 1)
        self.assertEqual(timing["sample_step_seconds"], .25)

    def test_bad_action_frame_rechecks_the_same_samples_without_waiving_missing_evidence(self):
        from cuetocut.engine import action
        bad = dict(state="visible", sample=0, detail="Hareket var.")
        for second in (dict(bad, sample=5), bad):
            with (patch.object(action, "extract_frames"), patch.object(action, "ff"),
                  patch.object(action, "flat_reframing", return_value=None),
                  patch.object(action, "generate", side_effect=[bad, second]) as judge):
                def inspect():
                    return action.read_samples("ollama", None, range(9), Path("."), "tuttu", "Tuttu.", "")
                if second is bad:
                    with self.assertRaisesRegex(ValueError, "örnek kare"):
                        inspect()
                else:
                    self.assertEqual(inspect()["sample"], 5)
                self.assertEqual(judge.call_count, 2)
                self.assertEqual(judge.call_args_list[0].args[3], judge.call_args_list[1].args[3])
                fields = judge.call_args.args[2]["properties"]
                self.assertEqual(fields["sample"]["enum"], [0, *range(2, 10)])
                self.assertEqual(fields["end_sample"]["enum"], [0, *range(2, 10)])
                self.assertEqual(fields["start_sample"]["enum"], list(range(10)))

    def test_consecutive_motion_checks_release_the_model_after_the_last_take(self):
        from cuetocut.engine import action
        with (patch.object(action, "extract_frames"), patch.object(action, "ff"),
              patch.object(action, "flat_reframing"), patch.object(action, "generate", side_effect=[
                  dict(state="visible", sample=1, detail="Wrong sample"),
                  dict(state="visible", sample=6, detail="Açıldı"),
                  dict(state="visible", sample=7, detail="Kapandı")]) as judge):
            for follow_up in (True, False):
                action.read_samples("ollama", None, range(9), Path("."), "kapı", "Kapı", "", follow_up=follow_up)
        self.assertEqual([call.kwargs["keep_alive"] for call in judge.call_args_list], [30, 30, 0])

    def test_first_frame_cannot_prove_a_discrete_action_happened(self):
        from cuetocut.engine import action
        with (patch.object(action, "extract_frames"), patch.object(action, "ff"), patch.object(action, "flat_reframing"),
              patch.object(action, "generate", return_value=dict(state="visible", sample=1, detail="Held."))):
            data = action.read_samples("ollama", None, range(9), Path("."), "tuttu", "Tuttu.", "")
        self.assertEqual(data["state"], "uncertain")

    def test_archive_timings_distinguish_speech_event_source_and_edit(self):
        from cuetocut.engine import cut
        from production_runner import portable_production_record
        timing = cut.scene_timing([(79, 138, "Yakalıyor")], 65, 3.375, True, {"state": "visible", "source_seconds": .521})
        self.assertEqual(timing, dict(speech_seconds=2.458, edit_seconds=2.708, mean_speed=1.246, source_seconds=3.375,
                                      event_at_seconds=.521))
        record = portable_production_record({}, dict(story=self.story(1), credits=[], scenes=[dict(timing=timing)]))
        self.assertEqual(record["scenes"][0]["timing"], timing)
        self.assertEqual(cut.scene_timing([], 120, 3.375, True, None)["mean_speed"], .675)
        self.assertNotIn("mean_speed", cut.scene_timing([], 120, 8, False, None))
        self.assertNotIn("event_at_seconds", cut.scene_timing([], 120, None, False, None))


class StoryContinuityTests(unittest.TestCase):
    def setUp(self):
        self.shots = [
            dict(show_character=True, motion_value=2, visual="A wheel on a table", motion="It rolls away.",
                 narration="Tekerlek masanın kenarına geldi.", visible_result="A wheel reaches the edge."),
            dict(show_character=True, motion_value=2, visual="The same wheel at the edge", reference_shot=1,
                 motion="The worker reaches out.", narration="Usta düşmeden yakaladı.",
                 visible_result="The same wheel stops in his gloved hand before hitting the floor."),
        ]
        self.rows = {
            "1": dict(subject="Usta", actor_scale="person", wardrobe="mavi", setting="atölye", prop="tahta teker",
                      grip="yok", before="Masanın ortası", after="Masanın kenarı", risk="none", change="Kenara geldi"),
            "2": dict(subject="Usta", actor_scale="person", wardrobe="mavi", setting="atölye", prop="tahta teker",
                      grip="sağ el", before="Teker kenarda", after="El tekeri tutuyor", risk="none", change="Teker durdu"),
        }
        self.reply = {k:dict(outcome="shown", continuity="consistent", compared_with=0, reason="Teker durdu.")
                      for k in self.rows}

    def assess(self):
        answers = []
        for k, decision in self.reply.items():
            answers.append(dict(evidence=decision["reason"], completed=decision["outcome"] == "shown",
                                contradicted=decision["outcome"] == "different"))
            if k != "1":
                answers.append(decision)
        with patch.object(editorial, "generate", side_effect=answers) as judge:
            editorial.compare_story("ollama", self.rows, self.shots)
        self.assertNotIn("gloved hand", judge.call_args_list[0].args[1])
        self.assertIn("gloved hand", judge.call_args_list[1].args[1])
        self.assertNotIn("Kenara geldi", judge.call_args_list[1].args[1])
        self.assertNotIn("Tekerlek masanın kenarına geldi.", judge.call_args_list[1].args[1])
        self.assertNotIn("gloved hand", judge.call_args_list[2].args[1])
        self.assertNotIn("Teker durdu", judge.call_args_list[2].args[1])
        self.assertEqual(judge.call_args.kwargs["keep_alive"], 0)
        self.assertTrue(all(call.kwargs["temperature"] == 0 for call in judge.call_args_list))
        review = dict(passed=True, summary="Tamam", issues=[])
        editorial.apply_observations(review, self.rows, self.shots)
        manifest = dict(visual_observations=self.rows, story=dict(shots=self.shots), credits=[],
                        scenes=[dict(number=i, source_method="generated_video") for i in range(1, len(self.shots)+1)])
        return review, release_checks(manifest)

    def test_independent_record_does_not_contain_conclusion_or_expected_action(self):
        with patch.object(editorial, "generate", side_effect=list(self.rows.values())) as reader:
            editorial.observe_cut("ollama", Path("frames"), 2, track_story=True)
        for call in reader.call_args_list:
            self.assertNotIn("gloved hand", call.args[1])
            self.assertNotIn("Usta", call.args[1])
            for field in ["wardrobe", "setting", "prop", "grip", "change"]:
                self.assertIn(field, call.args[2]["required"])
        self.rows["1"].pop("grip")
        with patch.object(editorial, "generate", return_value=self.rows["1"]):
            with self.assertRaises(ProviderUnavailable):
                editorial.observe_cut("ollama", Path("frames"), 1, track_story=True)

    def test_attempt_and_prop_change_block_even_if_motion_and_scale_passed(self):
        self.rows["2"].update(after="El tekerleğe uzanmış", change="El hareket etti", prop="kırmızı kutu")
        self.reply["2"].update(outcome="different", continuity="prop", compared_with=1, reason="El yalnızca uzanıyor.")
        review, pending = self.assess()
        self.assertFalse(review["passed"])
        self.assertEqual([i["category"] for i in review["issues"]], ["visual", "continuity"])
        self.assertEqual(pending, dict(action=[2], continuity=[2], source=[]))
        decision = dict(finding=2, first=1, last=9, first_observation="Kutu", last_observation="Teker", resolved=True)
        with patch.object(editorial, "generate", return_value={"decisions": [decision]}):
            second = editorial.verify_visual_findings("ollama", review, dict(shots=self.shots), "", "sheet", {2:"grid"})
        self.assertEqual(len(second["issues"]), 2)

    def test_second_look_needs_the_actual_result_as_well_as_two_observations(self):
        self.shots[1]["action_cue"] = "yakaladı"
        self.reply["2"].update(outcome="uncertain")
        review, pending = self.assess()
        self.assertEqual(pending["action"], [2])
        decision = dict(finding=1, first=2, last=8, first_observation="Kenarda", last_observation="Elde", resolved=True)
        for complete in (False, True):
            with patch.object(editorial, "generate", return_value={"decisions":[dict(**decision, completed=complete)]}) as call:
                second = editorial.verify_visual_findings("ollama", review, dict(shots=self.shots), "", "sheet", {2:"grid"})
            self.assertEqual(second["passed"], complete)
            self.assertIn("gloved hand", call.call_args.args[1])
            self.assertIn("completed", call.call_args.args[2]["properties"]["decisions"]["items"]["required"])

    def test_missing_movement_cannot_be_invented_by_comparison(self):
        for absent in ("belirsiz", "yok"):
            self.rows["2"]["change"] = absent
            self.reply["2"].update(outcome="shown")
            _, pending = self.assess()
            self.assertEqual(pending, dict(action=[2], continuity=[], source=[]))

    def test_identity_checks_include_nonadjacent_character_and_reference(self):
        self.shots += [{**self.shots[1], "reference_shot": 1}, {**self.shots[1], "reference_shot": 2}]
        for k in ("3", "4"):
            self.rows[k], self.reply[k] = dict(self.rows["2"]), dict(self.reply["2"])
        review, pending = self.assess()
        self.assertTrue(review["passed"])
        self.assertEqual(self.rows["4"]["story_check"]["compare_to"], [1,2,3])
        self.assertEqual(pending, dict(action=[], continuity=[], source=[]))

    def test_conflicting_votes_never_approve_an_action(self):
        answers = [dict(completed=True, contradicted=True, evidence="Çelişkili.")]*2 + [self.reply["2"]]
        with patch.object(editorial, "generate", side_effect=answers):
            editorial.compare_story("ollama", self.rows, self.shots)
        self.assertEqual(self.rows["2"]["story_check"]["outcome"], "uncertain")

    def test_missing_record_or_nonexistent_reference_cannot_approve(self):
        positive = dict(completed=True, contradicted=False, evidence="Teker durdu.")
        for invalid in [None, {}, {**self.reply["2"], "compared_with": 3}, {**self.reply["2"], "continuity":"grip"}]:
            with patch.object(editorial, "generate", side_effect=[positive, positive, invalid]), self.assertRaises(ProviderUnavailable):
                editorial.compare_story("ollama", self.rows, self.shots)
        for invalid in [None, {}, {**positive, "completed":1}]:
            with patch.object(editorial, "generate", return_value=invalid), self.assertRaises(ProviderUnavailable):
                editorial.compare_story("ollama", self.rows, self.shots)


class RetryTests(unittest.TestCase):
    def test_only_consecutive_equal_blockers_stop_the_retry(self):
        def error(scene=3, detail="Sabit kaldı", severity="blocking"):
            return json.dumps([dict(scene=scene, detail=detail, category="motion", severity=severity)])
        failure = error()
        decide = quality.retry_stop_reason
        self.assertIn("Sahne 3", decide([failure]*3, 200, 40))
        for other in (error(2), error(detail="Başka"), error(severity="warning"), "broken"):
            self.assertIsNone(decide([failure, other, failure], 200, 40))
        self.assertIsNone(decide([failure]*2, 200, 40))
        self.assertIsNone(decide([failure], 1, None))
        self.assertIn("Kalan süre 12 sn", decide([failure], 12, 36.5))
        self.assertIn("Kalite denetimi", decide(["Bad plan"]*3, 100, None))

    def test_single_retake_price_excludes_earlier_shots_and_review(self):
        tracker = metrics.Measurements(Path('.'), None, Mock())
        tracker.started = 0
        with patch.object(metrics.time, "perf_counter", side_effect=[0, 1, 120, 144, 200, 200, 200]):
            tracker.begin_attempt()
            tracker.stage("Senaryo ve çekim planı · 1")
            tracker.stage("Sahne 2 · Hareket · Görüntüsü hazır 1/4")
            tracker.stage("Teknik ve görsel kalite kontrolü")
            self.assertEqual(tracker.retry_seconds(2), 24)
            self.assertIsNone(tracker.retry_seconds(3))
            self.assertEqual(tracker.retry_seconds(), 200)

    def test_repeated_motion_requests_a_new_angle_only_for_flexible_shots(self):
        project = dict(genre="fiction", footage_search=dict(requested_scenes=[4]))
        shots = [dict(narration="Köprü", visual="wide", **extra) for extra in
                 ({}, {"asset_number": 1}, {"kind":"documentary"}, {}, {"original_constraints":{"model":"V2"}})]
        failed = json.dumps([dict(scene=i, category="motion", retake_motion=True) for i in range(1,6)])
        restaged, _ = editorial.reshoot_context(project, {"shots":shots}, [failed]*2)
        self.assertIn("simpler camera angle", restaged["shots"][0]["reshoot"])
        self.assertEqual(restaged["shots"][1:], shots[1:])
        self.assertEqual(shots[0]["visual"], "wide")
        protected, _ = editorial.reshoot_context(dict(project, existing_only=True), {"shots":shots}, [failed]*2)
        self.assertEqual(protected["shots"], shots)

    def test_runner_stops_identical_failures_before_media_and_persists_the_report(self):
        import time
        from production_runner import LocalProduction
        from cuetocut.engine import production
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            job = dict(kind="produce", id="job", workspace="work", project_id="project", provider="ollama",
                       elapsed=0, started=time.time())
            local = LocalProduction(job, base, base / "status.json")
            local.inputs = Mock(return_value=(dict(language="tr", genre="fiction", brief="Atölye"), {}, [], [], None, []))
            error = ValueError("Aynı plan hatası")
            with (patch.object(production.config, "project_dir", return_value=base),
                  patch("cuetocut.storage.require_space"), patch.object(production, "turkish_narrator", return_value="ema"),
                  patch.object(editorial, "plan", side_effect=[error]*3) as plan,
                  patch.object(production, "make_media", side_effect=AssertionError()) as media,
                  self.assertRaisesRegex(quality.QualityFailure, "üç denemede")):
                production.produce(job, local)
            self.assertEqual(plan.call_count, 3)
            media.assert_not_called()
            self.assertEqual(json.loads(local.status.read_text(encoding="utf8"))["error"], str(error))
            self.assertEqual(len(json.loads((base/"work/job-plan.json").read_text(encoding="utf8"))["failures"]), 3)

    def test_visual_stage_explicitly_identifies_reused_sources(self):
        from cuetocut.engine.production import visual_progress
        self.assertEqual(visual_progress([], 4), "")
        detail = visual_progress([dict(reused_source=True), {}, dict(reused_source=True)], 4)
        self.assertIn("3/4", detail)
        self.assertIn("Korunan sahneler 1, 3", detail)


class InstalledWriterTests(unittest.TestCase):
    def test_local_package_must_be_complete_before_skipping_download(self):
        import hashlib
        import os
        from cuetocut import readiness
        with (tempfile.TemporaryDirectory() as tmp, patch.object(readiness.shutil, "which", return_value="ollama.exe"),
              patch.dict(os.environ, OLLAMA_MODELS=tmp, STUDIO_OLLAMA_MODEL="qwen3.5:4b"),
              patch.object(readiness.config, "OLLAMA_URL", "http://127.0.0.1:11434")):
            root = Path(tmp)
            path = root / "manifests/registry.ollama.ai/library/qwen3.5/4b"
            path.parent.mkdir(parents=True)
            (root / "blobs").mkdir()
            def blob(kind):
                content = kind.encode()
                digest = hashlib.sha256(content).hexdigest()
                (root / "blobs" / ("sha256-" + digest)).write_bytes(content)
                return dict(mediaType=kind, digest="sha256:"+digest, size=len(content))
            selected = blob("application/vnd.docker.distribution.manifest.v2+json")
            layer = blob("application/vnd.ollama.image.model")
            info = dict(config=blob("config"), layers=[layer, selected])
            path.write_text(json.dumps(info))
            self.assertIn(selected["digest"][7:], readiness.installed_writer()[2])
            (root / "blobs" / layer["digest"].replace(":", "-")).write_bytes(b"x")
            self.assertIsNone(readiness.installed_writer())
            layer.update(digest="../outside")
            path.write_text(json.dumps(info))
            self.assertIsNone(readiness.installed_writer())

    def test_worker_requires_matching_digest_and_restores_the_existing_server(self):
        import os
        import production_runner as runner
        from cuetocut import readiness, config
        original = config.OLLAMA_URL
        with (patch.dict(os.environ, CUETOCUT_USE_INSTALLED_WRITER="1"),
              patch.object(readiness, "installed_writer", return_value=("ollama.exe", Path("models"), {"known"}, 1)),
              patch.object(readiness, "read_json") as fetch, patch.object(runner.subprocess, "Popen") as start,
              patch.object(runner, "stop_child_process") as stop):
            start.return_value.poll.return_value = None
            fetch.return_value = {"models":[dict(name="qwen3.5:4b", digest="other")]}
            with self.assertRaisesRegex(ValueError, "açılamadı"), runner.writer_service():
                self.fail("Unknown model accepted")
            self.assertEqual(config.OLLAMA_URL, original)
            stop.assert_called_once_with(start.return_value)
            fetch.return_value["models"][0]["digest"] = "known"
            with self.assertRaisesRegex(RuntimeError, "stop"), runner.writer_service():
                self.assertTrue(config.OLLAMA_URL.startswith("http://127.0.0.1:"))
                self.assertNotEqual(config.OLLAMA_URL, original)
                self.assertEqual(start.call_args.kwargs["env"]["OLLAMA_NO_CLOUD"], "1")
                self.assertEqual(start.call_args.kwargs["env"]["OLLAMA_NUM_PARALLEL"], "1")
                self.assertEqual(start.call_args.kwargs["env"]["OLLAMA_MAX_LOADED_MODELS"], "1")
                raise RuntimeError("stop")
            self.assertEqual(config.OLLAMA_URL, original)
            self.assertEqual(stop.call_count, 2)


class ExistingMediaTests(unittest.TestCase):
    def test_graphics_are_separate_from_the_editing_requirements_and_known_downloads(self):
        import cuetocut_client as client
        part = client.MODELS[-1]
        checks = dict(writer=dict(ready=True), voice=dict(ready=True),
                      graphics=dict(ready=False,missing=["models/"+part.path]*2))
        report = dict(ready=False, production_languages=[], edit_languages=["tr"], checks=checks)
        edit = client.setup_route(report, True)
        full = client.setup_route(report, False)
        self.assertTrue(edit["ready"])
        self.assertNotIn("graphics", edit["checks"])
        self.assertIn("kurulu", edit["size"])
        self.assertFalse(full["ready"])
        self.assertIn(f"{part.size/1e9:.2f} GB", full["size"])
        self.assertIn("graphics", report["checks"])
        checks["memory"] = dict(ready=False)
        self.assertFalse(client.setup_route({**report, "message":"Bellek bekleniyor."}, True)["ready"])
        self.assertIn("denetimden sonra", client.setup_route(None, False)["size"])

    def test_agent_only_accepts_visual_inputs_or_exact_presentation_edits_when_no_gpu(self):
        from cuetocut_client import JobAgent, EDIT_HEADER
        agent = object.__new__(JobAgent)
        agent.readiness = dict(production_languages=[], edit_languages=["tr"], edit_recording=False)
        agent.local = Mock()
        job = dict(kind="produce", language="tr")
        self.assertIsNotNone(agent.language_wait(job))
        for kind in ("video", "image"):
            media = {"items":[dict(kind=kind)]}
            self.assertIsNone(agent.language_wait({**job, "media":media}))
            self.assertIn("İngilizce", agent.language_wait({**job, "media":media, "language":"en"}))
            media["items"].append(dict(kind="audio"))
            self.assertIn("kaydı",agent.language_wait({**job, "media":media}))
        revision = dict(job, kind="revise", comments=[dict(channel="sound"),dict(channel="captions")])
        self.assertIsNone(agent.language_wait(revision))
        for channel in ("visual","scene","narration"):
            self.assertIsNotNone(agent.language_wait({**revision,"comments":[*revision["comments"],dict(channel=channel)]}))
        agent.send("POST","claim",{})
        headers = agent.local.client.request.call_args.args[-1]
        self.assertEqual(headers[EDIT_HEADER], "tr")
        self.assertEqual(headers["X-CueToCut-Production-Languages"], "none")

    def test_plan_only_offers_registered_assets_and_never_animates_a_photo(self):
        from cuetocut.engine import production
        project = dict(genre="fiction", language="tr", style="clay", motion=0, device_draft=True, title="Atölye",
                       brief="Duvar saati", use_local_media=True, existing_only=True,
                       uploaded_visuals=[dict(number=1, name="clock.jpg", kind="image")])
        def story(asset):
            return dict(style="clay", title="Atölye", shots=[dict(narration="Saat.", visual="A clock", motion="Tick",
                        action_cue="Saat", asset_number=asset, motion_value=3) for _ in range(4)])
        with patch.object(editorial, "generate", return_value=story(1)) as writer:
            plan = editorial.plan("ollama", project, {}, [], [])
            schema = writer.call_args.args[2]["properties"]["shots"]["items"]
            self.assertEqual(schema["properties"]["asset_number"]["enum"], [1])
            writer.return_value = story(0)
            with self.assertRaisesRegex(ValueError, "eklenmiş"):
                editorial.plan("ollama", project, {}, [], [])
        for shot in plan["shots"]:
            self.assertEqual((shot["motion_value"],shot["action_cue"]), (0,""))
        with patch.object(production, "Graphics", side_effect=AssertionError("no ComfyUI")):
            media, _ = production.make_media(dict(provider="ollama",kind="produce"), project, plan, Path("."), None,
                                            [dict(kind="image",filename="clock.jpg",relpath="clock.jpg")], None,notify=Mock())
            self.assertTrue(all(not source["video"] and source["source_method"]=="upload" for source in media))
            with self.assertRaisesRegex(RuntimeError, "kaynak dosyası"):
                production.make_media(dict(provider="ollama",kind="produce"),project,plan,Path("."),None,[],None,notify=Mock())

    def test_repeated_source_has_disjoint_windows_without_encoding_video(self):
        from cuetocut.engine import footage
        with (patch.object(footage,"probe",return_value={"format":{"duration":"20"}}),
              patch.object(footage,"ff", side_effect=AssertionError("no video")), patch.object(Path,"is_file",return_value=True)):
            plans = [footage.upload_section(Path("existing.mp4"),"abc",Path("."),i,4,15,4) for i in range(4)]
            self.assertEqual(len({key for key, _ in plans}),4)
            self.assertEqual([(s["start"],s["end"]) for _,s in plans],[(0,3.75),(5,8.75),(10,13.75),(15,18.75)])
