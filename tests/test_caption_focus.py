"""Geometry checks only. Do not start a renderer or a visual model."""
import unittest
from pathlib import Path
from unittest.mock import patch

from production_runner import portable_production_record
from cuetocut.engine import caption_focus, cut, editorial, preservation


class CaptionRevisionTests(unittest.TestCase):
    def test_verify_the_entire_cut_before_scoping_a_revision(self):
        old = dict(picture_sha256="picture", audio_sha256="audio", start=0, end=2, narration="hello",
                   caption_sha256="a", review_sha256="b")
        new = dict(old, caption_sha256="c", review_sha256="d")
        previous = dict(scenes=[old,old])
        notes = [dict(channel="captions", scenes=[1], text="Altyazıyı üste taşı.")]
        self.assertTrue(preservation.caption_revision(previous, [new,old], notes))
        for key in ("picture_sha256","audio_sha256","start","end","narration","caption_sha256","review_sha256"):
            self.assertFalse(preservation.caption_revision(previous, [dict(new, **{key:None}),old], notes))
        for rows in ([new], [new,new], [old,old]):
            self.assertFalse(preservation.caption_revision(previous, rows, notes))
        self.assertFalse(preservation.caption_revision(previous, [new,old], notes+[dict(channel="visual")]))

    def test_caption_revision_still_checks_readability_in_the_target_scene(self):
        story = dict(title="Title", shots=[dict(narration="Hello",caption_position="upper")])
        notes = [dict(channel="captions",scenes=[1],text="Move to the top")]
        result = {"1":dict(evidence="Altyazı başlığı kapatıyor.",subtitle_band="upper",request_met=True,readable=True,
                           clear_of_subject=True,clear_of_title=False)}
        with patch.object(editorial, "generate", return_value=result) as call:
            review = editorial.critique("ollama", story, [], [], ["after","before"], "Film", notes, story,
                                        captions_only=True)
        self.assertFalse(review["passed"])
        self.assertEqual(call.call_args.args[3], [Path(f"check-{i}.jpg") for i in (1,2,3)])
        self.assertEqual(list(call.call_args.args[2]["properties"]),["1"])
        self.assertEqual(review["issues"][0]["category"],"captions")
        self.assertIn("Move to the top", call.call_args.args[1])

    def test_new_caption_checks_all_require_observations_and_boolean_decisions(self):
        row = dict(evidence="Yazı üstte ve okunaklı.",subtitle_band="upper",request_met=True,readable=True,
                   clear_of_title=True, clear_of_subject=True)
        positions = {2:dict(caption_position="upper")}
        with patch.object(editorial,"generate",return_value={"2":row}):
            self.assertTrue(editorial.review_caption_changes("ollama","",[],positions)["passed"])
        for band in ("lower","unclear",None):
            with patch.object(editorial,"generate",return_value={"2":dict(row,subtitle_band=band)}):
                self.assertFalse(editorial.review_caption_changes("ollama","",[],positions)["passed"])
        for bad in ({}, {"1":row},{"2":dict(row,readable=1)},{"2":dict(row,evidence="")}):
            with patch.object(editorial,"generate",return_value=bad), self.assertRaises(editorial.ProviderUnavailable):
                editorial.review_caption_changes("ollama","",[],positions)


def observed(**bounds):
    focus = {kind:dict(label="none",top=0,bottom=0) for kind in ["face","part","graphic"]}
    for name,(top,bottom) in bounds.items():
        focus[name] = dict(label=name,top=top,bottom=bottom)
    return dict(focus=focus)


