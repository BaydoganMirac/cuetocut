import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from cuetocut.engine import cut, editorial, framing, opening, piston, providers, quality, schematic


class RenderRecoveryTests(unittest.TestCase):
    def test_review_samples_a_short_ignition_event_and_preserves_explicit_cues(self):
        scenes = [dict(number=1,start=0,end=3), dict(number=2,start=3,end=9),
                  dict(number=3,start=9,end=13,action=dict(target_seconds=1.1))]
        with patch.object(quality, "extract_frames") as frames, patch.object(quality, "ff"):
            quality.review_sheet(Path("out"), scenes, ignition={2,3})
        times = frames.call_args.args[1]
        self.assertAlmostEqual(times[3],3 + .115*6)
        self.assertAlmostEqual(times[7],9 + 1.1 + .12)

    def test_aac_transients_leave_headroom_without_shifting_the_timeline(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "voice.m4a"
            signal = "aevalsrc='0.06*sin(2*PI*440*t)+if(lt(mod(t,0.5),0.001),0.9,0)':s=48000:d=4"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",signal,
                            "-af",cut.master_audio(192000),"-c:a","aac","-b:a","128k",str(audio)], check=True)
            stream = cut.probe(audio)["streams"][0]
            self.assertEqual(float(stream["start_time"]), 0)
            self.assertAlmostEqual(float(stream["duration"]), 4, places=2)
            scan = subprocess.run(["ffmpeg","-nostdin","-i",str(audio),"-af","ebur128=peak=true:framelog=verbose",
                                   "-f","null","-"], capture_output=True, check=True).stderr.decode(errors="replace")
            self.assertLess(float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS",scan)[-1]), 0)
            self.assertTrue(-27 <= float(re.findall(r"I:\s+(-?[\d.]+) LUFS",scan)[-1]) <= -12)

    def test_final_review_uses_measured_direction_but_cannot_dismiss_an_unverified_valve(self):
        points = {i: (.60, .32 + i * .02) for i in range(1, 10)}
        data = dict(cylinder=True, findings={1: dict(category="visual", detail="Valf kapalı.")},
                    requests=[], measured_centres=points)
        verdict = dict(finding=1, first=1, last=9, first_observation="Kapalı", last_observation="Kapalı",
                       resolved=False)
        with patch.object(editorial, "generate", return_value=dict(decisions=[verdict])) as model:
            cleared, _ = editorial.inspect_visual_scene("ollama", data, "grid", "contact", None)
        self.assertIn("moves down", model.call_args.args[1])
        self.assertFalse(cleared)
        self.assertFalse(framing.crown_evidence({**points, 5: (.60, .32)}))
        self.assertFalse(framing.crown_evidence({i: (.60, .35) for i in points}))
        del points[5]
        self.assertFalse(framing.crown_evidence(points))

    def test_voice_complaints_about_frames_are_rechecked_against_their_own_shot(self):
        issues = [
            dict(scene=1, category="narration", detail="İlk karede kapı açılıyor ama altyazı pencere diyor."),
            dict(scene=2, category="narration", detail="The frame shows the opposite direction."),
            dict(scene=3, category="narration", detail="Cümlenin öznesi eksik."),
            dict(scene=4, category="accuracy", detail="İlk karede altyazı hatalı bir ölçü veriyor."),
        ]
        review = dict(issues=issues, passed=False, summary="Disputed frames")
        editorial.route_frame_disputes(review)
        self.assertEqual([i["category"] for i in issues], ["visual","visual","narration","accuracy"])
        self.assertFalse(review["passed"])
        story = dict(shots=[dict(narration="Kapı açıldı."), dict(narration="Pencere açıldı.")])
        with patch.object(editorial, "generate", return_value={"decisions":[]}) as reviewer:
            result = editorial.verify_visual_findings("ollama", review, story, "", "overview", {1:"grid"})
        self.assertEqual(result["issues"], issues)
        self.assertIn("Kapı açıldı.", reviewer.call_args.args[1])
        self.assertNotIn("Pencere açıldı.", reviewer.call_args.args[1])

    def test_disputed_reference_must_come_from_this_shot_and_support_the_actual_line(self):
        story = dict(shots=[dict(narration="Kol yukarı çıkar.", references=["S1"])])
        quote = "The arm moves from the lowest point to the highest point."
        sources = [dict(id=i, excerpt=quote) for i in ("S1","S2")]
        review = dict(passed=False, issues=[dict(scene=1, category="accuracy", detail="Kaynak S1 çelişiyor.")])
        good = dict(quote=quote, source="S1", reason="Başlangıç ve bitiş uyumlu.", verdict="supported")
        for change, expected in (({},True), (dict(source="S2"),False), (dict(quote=quote+" Invented"),False),
                                 (dict(verdict="uncertain"),False), (dict(quote="The arm"),False)):
            with patch.object(editorial, "generate", return_value={**good,**change}):
                checked = editorial.verify_reference_disputes("ollama", review, story, sources)
                self.assertEqual(checked["passed"], expected)

    def test_spoken_repair_cannot_copy_the_ending_or_switch_languages(self):
        story = {"shots": [dict(narration="Kapı açıldı."), dict(narration="Bir ayak sesi duyuldu."),
                           dict(narration="Kedi içeri girdi.")]}
        finding = [dict(scene=2, category="narration")]
        original = json.dumps(story)
        for line in ("Kedi içeri girdi.", "The cat went into the room."):
            with patch.object(editorial, "generate", return_value=dict(edits=[dict(scene=2, narration=line)])) as writer:
                self.assertFalse(editorial.repair_spoken_lines("ollama", story, "", finding, language="tr"))
                self.assertIn("Kedi içeri girdi.", writer.call_args.args[1])
                self.assertIn("Seslendirme dili Türkçe", writer.call_args.args[1])
                self.assertEqual(json.dumps(story), original)

    def test_spoken_repair_keeps_the_selected_mechanism_and_cited_source(self):
        shot = dict(narration="Gaz pistonun üstünde.", references=["S4"], piston_view="power")
        sources = [dict(id="S4", excerpt="Otto cycle"), dict(id="S11", excerpt="Unrelated excerpt")]
        issues = [dict(scene=1, category="narration")]
        with patch.object(editorial, "generate", return_value=dict(edits=[
                dict(scene=1, narration="Genleşen gaz pistonu aşağı iter.")])) as writer:
            self.assertTrue(editorial.repair_spoken_lines("ollama", dict(shots=[shot]), "", issues, sources, "tr"))
        prompt = writer.call_args.args[1]
        self.assertIn("spark-ignition", prompt)
        self.assertIn("Otto cycle", prompt)
        self.assertNotIn("Unrelated excerpt", prompt)
        self.assertEqual(shot["references"], ["S4"])

    def test_batched_seeks_preserve_jpegs_and_fail_on_an_empty_sample(self):
        from cuetocut.engine import media
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "moving.mp4"
            media.ff("-f", "lavfi", "-i", "testsrc2=s=180x320:r=24:d=1", "-c:v", "libx264", video)
            times = [0, 0.051, 0.5, 0.051, 0.83]
            files = [root / f"{i}.jpg" for i in range(len(times))]
            with patch.object(media, "ff", wraps=media.ff) as ff:
                media.extract_frames(video, times, files, 122, batch_size=3)
                self.assertEqual(ff.call_count, 2)
            for t, target in zip(times, files):
                media.extract_frame(video, root / "single.jpg", t, 122)
                self.assertEqual(target.read_bytes(), (root / "single.jpg").read_bytes())
            with self.assertRaises(RuntimeError):
                media.extract_frames(video, [0, 2], files[:2], 122)

    def test_reworded_failures_cannot_loop_after_regressing_from_review(self):
        guard = quality.RetryProgress()
        for attempt, percent in enumerate([90, 18, 21, 90, 90]):
            guard.observe("Kurgu" if percent == 90 else "Taslak", percent)
            reason = guard.failed(json.dumps([dict(scene=1 + attempt % 2, detail=f"bulgu {attempt}")]))
            if attempt < 4:
                self.assertIsNone(reason)
        self.assertIn("Kurgu", reason)

    def test_retry_budget_resets_for_completed_scenes_and_new_stages(self):
        guard = quality.RetryProgress()
        for percent, scenes in [(18,[1]), (32,[1,2]), (85,[1,2]), (85,[2]), (90,[3])]:
            for i in range(4):
                guard.observe("Kontrol", percent)
                self.assertIsNone(guard.failed(json.dumps([dict(scene=n, detail=str(i)) for n in scenes])))
        guard.observe("Taslak", 18)
        self.assertIsNotNone(guard.failed("bozuk rapor"))

    def test_cylinder_direction_is_measured_from_encoded_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            clips = [piston.render(work, view, "tr") for view in ("intake", "compression")]
            piston.ff("-i", clips[0], "-i", clips[1], "-filter_complex",
                      "[0:v][1:v]concat=n=2:v=1:a=0", "-an", work / "video.mp4")
            scenes = [dict(number=i+1, animated=True, start=i*4, end=i*4+4) for i in range(2)]
            full = quality.opening_strip(clips, scenes, work)
            detail = quality.opening_strip(clips, scenes, work, detail=True)
            self.assertNotEqual(full, detail)
            self.assertTrue(full.stat().st_size and detail.stat().st_size)
            observation = dict(subject="part", setting="diagram", objects="housing", start="upper",
                               end="lower", event="moving", change="action", sample=1)
            with patch.object(opening, "generate", return_value=observation) as reviewer:
                result = opening.observe("ollama", full, detail)
            self.assertEqual(result["sample"], 1)
            self.assertIn("aşağı", result["measured_travel"])
            self.assertEqual(reviewer.call_args.args[3], [full, detail])
            sheet = quality.review_sheet(work, scenes)
            result = framing.motion_positions(sheet, scenes, {0, 1})
            self.assertEqual(result[1]["screen_directions"], ["down"])
            self.assertEqual(result[2]["screen_directions"], ["up"])
            grid = quality.scene_grid(work / "video.mp4", scenes[1], work)
            positions = framing.detail_positions(grid, 2, cylinder=True)
            self.assertGreater(positions[1][1]-positions[9][1], 0.12)
            self.assertTrue(all(.27 < y < .54 for _,y in positions.values()))
            from cuetocut.engine import action
            with patch.object(action,"generate",return_value=dict(
                    state="contradicted", detail="Farklı eylem", sample=0)) as model:
                checked = action.inspect_action("ollama", clips[1], "", "Sıkıştırma", work, cylinder=True)
            self.assertIn("moves up", model.call_args.args[1])
            self.assertEqual(checked["state"], "contradicted")
            with patch.object(framing, "command", return_value=bytes(540 * 320 * 3)):
                self.assertFalse(framing.crown_positions(sheet, 1, {0}))

    def test_outline_recovery_requires_widespread_recurring_plan_findings(self):
        def rejected(*scenes, category="narration", **other):
            return json.dumps([dict(scene=i, category=category, **other) for i in scenes])
        first = [rejected(1, 2, category="shot_duration"), rejected(2, 3, 4)]
        self.assertTrue(editorial.needs_new_outline(first + [rejected(2, 3)], 4))
        for last in (rejected(2), rejected(1, 2, source_grid=True), rejected(2, 3, category="sound"), "bad"):
            self.assertFalse(editorial.needs_new_outline(first + [last], 4))
        self.assertFalse(editorial.needs_new_outline(first, 4))
        self.assertTrue(editorial.needs_new_outline([rejected(3)]*3, 4))

    def test_truncated_review_retries_once_without_turning_failures_into_passes(self):
        shot = dict(narration="Burada.", motion="The boat slips.", visual="A boat")
        finding = dict(scene=1, category="visual", severity="blocking", detail="Olay görülmüyor.")
        failure = dict(passed=False, issues=[finding], summary="Çekim gerekli.")
        for second in (failure, providers.IncompleteReply(), providers.ProviderUnavailable()):
            with patch.object(editorial, "generate", side_effect=[providers.IncompleteReply(), second]) as review:
                def inspect():
                    return editorial.critique("ollama", dict(title="Öykü", shots=[shot]), [], [])
                if isinstance(second, Exception):
                    with self.assertRaises(type(second)):
                        inspect()
                else:
                    self.assertEqual(inspect()["issues"], [finding])
                self.assertEqual(review.call_count, 2)
                self.assertIn("truncated", review.call_args.args[1])

    def test_review_compares_the_visible_result_and_releases_before_media(self):
        story = {"shots": [dict(narration="Kapı kapandı.", visual="Open door",
                                motion="Door swings shut.", visible_result="Latch engaged")]}
        review = dict(issues=[dict(scene=1, category="visual", detail="Unclear ending")])
        verdict = dict(finding=1, explanation="Kapı halen açık.", confirmed=True, sound_only=False)
        with patch.object(editorial, "generate", return_value={"decisions":[verdict]}) as generate:
            result = editorial.verify_fiction_plan("ollama", review, story, "Kapı kapanır.")
            self.assertFalse(result["passed"])
            self.assertIn("Latch engaged", generate.call_args.args[1])
            self.assertEqual(generate.call_args.kwargs["keep_alive"], 30)
            generate.return_value = {"findings":[]}
            editorial.changed_story_details("ollama", story, "Kapı kapanır.")
            self.assertEqual(generate.call_args.kwargs.get("keep_alive", 0), 0)

    def test_voice_verifier_reads_the_source_without_invented_words(self):
        story = {"shots": [dict(narration="Kapı kapanır.", visual="Open door", motion="Door closes.")]}
        finding = dict(scene=1, category="narration", detail="Invented reviewer quote")
        answer = dict(finding=1, confirmed=True, explanation="wrong direction", sound_only=False)
        with patch.object(editorial, "generate", return_value={"decisions":[answer]}) as gen:
            review = editorial.verify_fiction_plan("ollama", {"issues":[finding]}, story, "Kapı")
        self.assertIn("Door closes.", gen.call_args.args[1])
        self.assertIn("Kapı kapanır.", gen.call_args.args[1])
        self.assertNotIn(finding["detail"], gen.call_args.args[1])
        self.assertEqual(review["issues"], [finding])

    def test_brief_check_uses_final_result_and_keeps_unresolved_contradictions(self):
        story = {"shots": [dict(narration="Kapı açık."), dict(narration="Kapı kapanır.", visible_result="Latch engaged")]}
        finding = dict(scene=1, requested="kapanır", substituted="açık", detail="Kapı açık kalmış.")
        for confirmed in (False, True, None):
            decisions = [] if confirmed is None else [dict(finding=1, explanation="Son sahnede kapı kapanır.",
                                                            confirmed=confirmed, sound_only=False)]
            with patch.object(editorial, "generate", side_effect=[dict(findings=[finding]), dict(decisions=decisions)]) as gen:
                issues = editorial.changed_story_details("ollama", story, "Kapı kapanır.")
                self.assertEqual(bool(issues), confirmed is not False)
                for call in gen.call_args_list:
                    self.assertIn("Latch engaged", call.args[1])
                    self.assertEqual(call.kwargs.get("keep_alive", 0), 0)

    def test_two_plan_rejections_restage_only_the_repeated_original_story_beat(self):
        project = dict(genre="fiction", device_draft=True)
        draft = dict(shots=[dict(narration="A", visual="same view"), dict(narration="B", visual="wide")])
        issues = [json.dumps([dict(scene=1, category=c, detail="bad framing")]) for c in ("pacing", "visual")]
        revised, _ = editorial.reshoot_context(project, draft, issues)
        self.assertIn("reshoot", revised["shots"][0])
        between = json.dumps([dict(scene=2, category="narration")])
        retry, _ = editorial.reshoot_context(project, draft, [issues[0], between, issues[1]])
        self.assertEqual(retry, revised)
        self.assertEqual(editorial.reshoot_context(project, draft, [*issues, between])[0], draft)
        self.assertEqual(revised["shots"][1], draft["shots"][1])
        for attr in ("existing_only", "recorded_narration", "provided_narration", "uploaded_visuals"):
            kept, _ = editorial.reshoot_context({**project, attr:True}, draft, issues)
            self.assertEqual(kept, draft)
        self.assertEqual(draft["shots"][0]["visual"], "same view")

    def test_unfinished_structured_answer_is_distinct_from_connection_failure(self):
        with patch.object(providers, "build_opener") as opener:
            response = MagicMock()
            response.__iter__.return_value = [json.dumps(dict(done=True, message={"content": '{"layers": ['}))]
            opener.return_value.open.return_value.__enter__.return_value = response
            with self.assertRaises(providers.IncompleteReply):
                providers.ollama("draw", {})

    def test_schematic_retries_one_compact_reply_and_never_draws_invalid_data(self):
        for outcomes, error, count in [
                ([providers.IncompleteReply(), {"suitable": False}], None, 2),
                ([providers.IncompleteReply(), providers.IncompleteReply()], ValueError, 2),
                ([providers.ProviderUnavailable()], providers.ProviderUnavailable, 1)]:
            with (self.subTest(count=count, error=error), tempfile.TemporaryDirectory() as folder,
                  patch.object(schematic, "generate", side_effect=outcomes) as generate,
                  patch.object(schematic, "render_cached") as draw):
                def attempt():
                    return schematic.take("ollama", "test", dict(visual="x", motion="y", narration="z",
                                          references=["R"]), [{"id":"R", "excerpt":"text"}], "tr", Path(folder), True)
                if error:
                    with self.assertRaises(error):
                        attempt()
                else:
                    self.assertIsNone(attempt())
                self.assertEqual(generate.call_count, count)
                if count == 2:
                    self.assertEqual(generate.call_args.args[2]["properties"]["layers"]["maxItems"], 8)
                self.assertEqual(schematic.DESIGN["properties"]["layers"]["maxItems"], 16)
                draw.assert_not_called()

    def test_repair_confirmed_template_only_when_compatible(self):
        project = dict(genre="factual", motion=8)
        shot = dict(kind="diagram", motion='{"action_cue":"compression"}',
                    action_cue="compression", visual="Piston inside a cylinder")
        story = dict(style="technical", shots=[shot, dict(shot, required_media="video"),
                                                dict(shot, asset_number=1), dict(shot, kind="documentary")])
        with patch.object(editorial, "generate", return_value={
                "scene_1":dict(motion="The piston moves up.", piston_view="compression")}) as gen:
            self.assertTrue(editorial.repair_shot_directions("ollama", story, project))
            self.assertEqual(list(gen.call_args.args[2]["properties"]), ["scene_1"])
            self.assertEqual(story["shots"][0]["piston_view"], "compression")
            self.assertEqual(story["shots"][0]["motion"], "The piston moves up.")
            self.assertFalse(editorial.repair_shot_directions("ollama", story, project, story))

    def test_story_timing_uses_matching_alternate_and_rejects_unfinished_lines(self):
        shot = dict(narration="Bir yaprak yavaşça ağacın altına düştü.")
        guide = [dict(shot, alternate="Yaprak düştü."), dict(shot, alternate="Yaprağın altına")]
        project = dict(brief="Sonbahar", language="tr", scene_guide=guide)
        candidate = dict(shots=[dict(shot), dict(shot)])
        failure = json.dumps([dict(scene=n, category="shot_duration", narration_ms=5000) for n in (1, 2)])
        with patch.object(editorial, "generate", return_value={"scene_2":"Yaprağın altına"}) as gen:
            self.assertIsNone(editorial.fit_spoken_shots("ollama", project, candidate, failure))
            self.assertEqual(gen.call_args.args[2]["properties"], {"scene_2":editorial.STRING})
            self.assertNotIn("maxLength", editorial.STRING)
            gen.return_value = {"scene_2":"Yaprak yere düştü."}
            fixed = editorial.fit_spoken_shots("ollama", project, candidate, failure)
            self.assertEqual(fixed["shots"][0]["narration"], guide[0]["alternate"])
            self.assertEqual(fixed["shots"][1]["narration"], gen.return_value["scene_2"])
            guide[0]["narration"] = "Eski taslak."
            self.assertIsNone(editorial.fit_spoken_shots("ollama", project, candidate, failure))

    def test_timing_fix_is_local_and_does_not_mutate_checkpoint(self):
        shot = dict(narration="Bir yaprak yavaşça ağacın altına düştü.", caption_phrases=["Bir yaprak"],
                    motion="A leaf falls.", action_cue="yavaşça")
        candidate = {"shots": [dict(shot), dict(shot)]}
        failure = json.dumps([dict(scene=2, category="shot_duration", narration_ms=5000)])
        project = dict(brief="Sonbahar", language="tr")
        with patch.object(editorial, "generate", return_value={"scene_2":"Yaprak düştü."}) as gen:
            fixed = editorial.fit_spoken_shots("ollama", project, candidate, failure)
            self.assertEqual(fixed["shots"][0], shot)
            self.assertEqual(fixed["shots"][1], dict(shot, narration="Yaprak düştü.", caption_phrases=[], action_cue=""))
            self.assertEqual(candidate["shots"][1], shot)
            gen.return_value = {"scene_2":shot["narration"]}
            self.assertIsNone(editorial.fit_spoken_shots("ollama", project, candidate, failure))
            self.assertIsNone(editorial.fit_spoken_shots("ollama", project, candidate, failure.replace("shot_duration", "visual")))
            self.assertEqual(gen.call_count, 2)
