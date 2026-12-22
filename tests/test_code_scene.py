"""Programmable shots must survive the real renderer and retain media and timing checks."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cuetocut.engine import code_scene, editorial, film_look, hyperframes, production, scene_route, studio, web_scene
from tests.test_auto_direction import brief, draft
from tests.test_web_scene import SOURCES

GLSL = """vec3 paint(vec2 p, float t){
  float glow = 0.0;
  for(int i=0;i<3;i++){glow+=.8/(1.+90.*length(p-vec2(t*.7-.35,float(i)*.02)));}
  return mix(ink,mint,glow);
}"""
JS = """
function build(r){
  const group=new THREE.Group();
  const mat=new THREE.MeshStandardMaterial({color:palette.orange,roughness:.45});
  for(let i=0;i<3;i++){
    const m=new THREE.Mesh(new THREE.BoxGeometry(.32,1.8,.44),mat);
    m.position.set(i*.7-.7,0,0); m.rotation.z=.2*i; group.add(m);
  }
  group.rotation.y=r;
  return group;
}
const sculpture=build(t*3.14);
scene.add(sculpture);
camera.position.set(.45,1.0,6.2);
camera.lookAt(0,0,0);
"""


class CodeShots(unittest.TestCase):
    def test_camera_path_is_bounded_and_requires_distinct_depths(self):
        b = dict(camera_plan=dict(travel=[.15,0,0,0]))
        self.assertEqual(code_scene.camera_path([b,b]), [[.1,0,0,0]]*2)
        self.assertIsNone(code_scene.camera_path([{}]))
        with self.assertRaises(ValueError):
            code_scene.check_planes("viewPlane(p,1.0); // viewPlane(p,0.2)")
        code_scene.check_planes("viewPlane(p,1.1); viewPlane(p,.2)")

    def test_spatial_result_keeps_the_landmark_in_view_without_forcing_a_loop(self):
        b = dict(camera_plan=dict(role="resolve",move="track",travel=[.15,0,0,0]),
                 action_cue="past the bridge",closing=dict(ending="resolve"))
        for kind in ("webgl","three_code"):
            path = code_scene.camera_path([b])
            self.assertIn("both sides",code_scene.camera_notes(kind,[b],path))
            self.assertIn("clear of the near edge",code_scene.camera_notes(kind,[b],path))
            analogy = dict(b,camera_plan=dict(role="analogy"))
            self.assertIn("opaque strokes",code_scene.camera_notes(kind,[analogy],None))
            self.assertNotIn("opaque strokes",code_scene.camera_notes(kind,[b],path))
            for other in (dict(b,closing=dict(ending="loop")), dict(b,action_cue=""),dict(b,closing={})):
                self.assertNotIn("both sides",code_scene.camera_notes(kind,[other],path))

    def test_insert_review_is_bound_to_reference_and_detects_broken_connections(self):
        from cuetocut.engine import action
        ref = self.folder/"previous.jpg"
        clip = self.folder/"insert.mp4"
        ref.write_bytes(b"one")
        clip.write_bytes(b"video")
        meta = {"streams":[dict(codec_type="video",duration=2)]}
        defect = dict(state="visible",sample=4,detail="Landing",artifact="clear",
                      artifact_detail="Missing stroke between the hub and the rim.")
        args = ("codex", clip, "touches", "It touches the floor.", self.folder)
        with (patch.object(action,"probe",return_value=meta), patch.object(action,"extract_frames"),
              patch.object(action,"ff",side_effect=lambda *a: a[-1].write_bytes(b"grid")),
              patch.object(action,"flat_reframing",return_value=None),
              patch.object(action,"generate",return_value=defect) as review):
            read = action.inspect_action(*args,check_artifacts=True,insert_frame=ref)
            self.assertTrue(read["generated_artifact"])
            self.assertEqual(read["state"],"contradicted")
            self.assertEqual(review.call_args.args[3][-1],ref)
            self.assertEqual(action.inspect_action(*args,check_artifacts=True,insert_frame=ref,cached_only=True),read)
            self.assertIsNone(action.inspect_action(*args,check_artifacts=True,cached_only=True))
            ref.write_bytes(b"two")
            self.assertIsNone(action.inspect_action(*args,check_artifacts=True,insert_frame=ref,cached_only=True))

    def test_closing_uses_settled_contact_across_multiple_beats(self):
        start, end = self.folder/"first.jpg", self.folder/"end.jpg"
        start.write_bytes(b"first");end.write_bytes(b"grip")
        settled = dict(source_method="web",video=True,path=self.folder/"second.mp4")
        opening = dict(source_method="web",video=True,settled=settled)
        beat = dict(camera_plan=dict(role="resolve"),closing=dict(ending="resolve"))
        with patch.object(code_scene,"reference_frame",side_effect=[start,end]) as frame:
            images = []
            code_scene.closing_reference(opening,self.folder,images,{},closing_beat=beat)
            self.assertEqual(images,[start,end])
            self.assertEqual(frame.call_args.args[:2],(settled,"end"))

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_HYPERFRAMES") and os.environ.get("CUETOCUT_TEST_THREE"),
                         "Optional WebGL and Three.js")
    def test_real_camera_moves_static_geometry_and_keeps_depth(self):
        import numpy as np
        src = """vec3 paint(vec2 p,float t) {
        vec2 a=viewPlane(p,.2), b=viewPlane(p,1.2);
        float d=min(length(a-vec2(0.,.35)),length(b-vec2(0.,-.35)));
        return vec3(1.-smoothstep(.06,.07,d));}"""
        with patch.dict(os.environ,{hyperframes.ENV:os.environ["CUETOCUT_TEST_HYPERFRAMES"]}):
            for kind,code in (("webgl",src),("three_code",JS.replace("t*3.14","0.0"))):
                data=dict(kind=kind,source=code,colors=film_look.PALETTES["copper"],index=0,count=1,
                          rig=[[.15,0,0,0]])
                path=self.folder/(kind+"-travel.mp4")
                web_scene.capture(dict(program=data),path,9)
                raw=web_scene.ff("-i",path,"-vf","scale=180:320","-pix_fmt","gray","-f","rawvideo","pipe:1")
                pixels=np.frombuffer(raw,dtype=np.uint8).reshape((9,320,180))
                if kind=="webgl":
                    def displacement(half):
                        return np.where(pixels[0,half]>160)[1].mean()-np.where(pixels[-1,half]>160)[1].mean()
                    far,near=displacement(slice(0,160)),displacement(slice(160,320))
                    self.assertGreater(far,2)
                    self.assertGreater(near,far*4)

    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_restage_one_inaccurate_depiction_without_changing_spoken_lines(self):
        story,_=draft(brief(),["webgl"]*4)
        copies=[s.copy() for s in story["shots"]]
        finding=dict(category="accuracy",scene=2,detail="The door moves before its handle.")
        reply=dict(decision="restage",visual="Door and handle.",motion="Turn the handle first.",
                   end_state="An open door.")
        def repair(issues, sources=SOURCES):
            return editorial.repair_program_accuracy("codex",story,issues,sources,Path(__file__))
        with patch.object(editorial,"generate",return_value=reply) as ask:
            self.assertIsNone(repair([finding,finding]))
            self.assertIsNone(repair([finding],[]))
            self.assertIsNone(repair([dict(finding,scene=0)]))
            self.assertIsNone(repair([dict(finding,category="continuity")]))
            ask.assert_not_called()
            self.assertEqual(repair([finding]),2)
            self.assertIsNone(repair([finding]))
            ask.assert_called_once()
            self.assertEqual(ask.call_args.args[3],[Path(__file__)])
        for i,(old,new) in enumerate(zip(copies,story["shots"])):
            if i==1:
                self.assertEqual(new["motion"],reply["motion"])
                self.assertEqual(new["narration"],old["narration"])
                self.assertEqual(new["references"],old["references"])
                self.assertEqual(new["motion_take"],old.get("motion_take",0)+1)
            else:
                self.assertEqual(old,new)

    def test_replan_on_uncertain_accuracy(self):
        story,_=draft(brief(),["three_code"]*4)
        before=json.dumps(story)
        finding=dict(category="accuracy",scene=4,detail="Wrong claim.")
        for decision in ({"decision":"restage"},dict(decision="replan",visual="",motion="",end_state="")):
            with patch.object(editorial,"generate",return_value=decision):
                self.assertIsNone(editorial.repair_program_accuracy("codex",story,[finding],SOURCES,Path(__file__)))
                self.assertEqual(before,json.dumps(story))

    def test_reuse_requires_one_visible_take_and_exact_length(self):
        folder=self.folder/"graphics"
        folder.mkdir()
        beat=dict(program_kind="webgl",action_cue="turn",frames=120,motion="Turn and swing.",narration="Kapı açılıyor.")
        def clip(name):
            p=folder/("webgl-"+name+".mp4")
            p.write_bytes(b"clip")
            p.with_suffix(".json").write_text(json.dumps(dict(source=GLSL)),encoding="utf8")
            return p
        first=clip("first")
        find=lambda **kw:production.inspected_program(self.folder,"codex",dict(beat,**kw))
        with patch.object(production.action,"probe") as read,patch.object(production.action,"generate") as ask:
            self.assertIsNone(find())
            read.assert_not_called()
            ask.assert_not_called()
        meta=dict(streams=[dict(codec_type="video",nb_frames="120")])
        with patch.object(production,"probe",return_value=meta),patch.object(production.action,"inspect_action") as seen:
            seen.return_value={"state":"uncertain"}
            self.assertIsNone(find())
            seen.return_value={"state":"visible"}
            self.assertEqual(find(),first)
            self.assertTrue(seen.call_args.kwargs["cached_only"])
            self.assertEqual(seen.call_args.kwargs["motion"],beat["motion"])
            self.assertIsNone(find(frames=119))
            self.assertIsNone(find(action_cue=""))
            self.assertIsNone(find(program_kind="../webgl"))
            clip("second")
            self.assertIsNone(find())

    def test_restage_requires_same_story_and_unchanged_surrounding_actions(self):
        p=brief()
        story,_=draft(p,["webgl"]*4)
        for shot in story["shots"]:
            shot["join"]="match"
        score=studio.plan(p,story)
        studio.record_score(self.folder,score)
        story["shots"][1].update(visual="Looking at the hinge.",motion="Hinge rotates.",end_state="Door ajar.")
        score=studio.plan(p,story)
        def target(category="accuracy"):
            issues=json.dumps([dict(scene=2,category=category)])
            return production.restage_target(self.folder,score,issues)
        self.assertEqual(target(),2)
        self.assertEqual(target("continuity"),2)
        self.assertIsNone(target("narration"))
        self.assertIsNone(target("visual"))
        retake=json.dumps([dict(scene=2,category="visual",retake_motion=True)])
        self.assertEqual(production.restage_target(self.folder,score,retake),2)
        score[1]["narration"]="Kapı kapandı."
        self.assertIsNone(target())
        score[1]["narration"]=story["shots"][1]["narration"]
        score[0]["visual"]="A different door."
        self.assertIsNone(target())

    def test_rejected_end_is_distinct_from_continuity_reference_and_keyed_by_content(self):
        p=brief()
        story,_=draft(p,["webgl"]*4)
        story["shots"][0].update(motion_take=1,drawing_review="The destination is cut off.")
        beat=studio.plan(p,story)[0]
        frame=self.folder/"reference-abc-end.jpg"
        p["retake_evidence"]=frame
        def render(data,target,frames):
            target.write_bytes(b"clip")
        with (patch.object(code_scene,"generate",return_value=dict(source=GLSL)) as ask,
              patch.object(web_scene,"capture",side_effect=render)):
            for content in [b"first",b"first",b"second"]:
                frame.write_bytes(content)
                web_scene.take("codex",p,beat,SOURCES,self.folder,lambda *_:None)
            self.assertEqual(ask.call_count,2)
            self.assertIn("REJECTED final frame",ask.call_args.args[1])
            self.assertEqual(ask.call_args.args[3],[frame])

    def test_techniques_are_available_by_capability_not_topic(self):
        for provider in ("codex","claude","gemini"):
            p=brief("Ay tutulması",provider=provider)
            story,choices=draft(p,["webgl","three_code","diagram","three"],provider)
            self.assertFalse({"solar_edge","red_moon","blue_scatter","earth_shadow"} & choices)
            beats=studio.plan(p,story)
            self.assertEqual([b.get("program_kind") for b in beats],["webgl","three_code",None,None])
            self.assertEqual([b["route"] for b in beats],["web","three","schematic","three"])
        p=brief(graphics=False)
        _,choices=draft(p,["diagram"]*4)
        self.assertFalse({"webgl","three_code"} & choices)
        p=brief(three=False)
        scene_route.configure(p,"codex",True,webgl=True,three=False)
        _,choices=draft(p,["webgl"]*4)
        self.assertIn("webgl",choices)
        self.assertNotIn("three_code",choices)
        with self.assertRaisesRegex(ValueError,"WebGL"):
            brief("WebGL animasyonu",three=False)
        with self.assertRaisesRegex(ValueError,"WebGL"):
            draft(brief("WebGL ile göster"), ["web"]*4)
        with self.assertRaisesRegex(ValueError,"HTML"):
            draft(brief("WebGL ve HTML ile göster"), ["webgl"]*4)
        with self.assertRaisesRegex(ValueError,"Three.js"):
            draft(brief("Three.js kodu yaz"), ["three"]*4)
        draft(brief("WebGL ve Three.js kodu yaz"), ["webgl","web","three_code","three"])
        self.assertFalse(scene_route.needs_blender("WebGL ile 3B dalgalar"))

    def test_no_code_when_evidence_or_mandatory_recording_is_missing(self):
        p=brief()
        story,_=draft(p,["webgl"]*4)
        beat=studio.plan(p,story)[0]
        with patch.object(code_scene,"generate") as ask:
            for update in (dict(required_media="video"),dict(asset_number=1),
                           dict(references=["unknown"]),dict(route="three")):
                with self.assertRaises(ValueError):
                    web_scene.take("codex",p,dict(beat,**update),SOURCES,self.folder,lambda *_:None)
            ask.assert_not_called()
        for invalid in ({"source":" "},{"source":"x"*16001},{"source":"abc","js":"x"},{}):
            with self.assertRaises(ValueError):
                code_scene.source_text(invalid)

    def test_one_program_per_continuous_run_and_distinct_shot_timing(self):
        p=brief()
        story,_=draft(p,["three_code","three_code","webgl","webgl"])
        for s in story["shots"][1:]:
            s["join"]="continue"
        def capture(data,target,frames):
            target.write_bytes(b"clip")
        with (patch.object(code_scene,"generate",side_effect=[dict(source=JS),dict(source=GLSL)]) as generate,
              patch.object(web_scene,"capture",side_effect=capture) as draw,
              patch.object(code_scene,"reference_frame",return_value=Path(__file__)),
              patch.object(production.action,"inspect_action",return_value={"state":"visible"})):
            media,_=production.make_media(dict(id="job",kind="produce",provider="codex"),p,story,
                                          self.folder,self.folder,[],None,sources=SOURCES,notify=lambda *_:None)
            scene_route.check_delivery(p,story,media)
            self.assertEqual(generate.call_count,2)
            self.assertEqual([c.args[2] for c in draw.call_args_list],p["voice_frames"])
            self.assertEqual([c.args[0]["program"]["index"] for c in draw.call_args_list],[0,1,0,1])
            self.assertEqual([c.args[0]["program"]["timing"]["offset"] for c in draw.call_args_list],
                             [0,75,0,94])
            self.assertEqual(draw.call_args_list[1].args[0]["program"]["timing"],
                             dict(offset=75,length=87,total=162))
            self.assertEqual([s["program_kind"] for s in media], ["three_code"]*2+["webgl"]*2)
            self.assertEqual(media[0]["program_sha256"],media[1]["program_sha256"])
            media[0].pop("program_kind")
            with self.assertRaises(ValueError):
                scene_route.check_delivery(p,story,media)

    def test_resolve_can_see_the_completed_opening_in_addition_to_the_initial_pose(self):
        opening = dict(source_method="three", video=True)
        start, end = self.folder / "start.jpg", self.folder / "end.jpg"
        start.write_bytes(b"closed")
        end.write_bytes(b"revealed")
        def refs(ending):
            beat = dict(camera_plan=dict(role="resolve"), closing=dict(ending=ending))
            images, brief = [], {}
            with patch.object(code_scene, "reference_frame", side_effect=[start, end]):
                code_scene.closing_reference(opening, self.folder, images, brief, closing_beat=beat)
            return images, brief
        images, first = refs("resolve")
        self.assertEqual(images, [start, end])
        self.assertEqual(refs("loop")[0], [start])
        end.write_bytes(b"different")
        self.assertNotEqual(refs("resolve")[1]["opening_result_digest"], first["opening_result_digest"])
        end.write_bytes(start.read_bytes())
        self.assertEqual(refs("resolve")[0], [start])

    def test_closing_includes_the_opening_when_a_new_program_starts(self):
        p = brief()
        story, _ = draft(p, ["three_code","three_code","webgl","webgl"])
        story["arc"] = dict(ending="resolve", last_image="end", turn="change")
        story["narrative"] = dict(turn=2, payoff=3, link="verified")
        story["shots"][2]["join"] = "match"
        story["shots"][3]["join"] = "continue"
        first = self.folder / "first.jpg"
        first.write_bytes(b"open")
        previous = self.folder / "prior.jpg"
        previous.write_bytes(b"prior")
        scene = studio.plan(p,story)[2]
        def take(opening):
            return web_scene.take("codex", p, scene, SOURCES, self.folder, lambda *_:None,
                previous=dict(source_method="three", video=True), opening=opening)
        with (patch.object(code_scene,"generate",return_value=dict(source=GLSL)) as generate,
              patch.object(web_scene,"capture",side_effect=lambda data,path,n:path.write_bytes(b"clip")),
              patch.object(code_scene,"reference_frame",side_effect=lambda s,m,c:first if m=="start" else previous)):
            opening=dict(source_method="three",video=True)
            clip=take(opening)
            self.assertEqual(generate.call_args.args[3], [previous,first])
            self.assertIn("opening_state",generate.call_args.args[1])
            self.assertEqual(take(opening),clip)
            generate.assert_called_once()
            first.write_bytes(b"change")
            self.assertNotEqual(take(opening),clip)
            take(dict(opening,reused_source=True))
            self.assertEqual(generate.call_args.args[3],[previous])
            take(dict(opening,source_method="upload"))
            self.assertEqual(generate.call_count,3)

    def test_retake_does_not_replace_an_independent_program_at_a_match_cut(self):
        p = brief()
        story, _ = draft(p, ["webgl"]*4)
        for shot in story["shots"]:
            shot["join"] = "match"
        beat = studio.plan(p, story)[1]
        old = self.folder/"reference-previous-end.jpg"
        new = self.folder/"reference-new-end.jpg"
        old.write_bytes(b"previous")
        new.write_bytes(b"new")
        def take(project, direction):
            return web_scene.take("codex",project,direction,SOURCES,self.folder,lambda *_:None,
                                  previous=dict(source_method="web",video=True))
        with (patch.object(code_scene,"generate",return_value=dict(source=GLSL)) as ask,
              patch.object(web_scene,"capture",side_effect=lambda data,path,n:path.write_bytes(b"clip")),
              patch.object(code_scene,"reference_frame",return_value=old) as frame):
            first = take(p,beat)
            frame.return_value = new
            retry = dict(p,isolated_retake=True)
            self.assertEqual(take(retry,beat),first)
            ask.assert_called_once()
            self.assertNotEqual(take(retry,dict(beat,motion_take=1)),first)
            self.assertNotEqual(take(retry,dict(beat,join="continue")),first)
            self.assertNotEqual(take(p,beat),first)
            self.assertEqual(ask.call_count,4)

    def test_recorded_score_recovers_only_generated_shots_and_matching_sources(self):
        p = brief()
        story, _ = draft(p,["webgl"]*4)
        story["arc"] = dict(ending="resolve",last_image="end",turn="change")
        story["narrative"] = dict(turn=2,payoff=3)
        story["shots"][0]["motion_take"]=1
        score = studio.plan(p,story)
        studio.record_score(self.folder,score)
        failures = [json.dumps([dict(scene=1,category="visual",retake_motion=True)]), "webgl · error"]
        story["shots"][1]["narration"] = "changed"
        restored, recorded = studio.interrupted_retake(self.folder,story,failures)
        self.assertEqual(restored["shots"][1]["narration"],score[1]["narration"])
        self.assertEqual(story["shots"][1]["narration"], "changed")
        self.assertEqual(code_scene.replay_beats(recorded,[dict(score[0],frames=51)]),[score[0]])
        self.assertIsNone(code_scene.replay_beats(recorded,[dict(score[0],motion="new")]))
        self.assertIsNone(studio.interrupted_retake(self.folder,story,failures[:-1]+["plan_duration"]))
        story["shots"][0]["references"]=["different"]
        self.assertIsNone(studio.interrupted_retake(self.folder,story,failures))

    def test_compiler_feedback_repairs_only_the_failed_program_and_caches_it(self):
        p=brief()
        story,_=draft(p,["webgl"]*4)
        shot=studio.plan(p,story)[0]
        def draw(data,target,frames):
            if data["program"]["source"]=="bad":
                raise ValueError("GLSL line 3")
            target.write_bytes(b"rendered")
        with (patch.object(code_scene,"generate",side_effect=[dict(source="bad"),dict(source=GLSL)]) as ask,
              patch.object(web_scene,"capture",side_effect=draw)):
            def take():
                return web_scene.take("codex",p,shot,SOURCES,self.folder,lambda *_:None)
            path=take()
            self.assertEqual(path,take())
            self.assertEqual(ask.call_count,2)
            self.assertIn("GLSL line 3",ask.call_args.args[1])
            self.assertEqual(json.loads(path.with_suffix(".json").read_text())["source"],GLSL)

    def render(self,kind,code):
        with patch.dict(os.environ,{hyperframes.ENV:os.environ["CUETOCUT_TEST_HYPERFRAMES"]}):
            target=self.folder/(kind+".mp4")
            data=dict(kind=kind,source=code,colors=film_look.PALETTES["copper"],index=0,count=1)
            web_scene.capture(dict(program=data),target,8)
            v=web_scene.probe(target)["streams"][0]
            self.assertEqual((v["width"],v["height"],int(v["nb_frames"])),(1080,1920,8))

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_HYPERFRAMES"),"Optional WebGL 2")
    def test_real_glsl_and_compiler_diagnostics(self):
        for code in (GLSL.replace("float glow","float broken"), GLSL.replace("i<3","i<1000"),
                     "while(true){}"+GLSL, "#define x y\n"+GLSL):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError,"GLSL"):
                self.render("webgl",code)
        self.render("webgl",GLSL)

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_THREE") and os.environ.get("CUETOCUT_TEST_HYPERFRAMES"),
                         "Optional Three.js")
    def test_real_three_code_and_rejections(self):
        segment = """
