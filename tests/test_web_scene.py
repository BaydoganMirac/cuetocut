import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cuetocut.engine import editorial, hyperframes, production, scene_route, studio, web_scene

WEB = dict(html='<div id="art"><svg width="720" height="1280"><circle id="dot" cx="80" cy="580" '
                'r="60" fill="#ff5400"/></svg></div>',
           css='#art{background:#183042}',
           js="const u=(1-Math.cos(t*Math.PI))/2; attr('dot','cx',80+540*u);")
SOURCES = [dict(id="a", excerpt="A hinge turns and a door opens.")]


def project(topic="Kapının açılışını 3B ve HTML animasyonuyla göster."):
    p = dict(id="p", genre="factual", style="auto", language="tr", sources_only=True,
             brief=topic, motion=8, device_draft=True, target_seconds=15, voice_frames=[75,87,94,89])
    scene_route.configure(p, "codex", True)
    return p


def story_for(p):
    shots = [dict(footage=method, motion="Door swings out.", visual="Hinged door",
                  narration="Kapı açılıyor.", action_cue="", references=["a"], motion_value=2)
             for method in ("web", "constructed", "web", "constructed")]
    for s in shots:
        s.update(purpose="Explain the hinge", end_state="Door open")
    look = dict(palette="copper", identity="Copper door", screen_direction="left to right")
    with patch.object(editorial, "generate", return_value=dict(style="technical", title="Kapı", shots=shots,
                                                              film_look=look)) as ask:
        story = editorial.plan("codex", p, {}, SOURCES, [])
    choices = ask.call_args.args[2]["properties"]["shots"]["items"]["properties"]["footage"]["enum"]
    assert {"web", "constructed", "documentary", "diagram"} <= set(choices)
    return story


