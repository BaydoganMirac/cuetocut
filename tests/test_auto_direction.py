import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cuetocut.engine import (editorial, film_look, hyperframes, production, scene_route,
                             studio, three_scene, web_scene)
from tests.test_web_scene import SOURCES, WEB


def brief(topic="Kapı nasıl açılır?", *, provider="codex", graphics=True, three=True, blender=True):
    project = dict(id="p", genre="factual", style="auto", language="tr", sources_only=True,
                   brief=topic, motion=8, device_draft=True, target_seconds=15, voice_frames=[75,87,94,89])
    scene_route.configure(project, provider, graphics, three=three, blender=blender)
    return project


def draft(p, methods, provider="codex"):
    shots = [dict(footage=method, motion="Door swings out.", visual=f"Hinged copper door {i}",
                  narration="Kapı açılıyor.", action_cue="", references=["a"], motion_value=2,
                  purpose="Show the rotating door", end_state=f"Opened to position {i}")
             for i, method in enumerate(methods)]
    look = dict(palette="copper", identity="Copper door, steel hinge", screen_direction="right")
    result = dict(style="technical", title="Kapı", shots=shots, film_look=look)
    with patch.object(editorial, "generate", return_value=result) as ask:
        story = editorial.plan(provider, p, {}, SOURCES, [])
    schema = ask.call_args.args[2]
    assert "film_look" in schema["required"]
    return story, set(schema["properties"]["shots"]["items"]["properties"]["footage"]["enum"])


def example():
    return dict(yaw=-10, end_yaw=16, elevation=12, end_distance=9,
                parts=[dict(shape="box", color="orange", finish="metal", size=[1.3,1.8,.4],
                            position=[-.45,0,0], end_position=[.6,.15,.1], rotation=[0,0,0],
                            end_rotation=[0,60,0], start=0, stop=1, easing="smooth")])


