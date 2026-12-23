import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4

from cuetocut.engine import blender_scene, channel_studio, director, quality, storytelling, studio, workshop


class WorkshopTests(TestCase):
    def test_twin_kinematics_and_valve_clearance(self):
        import math
        from cuetocut.engine.bench_spec import bank_pose, valve_lift
        for degree in range(-720, 721):
            for right in (True, False):
                x, z, tilt, height = bank_pose(degree, right)
                self.assertAlmostEqual(x + .635*math.sin(tilt), 0)
                self.assertAlmostEqual(z + .635*math.cos(tilt), height)
                bank = math.radians(45 if right else -45)
                self.assertAlmostEqual(x*math.cos(bank)+z*math.sin(bank), .18*math.sin(math.radians(degree+45)))
                self.assertAlmostEqual(z*math.cos(bank)-x*math.sin(bank), .18*math.cos(math.radians(degree+45)))
                if right:
                    intake, exhaust = valve_lift(degree)
                    self.assertEqual(intake>0, 0<degree<180)
                    self.assertEqual(exhaust>0, 540<degree<720)
                    self.assertLess(height+.0865, .94-max(intake,exhaust))
        for bank in (True,False):
            self.assertGreater(bank_pose(0,bank)[3],bank_pose(90,bank)[3])
            self.assertLess(bank_pose(180,bank)[3],bank_pose(270,bank)[3])

    def test_crank_intervals_are_bounded_and_match_at_the_cut(self):
        a = dict(self.shot,view="twin_pair",start_deg=-60,end_deg=0)
        b = dict(a,scene=2,view="twin_bore",start_deg=0,end_deg=180)
        score = self.beats*2
        reply = dict(self.reply, turbo=False, takes=[a,b])
        self.assertEqual(workshop.plan_from(reply,score)["takes"][1]["frames"],138)
        for change in (dict(start_deg=1), dict(end_deg=0), dict(end_deg=361),
                       dict(end_deg=True), dict(start_deg=-780), dict(end_deg=720.0)):
            with self.assertRaises(ValueError):
                workshop.plan_from(dict(reply, takes=[a,dict(b,**change)]),score)

    def test_interrupted_twin_preview_needs_review_but_not_new_direction(self):
        self.job["brief"] = "V-twin motorcycle mechanics"
        take = dict(self.shot,view="twin_pair",start_deg=0,end_deg=90)
        self.ask.side_effect = [dict(self.reply,turbo=False,takes=[take]),director.DirectorTimeout(),self.passed]
        with self.assertRaises(director.DirectorTimeout):
            self.build()
        self.assertTrue(list(self.cache.glob("*.pending")))
        self.assertFalse(list(self.cache.glob("assembly-*.json")))
        self.build()
        self.assertFalse(list(self.cache.glob("*.pending")))
        self.assertEqual([c.args[1] for c in self.ask.call_args_list],
                         [workshop.TWIN_FORMAT,workshop.construction.REVIEW,workshop.construction.REVIEW])

    def setUp(self):
        self.cache = Path(self.enterContext(TemporaryDirectory()))
        self.job = dict(brief="What does a motorcycle turbo do?", construct_scene=True)
        self.beats = [dict(scene=1, frames=138, references=["manual"], narration="Look at the shaft.")]
        self.shot = dict(scene=1, view="shaft", yaw=0, pitch=0, scale=100)
        self.reply = dict(use=True, paint="blue", turbo=True, takes=[self.shot])
        self.passed = dict(approved=True, repair="none", scenes=[], reason="Visible")
        self.source = [dict(id="manual", excerpt="Two wheels are on one shaft.")]
        self.enterContext(patch.object(workshop.spatial, "executable", return_value="blender"))
        self.enterContext(patch.object(director, "codex_model", return_value=""))
        self.ask = self.enterContext(patch.object(director, "codex_json"))
        self.preview = self.enterContext(
            patch.object(workshop, "preview", side_effect=lambda cache, plan, path: path.write_bytes(b"render"))
        )

    def build(self):
        return studio.build(self.cache, self.job, self.beats, self.source, Mock())

    def test_mechanical_route_needs_real_sources_and_must_respect_required_footage(self):
        for fields in (
            dict(references=[]),
            dict(references=["other"]),
            dict(asset_number=2),
            dict(required_media="upload"),
            dict(original_constraints=["locked"]),
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                studio.build(self.cache, self.job, [dict(self.beats[0], **fields)], self.source, Mock())
        self.ask.assert_not_called()

    def test_opt_out_unrelated_topics_and_reserved_shots_use_existing_pipeline(self):
        for project, beats in (
            (dict(self.job, construct_scene=False), self.beats),
            (dict(self.job, brief="A helicopter"), self.beats),
            (self.job, [dict(self.beats[0], motion_take="locked")]),
        ):
            self.assertIsNone(workshop.build(self.cache, project, beats, [], Mock(), ""))
        self.ask.assert_not_called()
        self.ask.return_value = {"use": False}
        self.assertIsNone(workshop.build(self.cache, self.job, self.beats, [], Mock(), ""))
        self.preview.assert_not_called()

    def test_trusted_frame_count_and_no_executable_or_unbounded_fields(self):
        for changed in (
            dict(script="custom.py"),
            dict(view="../../file"),
            dict(view=[]),
            dict(frames=25),
            dict(yaw=13),
            dict(pitch=-7),
            dict(scale=float("nan")),
            dict(scene=True),
        ):
            with self.subTest(fields=changed), self.assertRaises(ValueError):
                workshop.plan_from(dict(self.reply, takes=[dict(self.shot, **changed)]), self.beats)
        for changed in (dict(turbo=False), dict(takes=[]), dict(paint="other")):
            with self.assertRaises(ValueError):
                workshop.plan_from(dict(self.reply, **changed), self.beats)
        plan = workshop.plan_from(self.reply, self.beats)
        self.assertEqual(plan["takes"][0]["frames"], 138)
        with self.assertRaises(ValueError):
            workshop.render(self.cache, plan, 0, 52)

    def test_approved_proof_reused_only_when_intact(self):
        self.ask.side_effect = [self.reply, self.passed] * 2
        graph, key = self.build()
        self.assertEqual(self.build(), (graph, key))
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(graph["assembly"]["takes"][0]["view"], "shaft")
        (self.cache / f"assembly-{key}.jpg").write_bytes(b"changed")
        self.build()
        self.assertEqual(self.ask.call_count, 4)

    def test_same_rejected_preview_does_not_trigger_a_rebuild_or_another_screening(self):
        self.job["generated_guide"] = True
        bad = dict(approved=False, scenes=[1], repair="motion", reason="Mil sıçrıyor.")
        self.ask.side_effect = [self.reply, bad, self.reply]
        with self.assertRaisesRegex(RuntimeError, "Mil sıçrıyor"):
            self.build()
        self.assertEqual(self.preview.call_count, 1)
        self.assertFalse(list(self.cache.glob("*.json")))

    def test_angles_link_only_adjacent_shots_and_ignore_camera_motion(self):
        for frames in (62, 110, 207):
            takes = [dict(view=v, frames=f) for v, f in zip(
                ("turbine", "shaft", "compressor", "lag"), (165, frames, 127, 102))]
            start = [workshop.rotor_phase(takes, i) for i in range(4)]
            for i in (0, 1):
                end = start[i] + 3.05 * takes[i]["frames"] / 24
                self.assertAlmostEqual(start[i + 1] - end, 3.05 / 24)
            takes[1]["pitch"] = 8
            self.assertEqual(start, [workshop.rotor_phase(takes, i) for i in range(4)])
            self.assertEqual(start[3], 0)

    def test_bad_proof_never_stamps_a_plan(self):
        bad = dict(self.passed, scenes=[1], repair="motion")
        self.ask.side_effect = [self.reply, bad, self.reply, bad]
        self.assertIsNone(workshop.build(self.cache, self.job, self.beats, [], Mock(), ""))
        self.assertEqual(self.preview.call_count, 2)
        self.assertFalse(list(self.cache.glob("*.json")))

    def test_obstructed_shot_gets_five_angles_and_a_fresh_screening(self):
        bad = dict(self.passed, approved=False, scenes=[1], repair="camera")
        self.ask.side_effect = [self.reply, bad, dict(rows=[2]), self.passed]
        graph, _ = self.build()
        self.assertEqual([len(c.args[1]["takes"]) for c in self.preview.call_args_list], [1, 5, 1])
        shot = graph["assembly"]["takes"][0]
        self.assertEqual((shot["yaw"], shot["frames"], shot["view"]), (-12, 138, "shaft"))
        self.assertIs(self.ask.call_args.args[1], workshop.construction.REVIEW)

    def test_measurements_support_screening_but_cannot_approve_a_hidden_part(self):
        def capture(cache, plan, path):
            path.write_bytes(b"render")
            return [{"shaft_rad": [0.0, .25, .5]}]

        self.preview.side_effect = capture
        blocked = dict(self.passed, approved=False, scenes=[1], repair="rig", reason="Covered shaft")
        self.ask.side_effect = [self.reply, blocked, dict(use=False)]
        self.assertIsNone(workshop.build(self.cache, self.job, self.beats, [], Mock(), ""))
        self.assertIn('"shaft_rad": [0.0, 0.25, 0.5]', self.ask.call_args_list[1].args[0])
        self.assertFalse(list(self.cache.glob("assembly-*.json")))
        report, = self.cache.glob("assembly-*.review-1.txt")
        self.assertIn("Covered shaft", report.read_text(encoding="utf8"))

    def test_full_3d_design_never_forces_fast_drafting(self):
        self.ask.return_value = {"parts": []}
        studio.validated("brief", studio.DESIGN, lambda x: x, Mock())
        self.assertFalse(self.ask.call_args.kwargs.get("drafting"))

    def test_freeform_meshes_have_valid_faces_and_reject_bad_paths(self):
        def form(row):
            design = dict(forms=["part " + row], materials=[], lighting="softbox")
            return blender_scene.studio_design(design, {"part": ("world", "box")})[0]["part"]

        for row in ("sweep .1 0 0 0 .6 .1 .2 .7 -.2 .5", "coil 7 .05 -1", "impeller 12 .07 .53"):
            vertices, faces = blender_scene.profile_mesh(form(row), (1, 1, 1))
            self.assertGreater(len(vertices), 24)
            self.assertTrue(all(0 <= i < len(vertices) for face in faces for i in face))
        for row in (
            "sweep .1 0 0 0 0 0 0",
            "sweep .1 0 0 0 .4 0 0 0 0 0",
            "sweep .2 0 0 0 1 1 1",
            "coil 20 .13 1",
            "coil 7.5 .05 1",
            "impeller 8 .05 nan",
            "impeller 80 .07 .5",
        ):
            with self.subTest(row=row), self.assertRaises(ValueError):
                form(row)


@skipUnless(os.environ.get("CUETOCUT_TEST_BLENDER") == "1", "Local Blender shaft visibility")
class ShaftVisibilityTests(TestCase):
    def test_crank_clearance_through_two_revolutions(self):
        self.run_blender("blender_crank.py")

    def test_rotating_index_remains_visible_at_the_broadside_reveal(self):
        self.run_blender("blender_shaft.py")

    def run_blender(self, filename):
        script = Path(__file__).with_name(filename).resolve()
        subprocess.run(
            [
                workshop.spatial.executable(),
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(script),
            ],
            check=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
        )


class ChannelStudioTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.job = dict(mode="hybrid", provider="codex", channel=str(uuid4()))
        self.folder = self.root / "channel-studio" / self.job["channel"]
        self.folder.mkdir(parents=True)
        self.profile = self.folder / "profile.json"
        self.profile.write_text(json.dumps(dict(playful=True, english_voice="am_puck")), encoding="utf8")

    def test_high_reasoning_only_in_hybrid_blender_jobs(self):
        job = dict(self.job, topic="V twin.\nFully 3D Blender.")

        def cli(command, **kwargs):
            (kwargs["cwd"] / "plan.json").write_text('{"ok":true}')
            return subprocess.CompletedProcess(command, 0, stderr=b"")

        with (
            patch.object(director.shutil, "which", return_value="codex"),
            patch.object(director.subprocess, "run", side_effect=cli) as run,
        ):
            with channel_studio.session(job, self.root):
                for draft in (False, True):
                    director.codex_json("camera", {}, drafting=draft, model="")
                    command = run.call_args.args[0]
                    self.assertIn('model_reasoning_effort="high"', command)
                    self.assertIn("read-only", command)
                    self.assertIn("shell_tool", command)
            with channel_studio.session(dict(job, topic="Regular topic"), self.root):
                director.codex_json("text", {}, model="")
                self.assertNotIn('model_reasoning_effort="high"', run.call_args.args[0])
        self.assertFalse(channel_studio.FULL_3D.get())

    def test_profile_never_leaks_across_jobs_or_providers(self):
        with channel_studio.session(self.job, self.root):
            self.assertTrue(channel_studio.playful())
            self.assertEqual(channel_studio.speaker(), "am_puck")
            for change in (
                dict(channel=str(uuid4())),
                dict(provider="other"),
                dict(mode="cloud"),
                dict(channel="../"),
            ):
                with channel_studio.session(dict(self.job, **change), self.root):
                    self.assertFalse(channel_studio.playful())
                    self.assertIsNone(channel_studio.speaker())
            self.assertTrue(channel_studio.playful())
        self.assertFalse(channel_studio.playful())

    def test_pinned_artwork_must_match_local_file(self):
        data = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + b"\0\0\0\x01" * 2 + b"\x08\x06" + bytes(8)
        mark = self.folder / "wordmark.png"
        self.profile.write_text(json.dumps(dict(wordmark_sha256=hashlib.sha256(data).hexdigest())))
        for image in (None, data + b"changed"):
            if image:
                mark.write_bytes(image)
            with self.assertRaises(ValueError), channel_studio.session(self.job, self.root):
                self.fail("must stop on missing or substituted artwork")
        mark.write_bytes(data)
        with channel_studio.session(self.job, self.root):
            self.assertTrue(channel_studio.stage_logo(self.root))
        self.assertEqual((self.root / "wordmark.png").read_bytes(), data)

    def test_tempo_and_hold_follow_the_line(self):
        question = channel_studio.performance("Really?")
        reaction = channel_studio.performance("Wow!")
        self.assertGreater(question[1], reaction[1])
        self.assertGreater(reaction[0], question[0])
        self.assertGreater(question[2], channel_studio.performance("Of course.")[2])

    @skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_logo_survives_both_hd_exports_and_the_audio_mix(self):
        from cuetocut.engine import cut, media

        def ff(*args):
            return subprocess.check_output(["ffmpeg", "-v", "error", *args], cwd=self.root, timeout=25)

        ff("-f", "lavfi", "-i", "color=black:s=180x320", "-frames:v", "1", "fixture.png")
        ff("-f", "lavfi", "-i", "color=white:s=128x32,format=rgba", "-frames:v", "1", "logo.png")
        ff("-f", "lavfi", "-i", "sine=duration=2", "voice.wav")
        logo = (self.root / "logo.png").read_bytes()
        (self.folder / "wordmark.png").write_bytes(logo)
        self.profile.write_text(json.dumps(dict(wordmark_sha256=hashlib.sha256(logo).hexdigest())))
        story = dict(
            title="",
            social_caption_layout=True,
            shots=[dict(narration="Still moving.", sound="none", music="reveal", motion_value=0)],
        )
        recording = dict(duration=2, groups=[[dict(text="Still moving.", start=0.1, end=1.5)]])
        out = self.root / "out"
        source = dict(path=self.root / "fixture.png", video=False, camera={"assembly": "drive"})
        with channel_studio.session(self.job, self.root):
            cut.assemble(
                story,
                [source],
                out,
                self.root,
                "en",
                self.root / "voice.wav",
                Mock(),
                recording,
                platform_exports=True,
            )
        for take in (out / "video.mp4", out / "platform-render" / "picture.mp4"):
            stream = media.probe(take)["streams"][0]
            self.assertEqual((stream["width"], stream["height"], int(stream["nb_frames"])), (1080, 1920, 48))
            pixel = ff(
                "-ss",
                "1.6",
                "-i",
                str(take),
                "-vf",
                "crop=8:8:100:126,format=gray",
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-",
            )
            self.assertGreater(min(pixel), 220)
        self.assertIn("audio", [s["codec_type"] for s in media.probe(out / "video.mp4")["streams"]])

    def test_detached_joke_and_invented_reaction_cannot_pass(self):
        project = dict(brief="The surprise", genre="fiction", language="en", direct_story=True)
        shots = [dict(narration=t) for t in ("My tire hates surprises.", "I bought a turbo.", "My tire quit.")]
        verdict = dict(
            opening="My tire",
            change="bought a turbo",
            payoff="My tire quit",
            verdict="pass",
            scene=3,
            reason="The tire reacts.",
            final_role="return",
            final_quote="My tire quit.",
            human_quote="My tire quit.",
            turn_of_feeling="Surprise turns into regret.",
            character="earned",
        )
        with channel_studio.session(self.job, self.root):
            for change in (
                dict(character="generic"),
                dict(character="flat"),
                dict(human_quote="Never said."),
                dict(turn_of_feeling=""),
            ):
                with self.subTest(change=change), self.assertRaises(quality.QualityFailure):
                    storytelling.review(
                        "codex", project, shots, judge=Mock(return_value=dict(verdict, **change))
                    )
            self.assertTrue(storytelling.review("codex", project, shots, judge=Mock(return_value=verdict)))
