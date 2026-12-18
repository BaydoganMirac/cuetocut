import json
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

    def test_timeout_retries_only_the_edit_with_same_model_and_frame(self):
        original = assembly()
        camera = "axis 0 0 0 0 30 25 20 3"
        notify = []
        with (tempfile.TemporaryDirectory() as temp,
              patch.dict("os.environ", CUETOCUT_CODEX_MODEL="gpt-6.3-astra"),
              patch.object(construction.spatial, "executable", return_value="blender"),
              patch.object(construction.spatial, "preview") as preview,
              patch.object(director, "codex_json", side_effect=[original, dict(approved=False, reason="blocked"),
                  director.DirectorTimeout(), dict(edits=[dict(row="c0",value=camera)]), dict(approved=True)]) as call):
            graph,_ = construction.build(Path(temp),dict(brief="telescope"),dict(shots=[dict(references=["a"])]),
                                         [dict(id="a")],lambda s,p: notify.append(s))
            first, retry = call.call_args_list[2:4]
            self.assertEqual(first.args, retry.args)
            self.assertIs(first.args[1], construction.CHANGES)
            self.assertTrue(first.kwargs["drafting"])
            self.assertFalse(retry.kwargs["drafting"])
            self.assertTrue(any("standart" in n for n in notify))
            self.assertEqual(preview.call_count, 2)
            self.assertEqual(graph["parts"], original["parts"])
            self.assertEqual(graph["takes"][0]["camera"], camera)

    def test_only_an_approved_preview_is_cached(self):
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview") as preview,
              patch.object(director,"codex_json",side_effect=[assembly(),dict(approved=False,reason="occlusion"),
                    dict(edits=[dict(row="c0",value="axis 0 0 0 0 30 25 20 3")]),dict(approved=True,reason="")]) as call):
            args=Path(temp),dict(brief="space telescope"),dict(shots=[dict(references=["a"])]),[dict(id="a")],lambda *_:None
            graph,key=construction.build(*args)
            self.assertEqual(construction.build(*args),(graph,key))
            self.assertEqual(preview.call_count,2)
            self.assertEqual((args[0]/f"scene-{key}-1.txt").read_text(encoding="utf8"),"occlusion")
            self.assertEqual(graph["takes"][0]["camera"],"axis 0 0 0 0 30 25 20 3")
            self.assertEqual(graph["parts"],assembly()["parts"])
            self.assertIn("occlusion",call.call_args_list[2].args[0])
            self.assertEqual(call.call_count,4)
            args[2]["shots"][0]["references"]=["b"]
            with self.assertRaisesRegex(ValueError,"kaynak"):
                construction.build(*args)

    def test_retake_keeps_shared_model_and_unchallenged_shots(self):
        original = assembly()
        original["takes"] *= 2
        updated = "axis 0 0 0 0 30 25 20 3"
        edits = dict(edits=[dict(row="p1",value="remove"),dict(row="c0",value="other"),
                            dict(row="c1",value=updated)])
        with (tempfile.TemporaryDirectory() as temp,
              patch.object(construction.spatial,"executable",return_value="blender"),
              patch.object(construction.spatial,"preview"),
              patch.object(director,"codex_json",side_effect=[original,dict(approved=True),edits,dict(approved=True)]) as call):
            shots = [dict(references=["a"]) for _ in range(2)]
            args=Path(temp),dict(brief="telescope"),dict(shots=shots),[dict(id="a")],lambda *_:None
            construction.build(*args)
            shots[1]["motion_take"]=1
            graph,_=construction.build(*args,findings="occluded")
            self.assertIn("occluded",call.call_args_list[2].args[0])
            self.assertEqual(graph["parts"],original["parts"])
            self.assertEqual(graph["takes"][0],original["takes"][0])
            self.assertEqual(graph["takes"][1]["camera"],updated)
            shots[0]["motion_take"]=1
            new_camera="axis 0 0 0 20 30 45 25 2"
            call.side_effect=[dict(edits=[dict(row="c0",value=new_camera)]),dict(approved=True)]
            next_graph,_=construction.build(*args,findings="opening")
            self.assertEqual(next_graph["takes"][0]["camera"],new_camera)
            self.assertEqual(next_graph["takes"][1],graph["takes"][1])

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
