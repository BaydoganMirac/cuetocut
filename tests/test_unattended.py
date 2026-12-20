"""Regression checks for the unattended factual studio. No model or network access."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cuetocut.engine import (caption_focus, captions, claims, cut, director, editorial, film_look,
                             measured_diagram, primary_sources, production, render, research, scene_review, scene_route,
                             storytelling, web_scene)
from tests.test_auto_direction import brief, draft
from tests.test_web_scene import SOURCES, WEB


class Evidence(unittest.TestCase):
    def test_long_chapter_keeps_neighbouring_hits_without_inventing_text(self):
        body = "Preface. " * 2000 + "Pressure valve. " + "Read this. " * 41 + "Wheel alignment. " * 2
        result = primary_sources.passages(body, ["pressure valve", "wheel alignment", "never printed"])
        self.assertIn("Pressure valve.", result)
        self.assertIn("Wheel alignment.", result)
        self.assertIn(result, body)
        self.assertLess(len(result), 1500)
        self.assertEqual(primary_sources.passages(body, ["not present"]), "")

    def test_handbooks_selected_but_only_read_on_their_actual_hosts(self):
        name = "motorcycle_manual"
        url = primary_sources.HANDBOOKS[name]
        body = "Preamble. " * 2000 + "Use a single-file formation. Keep the group together."
        spec = dict(book=name, terms=["single file", "no extra claim"])
        with patch.object(primary_sources, "read_page", return_value=(url,"Guide",body)) as reader:
            records = list(primary_sources.handbook_sources([dict(spec,book="https://example.invalid"),spec,spec]))
        reader.assert_called_once_with(url,directory={})
        self.assertEqual(len(records), 1)
        self.assertIn("single-file", records[0]["excerpt"])
        self.assertNotIn("no extra claim",records[0]["excerpt"])
        self.assertEqual(records[0]["page_text_sha256"], hashlib.sha256(body.encode()).hexdigest())
        with patch.object(primary_sources, "read_page", side_effect=OSError):
            self.assertFalse(list(primary_sources.handbook_sources([spec])))

    def test_guide_read_when_encyclopedia_has_no_answer_and_reused_after_review(self):
        project = dict(title="Guide", brief="How to ride?", language="en")
        plan = dict(queries=["riding"],handbooks=[dict(book="motorcycle_manual",terms=["group riding"])])
        url = primary_sources.HANDBOOKS["motorcycle_manual"]
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(research,"evidence",return_value=[]),
              patch.object(primary_sources,"read_page",return_value=(url,"Manual","Group riding chapter.")) as reader,
              patch.object(primary_sources.providers,"generate",side_effect=[plan,dict(ids=["S1"])]) as ask):
            receipt = Path(folder)/"sources.json"
            for _ in range(2):
                sources, assets = research.project_evidence(project, "codex", receipt)
                self.assertEqual([s["url"] for s in sources],[url])
                self.assertEqual(assets,[])
            self.assertEqual(ask.call_count,2)
            self.assertEqual(reader.call_count,1)

    def test_compound_duration_keeps_its_unit_in_long_evidence(self):
        source = dict(excerpt="Long " * 60 + "a two-second gap on high-speed roads " + "context " * 32)
        required = claims.values("iki saniye", "tr")
        self.assertEqual(list(required), [("2","s")])
        self.assertTrue(any(claims.values(x,"en")==required for x in claims.excerpts(source)))
        self.assertEqual(claims.values("two‑second", "en"), required)
        self.assertNotEqual(claims.values("two hundred metres", "en"),required)
        self.assertNotEqual(claims.values("the second vehicle", "en"),required)


class Direction(unittest.TestCase):
    def test_counter_needs_frame_code_but_static_comparisons_and_real_footage_stay(self):
        project = brief()
        shot = dict(visual="A stopwatch at the marker", motion="Move the car", references=["s"],
                    kind="diagram", motion_value=3)
        for protected in (dict(required_media="video"),dict(asset_number=1),dict(piston_view="intake"),
                          dict(kind="documentary"),dict(visual="Bar chart beside a timer"),
                          dict(visual="2020 vs 2021 timeline chart with timer")):
            other = dict(shot,**protected)
            scene_route.fit_timing(project,other)
            self.assertNotIn("render_method",other)
        scene_route.fit_timing(dict(project,web_scenes=False),shot)
        self.assertNotIn("render_method",shot)
        scene_route.fit_timing(project,shot)
        self.assertEqual(shot["render_method"],"web")

    def test_only_authoring_uses_longer_timeout(self):
        def fake(*args, **kwargs):
            (Path(kwargs["cwd"])/"plan.json").write_text("{}")
            return subprocess.CompletedProcess([],0,stderr=b"")
        with patch.object(director.shutil,"which",return_value="codex"),patch.object(
                director.subprocess,"run",side_effect=fake) as call:
            for spec,seconds in ((web_scene.PROGRAM,300),({"properties":{"source":{}}},300),
                                 ({"properties":{"narration":{}}},150)):
                director.codex_json("test",spec)
                self.assertEqual(call.call_args.kwargs["timeout"],seconds)
            director.codex_json("test",web_scene.PROGRAM,timeout=12)
            self.assertEqual(call.call_args.kwargs["timeout"],12)

    def test_local_inspector_shows_only_matching_code_as_text(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            clip = folder/"clip.mp4"
            payload = b'{"source":"</script><script>alert(123)</script>"}'
            clip.with_suffix(".json").write_bytes(payload)
            scene = dict(source_method="web",program_kind="webgl",start=0,narration="Test",
                         program_sha256=hashlib.sha256(payload).hexdigest())
            with patch.object(scene_review, "probe", return_value=dict(streams=[
                    dict(codec_type="video",duration=2.02,nb_frames="48")])):
                scene_review.write(folder,[scene,dict(scene,start=1)],[dict(path=clip)]*2,"Sample")
            page = (folder/"sahneler.html").read_text(encoding="utf8")
            self.assertNotIn("<script>alert",page)
            self.assertIn(r"\u003cscript>",page)
            self.assertIn("1.02",page)
            self.assertEqual(scene_review.inspectable(dict(path=clip),dict(scene,program_sha256="wrong")),"")

    def test_elapsed_action_is_not_a_calendar_plot(self):
        shot = dict(kind="diagram", render_method="web", references=["s"],visual="Timeline chart with a stopwatch in seconds")
        self.assertEqual(scene_route.choose(brief(),{},shot),"web")
        self.assertEqual(measured_diagram.mode(dict(shot,visual="Timeline chart: 2020 and 2024, in seconds")),"timeline")
        self.assertEqual(measured_diagram.mode(dict(shot,visual="Bar chart comparing times in seconds")),"comparison")

    def test_chapters_only_for_explicit_lists_with_room(self):
        for topic in ("Grup sürüşünde dikkat edilecek 5 şey", "Beş önemli ipucu", "Five key steps"):
            self.assertEqual(storytelling.list_order(topic,6),[0,1,2,3,4,5])
        self.assertEqual(storytelling.list_order("3 hata",6),[0,1,1,2,2,3])
        self.assertEqual(storytelling.list_order("4 tips",4),[1,2,3,4])
        for topic in ("altı madde", "ALTI MADDE", "6 madde"):
            self.assertEqual(storytelling.list_order(topic,6),[1,2,3,4,5,6])
        for topic in ("5 saniye", "50 tips", "15 şey", "3D animasyon", "5 tips"):
            self.assertEqual(storytelling.list_order(topic,4),[])

    def test_automatic_guide_does_not_replace_sourced_narration(self):
        project = brief("Kapı için üç ipucu")
        project.update(generated_guide=True,scene_guide=[dict(narration="Taslak.",method="diagram")]*4)
        shots = [dict(footage="web", motion="Turn.", visual="Door", narration=f"Kapı açılıyor {i}.",
                      action_cue="",references=["a"], motion_value=2, purpose="Show hinge",end_state="Open",
                      join="match") for i in range(4)]
        response = dict(title="Kapı",style="technical",shots=shots,headings=["Kapı","Bir","İki","Üç"],
                        film_look=dict(palette="copper",identity="door",screen_direction="forward"))
        with patch.object(editorial, "generate", return_value=response):
            result = editorial.plan("codex",project,{},SOURCES,[])
        self.assertEqual(result["shots"][0]["narration"], "Kapı açılıyor 0.")
        self.assertEqual([c["index"] for c in result["chapters"]], [0,1,2,3])
        self.assertEqual(result["chapters"][2]["label"],"İki")

    def test_visual_patch_has_no_access_to_timing_or_external_resources(self):
        edit = {"field":"html","find":'height="1280"',"replace":'height="1490"'}
        repaired = web_scene.apply_layout_edits(WEB,[edit])
        self.assertIn('height="1490"',repaired["html"])
        self.assertEqual(repaired["js"], WEB["js"])
        for invalid in ([], [None], [edit]*13, [dict(edit,field="js")], [dict(edit,find="id")],
                        [dict(edit,replace='height="1200" onload="x"')], [dict(edit,find="absent")],
                        [dict(field="css",find=WEB["css"],replace="x{background:url(http://invalid)}")]):
            with self.assertRaises(ValueError):
                web_scene.apply_layout_edits(WEB,invalid)

    def test_rendered_patch_is_cached_separately_and_rechecked(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            clip = cache/"original.mp4"
            clip.write_bytes(b"original")
            clip.with_suffix(".json").write_text(json.dumps(WEB))
            (cache/"issue.jpg").write_bytes(b"frames")
            finding = dict(evidence_file="issue.jpg",detail="Visible seam")
            edits = [dict(field="html",find='height="1280"',replace='height="1450"')]
            with (patch.object(web_scene,"generate",return_value=dict(changes=edits)) as ask,
                  patch.object(web_scene,"render",side_effect=lambda p,t,n:t.write_bytes(b"candidate")) as render_clip):
                for _ in range(2):
                    out = web_scene.repair_layout("codex",clip,dict(frames=109),finding,cache)
                    self.assertNotEqual(out,clip)
                    self.assertEqual(out.read_bytes(),b"candidate")
                    self.assertEqual(json.loads(out.with_suffix(".json").read_text())["js"], WEB["js"])
                self.assertEqual(render_clip.call_args.args[-1],109)
                ask.assert_called_once()
                self.assertEqual(ask.call_args.args[-1],[cache/"issue.jpg"])
                self.assertEqual(clip.read_bytes(), b"original")

    def test_accepted_repair_becomes_next_reference_without_changing_voice_frames(self):
        project = brief()
        story, _ = draft(project, ["web"]*4)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        broken, fixed = folder/"first.mp4",folder/"fixed.mp4"
        fixed.with_suffix(".json").write_text(json.dumps(WEB))
        failed = dict(state="contradicted",generated_artifact=True,detail="seam",evidence_file="defect.jpg")
        with (patch.object(web_scene,"take",return_value=broken) as take,
              patch.object(web_scene,"repair_layout",return_value=fixed) as repair,
              patch.object(production.action,"inspect_action",side_effect=[failed]+[dict(state="visible")]*4) as check):
            media,_ = production.make_media(dict(id="t",kind="produce",provider="codex"),project,story,
                                            folder,folder,[],None,sources=SOURCES,notify=lambda *_:None)
        repair.assert_called_once()
        self.assertEqual(check.call_count,5)
        self.assertTrue(all(args.kwargs["check_artifacts"] for args in check.call_args_list))
        self.assertEqual(check.call_args_list[1].args[1],fixed)
        self.assertEqual(take.call_args_list[1].kwargs["previous"]["path"],fixed)
        self.assertEqual([m["motion_frames"] for m in media],project["voice_frames"])
        self.assertEqual(media[0]["program_sha256"],hashlib.sha256(fixed.with_suffix(".json").read_bytes()).hexdigest())


class CaptionStudio(unittest.TestCase):
    terms = [(0,24,"Öndeki araç"),(24,48,"işaretten geçiyor.")]
    chapter = dict(index=2, total=5, label="Takip süresi")
    subjects = dict(focus=dict(face=dict(label="none",top=0,bottom=0),
                               part=dict(label="rider",top=520,bottom=675),
                               front=dict(label="leader",top=180,bottom=245),
                               graphic=dict(label="timer",top=255,bottom=295)))

    def test_both_subjects_and_timer_remain_clear(self):
        decision, band = caption_focus.compose({},self.terms,self.subjects,self.chapter)
        self.assertIn(decision["status"], ("moved","clear"))
        if decision["status"] == "moved":
            self.assertNotEqual(decision["position"],decision["prior"])
        self.assertGreater(band["top"], 295*1.28)
        self.assertLess(band["bottom"],520*1.28)
        _, locked = caption_focus.compose({}, self.terms, self.subjects, self.chapter, locked=True)
        self.assertEqual(locked["bottom"], 820)
        _, normal = caption_focus.compose({}, self.terms, {}, None)
        self.assertIsNone(normal["chapter"])

    def test_focus_summary_keeps_the_cloud_vocabulary(self):
        for blocked, locked in (((535,710),False), ((580,635),True), ((10,990),False)):
            none = dict(label="none", top=0,bottom=0)
            rider = dict(label="rider", top=blocked[0],bottom=blocked[1])
            subjects = dict(focus=dict(face=none,graphic=none,part=none,rear=rider,front=rider))
            d, _ = caption_focus.compose({},self.terms,subjects,self.chapter,locked=locked)
            self.assertNotEqual(d.get("prior"),d["position"])
            self.assertEqual("prior" in d,d["status"]=="moved")
            self.assertEqual(d.get("subjects",[]),["part"] if d["status"] in ("review","moved") else [])
            if locked:
                self.assertEqual(d["status"],"review")

    def test_heading_is_part_of_visual_and_caption_receipts(self):
        shot = dict(narration="Öndeki araç işaretten geçiyor.")
        story = dict(title="Film",social_caption_layout=True,adaptive_captions=True)
        ids = []
        for label in ("Takip","Aralık"):
            scene = dict(start=0, picture_sha256="picture")
            current = dict(story,shots=[dict(shot)],chapters=[dict(self.chapter,label=label)])
            cut.caption_positions(current,[scene],[self.terms],"",{"1":self.subjects},False)
            self.assertEqual(scene["caption_band"]["chapter"]["label"],label)
            ids.append([scene["review_sha256"],scene["caption_sha256"]])
        self.assertTrue(all(a!=b for a,b in zip(*ids)))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg needed")
    def test_final_caption_contrast_and_srt_on_both_exports(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for profile in ("instagram","tiktok"):
                _, band = caption_focus.compose({}, self.terms, self.subjects, self.chapter)
                render.write_captions(folder,self.terms,"",(720,1280),columns=24,
                        styles=[(37,"lower")]*2, social=profile, colors=film_look.PALETTES["ocean"],
                        bands=[dict(band,start=0,end=48)])
                ass = folder/"baslik-ve-altyazi.ass"
                self.assertIn("02 / 05", ass.read_text(encoding="utf8"))
                self.assertNotIn("Takip süresi", (folder/"captions.srt").read_text(encoding="utf8"))
                self.assertNotIn("Takip süresi", captions.caption_mask(ass.read_text(encoding="utf8")))
                movie = folder/"test.mp4"
                subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=white:s=720x1280:r=24:d=2",
                                "-vf","ass="+ass.name,"-threads","2","-c:v","libx264",movie.name],
                                check=True,cwd=folder,timeout=30)
                check = captions.caption_contrast(movie,ass,self.terms,platform=profile)
                self.assertTrue(check["passed"],check)