class WebSceneTests(unittest.TestCase):
    def test_explicit_scope_and_optional_install(self):
        for topic in ("3 boyutlu bir video istiyorum", "Tamamı 3B olsun, HTML istemiyorum",
                      "Tamamen 3D ve hareketli grafikler"):
            p = project(topic)
            self.assertTrue(p["construct_scene"])
            self.assertNotIn("mixed_scene", p)
            self.assertNotIn("web_scenes", p)
        self.assertTrue(project("Sadece mekanizmayı 3B göster.")["mixed_scene"])
        p = dict(style="auto", brief="Şemayı HTML animasyonu ile göster.")
        with self.assertRaisesRegex(ValueError, "Grafikler"):
            scene_route.configure(p, "codex", False)
        scene_route.configure(p, "ollama", True)
        self.assertNotIn("web_scenes", p)
        for provider in ("codex", "claude", "gemini"):
            p = dict(style="auto", brief="Nasıl çalışır?")
            scene_route.configure(p, provider, False)
            self.assertNotIn("web_scenes", p)
            scene_route.configure(p, provider, True)
            self.assertTrue(p["web_scenes"])

    def test_mixed_score_reindexes_only_the_3d_group(self):
        p = project()
        story = story_for(p)
        score = studio.plan(p, story)
        self.assertEqual([s["route"] for s in score], ["web","constructed"]*2)
        self.assertEqual([s["start_frame"] for s in score], [0,75,162,256])
        group, indices = studio.constructed_group(score)
        self.assertEqual(indices, {1:0, 3:1})
        self.assertEqual([s["scene"] for s in group], [1,2])
        self.assertEqual([s["film_scene"] for s in group], [2,4])
        self.assertEqual([s["frames"] for s in group], [87,89])
        self.assertEqual([s["scene"] for s in score], [1,2,3,4])

    def test_mixed_film_accepts_real_library_mechanisms_and_rejects_flat_substitutes(self):
        p = project()
        story = story_for(p)
        for shot in story["shots"][1::2]:
            shot.pop("render_method")
            shot["spatial_view"] = "pendulum"
        self.assertEqual([b["route"] for b in studio.plan(p,story)], ["web","mechanism"]*2)
        media = [dict(source_method=name,video=True) for name in ("web","blender")*2]
        scene_route.check_delivery(p,story,media)
        media[1]["source_method"] = "diagram"
        with self.assertRaises(ValueError):
            scene_route.check_delivery(p,story,media)

    def test_previous_sources_remain_reusable_without_graphics(self):
        p = project()
        story = story_for(p)
        old = dict(genre="factual")
        with self.assertRaises(ValueError):
            studio.plan(old,story)
        beats = studio.plan(old,story,reuse=True)
        self.assertTrue(all(b["route"] == "previous" for b in beats))

    def test_production_keeps_motion_checks_and_actual_frames(self):
        p = project()
        story = story_for(p)
        graph = dict(takes=[dict(camera="wide"), dict(camera="close")])
        with (tempfile.TemporaryDirectory() as tmp, patch.object(studio, "build", return_value=(graph,"rig")) as build,
              patch.object(web_scene, "take", return_value=Path("web.mp4")) as web,
              patch.object(production.spatial, "render", return_value=Path("render.mp4")) as render,
              patch.object(production.action, "inspect_action", return_value={"state":"visible"}) as inspect):
            base = Path(tmp)
            media, _ = production.make_media(dict(id="job",kind="produce",provider="codex"),
                                             p, story, base, base, [], None, sources=SOURCES, notify=lambda *_:None)
            scene_route.check_delivery(p, story, media)
            self.assertEqual([m["source_method"] for m in media], ["web","blender"]*2)
            self.assertEqual([m["motion_frames"] for m in media], p["voice_frames"])
            self.assertEqual([m["camera"]["index"] for m in media[1::2]], [0,1])
            self.assertEqual(inspect.call_count, 4)
            self.assertTrue(all(call.kwargs["procedural"] for call in inspect.call_args_list))
            self.assertEqual([call.kwargs["frames"] for call in render.call_args_list], [87,89])
            self.assertEqual(web.call_count, 2)
            self.assertEqual(build.call_count, 1)
            self.assertEqual(len(build.call_args.args[2]), 2)
            media[1]["source_method"] = "schematic"
            with self.assertRaises(ValueError):
                scene_route.check_delivery(p, story, media)

    def test_no_downgrade_or_replacement_of_mandatory_source(self):
        p = project()
        for routes in (["constructed"]*4, ["web"]*4, ["constructed","catalog"]):
            with self.assertRaises(ValueError):
                scene_route.check_routes(p, routes)
        for key, value in (("original_constraints", {"year":"2024"}),("required_media","video"),("asset_number",1)):
            story = story_for(p)
            story["shots"][0][key] = value
            with self.assertRaises(ValueError):
                studio.plan(p, story)
        with patch.object(web_scene, "generate") as generate:
            with self.assertRaises(ValueError):
                web_scene.take("codex", p, dict(references=["missing"]), SOURCES, None, None)
            generate.assert_not_called()

    def test_data_only_markup(self):
        for markup in ('<script/>','<img src="file:///x"/>','<div onclick="x"/>','<iframe/>',
                       '<svg><use href="#x"/></svg>', '<span id="x"/><span id="x"/>', '<!DOCTYPE x>'):
            with self.assertRaises(ValueError):
                web_scene.validate(dict(WEB,html="<div>"+markup+"</div>"))
        for css in ("@import 'x';", "div{background:url(x)}", r"p{color:\70ink}"):
            with self.assertRaises(ValueError):
                web_scene.validate(dict(WEB,css=css))
        escaped = web_scene.validate(dict(WEB,html="<div>&lt;script&gt;</div>"))
        self.assertEqual(escaped["tree"]["text"], "<script>")

    def test_retry_and_voice_sensitive_cache(self):
        def draw(program, target, frames):
            if program["html"] == "broken":
                raise ValueError("invalid markup")
            target.write_bytes(b"fixture")
        p = project()
        beat = studio.plan(p, story_for(p))[0]
        beat.pop("look")  # Legacy receipt without a film palette.
        with (tempfile.TemporaryDirectory() as tmp, patch.object(web_scene,"render",side_effect=draw),
              patch.object(web_scene,"generate",side_effect=[dict(WEB,html="broken"),WEB,WEB]) as ask):
            def take(b):
                return web_scene.take("codex", p, b, SOURCES, Path(tmp), lambda *_:None)
            first = take(beat)
            self.assertEqual(take(beat),first)
            self.assertNotEqual(take(dict(beat,frames=80)), first)
            self.assertEqual(ask.call_count,3)
            self.assertIn("invalid markup",ask.call_args_list[1].args[1])
            self.assertEqual(json.loads(first.with_suffix(".json").read_text()),WEB)

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_HYPERFRAMES"), "Optional browser runtime")
    def test_real_runtime_and_rejected_programs(self):
        with (tempfile.TemporaryDirectory() as tmp,
              patch.dict(os.environ,{hyperframes.ENV:os.environ["CUETOCUT_TEST_HYPERFRAMES"]})):
            target = Path(tmp)/"take.mp4"
            for code in ("window.foo=1", "fetch('x')", "while(true){}", "import('x')", "Math.random()",
                         "const a = Math['PI'];", "style.constructor('anything')()", "for(let i=0;i<2000;i++){}"):
                with self.subTest(code=code), self.assertRaisesRegex(ValueError,"JavaScript"):
                    web_scene.render(dict(WEB,js=code),target,8)
                self.assertFalse(target.exists())
            web_scene.render(WEB, target, 12)
            self.assertEqual(int(web_scene.probe(target)["streams"][0]["nb_frames"]),12)
