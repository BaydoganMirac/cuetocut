import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from cuetocut.engine import blender_scene, cut, director, editorial, schematic, spatial, studio, timeline


def design():
    return dict(parts=["hinge world joint steel 0 0 1 0 0 0 1 1 1",
                       "leaf hinge box gold .2 0 0 0 0 0 1 .15 .6",
                       "post world tube steel -.35 0 .5 0 0 0 .24 .24 1"],
                studio=dict(lighting="gallery",materials=["gold C76824 .8 .26 .1"],
                            forms=["leaf extrude -1 -1 1 -.8 .8 1 -1 .7",
                                   "post turn .9 -1 1 -.75 .65 .65 .4 1"]))


def takes():
    return [dict(scene=i,focus="leaf",reference="post",camera="world 0 0 .8 0 20 4 20 2",
                 alignment="",trace="",channels=channels) for i,channels in enumerate(
                     [["hinge rz smooth 1 35","leaf z linear .8 .2"],["hinge rz linear .7 75 1 90"]],1)]


class StageTests(unittest.TestCase):
    def test_design_timeout_splits_work_and_restarts_at_verified_geometry(self):
        model = design()
        finish = dict(setting=[], studio=model["studio"])
        with tempfile.TemporaryDirectory() as folder, patch.object(director, "codex_json") as ask:
            path = Path(folder)/"model.geometry"
            ask.side_effect = [director.DirectorTimeout(), dict(parts=model["parts"]),
                               director.DirectorTimeout(), finish]
            def run():
                return studio.validated("one", studio.DESIGN, studio.validate_design, Mock(), checkpoint=path)
            with self.assertRaises(director.DirectorTimeout):
                run()
            self.assertTrue(path.is_file())
            self.assertEqual(run()["parts"], model["parts"])
            self.assertEqual([c.args[1] for c in ask.call_args_list],
                             [studio.DESIGN, studio.construction.FORMAT, studio.FINISH, studio.FINISH])
            self.assertFalse(any(c.kwargs.get("drafting") for c in ask.call_args_list))

    def test_staged_design_revalidates_changed_or_damaged_geometry(self):
        model = design()
        with tempfile.TemporaryDirectory() as folder, patch.object(director, "codex_json") as ask:
            path = Path(folder)/"model.geometry"
            for prompt in ("one", "two", "two"):
                ask.reset_mock()
                ask.side_effect = [dict(parts=model["parts"]), dict(setting=[], studio=model["studio"])]
                studio.validated(prompt, studio.DESIGN, studio.validate_design, Mock(), checkpoint=path, staged=True)
                self.assertEqual(ask.call_count, 2)
                self.assertIs(ask.call_args_list[0].args[1], studio.construction.FORMAT)
                if prompt == "two":
                    path.write_text("incomplete")

    def test_setting_is_shared_and_cannot_follow_an_actor(self):
        set_piece = "wall world box ground 0 2 1 0 0 0 6 .2 2"
        asset = studio.validate_design(dict(design(),setting=[set_piece]))
        self.assertEqual(asset["studio"]["fixed"],["wall"])
        shots = takes()
        graph = timeline.compile_film(asset,shots,2)
        self.assertIn(set_piece,graph["parts"])
        shots[1]["channels"].append("wall x linear 1 1")
        with self.assertRaisesRegex(ValueError,"fixed"):
            timeline.compile_film(asset,shots,2)
        for setting in ([set_piece.replace("world","hinge")],[set_piece.replace("wall","leaf")],
                        [set_piece]*21,["wall world joint ground 0 0 0 0 0 0 1 1 1"]):
            with self.assertRaises(ValueError):
                studio.validate_design(dict(design(),setting=setting))

    @unittest.skipUnless(os.getenv("CUETOCUT_TEST_BLENDER"),"opt-in Blender")
    def test_bent_profile_is_visible_away_from_its_bounding_axis(self):
        asset = design()
        asset["setting"] = ["edge world box ivory 0 0 0 90 0 0 4 .02 20"]
        asset["studio"]["forms"].append("edge extrude .08 1 .12 1 .12 -.45 .9 -.95 .9 -1 .08 -.5")
        rows = takes()
        for row in rows:
            row.update(reference="edge",camera="world .2 0 .5 0 79 0 79 1.15")
        graph = timeline.compile_film(studio.validate_design(asset),rows,2)
        with tempfile.TemporaryDirectory() as d:
            reports = spatial.preview(Path(d),graph,Path(d)/"proof.jpg",inspect=[0])
            self.assertNotIn("edge",reports[0]["hidden"])
            self.assertGreater(reports[0]["before"],0)

    def test_small_spoken_shortfall_can_finish_motion_but_never_hide_short_script(self):
        for missing in (1,10,12):
            durations = [96]*5+[96-missing]
            fixed = cut.settle_motion(durations,30)
            self.assertGreaterEqual(sum(fixed),24*24)
            self.assertTrue(all(0<=y-x<=4 for x,y in zip(durations,fixed)))
        for durations in ([72]*6,[120]*6,[130]*6,[]):
            self.assertEqual(cut.settle_motion(durations,30),durations)
        self.assertEqual(sum(cut.settle_motion([119]*6,30)),720)
        self.assertEqual(cut.settle_motion([240,120,120,120,95],30)[0],240)

    def test_rejected_automatic_guide_can_be_replaced_but_creator_guide_stays(self):
        project = dict(language="tr",genre="factual",style="technical",construct_scene=True,
                       device_draft=True,target_seconds=30,sources_only=True,brief="original request",
                       scene_guide=[{"narration":"original outline"}]*6)
        failures = ["3B önizleme kalite denetiminden geçemedi. hidden"]
        for auto,reasons,keep in [(False,failures,True),(True,[],True),(True,failures,False)]:
            with self.subTest(auto=auto,reasons=reasons),patch.object(editorial,"generate",side_effect=StopIteration) as ask:
                with self.assertRaises(StopIteration):
                    editorial.plan("codex",dict(project,generated_guide=auto),{},[dict(id="s",excerpt="evidence")],
                                   [],failures=reasons)
                prompt = ask.call_args.args[1]
                self.assertIn("original request",prompt)
                self.assertIn("evidence",prompt)
                self.assertEqual("original outline" in prompt,keep)
                self.assertEqual("Restage from" in prompt,not keep)
                self.assertEqual(ask.call_args.args[2]["properties"]["shots"]["items"]["properties"]["footage"]["enum"],
                                 ["diagram"])

    def test_surface_samples_do_not_alias_on_regular_rings(self):
        for total in (12,48,64*20,96*32):
            indices = blender_scene.face_samples(total)
            self.assertEqual(len(set(indices)),min(total,32))
            self.assertTrue(all(0<=i<total for i in indices))
        self.assertGreater(len({i%32 for i in indices}),16)

    def test_short_reversal_between_quarter_marks_is_visible_in_proof(self):
        rows = takes()
        rows[0]["channels"] = ["hinge rz linear .61 35 .68 0 .91 9 1 3"]
        tracks = blender_scene.parse_graph(timeline.compile_film(design(),rows,2))[1][0][2]
        times = blender_scene.proof_times(tracks)
        self.assertEqual(len(set(times)),blender_scene.PROOF_COLUMNS)
        self.assertEqual(times,sorted(times))
        self.assertTrue(set(blender_scene.PROOF_TIMES+(.61,.68,.91))<=set(times))

    def test_small_fast_reversal_survives_other_large_transitions(self):
        tracks = {str(i):[(0,0),(t,0),(t+.05,1),(1,1)] for i,t in enumerate([.08,.3,.53,.78])}
        tracks["arm"] = [(0,0),(.65,1),(.92,.4),(1,.47)]
        times = blender_scene.proof_times(tracks)
        self.assertIn(.65,times)
        self.assertIn(.92,times)

    def test_resolved_failure_leaves_history_without_stale_error(self):
        from production_runner import LocalProduction
        with tempfile.TemporaryDirectory() as d,patch("cuetocut.storage.require_space"):
            path = Path(d)/"status.json"
            local = LocalProduction(dict(kind="produce"),Path(d),path)
            local.notify("Review",18)
            local.report("Missing link",category="story_arc")
            local.notify("Rewrite",24,retry=True)
            self.assertTrue(json.loads(path.read_text(encoding="utf8"))["error"])
            local.notify("Timing",21)
            status = json.loads(path.read_text(encoding="utf8"))
            self.assertIsNone(status["error"])
            self.assertEqual(status["quality_findings"],["narration"])

    def test_writer_hears_both_sides_without_copying_reviewer_suggestions(self):
        story = dict(shots=[dict(narration=t,motion="bends",visual="shadow",references=["r"])
                           for t in ("Why does it change?","It moves.","The light returns.")])
        issue = dict(category="story_arc",scene=2,detail="fabricated replacement")
        with patch.object(editorial,"generate",return_value=dict(edits=[
                dict(scene=2,narration="The branch bends away from the light.")])) as writer:
            self.assertTrue(editorial.repair_spoken_lines("codex",story,"light",[issue],
                [dict(id="r",excerpt="the branch bends")],"en"))
            prompt = writer.call_args.args[1]
            self.assertIn("Why does it change?",prompt)
            self.assertIn("The light returns.",prompt)
            self.assertNotIn("fabricated replacement",prompt)
            self.assertEqual(story["shots"][1]["caption_phrases"],[])
            self.assertEqual(story["shots"][0]["narration"],"Why does it change?")

    def test_speech_offsets_and_media_choice(self):
        story = dict(style="technical",shots=[dict(kind="diagram"),dict(kind="documentary"),dict(asset_number=1)])
        plan = studio.plan(dict(voice_frames=[60,90,30],genre="factual"),story)
        self.assertEqual([s["route"] for s in plan],["schematic","catalog","upload"])
        self.assertEqual([s["start_frame"] for s in plan],[0,60,150])
        self.assertEqual(plan[1]["seconds"],3.75)
        with self.assertRaises(ValueError):
            studio.plan(dict(voice_frames=[60]),story)

    def test_motion_order_is_shared_by_timeline_and_native_drawing(self):
        for phase in ("accelerate","brake","linear"):
            curve = timeline.channel(f"leaf x {phase} 1 1",blender_scene.parse_parts(design()["parts"]),{})[2]
            start,end = (0,1) if phase=="linear" else (.12,.84)
            for u in (0,.25,.55,.9,1):
                self.assertAlmostEqual(timeline.sample(curve,u),
                    schematic.progress_at(dict(phase=phase),start+u*(end-start),"hold_last_pose"))
        self.assertGreater(schematic.progress_at(dict(phase="action"),.3,"hold_last_pose"),0)
        self.assertEqual(schematic.progress_at(dict(phase="effect"),.3,"hold_last_pose"),0)

    def test_linked_drawings_retry_bad_layer_without_rewriting_speech(self):
        def line(x):
            return [dict(x=x,y=210),dict(x=x+60,y=280)]
        layer = dict(shape="ellipse",color="ink",points=line(50),end_points=line(250),text="",phase="action")
        design = dict(suitable=True,background="paper",ending="hold_last_pose",
                      layers=[layer,dict(layer,points=line(280),end_points=[],color="orange")])
        shot = dict(visual="test",narration="narration",references=["r"],motion="advance")
        art = {}
        with tempfile.TemporaryDirectory() as d,patch.object(schematic,"generate",
              side_effect=[dict(suitable=False),design,design]) as generate,patch.object(schematic,"render_cached"):
            for i in (1,2):
                schematic.take("codex","test",shot,[dict(id="r",excerpt="fact")],"en",Path(d),True,
                               direction=dict(scene=i),art=art)
            self.assertEqual(generate.call_count,3)
            self.assertIn("previous_line",generate.call_args.args[1])
            self.assertEqual(art["previous"],design)
            self.assertIsNone(schematic.validated(dict(design,layers=[layer,dict(layer,phase="bad")]),"",True))

    def test_unkeyed_child_and_parent_stay_put_when_cutting(self):
        graph = timeline.compile_film(design(),takes(),2)
        timeline.check_cuts(graph)
        first,second = blender_scene.parse_graph(graph)[1]
        self.assertEqual(first[2]["hinge"][-1][1:], second[2]["hinge"][0][1:])
        self.assertEqual(second[2]["leaf"][-1][3],.2)
        self.assertEqual(second[2]["hinge"][-1][-1],90)
        self.assertLess(first[2]["hinge"][2][-1],35*.25)
        graph["takes"][1]["tracks"].pop()
        with self.assertRaisesRegex(ValueError,"discontinuity"):
            timeline.check_cuts(graph)

    def test_reject_resets_scripts_duplicate_axes_and_invalid_times(self):
        for command in ["hinge rz smooth 0 0 1 100","leaf rx smooth .75 2 .3 3","leaf z linear 1 inf",
                        "leaf y linear 1 61","leaf z exec 1 .1","hinge rz linear .1 10","world z linear 1 1"]:
            rows = takes()
            rows[1]["channels"].append(command)
            with self.subTest(command=command),self.assertRaises(ValueError):
                timeline.compile_film(design(),rows,2)

    def test_scale_returns_to_rest_without_a_cut_jump(self):
        rows = takes()
        rows[0]["channels"].append("leaf sx smooth .75 .5")
        rows[1]["channels"].append("leaf sx linear 1 1")
        rows.append(dict(takes()[0],scene=3,channels=["hinge x smooth 1 .2"]))
        graph = timeline.compile_film(design(),rows,3)
        timeline.check_cuts(graph)
        a,b,c = blender_scene.parse_graph(graph)[1]
        self.assertEqual(a[2]["leaf"][-1][7],.5)
        self.assertEqual(b[2]["leaf"][0][7],.5)
        self.assertEqual(len(c[2]["leaf"][0]),7)
        rows[0]["channels"].append("leaf sy smooth 1 -1")
        with self.assertRaises(ValueError):
            timeline.compile_film(design(),rows,3)

    def test_solid_topology(self):
        from collections import Counter
        parts = blender_scene.parse_parts(design()["parts"])
        forms,paints = blender_scene.studio_design(design()["studio"],parts)
        self.assertEqual(paints["gold"][1:],(.8,.26,.1))
        shaped = dict(design()["studio"],forms=["leaf side -1 -1 1 0 -1 1",
                       "post loft -1 0 0 .4 .5 0 0 .1 1 .9 .8 0 .2 .6 .7 1 0 .2 .3 .3"])
        extra,_ = blender_scene.studio_design(shaped,parts)
        for node,form in [*forms.items(),*extra.items()]:
            vertices,faces = blender_scene.profile_mesh(form,parts[node][-1])
            self.assertTrue(all(abs(v)<=size/2+1e-9 for p in vertices for v,size in zip(p,parts[node][-1])))
            edges = Counter((a,b) for f in faces for a,b in zip(f,f[1:]+f[:1]))
            self.assertTrue(all(0<=a<len(vertices) and c==1 and edges[b,a]==1 for (a,b),c in edges.items()))
        side,_ = blender_scene.profile_mesh(extra["leaf"],(2,4,6))
        self.assertEqual(side[:3],[(1,-2,-3),(1,2,0),(1,-2,3)])
        loft,_ = blender_scene.profile_mesh(extra["post"],(2,4,6))
        self.assertEqual(loft[0],(.4,0,-3))
        self.assertIn((1,.2,0),loft)

    def test_reject_bad_design(self):
        for change in [dict(lighting="file"),dict(forms=["post turn 1 1 .2 0 0 -.1"]),
                       dict(forms=["leaf side 0 1 1 0 -1 0 0"]),
                       dict(forms=["post loft -1 0 0 1 1 1 0 0 1 1"]),
                       dict(forms=["post loft -1 0 0 1 1 0 0 0 1 1 0 0 0 1 1"]),
                       dict(forms=["post loft -1 0 0 1 1 0 0 0 1 1 1 .5 0 1 1"]),
                       dict(forms=["post loft -1 0 0 1 1 0 0 0 1 1 1 0 0 1 0"]),
                       dict(forms=["leaf extrude 0 0 0 0 1 1"]),dict(forms=["hinge extrude 0 0 0 1 1 1"]),
                       dict(materials=["gold ABCDEF 0 0 0"]),dict(materials=["gold 00ffFF 1 .4 NaN"]),
                       dict(forms=["leaf import os;exec()"]),dict(materials=["steel 123456 0 .5 1"]*2)]:
            asset = design()
            asset["studio"].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):
                studio.validate_design(asset)

    def test_span_checks_both_anchors_and_movement(self):
        asset = design()
        asset["parts"].append("link world rod steel 0 0 0 0 1 0 .1 .1 .1")
        asset["studio"]["forms"] = ["link span post leaf"]
        rows = takes()
        rows[0].update(focus="link")
        timeline.check_cuts(timeline.compile_film(asset,rows,2))
        for row in ("leaf span post hinge","link span link leaf","link span x hinge","link span post post"):
            asset["studio"]["forms"] = [row]
            with self.subTest(row=row),self.assertRaises(ValueError):
                studio.validate_design(asset)
        asset["studio"]["forms"] = ["link span post leaf"]
        asset["parts"].append("cycle link joint steel 0 0 0 0 0 0 1 1 1")
        with self.assertRaises(ValueError):
            studio.validate_design(asset)

    def test_repair_cannot_change_a_locked_next_shot(self):
        graph = timeline.compile_film(design(),takes(),2)
        repair = dict(takes=[dict(takes()[0],channels=["hinge rz linear 1 19"])])
        with self.assertRaisesRegex(ValueError,"preserve"):
            studio.merge(design(),takes(),repair,[1],2,locked=graph)

    def test_no_substitution_for_protected_footage_or_missing_references(self):
        with patch.object(spatial,"executable",return_value="blender"),patch.object(director,"codex_json") as ask:
            for extra in (dict(references=["missing"]),dict(asset_number=1),dict(required_media="real")):
                with self.assertRaises(ValueError):
                    studio.build(None,{},[dict({"references":["r"]},**extra)],[dict(id="r")],Mock())
            ask.assert_not_called()

    def test_unseen_subject_cannot_pass_even_if_model_approves(self):
        def preview(cache,graph,sheet,inspect):
            sheet.write_bytes(b"same")
            return [dict(scene=1,blind=blender_scene.PROOF_TIMES,camera=takes()[0]["camera"])]
        score = [dict(scene=i,narration="Test",references=["r"]) for i in (1,2)]
        with tempfile.TemporaryDirectory() as d,patch.object(spatial,"executable",return_value="blender"), \
                patch.object(spatial,"preview",side_effect=preview),patch.object(director,"codex_json",
                side_effect=[design(),dict(takes=takes()),dict(approved=True,reason="",repair="none",scenes=[]),
                             dict(takes=takes()[:1])]):
            with self.assertRaisesRegex(ValueError,"tekrarlanıyor"):
                studio.build(Path(d),dict(brief="test"),score,[dict(id="r")],Mock())
            self.assertFalse(list(Path(d).glob("studio-*.json")))

    def test_resume_repair_proof_and_cache(self):
        source = [dict(id="src",excerpt="reference")]
        score = [dict(scene=i,narration="Test",references=["src"],seconds=3.0) for i in (1,2)]
        rejected = dict(approved=False,reason="occluded",scenes=[1],repair="camera")
        passed = dict(approved=True,reason="visible",scenes=[],repair="none")
        repair = dict(takes=[dict(scene=1,camera="world 0 0 .8 4 22 10 22 2")])
        def preview(cache,graph,sheet,inspect):
            sheet.write_bytes(json.dumps(graph).encode())
            return []
        with tempfile.TemporaryDirectory() as d,patch.object(spatial,"executable",return_value="blender"), \
                patch.object(spatial,"preview",side_effect=preview),patch.object(director,"codex_json",
                side_effect=[design(),dict(takes=takes()),rejected,director.DirectorTimeout("later"),repair,passed]) as ask:
            args = Path(d),dict(brief="brief"),score,source,Mock()
            with self.assertRaises(director.DirectorTimeout):
                studio.build(*args)
            self.assertFalse(list(Path(d).glob("studio-*.json")))
            graph,key = studio.build(*args)
            self.assertEqual(graph["takes"][1],timeline.compile_film(design(),takes(),2)["takes"][1])
            self.assertEqual(graph["takes"][0]["camera"],repair["takes"][0]["camera"])
            self.assertEqual(studio.build(*args),(graph,key))
            self.assertEqual(ask.call_count,6)
            record = next(Path(d).glob("studio-*.json"))
            item = json.loads(record.read_text())
            item["graph"]["takes"][0]["camera"] = "world 0 0 .8 4 22 10 22 3"
            record.write_text(json.dumps(item))
            with self.assertRaises(ValueError):
                studio.build(*args)

    def test_blind_camera_repair_can_pick_a_visible_reference_and_requires_screening(self):
        def preview(cache,graph,sheet,inspect):
            sheet.write_bytes(json.dumps(graph).encode())
            if graph["takes"][0]["reference"]=="post":
                return [dict(scene=1,blind=blender_scene.PROOF_TIMES,camera=takes()[0]["camera"],
                             hidden=["post"],visible=["pin"])]
            return []
        asset = design()
        asset["parts"].append("pin world box steel -.35 -.15 .5 0 0 0 .1 .1 .1")
        score = [dict(scene=i,narration="demo",references=["src"]) for i in (1,2)]
        with tempfile.TemporaryDirectory() as d,patch.object(spatial,"executable",return_value="blender"), \
                patch.object(spatial,"preview",side_effect=preview),patch.object(director,"codex_json",
                side_effect=[asset,dict(takes=takes()),dict(approved=False,scenes=[1],repair="camera",reason="blocked"),
                             dict(takes=[dict(takes()[0],reference="pin")]),
                             dict(approved=True,reason="clear",scenes=[],repair="none")]) as ask:
            graph,_ = studio.build(Path(d),dict(brief="test"),score,[dict(id="src")],Mock())
            self.assertEqual(ask.call_count,5)
            self.assertIn('"hidden":["post"],"scene":1,"visible":["pin"]',ask.call_args_list[3].args[0])
            self.assertEqual(graph["takes"][0]["reference"],"pin")
            self.assertEqual(graph["takes"][1]["reference"],"post")

    @unittest.skipUnless(os.getenv("CUETOCUT_TEST_BLENDER"),"opt-in Blender")
    def test_real_loft_side_and_occlusion_report(self):
        with tempfile.TemporaryDirectory() as d:
            asset = design()
            asset["studio"]["forms"] = ["leaf side -1 -1 1 -.8 .8 1 -1 .7",
                                        "post loft -1 0 0 .4 .5 0 0 .1 1 .9 .8 0 .2 .6 .7 1 0 .2 .3 .3"]
            asset["parts"] += ["skin world box rubber -.35 0 .5 0 0 0 .45 .45 1.3",
                               "floor world box ground 0 0 -.1 0 0 0 5 5 .2",
                               "link world rod steel 0 0 0 0 0 1 .04 .04 .04",
                               "button hinge ball blue .4 -.12 .1 0 0 0 .16 .16 .16"]
            asset["studio"]["forms"].append("link span skin button")
            graph = timeline.compile_film(asset,takes(),2)
            reports = spatial.preview(Path(d),graph,Path(d)/"proof.jpg",inspect=[0])
            self.assertIn("post",reports[0]["hidden"])
            self.assertIn("skin",reports[0]["visible"])
            self.assertNotIn("post",reports[0]["visible"])

    @unittest.skipUnless(os.getenv("CUETOCUT_TEST_BLENDER"),"opt-in Blender")
    def test_real_blender_profiles_continuity_and_speech_frames(self):
        with tempfile.TemporaryDirectory() as d:
            rows = takes()
            rows[0]["channels"].append("leaf sx smooth 1 .8")
            graph = timeline.compile_film(design(),rows,2)
            sheet = Path(d)/"proof.jpg"
            reports = spatial.preview(Path(d),graph,sheet,inspect=[0,1])
            self.assertEqual(len(reports),2)
            timeline.check_cuts(graph)
            clip = spatial.render(Path(d),dict(graph=graph,index=1,action="constructed"),frames=6)
            self.assertGreater(clip.stat().st_size,2000)
