"""Verify numerical layouts and limits without executing a renderer."""
import unittest
from unittest.mock import patch

from cuetocut.engine import claims, measured_diagram, schematic
from cuetocut.engine.quality import QualityFailure


class DiagramTests(unittest.TestCase):
    def plan(self, visual, *lines, language="tr", moving=True, alter=None):
        shot = dict(visual=visual, narration=" ".join(lines), references=["S1","S2"])
        evidence = [dict(statement=line, quote=line, source="S1", scene=1,
                         values=list(claims.values(line, language).values())) for line in lines]
        if alter:
            alter(evidence)
        with patch.object(schematic,"render",side_effect=AssertionError("No rendering in this test")):
            return measured_diagram.plan(shot,evidence,language,1,moving)

    def test_common_baseline_and_proportional_bars_with_local_decimal_labels(self):
        kind, design = self.plan("bar chart","Önce 12,5 kg.","Sonra 25 kg.")
        self.assertEqual(kind,"comparison")
        bars = [row for row in design["layers"] if row["shape"]=="rectangle" and row["color"]!="pale"]
        a,b = [layer["points"] for layer in bars]
        self.assertEqual(a[0]["x"], b[0]["x"])
        self.assertEqual((a[1]["x"]-a[0]["x"])*2,b[1]["x"]-b[0]["x"])
        self.assertEqual(design["layers"][0]["text"],"12,5 kg")
        self.assertTrue(all(not bar["end_points"] for bar in bars))

    def test_true_length_scale_and_static_case(self):
        kind, design = self.plan("length comparison","One is 12 cm.","The other is 36 cm.",language="en",moving=False)
        self.assertEqual(kind,"scale")
        self.assertFalse(any(layer["end_points"] for layer in design["layers"]))
        ends = [layer["points"] for layer in design["layers"] if layer["shape"]=="dimension"]
        self.assertAlmostEqual(3*(ends[0][1]["x"]-ends[0][0]["x"]),ends[1][1]["x"]-ends[1][0]["x"])

    def test_timeline_keeps_exact_year_value_pairs_and_never_invents_missing_data(self):
        kind, design = self.plan("timeline chart","2021 yılında 12 kg.","2025 yılında 20 kg.")
        self.assertEqual(kind,"timeline")
        self.assertEqual([layer["text"] for layer in design["layers"] if layer["text"]],
                         ["2021   ·   12 kg","2025   ·   20 kg"])
        for override in [dict(quote="2022 yılında 12 kg."),dict(values=["12 kg"]),dict(scene=2),dict(source="S3")]:
            with self.assertRaises(QualityFailure):
                self.plan("timeline chart","2021 yılında 12 kg.","2025 yılında 20 kg.",alter=lambda r:r[0].update(override))

    def test_circular_section_requires_both_diameters_and_a_shared_source(self):
        kind, design = self.plan("pipe cross-section","Dış çap 40 mm.","İç çap 30 mm.")
        self.assertEqual(kind,"section")
        circles = [layer["points"] for layer in design["layers"] if layer["shape"]=="ellipse"]
        outer,inner = [points[1]["x"]-points[0]["x"] for points in circles]
        self.assertAlmostEqual(inner/outer,.75)
        for override in [dict(quote="Dış çap 30 mm."),dict(source="S2"),dict(quote="İç çap 20 mm.")]:
            with self.assertRaises(QualityFailure):
                self.plan("pipe cross-section","Dış çap 40 mm.","İç çap 30 mm.",alter=lambda r:r[1].update(override))

    def test_mixed_units_incompatible_properties_and_distorted_scales_stop(self):
        for case in [("bar chart","Motor 80 kW.","Şarj 40 kW."),("bar chart","En fazla 25 kg.","Ortalama 20 kg."),
                     ("bar chart","Model 25 kg.","Diğeri 90 kW."),("bar chart","İlk 20 kg.","İkinci -10 kg."),
                     ("bar chart","İlk 1 kg.","İkinci 200 kg."),("bar chart","Hiç veri yok."),
                     ("length comparison","First 10 kg.","Second 20 kg."),
                     ("timeline chart","2023 yılında 12 kg.","2021 yılında 20 kg."),
                     ("timeline chart","2023 yılında 12 kg.","2023 yılında 20 kg."),
                     ("pipe cross-section","İç çap 40 mm.","Dış çap 30 mm.")]:
            with self.subTest(case=case), self.assertRaises(QualityFailure):
                self.plan(*case)

    def test_generic_sketch_is_not_silently_promoted_to_a_measured_section(self):
        self.assertIsNone(self.plan("Cross section of an engine","İç çap 12 mm.","Dış çap 18 mm."))
        with self.assertRaises(QualityFailure):
            self.plan("bar chart","İlk 45 kg.","Diğeri 12 kg.",alter=lambda r:r.clear())
