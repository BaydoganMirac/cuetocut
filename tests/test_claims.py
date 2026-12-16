"""Test the factual review and source payload without producing media."""
import unittest
from unittest.mock import patch

from production_runner import claim_evidence, portable_production_record, review_sources
from cuetocut.engine import claims
from cuetocut.engine.quality import QualityFailure


class ClaimTests(unittest.TestCase):
    def test_ignition_requires_distinct_parts_and_a_cited_source(self):
        shot = dict(kind="diagram", piston_view="power", references=["S1"])
        sources = [dict(id="S1", url="https://example.org/engine", excerpt="The spark plug fires.")]
        for line in ("Yanma supabından çıkan kıvılcım karışımı ateşler.", "The valve ignites the fuel."):
            with self.assertRaises(QualityFailure) as failure:
                claims.inspect("ollama", {"shots":[dict(shot, narration=line)]}, sources, "tr")
            self.assertEqual(failure.exception.category, "narration")
        shot["narration"] = "Supaplar kapalıyken buji karışımı ateşler."
        self.assertEqual(claims.inspect("ollama", {"shots":[shot]}, sources, "tr"), [])
        shot["references"] = ["S2"]
        with self.assertRaises(QualityFailure):
            claims.inspect("ollama", {"shots":[shot]}, sources, "tr")

    def setUp(self):
        self.text = "2025 model Alba X2, 85 kW güç üretiyor."
        self.shot = dict(narration=self.text, references=["S1"])
        self.story = dict(title="Alba X2", shots=[self.shot])
        self.source = dict(id="S1", title="Alba X2", url="https://example.org/x2", language="en",
                           excerpt="The 2025 Alba X2 motor delivers 85 kW of power. Battery charging is limited to 40 kW.")
        self.sources = [self.source]
        self.scene = dict(number=1, narration=self.text)

    def review(self):
        return claims.inspect("ollama", self.story, self.sources, "tr")

    def test_quantities_are_not_substrings_and_translation_preserves_dimensions(self):
        self.assertEqual(claims.values("V2 S 90,5 kW, 8.000 rpm, 56 N·m", "tr"),
                         claims.values("90.5 kilowatts at 8,000 rpm and 56 Nm", "en"))
        self.assertEqual(claims.values("yüzde 15, 890 santimetreküp, iki bin yirmi beş", "tr"),
                         claims.values("15%, 890 cm³, 2025", "en"))
        self.assertEqual(claims.values("Sıcaklık −12 °C", "tr"), {("-12","°C"):"-12 °C"})
        self.assertNotEqual(claims.values("9000 rpm","en"), claims.values("9 rpm","en"))
        self.assertNotEqual(claims.values("9,000 rpm"), claims.values("9 rpm"))
        self.assertFalse(claims.values("V2 S ve bir atölye", "tr"))
        self.assertNotEqual(claims.values("30 nm"), claims.values("30 Nm"))

    def test_wrong_number_year_unit_property_and_bound_fail_before_model_selection(self):
        for line in ("9 kW.", "185 kW.", "2024 model Alba.", "85 kWh.", "85 beygir gücü.",
                     "Alba 85 kW hızla şarj oluyor.", "Ortalama şarj hızı 40 kW."):
            with self.subTest(line=line), patch.object(claims,"generate",side_effect=AssertionError()):
                self.shot["narration"] = line
                with self.assertRaises(QualityFailure) as error:
                    self.review()
                self.assertEqual(error.exception.category,"accuracy")

    def test_a_source_not_cited_by_the_scene_cannot_supply_another_scenes_value(self):
        self.shot["references"] = ["S2"]
        self.sources.append(dict(self.source, id="S2", excerpt="This motor delivers 185 kW."))
        with patch.object(claims,"generate",side_effect=AssertionError()), self.assertRaises(QualityFailure):
            self.review()

    def test_model_cannot_add_a_quote_or_skip_a_decision(self):
        for choices in ([], [2], [True], [0], ["1"], [99], None):
            with patch.object(claims, "generate", return_value={"rows":[{"id":1, "choices":choices}]}):
                with self.assertRaises(QualityFailure):
                    self.review()
        with patch.object(claims, "generate", return_value={"rows":[]}):
            with self.assertRaises(QualityFailure):
                self.review()

    def test_the_final_cut_and_export_need_the_original_supported_line(self):
        with patch.object(claims, "generate", return_value={"rows":[{"id":1, "choices":[1], "quote":"invented"}]}):
            rows = self.review()
        self.assertEqual(rows[0]["quote"], "The 2025 Alba X2 motor delivers 85 kW of power.")
        self.assertEqual(rows[0]["values"], ["2025","85 kW"])
        def verify():
            claims.check_cut(self.story, [self.scene], self.sources, rows, "tr")
        verify()
        manifest = dict(story=self.story, scenes=[self.scene], claim_evidence=rows, credits=[self.source])
        sources = review_sources(manifest)
        self.assertEqual(claim_evidence(manifest,sources)[0]["source"], 1)
        self.assertEqual(portable_production_record({}, manifest)["claim_evidence"], rows)
        with self.assertRaises(ValueError):
            claim_evidence(manifest, [])
        for record, data in ((self.scene, {"narration":"Farklı."}), (self.shot, {"references":["S2"]}),
                             (self.source, {"excerpt":"Yeni kaynak metni."})):
            with patch.dict(record, data), self.assertRaises(QualityFailure):
                verify()
        self.scene["narration"] = self.shot["narration"] = self.text + " 80 kg."
        with self.assertRaises(QualityFailure):
            verify()

    def test_every_quantity_needs_an_excerpt_even_across_multiple_references(self):
        self.source["excerpt"] = "Alba X2 was introduced in 2025."
        self.sources.append(dict(self.source, id="S2", url="https://example.org/spec", excerpt="Engine output is 85 kW."))
        self.shot["references"].append("S2")
        with patch.object(claims, "generate", return_value={"rows":[dict(id=1, choices=[1])]}) as judge:
            with self.assertRaises(QualityFailure):
                self.review()
            judge.return_value["rows"][0]["choices"] = [1,2]
            self.assertEqual({row["source"] for row in self.review()}, {"S1","S2"})

    def test_unquantified_text_needs_no_extra_model_call(self):
        self.shot["narration"] = "Motor soğukken ne olur?"
        with patch.object(claims, "generate", side_effect=AssertionError()):
            self.assertEqual(self.review(), [])