class DirectionTests(unittest.TestCase):
    def test_topic_needs_no_technical_words_and_guides_do_not_override_selection(self):
        p = brief()
        p["scene_guide"] = [dict(method="pendulum", narration="Kapı açılıyor.", opening="Swing", action="Moves")
                            for _ in range(4)]
        methods = ["three","web","constructed","diagram"]
        story, choices = draft(p, methods)
        self.assertTrue({"documentary",*methods} <= choices)
        score = studio.plan(p, story)
        self.assertEqual([b["route"] for b in score], ["three","web","constructed","schematic"])
        self.assertEqual(score[0]["incoming"], "")
        for first, second in zip(score, score[1:]):
            self.assertEqual(first["end_state"], second["incoming"])
            self.assertEqual(first["look"], second["look"])
            self.assertEqual(first["next_opening"], second["visual"])
        self.assertEqual(studio.constructed_group(score)[0][0]["incoming"], "Opened to position 1")
        for field in ("purpose", "end_state"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                studio.plan(p, dict(story,shots=[dict(story["shots"][0], **{field:""})]))
        with self.assertRaises(ValueError):
            studio.plan(p,dict(story,film_look=dict(story["film_look"],palette="unknown")))

    def test_capabilities_and_explicit_instructions(self):
        for provider in ("claude", "gemini", "codex"):
            p = brief(provider=provider, graphics=False, blender=False)
            story, choices = draft(p, ["diagram"]*4, provider)
            self.assertFalse({"web","three","constructed"} & choices)
            p = brief(provider=provider, three=False)
            _, choices = draft(p, ["web"]*4, provider)
            self.assertNotIn("three", choices)
            self.assertEqual("constructed" in choices, provider == "codex")
        with self.assertRaisesRegex(ValueError, "WebGL"):
            brief("Three.js animasyonu hazırla", three=False)
        p = brief("Three.js ile 3B animasyon hazırla",provider="claude",blender=False)
        with self.assertRaisesRegex(ValueError,"Three.js"):
            draft(p, ["diagram"]*4, "claude")
        self.assertNotIn("construct_scene", p)
        story, _ = draft(p, ["three"]*4, "claude")
        self.assertEqual({s["route"] for s in studio.plan(p,story)}, {"three"})
        self.assertTrue(brief("Tamamı 3B olsun")["construct_scene"])
        self.assertNotIn("auto_direct",brief(provider="ollama"))

    def test_delivery_retakes_timing_and_source_constraints(self):
        p = brief()
        story,_ = draft(p, ["three","web"]*2)
        with (tempfile.TemporaryDirectory() as tmp, patch.object(web_scene,"take",return_value=Path("out.mp4")),
              patch.object(production.action,"inspect_action",return_value={"state":"visible"}) as inspect):
            media,_ = production.make_media(dict(id="t",kind="produce",provider="codex"),p,story,
                                            Path(tmp),Path(tmp),[],None,sources=SOURCES,notify=lambda *_:None)
            self.assertEqual([m["motion_frames"] for m in media],p["voice_frames"])
            self.assertEqual([m["source_method"] for m in media], ["three","web"]*2)
            self.assertTrue(all(c.kwargs["procedural"] for c in inspect.call_args_list))
            scene_route.check_delivery(p,story,media)
            media[0]["source_method"]="web"
            with self.assertRaises(ValueError):
                scene_route.check_delivery(p,story,media)
            original = story["shots"][0]["visual"]
            story["shots"][0]["visual"] = "A measured bar chart"
            with self.assertRaises(ValueError):
                studio.plan(p,story)
            story["shots"][0]["visual"] = original
            story["shots"][0]["required_media"]="video"
            with self.assertRaises(ValueError):
                studio.plan(p,story)

    def test_continuous_cuts_lock_geometry_and_start_at_exact_final_pose(self):
        first = example()
        move = dict(part=0,end_rotation=[0,85,0],end_position=[1,.1,.2],start=0,stop=1,easing="smooth")
        change = dict(yaw=20,end_yaw=30,elevation=18,end_distance=8.5,moves=[move])
        second = three_scene.continue_stage(first,change)
        old, new = first["parts"][0], second["parts"][0]
        self.assertEqual(old["end_position"],new["position"])
        self.assertEqual(old["end_rotation"],new["rotation"])
        self.assertEqual(old["size"],new["size"])
        self.assertNotEqual(old["position"],new["position"])
        for bad in (dict(move,part=-1),dict(move,size=[1,1,1]),dict(move,part=True)):
            with self.assertRaises(ValueError):
                three_scene.continue_stage(first,dict(change,moves=[bad]))

    def test_bounded_scene_data(self):
        self.assertEqual(three_scene.validate(example()),example())
        for delta in (dict(shape="load"), dict(texture="https://example.org"), dict(color="custom"),
                      dict(size=[1,2]), dict(stop=0), dict(start=True), dict(rotation=[0,0,float("nan")]),
                      dict(position=[20,0,0]), dict(end_rotation=[0,0,0],end_position=[-.45,0,0])):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                three_scene.validate(dict(example(),parts=[dict(example()["parts"][0],**delta)]))
        for delta in (dict(js="alert(1)"),dict(parts=example()["parts"]*37),dict(yaw=999)):
            with self.assertRaises(ValueError):
                three_scene.validate(dict(example(),**delta))

    def test_palette_and_incoming_pose_are_part_of_cache(self):
        p = brief()
        story,_ = draft(p, ["web","three"]*2)
        first, second = studio.plan(p,story)[:2]
        web = dict(WEB,css="#art{background:#101C2A;color:#F29952}")
        def draw(program, target, frames, **kwargs):
            target.write_bytes(b"ok")
        with (tempfile.TemporaryDirectory() as tmp,patch.object(web_scene,"render",side_effect=draw) as render,
              patch.object(web_scene,"generate",side_effect=[WEB,web,example(),example(),example()]) as ask):
            def take(b):
                return web_scene.take("codex", p, b, SOURCES, Path(tmp),lambda *_:None)
            take(first)
            self.assertIn("exact #RRGGBB",ask.call_args.args[1])
            old = take(second)
            self.assertEqual(render.call_args.kwargs["colors"],film_look.PALETTES["copper"])
            self.assertEqual(old, take(second))
            self.assertNotEqual(old, take(dict(second,incoming="New pose")))
            story["film_look"]["palette"] = "ocean"
            self.assertNotEqual(old,take(studio.plan(p,story)[1]))
            self.assertEqual(ask.call_count,5)
            self.assertEqual(json.loads(old.with_suffix(".json").read_text()),example())

    def test_tampered_graphics_cannot_run_or_overwrite_old_install(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(hyperframes,"installed",return_value=True):
            root = Path(tmp)
            folder = root / hyperframes.THREE_DIR
            folder.mkdir()
            file = folder / "three.cjs"
            file.write_bytes(b"wrong")
            self.assertFalse(hyperframes.three_ready(root))
            with self.assertRaises(ValueError):
                hyperframes.install_three(root)
            self.assertEqual(file.read_bytes(),b"wrong")

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_THREE"),"Optional Three.js and WebGL 2")
    def test_true_three_renderer(self):
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,
                {hyperframes.ENV:os.environ["CUETOCUT_TEST_HYPERFRAMES"]})):
            self.assertTrue(web_scene.three_available())
            target = Path(tmp)/"test.mp4"
            web_scene.render(example(),target,12,colors=film_look.PALETTES["plum"])
            self.assertEqual(int(web_scene.probe(target)["streams"][0]["nb_frames"]),12)
