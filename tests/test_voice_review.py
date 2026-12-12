"""Spoken language QA without starting speech or video generation."""
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from production_runner import portable_production_record
from cuetocut.engine import cut, editorial, voice_review
from cuetocut.engine.quality import QualityFailure
from cuetocut.engine.voice import Pronunciations


class VoiceReviewTests(unittest.TestCase):
    def setUp(self):
        self.tr = Pronunciations([dict(written="V2 S", spoken="vi iki es", language="tr")],"tr")
        self.line = "V2 S için 85 kW, 100 Nm ve 210 kg açıklandı."

    def test_silent_effect_is_not_a_dialogue_defect_or_a_reason_to_skip_explicit_briefs(self):
        story = {"title":"Usta","shots":[dict(narration="Usta kapıyı kapattı.",sound="none",music="none")]}
        result = {"passed":True,"issues":[],"summary":"Uygun."}
        for brief, sound in [("Usta kapıyı kapatır.",False),("Kapı sesi duyulsun.",True),
                             ("Kapı için efekt kullan.",True)]:
            with patch.object(editorial,"generate",return_value=result) as model:
                editorial.critique("ollama",story,[],[],brief=brief,synthesized_audio=True,editable_narration=True)
            prompt = model.call_args.args[1]
            self.assertEqual('"sound": "none"' in prompt,sound)
            self.assertIn("Would a person say this aloud",prompt)
            self.assertEqual(story["shots"][0]["sound"],"none")

    def test_sentences_split_load_without_penalizing_comparisons(self):
        with self.assertRaises(QualityFailure) as error:
            voice_review.check_load([dict(narration="Bir bak."),dict(narration=self.line)],"tr")
        issue, = json.loads(str(error.exception))
        self.assertEqual((issue["scene"],issue["category"]),(2,"spoken_load"))
        voice_review.check_load([dict(narration="Gücü 85 kW. Tork 100 Nm. Ağırlığı 210 kg.")],"tr")
        voice_review.check_load([dict(narration="It went from 1.6 kg to 2 kg and then 3 kg.")],"en")
        with self.assertRaisesRegex(QualityFailure,"Durak"):
            voice_review.check_load([dict(narration="word "*27)],"en")

    def test_prose_retry_keeps_footage_and_rejects_altered_measurements(self):
        project = dict(brief="Ölçüler",language="tr",genre="fiction",target_seconds=15,style="clay",device_draft=True,motion=8)
        shots = [dict(narration="Olanlar",visual="A wheel rolls",motion_value=2,kind="illustration") for _ in range(4)]
        story = dict(title="Ölçüler",subject="A technician",style="clay",shots=shots)
        shots[1]["narration"] = self.line
        with self.assertRaises(QualityFailure) as issue:
            voice_review.check_load(shots,"tr")
        fixed = "Gücü 85 kW. Tork 100 Nm. Ağırlığı 210 kg."
        for line,expected in [(fixed,fixed),(fixed.replace("85","80"),self.line)]:
            changes = [dict(s,narration=line,visual="A different wheel") for s in shots]
            with patch.object(editorial,"generate",return_value=dict(story,shots=changes)):
                plan = editorial.plan("ollama",project,{},[],[],candidate=story,failures=[str(issue.exception)])
            self.assertEqual([s["narration"] for s in plan["shots"]],["Olanlar",expected,"Olanlar","Olanlar"])
            self.assertEqual({s["visual"] for s in plan["shots"]},{"A wheel rolls"})

    def test_measured_pause_cue_level_and_dictionary_count_are_exported(self):
        levels = [0]*3 + [100000]*25 + [0]*11 + [200000]*25 + [0]*6
        marks = [["vi",0.1],["iki",0.25],["es",0.4],["geldi",0.9]]
        with patch.object(voice_review,"energy",return_value=levels),patch.object(Path,"read_text",return_value=json.dumps(marks)):
            report = voice_review.scene([(24,58,"V2 S geldi")],{24:Path("old.wav")},self.tr,24,24,0.9)
        row, = report
        self.assertEqual(row["start_ms"],1000)
        self.assertEqual((row["voice_start_ms"],row["voice_end_ms"],row["longest_run_ms"]),(60,1280,500))
        self.assertEqual((row["pauses_ms"],row["dictionary_hits"],row["word_source"]),([220],1,"ema"))
        self.assertGreater(row["cue_relative_db"],0)
        self.assertEqual(row["cue_ms"],900)
        manifest = dict(story=dict(shots=[{}]),credits=[],scenes=[dict(number=1,speech_review=report)])
        self.assertEqual(portable_production_record({},manifest)["scenes"][0]["speech_review"],report)

    def test_missing_or_invalid_data_never_confirms_a_pronunciation(self):
        with patch.object(voice_review,"energy",return_value=[0]*75):
            self.assertEqual(voice_review.measure(Path("x.wav"),"V2 S",self.tr),{"status":"quiet"})
        with patch.object(voice_review,"energy",return_value=[90000]*50),patch.object(Path,"read_text",return_value="bad"):
            row = voice_review.measure(Path("x.wav"),"V2 S",self.tr)
        self.assertEqual((row["word_source"],row["words"]),("script",3))
        self.assertNotIn("cue_relative_db",row)

    def test_only_editable_preflight_slows_down_a_measured_rushed_line(self):
        audio = Mock(narrator="ema",pronunciations=self.tr)
        row = dict(words=9,word_source="ema",words_per_second=4.5)
        for editable,expected in [(True,0.8),(False,1)]:
            shot = dict(pace=1,narration="Başla.")
            with (patch.object(cut,"spoken_audio",return_value=[]),
                  patch.object(cut,"speech_timeline",return_value=([(0,48,"Başla.")],{},2)),
                  patch.object(voice_review,"scene",return_value=[row])):
                cut.captioned_narration(audio,shot,0,0,1,True,Mock(),check_delivery=editable)
            self.assertEqual(shot["pace"],expected)
