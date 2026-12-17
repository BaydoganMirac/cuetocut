import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuetocut.engine import action, editorial, quality, spatial
from cuetocut.engine.providers import ProviderUnavailable


class CutReviewTests(unittest.TestCase):
    def test_single_render_fault_can_change_camera_but_not_replace_an_original(self):
        issue = dict(scene=1, category="visual", detail="Crop")
        for method,allowed in (("blender",True), ("catalog",False), ("upload",False)):
            media = [dict(source_method=method)]
            self.assertEqual(bool(quality.isolated_motion_retake([issue],media)),allowed)
            self.assertFalse(quality.isolated_motion_retake([{**issue,"category":"accuracy"}],media))
            self.assertFalse(quality.isolated_motion_retake([issue,issue],media))

    def test_large_transition_requires_distinct_views_and_positive_facts(self):
        old = dict(state="contradicted",detail="Sabit kalıyor.")
        verified = dict(state="visible",early="Kol altta",middle="Ortada",late="Yukarıda",
                        comparison="Kol sabit gövdeye göre yükseliyor.")
        with patch.object(action, "extract_frames"), patch.object(action,"ff"), patch.object(
                action, "generate") as model, patch.object(action, "digest") as digest:
            def inspect(**change):
                model.return_value = {**verified,**change}
                digest.side_effect = ["1","2","3"]
                return action.inspect_transition("ollama","clip",list(range(9)),Path("."),"Yükselir.","Rises",old,1)
            self.assertEqual(inspect()["first_read"],old["detail"])
            self.assertIs(inspect(state="uncertain"),old)
            self.assertIs(inspect(early="Ortada"),old)
            self.assertIs(inspect(late=""),old)
            self.assertIs(inspect(comparison=None),old)
            digest.side_effect = ["1","1","1"]
            self.assertIs(action.inspect_transition("ollama","clip",list(range(9)),Path("."),"","Rises",old,1),old)
            self.assertEqual(model.call_count,5)

    def test_visual_retake_cannot_rewrite_the_voiceover(self):
        for category, expected in (("visual","Kapı açılır."), ("accuracy","Başka söz.")):
            revised = dict(shots=[dict(narration="Başka söz.",motion="new angle"),{}])
            editorial.preserve_visual_retry(self.story,revised,json.dumps([dict(scene=1,category=category)]))
            self.assertEqual(revised["shots"][0]["narration"],expected)
            self.assertEqual(revised["shots"][0]["motion"],"new angle")

    def setUp(self):
        self.shots = [dict(narration=n, motion=m, references=["S1"]) for n,m in
                      [("Kapı açılır.", "Opens"), ("Kapı kapanır.", "Closes")]]
        self.story = dict(shots=self.shots, title="Kapı")
        self.sources = [{"id":"S1", "text":"Hareket"}]
        self.stamp = editorial.plan_stamp(self.story, self.sources, "Konu")
        self.order = {i:dict(matched_percent=[[j,j] for j in range(10,100,10)],
                             observed_on_source=shot["motion"]) for i,shot in enumerate(self.shots,1)}

    def review(self, **kwargs):
        return editorial.critique("ollama",self.story,self.sources,[],[Path("contact.jpg")],"Konu",
                                  verified_order=self.order, approved_plan=self.stamp, **kwargs)

    def test_layout_does_not_reassess_motion_from_partial_lines(self):
        with (patch("cuetocut.engine.media.ff") as crop,
              patch.object(editorial, "generate", side_effect=[
                  dict(readable_text=True,subject_visible=True,intact_picture=True,detail="Net."),
                  dict(readable_text=False,subject_visible=True,intact_picture=True,detail="Kesik.")]) as model):
            result = self.review()
        self.assertFalse(result["passed"])
        self.assertEqual([i["scene"] for i in result["issues"]],[2])
        self.assertEqual(result["issues"][0]["category"], "captions")
        self.assertEqual(crop.call_count,2)
        for i,call in enumerate(model.call_args_list):
            self.assertNotIn(self.shots[i]["narration"],call.args[1])
            self.assertNotIn(self.shots[1-i]["narration"],call.args[1])
            self.assertEqual(call.args[3],[Path(f"edited-{i+1}.jpg")])

    def test_incomplete_review_never_passes(self):
        with patch("cuetocut.engine.media.ff"), patch.object(editorial, "generate", return_value={}):
            with self.assertRaises(ProviderUnavailable):
                self.review()
        with (patch("cuetocut.engine.media.ff"), patch.object(editorial, "generate",
                return_value=dict(readable_text=True,subject_visible=False,intact_picture=True,detail="Kenar görünmüyor."))):
            self.assertFalse(self.review()["passed"])

    def test_approval_does_not_cover_changed_claims_or_unmatched_motion(self):
        self.assertTrue(editorial.complete_motion(self.order,2))
        self.assertFalse(editorial.complete_motion(self.order,3))
        for pairs in ([[10,10],[20,20]], [[j,100-j] for j in range(10,100,10)],
                      [[j,j] for j in range(10,90,10)], [[j,50] for j in range(10,100,10)]):
            self.order[2]["matched_percent"] = pairs
            self.assertFalse(editorial.complete_motion(self.order,2))
        self.assertNotEqual(self.stamp, editorial.plan_stamp(self.story, [], "Konu"))
        self.shots[0]["motion_take"] = 2
        self.assertEqual(self.stamp, editorial.plan_stamp(self.story,self.sources,"Konu"))
        self.shots[0]["narration"] = "Kapı kapanır."
        self.assertNotEqual(self.stamp, editorial.plan_stamp(self.story,self.sources,"Konu"))

    def test_source_binding_and_direction(self):
        frames = [bytes([i*20])*576 for i in range(11)]
        shot = self.shots[0]
        scene = dict(number=1, animated=True, start=0,end=3,narration=shot["narration"])
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/"door.mp4"
            source.write_bytes(b"original")
            stamp = action.inspected_take(spatial.digest(source),"",shot["narration"],shot["motion"])
            media = [dict(source_method="schematic", path=source, action=dict(
                state="visible", detail="Açılıyor", inspected_take=stamp))]
            def check(cut):
                with patch.object(spatial,"ff",side_effect=[b"".join(cut),b"".join(frames)]):
                    return spatial.cut_evidence("cut.mp4",[scene],media,[shot])
            self.assertTrue(check(frames))
            self.assertFalse(check(frames[::-1]))
            self.assertFalse(check([frames[4]]*11))
            scene["narration"] = "Başka metin."
            self.assertFalse(check(frames))
            scene["narration"] = shot["narration"]
            source.write_bytes(b"replacement")
            self.assertFalse(check(frames))

    def test_narration_with_a_picture_claim_is_verified_on_its_own_grid(self):
        issue = dict(category="narration", detail="The visual depicts a closed door.")
        editorial.route_frame_disputes(dict(issues=[issue]))
        self.assertEqual(issue["category"],"visual")
        self.assertTrue(issue["narration_comparison"])

    def test_fallback_needs_evidence_for_every_spoken_line(self):
        quote = "A door opens and then closes once."
        source = [dict(id="S1",excerpt=quote)]
        check = dict(source="S1",quote=quote,reason="Açılıp kapanıyor.",verdict="supported")
        for change, passed in (({},True), (dict(source="S2"),False), (dict(quote="invented"),False),
                               (dict(verdict="uncertain"),False)):
            with patch.object(editorial, "generate", side_effect=[{}, {}, {"1":check,"2":{**check, **change}}]):
                review = editorial.critique("ollama",self.story,source,[],editable_narration=True)
            self.assertEqual(review["passed"],passed)
        with patch.object(editorial, "generate", return_value={"1":check}), self.assertRaises(ProviderUnavailable):
            editorial.review_cited_script("ollama",self.story,source,"Konu")

    def test_dispute_need_not_name_the_source_but_still_needs_proof(self):
        issue = dict(scene=1, category="narration", detail="The direction is wrong.")
        quote = "A door opens and then closes once."
        check = dict(source="S1",quote=quote,reason="Hareket doğrulandı.",verdict="supported")
        with patch.object(editorial,"generate",side_effect=[None,check]):
            for expected in (False,True):
                result = editorial.verify_reference_disputes(
                    "ollama",dict(issues=[issue]),self.story,[dict(id="S1",excerpt=quote)])
                self.assertEqual(result["passed"],expected)
