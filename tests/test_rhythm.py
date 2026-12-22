import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cuetocut_client as desktop
from cuetocut.engine import finishing, film_look, remotion, render, scene_route, voice, whole_voice


def shot(need, **props):
    return dict(visual_need=need, kind="diagram", references=["a"], motion_value=2,
                narration="Toplam kırk dokuz kare.", **props)


class RhythmTests(unittest.TestCase):
    project = dict(brief="Satranç tahtası", genre="factual", auto_direct=True,
                   three_scenes=True, web_scenes=True, webgl_scenes=True)

    def test_compact_caption_clears_with_speech_and_is_part_of_the_edit_signature(self):
        from cuetocut.engine import cut
        story = dict(title="", adaptive_captions=True, social_caption_layout=True,
                     shots=[shot("other")])
        cues = [(0, 72, story["shots"][0]["narration"])]
        def render_script(version, social=True):
            story["edit_version"] = version
            scene = dict(start=0, picture_sha256="image")
            styles = cut.caption_positions(story, [scene], [cues], "", {}, False)
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                render.write_captions(work,cues,"",(720,1280),columns=24,styles=styles,
                    social=social,colors=film_look.PALETTES["forest"],
                    bands=[dict(scene["caption_band"],start=0,end=96)],balanced=True)
                return scene["caption_sha256"],(work/"baslik-ve-altyazi.ass").read_text(encoding="utf8")
        old, prior = render_script("rhythm-1")
        self.assertIn(",Bant,,",prior)
        for profile in (True, "tiktok"):
            signature, script = render_script("rhythm-2",profile)
            self.assertNotEqual(old, signature)
            self.assertNotIn(",Bant,,",script)
            self.assertIn("0:00:03.00,Altyazı,,",script)
            self.assertIn(",3,4,0,2,",script)

    def test_planner_carries_intent_to_the_recorded_shot_list(self):
        from cuetocut.engine import editorial, studio
        from tests.test_auto_direction import brief
        from tests.test_web_scene import SOURCES
        project = brief("Kareleri nasıl sayarız?")
        needs = ("spatial", "continuity", "flow", "graphic")
        shots = [dict(footage="web", visual_need=need, motion_value=2, references=["a"],
                      visual="Grid of squares", motion="Trace an outline", accent="", action_cue="",
                      narration="Kareleri sayalım.", purpose="Count", end_state="Outline", join="match")
                 for need in needs]
        data = dict(style="technical", title="Kare", shots=shots,
                    film_look=dict(palette="copper", identity="Maple", screen_direction="right"))
        with patch.object(editorial, "generate", return_value=data) as generate:
            story = editorial.plan("codex", project, {}, SOURCES, [])
        schema = generate.call_args.args[2]["properties"]["shots"]["items"]
        self.assertTrue({"visual_need", "accent"}.issubset(schema["required"]))
        beats = studio.plan(project, story)
        self.assertEqual([b["route"] for b in beats], ["three","three","web","web"])
        self.assertEqual(beats[1]["program_index"], 1)
        self.assertEqual(beats[2]["routing"]["selected"], "webgl")
        self.assertEqual(beats[-1]["start_frame"], sum(project["voice_frames"][:-1]))

    def test_intent_keeps_a_continuous_program_and_respects_data(self):
        shots = [shot("spatial"), shot("continuity"), shot("flow"), shot("graphic"),
                 shot("graphic", render_method="web", visual="Yearly chart 1970 to 2022")]
        scene_route.direct_shots(self.project, shots)
        self.assertEqual([s["routing"]["selected"] for s in shots],
                         ["three_code", "three_code", "webgl", "web", "measured"])
        self.assertEqual(shots[1]["join"], "continue")
        self.assertNotIn("render_method", shots[-1])

    def test_continuous_pair_survives_an_automatic_technique_change(self):
        shots = [shot("spatial",render_method="web",program_kind="webgl"),
                 shot("flow",render_method="web",program_kind="webgl",join="continue"),
                 shot("flow",render_method="web",program_kind="webgl",join="match")]
        scene_route.direct_shots(self.project, shots)
        self.assertEqual([s["program_kind"] for s in shots], ["three_code","three_code","webgl"])

    def test_return_matches_the_opening_technique_without_replaying_the_cutaway(self):
        shots = [shot("flow"), shot("spatial"), shot("return", render_method="three", join="continue"),
                 shot("return", required_media="video"), shot("return", visual="Yearly chart 1970 to 2022")]
        scene_route.direct_shots(self.project, shots)
        self.assertEqual(shots[2]["program_kind"], "webgl")
        self.assertEqual(shots[2]["join"], "match")
        self.assertEqual(shots[2]["routing"]["reason"], "return")
        self.assertNotIn("routing", shots[3])
        self.assertEqual(shots[4]["routing"]["selected"], "measured")

    def test_protected_sources_and_explicit_technique(self):
        shots = [shot("flow", asset_number=1), shot("graphic", required_media=True),
                 shot("flow", render_method="constructed"), shot("spatial", spatial_view="gear")]
        scene_route.direct_shots(self.project, shots)
        explicit = shot("graphic")
        scene_route.direct_shots(dict(self.project, brief="Use Three.js"), [explicit])
        limited = shot("flow")
        scene_route.direct_shots(dict(self.project, webgl_scenes=False), [limited])
        self.assertFalse(any("routing" in s for s in shots+[explicit, limited]))

    def test_callout_must_quote_spoken_words(self):
        shots = [shot("other", accent="kare"), shot("other", accent="kırk dokuz"),
                 shot("other", accent="elli"), shot("other", accent="kır")]
        scene_route.direct_shots(self.project, shots)
        self.assertEqual([s["accent"] for s in shots], ["", "kırk dokuz", "", ""])

    def test_no_wipe_over_first_event_or_continuous_take(self):
        story = dict(shots=[{}, shot("graphic", transition="fade", accent="kırk dokuz")])
        def plan(join, cue):
            return finishing.edit_plan(story, 1, 70, join, cue, .7, "Title")
        self.assertEqual(plan(False, .12)["frames"], 0)
        self.assertEqual(plan(True, None), dict(transition="cut", frames=0))
        self.assertEqual(plan(False, None)["transition"], "wipe")
        self.assertEqual(plan(False, None)["beat"], .7)
        self.assertLessEqual(plan(False, .4)["frames"], 7)
        self.assertNotIn("label", finishing.edit_plan(story, 1, 30, False, None, 1.1, "Title"))

    def test_duplicate_accent_uses_only_the_caption_and_keeps_the_sound_cue(self):
        story = dict(shots=[{}, shot("flow", accent="basınç giderek artıyor")])
        def plan(left, right, text):
            return finishing.edit_plan(story, 1, 100, False, None, 1.5, "Title",
                                       captions=[(left, right, text)])
        self.assertEqual(plan(32, 80, "BASINÇ GİDEREK ARTIYOR."), dict(transition="cut", frames=0, beat=1.5))
        self.assertIn("label", plan(0, 32, "Basınç giderek artıyor."))
        self.assertIn("label", plan(80, 90, "Basınç giderek artıyor."))
        self.assertIn("label", plan(32, 80, "Basınç artıyor."))

    def test_matching_words_in_longer_or_adjacent_captions_keep_only_the_audio_beat(self):
        story = dict(shots=[{}, shot("flow", accent="hava direncini")])
        for cues in ([(1, 42, "Bu girdap hava direncini")],
                     [(0, 45, "Bu girdap HAVA"), (45, 64, "DİRENCİNİ artırıyor.")]):
            plan = finishing.edit_plan(story, 1, 100, False, None, 1.5, "Title", captions=cues)
            self.assertEqual(plan, dict(transition="cut", frames=0, beat=1.5))
        other = [(32, 80, "Hava direncinin etkisi")]
        plan = finishing.edit_plan(story, 1, 100, False, None, 1.5, "Title", captions=other)
        self.assertEqual(plan["label"], "hava direncini")

    def test_flow_leaves_space_for_traces_above_a_lower_subject(self):
        from cuetocut.engine import caption_focus
        focus = dict(face=dict(label="none",top=0,bottom=0),part=dict(label="seed",top=340,bottom=750),
                     graphic=dict(label="ledge",top=805,bottom=850))
        for locked, expected in ((False,249),(True,820)):
            _, band = caption_focus.compose(shot("flow"), [(0,30,"Yükseliyor")], {"focus":focus}, None,
                                            locked=locked)
            self.assertEqual(band["bottom"],expected)

    def test_crowded_frame_does_not_place_captions_on_remotion_text(self):
        from cuetocut.engine import caption_focus
        observation = dict(focus={k: dict(top=276, bottom=950, label="subject")
                                  for k in ("part", "graphic", "face")})
        cues = [(1, 47, "İki satıra yayılacak bir altyazı örneği")]
        decision, band = caption_focus.compose(shot("other"), cues, observation, None, title=True)
        self.assertGreaterEqual(band["top"], 305*1.28+14)
        self.assertEqual(decision["status"], "review")

    def test_turkish_counts_need_exact_value(self):
        text = whole_voice.terms("Bugün toplam iki yüz dört kare var")
        def read(number):
            heard = [(w, i*.5, (i+1)*.5, 1) for i, w in enumerate(["Bugün", "toplam", number, "kare", "var."])]
            return whole_voice.align(text, heard, 3, "tr")
        starts, ratio = read("204")
        self.assertEqual(ratio, 1)
        self.assertTrue(1 == starts[2] < starts[3] < starts[4] < 1.5)
        for value in ("205", "2040", "20,4", "0204"):
            self.assertIsNone(read(value))

    def test_readable_sentence_break_and_no_orphan(self):
        line = "Onu sağa kaydır. Tek sırada yedi farklı yer var."
        marks = [0, .23, .59, 1.61, 1.65, 2.05, 2.27, 2.65, 2.85]
        with patch.object(finishing, "caption_starts", return_value=marks):
            cards = finishing.phrase_cues([(0, 79, line)], {0:Path("speech.wav")}, voice.Pronunciations([], "tr"))
        self.assertEqual(cards[0], (0, 39, "Onu sağa kaydır."))
        self.assertEqual(" ".join(c[2] for c in cards), line)
        balanced = render.balance_caption("sırada yedi farklı yer\nvar.", 24)
        self.assertEqual(balanced.split(), line.split()[-5:])
        self.assertGreater(len(balanced.splitlines()[1].split()), 1)
        self.assertEqual(render.balance_caption("Yedi sıra, kırk dokuz\nkare daha.", 24),
                         "Yedi sıra,\nkırk dokuz kare daha.")

    def test_flat_or_inconsistent_reading_scores_worse(self):
        def cost(span, step):
            return whole_voice.delivery_cost([dict(text="Tahtada kaç kare var?",tone="curious")],
                [SimpleNamespace(seconds=1.6, span_st=span)], [dict(reference_st=1, level_step_db=step)], "tr")
        self.assertLess(cost(4, 1), cost(1, 1))
        self.assertLess(cost(4, 1), cost(4, 8))

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_REMOTION"), "Local Remotion required")
    def test_render_motion_and_reuse_checked_layer(self):
        root = Path(os.environ["CUETOCUT_TEST_REMOTION"])
        props = dict(label="Kırk dokuz", frames=24, sweep=8, index=2, count=4,
                     palette=film_look.PALETTES["copper"], type="accent")
        with tempfile.TemporaryDirectory() as tmp:
            movie = remotion.overlay(root, props, Path(tmp))
            with patch.object(remotion, "installed", side_effect=AssertionError):
                self.assertEqual(movie, remotion.overlay(root, props, Path(tmp)))

    def test_basic_install_reuses_environment_and_omits_speech(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = desktop.LocalPlayback(desktop.Client("http://127.0.0.1:8765"), root / "index.json")
            worker = desktop.JobAgent(local, threading.Event())
            worker.requirements = Path(desktop.__file__).with_name("requirements-engine.txt")
            core = worker.requirements.with_name("requirements-core.txt")
            self.assertIn("-r requirements-core.txt", worker.requirements.read_text())
            self.assertEqual({p.split("==")[0] for p in core.read_text().splitlines()},
                             {"websockets", "opencv-python-headless"})
            with patch.object(worker, "base_python", return_value=sys.executable), \
                    patch.object(desktop, "run_preparation_process") as run:
                worker.prepare_dependencies(core=True)
                worker.prepare_dependencies()
                args = [c.args[0] for c in run.call_args_list]
                self.assertEqual(args[1][-1], str(core))
                self.assertEqual(args[1][0], args[4][0])
                self.assertEqual(args[4][-1], str(worker.requirements))