class CaptionFocusTests(unittest.TestCase):
    def setUp(self):
        self.shot = dict(kind="illustration",caption_size=37,narration="Kolu yavaşça çek.")
        self.cues = [(0,24,self.shot["narration"])]

    def test_tiktok_only_overlap_moves_once_for_both_exports(self):
        for kind in ("face","part","graphic"):
            row = observed(**{kind:(660,695)})
            result = caption_focus.layout(self.shot,self.cues,row)
            self.assertEqual(result,dict(status="moved",prior="lower",position="upper",subjects=[kind]))
            self.assertEqual(caption_focus.layout(dict(self.shot,caption_position="upper"),self.cues,row)["status"],"clear")

    def test_protects_title_requested_positions_artwork_and_both_sides(self):
        for shot,options in [(self.shot,{"locked":True}),(self.shot,{"title":True}),
                             (dict(self.shot,kind="documentary"),{})]:
            result = caption_focus.layout(shot,self.cues,observed(part=(520,800)),**options)
            self.assertEqual((result["status"],result["position"]),("review","lower"))
        for face in [(180,300),(261,290)]:
            result = caption_focus.layout(self.shot,self.cues,observed(face=face,part=(520,720)))
            self.assertEqual(result["status"],"review")
        above = dict(self.shot,caption_position="above_artwork")
        self.assertEqual(caption_focus.layout(above,self.cues,observed(graphic=(90,280)))["status"],"review")

    def test_unknown_or_unlocated_face_cannot_authorize_a_move(self):
        row = observed(part=(520,800))
        for label in ("unknown","belirsiz",""):
            row["focus"]["face"]["label"] = label
            self.assertEqual(caption_focus.layout(self.shot,self.cues,row)["status"],"unknown")
        row["focus"]["face"]["label"] = "none"
        row["endpoints"] = {"first":{"face":"absent"},"last":{"face":"small"}}
        self.assertEqual(caption_focus.layout(self.shot,self.cues,row),{"status":"unknown","position":"lower"})
        row["endpoints"]["last"]["face"] = "absent"
        self.assertEqual(caption_focus.layout(self.shot,self.cues,row)["status"],"moved")

    def test_never_shifts_on_invalid_or_empty_observations(self):
        for data in ({},observed(part=(800,400)),observed(part=(.2,.7)),observed(face=(0,1001))):
            self.assertEqual(caption_focus.layout(self.shot,self.cues,data)["status"],"unknown")
        self.assertEqual(caption_focus.layout(self.shot,self.cues,observed())["status"],"none_detected")
        self.assertTrue(caption_focus.requested_position("Altyazıyı üste al"))
        self.assertTrue(caption_focus.requested_position("Keep captions at the bottom."))
        self.assertFalse(caption_focus.requested_position("Üst katı göster."))

    def test_all_cues_and_the_review_hash_change_but_the_picture_does_not(self):
        story = dict(title="Başlık",shots=[self.shot],social_caption_layout=True)
        scene = dict(number=1,start=5,picture_sha256="same")
        cues = [self.cues + [(25,48,"Dur.")]]
        self.assertEqual(cut.caption_positions(story,[scene],cues,"Başlık",{},False),[(37,"lower")]*2)
        old = dict(scene)
        rows = {"1":observed(part=(500,790))}
        self.assertEqual(cut.caption_positions(story,[scene],cues,"Başlık",rows,False),[(37,"upper")]*2)
        self.assertEqual(self.shot["caption_position"],"upper")
        self.assertEqual(scene["picture_sha256"],old["picture_sha256"])
        for key in ("review_sha256","caption_sha256"):
            self.assertNotEqual(scene[key],old[key])
        record = portable_production_record({},dict(story=story,scenes=[scene],credits=[]))
        self.assertEqual(record["scenes"][0]["caption_focus"],caption_focus.report([scene])["1"])

    def test_prompt_stays_blind_and_does_not_make_a_second_model_call(self):
        response = dict(subject="Masa",actor_scale="other",distance="detail",before="Masa",after="Masa",
                        risk="none",missing_sample=0,**observed(graphic=(450,800)))
        with patch.object(editorial,"generate",return_value=response) as model:
            rows = editorial.observe_cut("ollama",Path("clean"),1,protect_text=True)
        model.assert_called_once()
        self.assertEqual(rows["1"]["focus"],response["focus"])
        self.assertIn("focus",model.call_args.args[2]["required"])
        self.assertNotIn(self.shot["narration"],model.call_args.args[1])
