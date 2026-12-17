"""Compare finished speech with critical script terms. Never invoke an audio or video model."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from production_runner import portable_production_record
from cuetocut.engine import audible, transcription
from cuetocut.engine.voice import Pronunciations


class AudibleTests(unittest.TestCase):
    def setUp(self):
        self.tr = Pronunciations([dict(written="V2 S",spoken="vi iki es",language="tr")],"tr")
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.scenes = [dict(number=1,start=0,end=3,narration="2025 Ducati Multistrada V2 S."),
                       dict(number=2,start=3,end=6,narration="85 kW ve 100 Nm.")]
        self.captions = [dict(start=0,end=3,text="2025 Ducati Multistrada V2 S."),
                         dict(start=3,end=4,text="85 kW"),dict(start=4,end=6,text="ve 100 Nm.")]
        self.rules = dict(family="Multistrada",model="V2 S")

    def run_check(self,heard=None,installed=True):
        with (patch.object(audible,"read_srt",return_value=self.captions),
              patch.object(transcription,"model_installed",return_value=installed),
              patch.object(audible,"digest",return_value=transcription.MODEL_SHA),
              patch.object(transcription,"recognize",return_value=heard,side_effect=heard if isinstance(heard,Exception) else None) as model):
            result = audible.review(self.folder,self.scenes,"tr",[],self.rules,Mock())
        if result["status"] in ["compared","unavailable"]:
            self.assertEqual(model.call_args.args[0],(self.folder/"video.mp4").resolve())
            self.assertEqual(len(model.call_args.args),4)
        else:
            model.assert_not_called()
        return result

    def test_names_units_and_exact_readings(self):
        self.assertTrue(audible.matches("V2 S","yeni vi iki es geldi",self.tr))
        self.assertFalse(audible.matches("V2 S","yeni V2 geldi",self.tr))
        self.assertTrue(audible.matches("92,1 newton metre","92.1 Nm",self.tr))
        self.assertTrue(audible.matches("85 kW","seksen beş kilovat",self.tr))
        self.assertFalse(audible.matches("85 kW","85 beygir",self.tr))

    def test_cloud_voice_compares_only_the_matching_audio_interval(self):
        with (patch.object(audible,"read_srt",return_value=self.captions),
              patch.object(transcription,"model_path",side_effect=AssertionError),
              patch("cuetocut.engine.media.ff",return_value=b"audio"),
              patch("cuetocut.engine.remote.transcribe",side_effect=["100 Nm","85 kW"]) as remote):
            result = audible.review(self.folder,self.scenes[1:],"tr",[],{},Mock(),cloud_voice=True)
        self.assertEqual(remote.call_count,2)
        self.assertEqual(len(result["pending"]),2)
        self.assertFalse(audible.matches("10.750 devirde","1750 devirde",self.tr))
        self.assertFalse(audible.matches("2025","12025",self.tr))
        self.assertFalse(audible.matches("V2 S","V2 Sports",self.tr))
        self.assertTrue(audible.matches("92 Nm","92 newton meters",Pronunciations([],"en")))

    def test_split_unit_joins_at_the_caption_boundary(self):
        cues = [dict(start=0,end=3,text="2025 Ducati Multistrada V2 S."),
                dict(start=3,end=4,text="85 kilovat"),dict(start=4,end=5,text="ve 100 Newton"),
                dict(start=5,end=6,text="metre")]
        result = self.run_check(cues)
        self.assertEqual(result,dict(status="compared",count=6,pending=[]))

    def test_matching_number_in_adjacent_scene_cannot_clear_review(self):
        result = self.run_check([dict(start=0,end=3,text="2025 Ducati Multistrada V2 S. 85 kW."),
                                 dict(start=3,end=4,text="95 kW"),dict(start=4,end=6,text="100 Nm")])
        self.assertEqual(result["pending"],[dict(scene=2,term="85 kW",at_ms=3000)])
        manifest = dict(story=dict(shots=[{},{}]),credits=[],scenes=self.scenes,speech_check=result)
        self.assertEqual(portable_production_record({},manifest)["speech_check"],result)

    def test_missing_or_failed_recognition_never_passes_or_installs(self):
        with patch.object(transcription,"install_model",side_effect=AssertionError("download")):
            self.assertEqual(len(self.run_check(installed=False)["pending"]),6)
            self.assertEqual(self.run_check(installed=False)["status"],"model_missing")
            result = self.run_check(RuntimeError("decoder"))
            self.assertEqual((result["status"],len(result["pending"])),("unavailable",6))

    def test_no_sensitive_terms_skips_the_model(self):
        self.scenes = [dict(number=1,start=0,end=2,narration="Tekerlek düşerken yakaladı.")]
        self.assertEqual(self.run_check(),dict(status="no_terms",count=0,pending=[]))
