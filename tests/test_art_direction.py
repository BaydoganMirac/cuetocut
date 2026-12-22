import unittest

import cuetocut_client as client
from cuetocut import config
from cuetocut.engine import art_direction as art, media, scene_route, studio
from tests.test_auto_direction import brief, draft


class ArtDirectionTests(unittest.TestCase):
    def test_timed_travel_changes_depth_but_does_not_move_comparison(self):
        p = dict(brief(), target_seconds=30, voice_frames=[45,115,117,113,127,157])
        story, _ = draft(p, ["webgl"] * 6)
        roles = ["action","action","section","analogy","analogy","resolve"]
        for i,(s,role) in enumerate(zip(story["shots"],roles)):
            continued = i in (1,4)
            s.update(staging=dict(role=role,setting="Outdoors",support="Window",
                                  move="pullback" if i==2 else "locked"),
                     join="continue" if continued else "match",
                     visual_need="continuity" if continued else "flow" if i<3 else "spatial")
        story["arc"] = dict(ending="resolve",last_image="end",turn="middle")
        story["narrative"] = dict(turn=3,payoff=6,link="verified")
        score = studio.plan(p,story)
        self.assertEqual(art.opening_end(score),1)
        self.assertEqual(score[-1]["closing"]["opening_state"],story["shots"][1]["end_state"])
        self.assertEqual([b["camera_plan"]["move"] for b in score],
                         ["track","locked","pullback","locked","locked","crane"])
        self.assertEqual([b["frames"] for b in score],p["voice_frames"])
        self.assertEqual(score[0]["program_beats"][1]["camera_plan"]["travel"],[0]*4)
        self.assertEqual(story["shots"][0]["staging"]["move"],"locked")
        self.assertFalse(any(b.get("camera_plan") for b in studio.plan(dict(p,brief="Sabit kamera"),story)))

    def test_gallery_preview_and_generation_material_are_available(self):
        self.assertEqual(set(client.LOCAL_STYLES), set(config.STYLES))
        self.assertEqual(set(media.STYLE_PROMPTS), set(config.STYLES) - {"auto"})
        self.assertEqual(len({v.colors for v in art.LOOKS.values()}), len(art.LOOKS))
        all_styles = [k for keys in client.STYLE_GROUPS.values() for k in keys]
        self.assertCountEqual(all_styles, set(config.STYLES) - {"auto"})
        for key, look in art.LOOKS.items():
            with self.subTest(key=key):
                self.assertEqual(config.STYLES[key], look.title)
                self.assertEqual(client.STYLE_USES[key], look.use)
                self.assertEqual(media.STYLE_PROMPTS[key], look.direction)
                self.assertIn(key, media.MATERIAL_STYLES)
                for rel in ("style-previews/{}.png", "style-previews/stage/{}.png",
                            "frontend/assets/styles/{}.webp"):
                    self.assertTrue((config.ROOT / rel.format(key)).is_file())

    def test_hybrid_brief_reaches_editor_and_matching_program(self):
        for key in art.LOOKS:
            with self.subTest(style=key):
                p = dict(brief(graphics=False, blender=False), style=key)
                p.pop("auto_direct")
                self.assertTrue(scene_route.hybrid_topic(dict(kind="produce", options=p)))
                scene_route.configure(p, "codex", True, three=True)
                self.assertTrue(p["auto_direct"])
                story, choices = draft(p, ["diagram"] * 4)
                self.assertEqual(story["style"], key)
                kind = "three_code" if key == "isometric" else "webgl"
                self.assertIn(kind, choices)
                score = studio.plan(p, story)
                self.assertEqual([b["frames"] for b in score], p["voice_frames"])
                self.assertEqual({b["program_kind"] for b in score}, {kind})
                self.assertEqual({b["look"]["medium"] for b in score}, {key})
                self.assertEqual(score[-1]["camera_plan"]["view"], "return")
                self.assertEqual(score[2]["incoming"], score[1]["end_state"])

    def test_style_never_grants_renderer_or_replaces_required_sources(self):
        p = dict(brief(graphics=False, blender=False), style="blueprint")
        scene_route.configure(p, "codex", False)
        story, choices = draft(p, ["diagram"] * 4)
        self.assertNotIn("webgl", choices)
        self.assertEqual({b["route"] for b in studio.plan(p, story)}, {"schematic"})
        p = dict(brief("Three.js ile kapı"), style="comic")
        story, _ = draft(p, ["three"] * 4)
        self.assertEqual({b["route"] for b in studio.plan(p, story)}, {"three"})
        shots = [dict(kind="diagram", references=["a"], motion_value=2, visual="door",
                      motion="turn", narration="Kapı", **extra)
                 for extra in (dict(visual_need="measurement"), dict(visual_need="evidence"),
                               dict(asset_number=1), dict(required_media=True))]
        scene_route.direct_shots(dict(p, brief="Kapı"), shots)
        self.assertFalse(any(s.get("render_method") for s in shots))

    def test_same_object_allows_new_views_without_cutting_a_continuing_gesture(self):
        p = dict(brief(), target_seconds=30, voice_frames=[70] * 6, style="blueprint")
        story, _ = draft(p, ["webgl"] * 6)
        for s in story["shots"][1:]:
            s["join"] = "continue"
        story["shots"][1]["visual_need"] = "continuity"
        score = studio.plan(p, story)
        self.assertEqual([b["camera_plan"]["view"] for b in score],
                         ["close", "close", "context", "detail", "oblique", "return"])
        self.assertTrue(score[1]["camera_plan"]["hold"])
        self.assertIn("circular", art.render_note(score[3]))
        self.assertEqual(len(score[0]["program_beats"]), 2)
        self.assertFalse(any("program_beats" in b for b in score[2:]))
        self.assertEqual([b["start_frame"] for b in score], list(range(0, 420, 70)))
        self.assertEqual(story["shots"][3]["join"], "continue")

    def test_fixed_camera_short_runs_and_explicit_continuity(self):
        p = brief()
        story, _ = draft(p, ["webgl"] * 4)
        for topic in ("Sabit kamera ile anlat", "tek plan", "Kadraj sabit kalsın", "single take"):
            score = studio.plan(dict(p, brief=topic), story)
            self.assertFalse(any("camera_plan" in b for b in score))
        for number in (1, 2):
            score = studio.plan(dict(p, voice_frames=[80]*number), dict(story, shots=story["shots"][:number]))
            self.assertFalse(any("camera_plan" in b for b in score))
        for s in story["shots"][1:]:
            s.update(join="continue", visual_need="continuity")
        score = studio.plan(p, story)
        self.assertEqual({b["camera_plan"]["setup"] for b in score}, {1})
        self.assertEqual(len(score[0]["program_beats"]), 4)

    def test_fiction_reframes_original_drawings_and_protects_reference_frames(self):
        p = dict(genre="fiction", style="watercolor", brief="Kaybolan kuş")
        shots = [dict(kind="illustration") for _ in range(5)]
        shots[1].update(reference_shot=1, reference_moment="end")
        shots[3]["asset_number"] = 1
        score = studio.plan(p, dict(style=p["style"], shots=shots))
        self.assertNotIn("camera_plan", score[1])
        self.assertNotIn("camera_plan", score[3])
        self.assertIn("setting", score[2]["camera_plan"]["instruction"])
        self.assertEqual(score[4]["camera_plan"]["view"], "return")

    def test_automatic_offers_only_available_media_and_respects_fixed_camera(self):
        for enabled in (True, False):
            schema = {"properties":{}, "required":[]}
            shot = {"properties":{}, "required":[]}
            prompt = art.design(schema, shot, dict(style="auto", web_scenes=enabled, genre="factual"))
            self.assertIn("style_reason", prompt)
            self.assertEqual("staging" in shot["required"], enabled)
            self.assertEqual("neon" in schema["properties"]["style"]["enum"], enabled)
        shot = {"properties":{}, "required":[]}
        art.design({}, shot, dict(style="pixel", brief="Sabit kamera", web_scenes=True))
        self.assertNotIn("staging", shot["required"])

    def test_staging_and_movement_reach_the_render_and_survive_a_continuous_reveal(self):
        p = dict(brief(), target_seconds=30, voice_frames=[81]*6)
        story, _ = draft(p, ["webgl"] * 6)
        for s,role,move in zip(story["shots"], art.ROLES, art.MOVES, strict=True):
            s.update(staging=dict(role=role, setting="Workshop", support="Brass lever", move=move), join="match")
        score = studio.plan(p,story)
        for beat, role, move in zip(score, art.ROLES, art.MOVES, strict=True):
            note = art.render_note(beat)
            self.assertIn(art.ROLES[role], note)
            self.assertIn(art.MOVES[move], note)
            self.assertIn("Brass lever", note)
            self.assertIn("Workshop", note)
        story["shots"][1].update(visual_need="continuity", join="continue")
        score = studio.plan(p,story)
        self.assertEqual(score[0]["camera_plan"]["setup"],score[1]["camera_plan"]["setup"])
        self.assertEqual(score[1]["camera_plan"]["move"],"dolly")
        self.assertEqual(len(score[0]["program_beats"]),2)
        self.assertIsNone(art.staging({"staging":{"role":"unknown","setting":"x","support":"y","move":"track"}}))

    def test_fiction_uses_the_move_only_for_an_original_animation(self):
        shot = dict(kind="illustration", staging=dict(role="insert",move="track",setting="Harbor",support="A boat"))
        score = studio.plan(dict(genre="fiction", brief="Port"), dict(style="neon",shots=[shot,shot,shot]))
        self.assertIn(art.MOVES["track"], art.animation_motion("Wave.",score[1]))
        self.assertEqual(art.animation_motion("Wave.", dict(score[1],route="upload")), "Wave.")

    def test_protected_shots_are_never_reframed(self):
        story = {"shots": [{}, dict(visual_need="evidence"), dict(asset_number=1), {},
                           dict(original_constraints=["front"]), dict(orbit_take=True), {}]}
        beats = [dict(route="web", look={}, join="match") for _ in story["shots"]]
        beats[3]["route"] = "catalog"
        art.plan(dict(auto_direct=True, style="comic"), story, beats)
        self.assertEqual([i for i,b in enumerate(beats) if b.get("camera_plan")], [0, 6])
        self.assertFalse(any(b["look"] for b in beats[1:-1]))
