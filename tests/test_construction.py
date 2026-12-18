import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine import blender_scene, construction, director, scene_route, sequence


def assembly():
    return {"parts":["axis world joint steel 0 0 0 0 0 0 1 1 1",
                     "panel axis box gold 0 0 1 0 0 0 1 .01 1",
                     "bracket axis rod ink 0 0 0 0 1 0 .1 .1 .1"],
            "takes":[{"camera":"axis 0 0 0 0 20 25 20 3","tracks":["axis 0 0 0 0 0 0 0 1 0 0 0 0 0 60"]}]}


OK = dict(approved=True, scenes=[], repair="none", reason="")
BLOCKED = dict(approved=False, scenes=[1], repair="camera", reason="occlusion")


def responses(graph):
    return [dict(parts=graph["parts"]),
            dict(takes=[dict(t, scene=i, focus="panel", reference="bracket")
                        for i,t in enumerate(graph["takes"],1)])]


class AssemblyTests(unittest.TestCase):
    def test_pair_review_requires_new_visible_evidence_and_cannot_excuse_duplicates(self):
        first=dict(scene=1,role="setup",link="new_view",reason="setup")
        second=dict(scene=2,role="repeat",link="redundant",reason="repeated")
        verdict=dict(first="Cisim harekete geçer.",second="Kanatları açılır.",link="reveal")
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(sequence,"generate",side_effect=[dict(verdict,link="redundant"),verdict]) as ask):
            root=Path(temp)
            for i in (1,2):
                (root/f"shot-{i}.jpg").touch()
            decisions=[first,second]
            scenes=[dict(picture_sha256="a"),dict(picture_sha256="a")]
            sequence.compare_disputed_cuts("codex",decisions,root,scenes)
            ask.assert_not_called()
            scenes[1]["picture_sha256"]="b"
            sequence.compare_disputed_cuts("codex",decisions,root,scenes)
            self.assertTrue(sequence.findings(decisions,[{},{}],scenes))
            sequence.compare_disputed_cuts("codex",decisions,root,scenes)
            self.assertFalse(sequence.findings(decisions,[{},{}],scenes))
            self.assertEqual(len(ask.call_args.args[3]),2)
    def test_one_opening_finding_can_reuse_a_plan_only_once(self):
        from cuetocut.engine.quality import isolated_motion_retake
        rows = [dict(scene=1,category="visual",opening_check=True)]
        media = [dict(source_method="blender",camera=dict(action="constructed"))]
        self.assertEqual(isolated_motion_retake(rows,media).scene,1)
        self.assertEqual(construction.retry_scene(json.dumps(rows),4,set()),1)
        self.assertIsNone(construction.retry_scene(json.dumps(rows),4,{1}))
        self.assertIsNone(construction.retry_scene(json.dumps(rows*2),4,set()))
        self.assertIsNone(construction.retry_scene("other",4,set()))
        media[0]["camera"] = dict(action="pendulum")
        self.assertIsNone(isolated_motion_retake(rows,media))

    def test_only_matching_render_survives_a_change_to_another_take(self):
        original=assembly()
        original["takes"]*=2
        plan=dict(action="constructed",graph=original,index=1)
        with tempfile.TemporaryDirectory() as temp:
            cache=Path(temp)
            (cache/"scene-untouched.json").write_text(json.dumps(original))
            video=construction.spatial._cached_take(cache,plan,96)
            video.touch()
            revised=json.loads(json.dumps(plan))
            revised["graph"]["takes"][0]["camera"]="axis 0 0 0 45 20 30 20 3"
            self.assertEqual(construction.spatial.render(cache,revised),video)
            revised["index"]=0
            with (patch.object(construction.spatial,"_render_frames",side_effect=RuntimeError("changed")),
                  self.assertRaisesRegex(RuntimeError,"changed")):
                construction.spatial.render(cache,revised)

    def test_moves_a_parent_instead_of_requiring_a_named_template(self):
        parts, takes = blender_scene.parse_graph(assembly())
        self.assertEqual(parts["panel"][0],"axis")
        self.assertEqual(blender_scene.interpolate(takes[0][2]["axis"],.5)[-1],30)
        for topic in ("3B uzay aracı","3 boyutlu bir pervane","Three-dimensional orbit","üç boyutlu köprü"):
            self.assertTrue(scene_route.wants_3d(topic))
        for topic in ("3D baskı","3D yazıcı","3B istemiyorum","3D printer","A normal orbit"):
            self.assertFalse(scene_route.wants_3d(topic))

    def test_rejects_bad_identifiers_cycles_expressions_static_and_invalid_tracks(self):
        for old,new in (("panel axis","panel panel"),("panel axis","axis axis"),("panel","file://x"),
                        ("box","script"),("gold","eval"),(".01","nan"),(".01","0"),(".01","10000")):
            graph=assembly()
            graph["parts"][1]=graph["parts"][1].replace(old,new)
            with self.assertRaises(ValueError):
                blender_scene.parse_graph(graph)
        for track in ("missing 0 0 0 0 0 0 0 1 0 0 0 0 0 1","axis 0 0 0 0 0 0 0 1 0 0 0 0 0 0",
                      "axis 0 0 0 0 0 0 0 0 0 0 0 0 0 20","axis 0 0 0 0 0 0 0 .9 0 0 0 0 0 20"):
            graph=assembly()
            graph["takes"][0]["tracks"]=[track]
            with self.assertRaises(ValueError):
                blender_scene.parse_graph(graph)

    def test_draft_requires_complete_parts_before_blender(self):
        pattern = construction.FORMAT["properties"]["parts"]["items"]["pattern"]
        self.assertRegex("arm armBase box cyan 0 -0.5 0 0 0 0 .15 0.9 0.8", pattern)
        self.assertNotRegex("arm armBase box cyan 0 -0.5 0 0 0 .15 0.9 0.8", pattern)

    def test_timeout_retries_only_assembly_and_tracks_do_not_force_high_effort(self):
        original = assembly()
        camera = "axis 0 0 0 0 30 25 20 3"
        notify = []
        with (tempfile.TemporaryDirectory() as temp,
              patch.dict("os.environ", CUETOCUT_CODEX_MODEL="gpt-6.3-astra"),
              patch.object(construction.spatial, "executable", return_value="blender"),
              patch.object(construction.spatial, "preview",return_value=[]) as preview,
              patch.object(director, "codex_json", side_effect=[director.DirectorTimeout(),*responses(original),
                  BLOCKED,dict(takes=[dict(scene=1,camera=camera)]), OK]) as call):
            graph,_ = construction.build(Path(temp),dict(brief="telescope"),dict(shots=[dict(references=["a"])]),
                                         [dict(id="a")],lambda s,p: notify.append(s))
            first, retry = call.call_args_list[:2]
            self.assertEqual(first.args, retry.args)
            self.assertIs(first.args[1], construction.FORMAT)
            self.assertFalse(call.call_args_list[2].kwargs["drafting"])
            camera_call = call.call_args_list[4]
            self.assertIs(camera_call.args[1],construction.CAMERAS)
            self.assertFalse(camera_call.kwargs["drafting"])
            self.assertLess(camera_call.kwargs["timeout"],90)
            self.assertTrue(first.kwargs["drafting"])
            self.assertFalse(retry.kwargs["drafting"])
            self.assertTrue(any("standart" in n for n in notify))
            self.assertEqual(preview.call_count, 2)
            self.assertEqual(graph["parts"], original["parts"])
            self.assertEqual(graph["takes"][0]["camera"], camera)

    def test_repeated_occlusion_changes_blocking_and_stops_after_four_failed_proofs(self):
        rig,motion = responses(assembly())
        fixes = [dict(takes=[dict(motion["takes"][0],camera=f"axis 0 0 0 {n} 30 25 20 3")])
                 for n in (10,20,30)]
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",return_value=[]) as preview,
              patch.object(director,"codex_json",side_effect=[rig,motion,BLOCKED,fixes[0],BLOCKED,
                           fixes[1],BLOCKED,fixes[2],BLOCKED]) as ask,
              self.assertRaisesRegex(RuntimeError,"occlusion")):
            construction.build(Path(temp),dict(brief="comet"),dict(shots=[dict(references=["a"])]),
                               [dict(id="a")],lambda *_:None)
        self.assertEqual(sum(c.args[2].suffixes==[".jpg"] for c in preview.call_args_list),4)
        self.assertEqual(sum(c.args[2].name.endswith(".angles.jpg") for c in preview.call_args_list),1)
        self.assertIs(ask.call_args_list[3].args[1],construction.CAMERAS)
        self.assertIs(ask.call_args_list[5].args[1],construction.TAKES)

    def test_multiple_shots_compare_angles_in_one_call_and_only_change_requested_cameras(self):
        graph = assembly()
        graph["takes"] = [dict(graph["takes"][0]) for _ in range(3)]
        old = graph["takes"][1].copy()
        def angles(cache,group,path,inspect):
            self.assertEqual(len(group["takes"]),5)
            return [dict(scene=i+1,camera=t["camera"],blind=[]) for i,t in enumerate(group["takes"])]
        with (tempfile.TemporaryDirectory() as tmp,
              patch.object(construction.spatial,"preview",side_effect=angles),
              patch.object(director,"codex_json",return_value=dict(rows=[2,4])) as choose):
            args = (Path(tmp),graph,[1,3],Path(tmp)/"proof.jpg","review",[{}]*3,"test")
            reports = construction.select_angles(*args)
            choose.assert_called_once()
            self.assertEqual(len(choose.call_args.args[2]),2)
            self.assertEqual([r["scene"] for r in reports],[1,3])
            self.assertEqual(graph["takes"][1],old)
            self.assertNotEqual(graph["takes"][0]["camera"],graph["takes"][2]["camera"])
            before = json.dumps(graph)
            choose.return_value = dict(rows=[2,9])
            with self.assertRaises(ValueError):
                construction.select_angles(*args)
            self.assertEqual(json.dumps(graph),before)

    def test_angle_choice_uses_surveyed_camera_but_never_replaces_sequence_review(self):
        rig,motion = responses(assembly())
        fixes = [dict(takes=[dict(motion["takes"][0],camera=f"axis 0 0 0 {n} 30 25 20 3")])
                 for n in (10,20,30)]
        cameras=[f"axis 0 0 0 {n} 55 25 20 3" for n in range(5)]
        def preview(cache,graph,path,**kw):
            if "angles" in path.name:
                self.assertEqual(len(graph["takes"]),5)
                self.assertTrue(all(t["tracks"]==motion["takes"][0]["tracks"] for t in graph["takes"]))
                return [dict(scene=n+1,camera=c,blind=[]) for n,c in enumerate(cameras)]
            if "-4." in path.name:
                self.assertEqual(graph["takes"][0]["camera"],cameras[2])
                self.assertFalse(kw.get("inspect"))
            return []
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",side_effect=preview),
              patch.object(director,"codex_json",side_effect=[rig,motion,BLOCKED,fixes[0],BLOCKED,
                           fixes[1],BLOCKED,fixes[2],dict(rows=[3]),BLOCKED]) as ask):
            with self.assertRaisesRegex(RuntimeError,"occlusion"):
                construction.build(Path(temp),dict(brief="wind vane"),dict(shots=[dict(references=["a"])]),
                                   [dict(id="a")],lambda *_:None)
            self.assertIs(ask.call_args_list[-2].args[1],construction.CHOICE)
            self.assertIs(ask.call_args_list[-1].args[1],construction.REVIEW)
            self.assertFalse(list(Path(temp).glob("*.json")))

    def test_identical_image_stops_before_another_review_and_never_publishes(self):
        rig,motion = responses(assembly())
        def proof(cache,graph,sheet,**kw):
            sheet.write_bytes(b"identical image")
            return []
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",side_effect=proof),
              patch.object(director,"codex_json",side_effect=[rig,motion,BLOCKED,
                 dict(takes=[dict(scene=1,camera="axis 0 0 0 0 30 25 20 3")])]) as ask):
            with self.assertRaisesRegex(RuntimeError,"occlusion"):
                construction.build(Path(temp),dict(brief="tripod"),dict(shots=[dict(references=["a"],
                   visual="unused blue prop",narration="A leg unfolds.")]),[dict(id="a")],lambda *_:None)
            self.assertEqual(ask.call_count,4)
            self.assertFalse(list(Path(temp).glob("*.json")))
            self.assertIn("A leg unfolds.",ask.call_args_list[2].args[0])
            self.assertNotIn("unused blue prop",ask.call_args_list[2].args[0])

    def test_only_an_approved_preview_is_cached(self):
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",return_value=[]) as preview,
              patch.object(director,"codex_json",side_effect=[*responses(assembly()),BLOCKED,
                    dict(takes=[dict(scene=1,camera="axis 0 0 0 0 30 25 20 3")]),OK]) as call):
            args=Path(temp),dict(brief="space telescope"),dict(shots=[dict(references=["a"])]),[dict(id="a")],lambda *_:None
            graph,key=construction.build(*args)
            self.assertEqual(construction.build(*args),(graph,key))
            self.assertEqual(preview.call_count,2)
            self.assertEqual((args[0]/f"scene-{key}-1.txt").read_text(encoding="utf8"),"occlusion")
            self.assertEqual(graph["takes"][0]["camera"],"axis 0 0 0 0 30 25 20 3")
            self.assertEqual(graph["parts"],assembly()["parts"])
            self.assertIn("occlusion",call.call_args_list[3].args[0])
            self.assertEqual(call.call_count,5)
            args[2]["shots"][0]["references"]=["b"]
            with self.assertRaisesRegex(ValueError,"kaynak"):
                construction.build(*args)

    def test_retake_keeps_shared_model_and_unchallenged_shots(self):
        original = assembly()
        original["takes"] *= 2
        updated = "axis 0 0 0 0 30 25 20 3"
        def edit(n, camera):
            return dict(takes=[dict(responses(original)[1]["takes"][n-1],camera=camera)])
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",return_value=[]),
              patch.object(director,"codex_json",side_effect=[*responses(original),OK,edit(2,updated),OK]) as call):
            shots = [dict(references=["a"]) for _ in range(2)]
            args=Path(temp),dict(brief="telescope"),dict(shots=shots),[dict(id="a")],lambda *_:None
            construction.build(*args)
            shots[1]["motion_take"]=1
            graph,_=construction.build(*args,findings="occluded")
            self.assertIn("occluded",call.call_args_list[3].args[0])
            self.assertEqual(graph["parts"],original["parts"])
            self.assertEqual(graph["takes"][0],dict(original["takes"][0],focus="panel",reference="bracket"))
            self.assertEqual(graph["takes"][1]["camera"],updated)
            shots[0]["motion_take"]=1
            new_camera="axis 0 0 0 20 30 45 25 2"
            call.side_effect=[edit(1,new_camera),OK]
            next_graph,_=construction.build(*args,findings="opening")
            self.assertEqual(next_graph["takes"][0]["camera"],new_camera)
            self.assertEqual(next_graph["takes"][1],graph["takes"][1])

    def test_validation_requires_named_moving_surface_and_distinct_visible_landmark(self):
        graph = assembly()
        take = graph["takes"][0]
        take.update(focus="panel", reference="bracket")
        blender_scene.parse_graph(graph)
        for bad in (dict(focus="axis"),dict(reference="missing"),dict(reference="panel"),
                    dict(tracks=["axis 0 0 0 0 0 0 0 1 0 0 0 0 0 0","dummy 0 0 0 0 0 0 0 1 0 1 0 0 0 0"])):
            parts = graph["parts"]+["dummy world box ink 0 0 1 0 0 0 1 1 1"]
            with self.assertRaises(ValueError):
                blender_scene.parse_graph(dict(parts=parts,takes=[dict(take,**bad)]))

    def test_only_existing_moving_trace_nodes_are_accepted(self):
        model = assembly()
        model["parts"].append("base world box ink 0 0 0 0 0 0 .2 .2 .2")
        row = dict(responses(model)[1]["takes"][0],trace="panel")
        graph = construction.stage(dict(parts=model["parts"],takes=[]),[row],[1],False)
        self.assertEqual(graph["takes"][0]["trace"],"panel")
        for invalid in ("base","world","unknown","../file"):
            with self.assertRaises(ValueError):
                construction.stage(graph,[dict(row,trace=invalid)],[1],False)

    def test_alignment_is_bound_to_real_axes_and_cannot_combine_with_a_trail(self):
        model = assembly()
        row = dict(responses(model)[1]["takes"][0],alignment="panel axis Y world Y .9")
        graph = construction.stage(dict(parts=model["parts"],takes=[]),[row],[1],False)
        self.assertEqual(graph["takes"][0]["alignment"],row["alignment"])
        for invalid in ("panel axis Y axis Y .8","a axis Y world X 2","panel axis X world Z nan",
                        "panel axis Z world W 1","panel axis X world Z -1","panel axis Z world X 40"):
            with self.assertRaises(ValueError):
                construction.stage(graph,[dict(row,alignment=invalid)],[1],False)
        with self.assertRaises(ValueError):
            construction.stage(graph,[dict(row,trace="panel")],[1],False)

    def test_invalid_or_partial_edits_never_corrupt_the_model(self):
        original = assembly()
        take = responses(original)[1]["takes"][0]
        for rows in ([],[take,take],[dict(take,scene=True)],[dict(take,scene=2)],[dict(take,camera="bad")]):
            with self.assertRaises(ValueError):
                construction.stage(original,rows,[1],False)
        self.assertEqual(original,assembly())
        with self.assertRaises(ValueError):
            construction.fix_parts(original,[dict(row=2,value="other")])
        row = original["parts"][1].replace("gold","jade")
        fixed = construction.fix_parts(original,[dict(row=2,value=row)])
        self.assertEqual(fixed["parts"][1],row)
        self.assertEqual(fixed["takes"],original["takes"])

    def test_a_malformed_model_repairs_only_invalid_parts_before_blocking(self):
        rig, motion = responses(assembly())
        good = rig["parts"][1]
        rig["parts"][1] = good.replace("panel axis","panel missing")
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",return_value=[]),
              patch.object(director,"codex_json",side_effect=[rig,dict(edits=[dict(row=2,value=good)]),
                  motion,OK]) as ask):
            result,_ = construction.build(Path(temp),dict(brief="box"),dict(shots=[dict(references=["a"])]),
                                          [dict(id="a")],lambda *_:None)
            self.assertEqual(result["parts"],assembly()["parts"])
            self.assertIs(ask.call_args_list[1].args[1],construction.CHANGES)

    def test_timeout_keeps_the_completed_stage_but_never_bypasses_review(self):
        rig,motion = responses(assembly())
        def proof(cache,graph,sheet,**kwargs):
            sheet.touch()
            return []
        with (tempfile.TemporaryDirectory() as temp,
              patch.dict(os.environ,CUETOCUT_CODEX_MODEL=""),
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",side_effect=proof) as preview,
              patch.object(director,"codex_json",side_effect=[rig,director.DirectorTimeout(),motion,
                  director.DirectorTimeout(),OK]) as ask):
            args = Path(temp),dict(brief="solar array"),dict(shots=[dict(references=["a"])]),[dict(id="a")],lambda *_:None
            for _ in range(2):
                with self.assertRaises(director.DirectorTimeout):
                    construction.build(*args)
                self.assertFalse(list(Path(temp).glob("scene-*.json")))
            construction.build(*args)
            self.assertFalse(list(Path(temp).glob("*.draft")))
            self.assertEqual(preview.call_count,1)
            self.assertEqual([c.args[1] for c in ask.call_args_list],
                             [construction.FORMAT, construction.TAKES, construction.TAKES, construction.REVIEW, construction.REVIEW])

    def test_review_replaces_tracks_only_for_rejected_shot_and_survives_a_bad_reply(self):
        graph=assembly()
        graph["takes"]*=2
        rig,motion = responses(graph)
        updated = dict(motion["takes"][1],tracks=["panel 0 0 0 0 0 0 0 1 0 0 0 0 0 60"])
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",return_value=[]) as preview,
              patch.object(director,"codex_json",side_effect=[rig,motion,dict(BLOCKED,scenes=[2],repair="motion"),
                  motion,dict(takes=[updated]),OK]) as ask):
            result,_ = construction.build(Path(temp),dict(brief="windmill"),dict(shots=[dict(references=["a"])]*2),
                                          [dict(id="a")],lambda *_:None)
            self.assertEqual(preview.call_args.kwargs["inspect"],[1])
            self.assertEqual(result["takes"][0]["tracks"],graph["takes"][0]["tracks"])
            self.assertEqual(result["takes"][1]["tracks"],updated["tracks"])
            self.assertEqual(sum(c.args[1]==construction.FORMAT for c in ask.call_args_list),1)

    def test_entirely_invisible_shot_cannot_be_approved_by_text_alone(self):
        rig,motion = responses(assembly())
        fixed = dict(motion["takes"][0],camera="axis 0 0 0 10 30 25 20 3")
        blind = [dict(scene=1,blind=list(blender_scene.PROOF_TIMES))]
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview",side_effect=[blind,[]]),
              patch.object(director,"codex_json",side_effect=[rig,motion,OK,dict(takes=[fixed]),OK])):
            result,_ = construction.build(Path(temp),dict(brief="hinge"),dict(shots=[dict(references=["a"])]),
                                          [dict(id="a")],lambda *_:None)
            self.assertEqual(result["takes"][0]["camera"],fixed["camera"])

    def test_render_only_depends_on_the_requested_take(self):
        graph = assembly()
        graph["takes"].append(dict(graph["takes"][0], camera="axis 0 0 0 30 0 25 20 3"))
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"_render_frames",side_effect=RuntimeError("renderer")) as start,
              self.assertRaisesRegex(RuntimeError,"renderer")):
            construction.spatial.render(Path(temp), dict(action="constructed",graph=graph,index=1))
        _,plan,frames = start.call_args.args
        self.assertEqual(plan["index"],0)
        self.assertEqual(plan["graph"]["parts"],graph["parts"])
        self.assertEqual(plan["graph"]["takes"],[graph["takes"][1]])
        self.assertEqual(frames,96)

    def test_auto_camera_cannot_flip_or_erase_relative_screen_motion(self):
        path = [(0,0),(.01,.2),(-.1,.2)]
        self.assertTrue(blender_scene.preserves_direction(path,[(0,0),(-.01,.12),(-.2,.15)]))
        for last in ((.1,.2),(-.1,-.3),(0,.2)):
            self.assertFalse(blender_scene.preserves_direction(path,path[:2]+[last]))

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_BLENDER")=="1", "Local Blender trajectory test")
    def test_long_rotated_rail_visible_off_center_but_opaque_cover_still_blocks_it(self):
        parts = ["orb world ball jade 0 0 1 0 0 0 .2 .2 .2",
                 "rail world box gold 9 0 1.25 0 90 0 .03 .03 32",
                 "hidden world box red 9 0 .6 0 90 0 .03 .03 32",
                 "cover world box ink 9 0 .6 0 90 0 .18 .18 33"]
        takes = [dict(focus="orb",reference=ref,camera="world 0 0 1 0 0 0 0 1.5",
                      trace="orb" if ref=="rail" else "",
                      tracks=["orb 0 -.4 0 0 0 0 0 1 .4 0 0 0 0 0"]) for ref in ("rail","hidden")]
        takes.append(dict(focus="orb",reference="rail",camera="world 0 0 1 0 0 0 0 1.5",
                          alignment="orb orb Z world Z .55",
                          tracks=["orb 0 0 0 0 0 0 0 1 0 0 0 0 60 0"]))
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            clear,blind,axes = construction.spatial.preview(cache,dict(parts=parts,takes=takes),cache/"proof.jpg",inspect=[0,1,2])
            self.assertGreater(axes["after"],0)
            self.assertGreater(clear["before"],.5)
            self.assertEqual(blind["after"],0)
            self.assertEqual(blind["blind"],list(blender_scene.PROOF_TIMES))

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_BLENDER")=="1", "Local Blender camera test")
    def test_blender_finds_clear_angle_keeps_good_view_and_reports_impossible_view(self):
        parts = [
            "surface world ball jade 0 0 1 0 0 0 .32 .32 .32",
            "post world box gold .48 0 1 0 0 0 .14 .25 .5",
            "wall world box ink 0 -.75 1 0 0 0 .68 .11 .7",
            "loop world ring cyan 0 0 2 90 0 0 .45 .45 .08",
            "box world box red 0 0 3 0 0 0 .25 .25 .25",
            "shell world box steel 0 0 3 0 0 0 .9 .9 .9",
        ]
        takes = [dict(focus=name,reference=ref,camera=cam,
                      tracks=[name+" 0 -.1 0 0 0 0 0 1 .1 0 0 0 0 0"]) for name,ref,cam in (
            ("surface","post","world 0 0 1 0 0 0 0 1.6"),
            ("loop","","world 0 0 2 0 0 0 0 1"),
            ("box","","world 0 0 3 0 0 0 0 1.5"))]
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            sheet = cache/"proof.jpg"
            changed, kept, blind = construction.spatial.preview(
                cache,dict(parts=parts,takes=takes),sheet,inspect=[0,1,2])
            self.assertGreater(sheet.stat().st_size,1000)
            self.assertEqual(changed["before"],0)
            self.assertGreater(changed["after"],0)
            self.assertEqual(changed["camera"],takes[0]["camera"])
            self.assertFalse(kept["changed"])
            self.assertFalse(kept["blind"])
            self.assertEqual(blind["blind"],list(blender_scene.PROOF_TIMES))
