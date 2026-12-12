"""Opening QA on timeline coordinates and archived descriptions. No media production."""
import unittest
from pathlib import Path
from unittest.mock import patch

from production_runner import portable_production_record
from cuetocut.engine import opening, quality
from cuetocut.engine.providers import ProviderUnavailable


class OpeningTests(unittest.TestCase):
    def setUp(self):
        self.shots = [dict(narration="Masanın kenarında küçük bir tekerlek."),dict(narration="Sonra gizli söz.")]
        self.scenes = [dict(number=1, start=0, end=3),dict(number=2, start=3, end=6)]
        self.row = dict(subject="Küçük bir figür", setting="Tezgâh", objects="Kutular", start="Masada duruyor.",
                        end="Aynı yerde.", event="belirsiz", change="still", sample=1)

    def assess(self, row, genre="fiction", rules=None, credits=()):
        return opening.assess("ollama",row,"Alba X2 özellikleri",genre,self.shots,self.scenes,rules or {},credits)

    def test_first_two_seconds_span_multiple_shots_and_never_sample_the_third_second(self):
        scenes = [dict(start=0,end=.5),dict(start=.5,end=1.5),dict(start=1.5,end=2),dict(start=2,end=4)]
        self.assertEqual(quality.opening_samples(scenes), [(1,0),(2,0),(2,12),(3,0),(3,11)])
        with patch.object(quality,"ff") as command:
            quality.opening_strip(["a","b","c","later"],scenes,Path("."))
        self.assertNotIn("later",command.call_args.args)
        with self.assertRaises(quality.QualityFailure):
            quality.opening_samples(scenes[:2])

    def test_blind_observer_has_no_access_to_brief_or_later_lines(self):
        with patch.object(opening,"generate",return_value=self.row) as model:
            sheet = Path("opening.jpg")
            observation = opening.observe("ollama",sheet)
            self.assertEqual(model.call_args.args[3],[sheet])
            self.assertNotIn("Alba",model.call_args.args[1])
            model.return_value = dict(choice=2)
            result = self.assess(observation,"factual")
            self.assertNotIn("gizli söz",model.call_args.args[1])
            self.assertTrue(result["passed"])
            self.assertEqual(result["detail"], "Tezgâh")
            manifest = dict(story=dict(shots=self.shots), scenes=self.scenes, credits=[], opening_check=result)
            self.assertEqual(portable_production_record({},manifest)["opening_check"],result)

    def test_the_workshop_portrait_does_not_prove_a_rolling_wheel(self):
        for row in (self.row,dict(self.row,sample=0),dict(self.row,change="camera_only"),dict(self.row,change="unclear")):
            with patch.object(opening,"generate") as model:
                result = self.assess(row)
                model.assert_not_called()
            review = dict(passed=True,issues=[])
            opening.apply(review,result)
            self.assertFalse(review["passed"])
            self.assertTrue(review["issues"][0]["opening_check"])

    def test_first_visible_product_must_have_matching_year_and_model(self):
        rules = dict(model="X2",year="2025")
        self.scenes[0].update(source_method="catalog",end=.5)
        self.scenes[1].update(source_method="catalog",start=.5)
        first = dict(self.row, sample=2)
        with patch.object(opening,"generate",return_value=dict(choice=1)) as model:
            for credit in (dict(scene=1,title="Alba X2 2025"),dict(scene=2,title="Alba X2 2024"),
                           dict(scene=2,title="Alba X3 2025"),dict(scene=2,title="Alba X2 2025",role="sound")):
                result = self.assess(first,"factual",rules,[credit])
                self.assertFalse(result["passed"])
                self.assertEqual(result["scene"],2)
            model.assert_not_called()
            self.assertTrue(self.assess(first,"factual",rules,[dict(scene=2,title="Alba X2 2025")])["passed"])

    def test_incomplete_response_or_late_reveal_cannot_pass(self):
        with patch.object(opening,"generate") as model:
            for item in (dict(self.row,sample=True),dict(self.row,sample=6),dict(self.row,objects="")):
                model.return_value = item
                with self.assertRaises(ProviderUnavailable):
                    opening.observe("ollama",Path("."))
            row = dict(self.row,change="action",event="Tekerlek hareket ediyor")
            model.return_value = dict(choice=0)
            self.assertFalse(self.assess(row)["passed"])
            model.return_value = dict(choice=3)
            self.assertEqual(self.assess(row)["detail"],row["event"])
            for choice in (True, 7, -1, "2"):
                model.return_value = dict(choice=choice)
                with self.assertRaises(ProviderUnavailable):
                    self.assess(row)