const root=new THREE.Group();
root.position.set(-1,-1,0); root.rotation.y=.7; scene.add(root);
const part=new THREE.Mesh(new THREE.CylinderGeometry(.1,.1,1,12),
                         new THREE.MeshBasicMaterial({color:palette.orange}));
root.add(part);
"""
        for invalid in ("root.fitSegment(0,0,0,0,1,0)", "part.fitSegment(1,1,1,1,1,1)",
                        "part.fitSegment(1,2,3)", "part.fitSegment(0,0,0,1,2,'x')"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Three.js"):
                self.render("three_code",segment+invalid)
        self.render("three_code",segment+"""
part.fitSegment(0,0,0,3,4,0);
if(part.position.x!==1.5 || part.position.y!==2 || part.scale.y!==5 ||
   Math.abs(part.rotation.z+Math.atan2(3,4))>.00001){scene.add(scene);}
part.fitSegment(0,1,0,0,-1,0);
if(part.position.y!==0 || part.scale.y!==2){scene.add(scene);}
""" + JS)
        for code in ("window.alert(1)", "new THREE.TextureLoader()", "scene.constructor('x')",
                     "const size=1; size++;", "t=0;", "const a=new THREE.Group(); a.add(a);",
                     "while(true){}", "new THREE.SphereGeometry(1,20000,20000)", "scene.add(scene)",
                     "for(let i=0;i<500;i++){}"):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError,"Three.js"):
                self.render("three_code",code)
        self.render("three_code", """
const points=[];
for(let i=0;i<3;i++){points.push([i, .5]);}
let index=0;
if(points[index++][0]!==0 || index!==1) {scene.add(scene);}
""" + JS)
