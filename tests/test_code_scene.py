"""Programmable shots must survive the real renderer and retain media and timing checks."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cuetocut.engine import code_scene, film_look, hyperframes, production, scene_route, studio, web_scene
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
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))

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
