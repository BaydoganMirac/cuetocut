"""No rendering or model calls. Exercise the actual worker with fingerprints and local sources."""

import hashlib
import json
import tempfile
import unittest
import wave
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import production_runner
from cuetocut.engine import preservation, production
from cuetocut.engine.voice import Voice


class RevisionLocks(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.scenes = [dict(number=n, start=n-1, end=n, source_sha256=str(n), audio_sha256=str(n),
                            picture_sha256=str(n)) for n in (1,2)]
        self.original = {"shots":[dict(visual="a", narration="bir", nested={"x":1}, pace=1),
                                  dict(visual="b", narration="iki", music="warm")]}

    def test_mixed_edits_restore_only_locked_layers_including_absent_values(self):
        edited = {"shots":[dict(visual="c", narration="üç", music="new", caption_size=41),
                           dict(visual="d", narration="dört", sound="bell", pace=.8)]}
        preservation.enforce(edited, self.original, {"1":"visual", "2":"sound"})
        self.assertEqual(edited["shots"][0],dict(visual="a", nested={"x":1}, narration="üç", music="new", caption_size=41))
        self.assertEqual(edited["shots"][1],dict(visual="d", narration="iki", music="warm"))
        edited["shots"][0]["nested"]["x"] = 2
        self.assertEqual(self.original["shots"][0]["nested"]["x"],1)
        edited["shots"].pop()
        with self.assertRaises(RuntimeError):
            preservation.enforce(edited, self.original, {"2":"sound"})

    def test_interval_conflict_and_automatic_caption_protection(self):
        old = dict(scenes=self.scenes)
        notes = production.note_scenes([dict(start=.99,end=1.01,channel="narration")],old)
        with self.assertRaisesRegex(ValueError, "Sahne 2"):
            preservation.resolve({"2":"sound"},old,notes)
        with self.assertRaises(ValueError):
            preservation.resolve({"3":"sound"},old,notes)
        notes[0]["channel"] = "captions"
        self.assertEqual(preservation.resolve({},old,notes),{"1":"both","2":"both"})
        notes[0]["channel"] = "sound"
        self.assertEqual(preservation.resolve({},old,notes),{"1":"visual","2":"visual"})

    def test_time_shift_is_not_picture_or_audio_drift(self):
        new = [{**s,"start":s["start"]+1,"end":s["end"]+1} for s in self.scenes]
        locks = {"2":"both"}
        preservation.verify(locks,self.scenes,new,sources=True)
        for field in ("audio_sha256","source_sha256","picture_sha256"):
            new[1][field] = "changed"
            with self.assertRaisesRegex(RuntimeError,"Sahne 2"):
                preservation.verify(locks,self.scenes,new,sources=True)
            new[1][field] = "2"

    def test_audio_check_uses_samples_from_each_scene_not_the_entire_mix(self):
        def sound(name, data):
            path = self.folder / name
            with wave.open(str(path),"wb") as w:
                w.setparams((1,1,8,0,"NONE",""))
                w.writeframes(data)
            return path
        effects = sound("fx.wav",b"a"*16)
        music = sound("music.wav",b"b"*16)
        speech = [sound("a.wav",b"1"*8),sound("b.wav",b"2"*8)]
        old = deepcopy(self.scenes)
        preservation.stamp_audio(old,speech,None,effects,music)
        sound("music.wav",b"b"*8+b"c"*8)
        preservation.stamp_audio(self.scenes,speech,None,effects,music)
        preservation.verify({"1":"sound"},old,self.scenes)
        with self.assertRaises(RuntimeError):
            preservation.verify({"2":"sound"},old,self.scenes)
        preservation.stamp_audio(old,[],music,effects,None)
        sound("music.wav",b"b"*16)
        preservation.stamp_audio(self.scenes,[],music,effects,None)
        with self.assertRaises(RuntimeError):
            preservation.verify({"1":"sound"},old,self.scenes)

    def test_missing_voice_cannot_fall_back_to_synthesis(self):
        voice = Voice("tr",self.folder,"ema")
        voice.protected_scene = 1
        with patch.object(voice,"_synthesize") as synth, self.assertRaisesRegex(RuntimeError, "eski ses"):
            voice.speak("Bir ses")
        synth.assert_not_called()

    def test_scene_referenced_by_a_timestamp_never_triggers_a_redraw(self):
        base = str(uuid4())
        job = dict(kind="revise",base=base,id=str(uuid4()),project=str(uuid4()),title="Şehir",topic="Yol",channel="c",
                   concept="test",language="tr",channel_name="Yol",options={"genre":"factual","language":"tr"},
                   comments=[dict(start_ms=1000,end_ms=1000,body="Yazıyı büyüt",channel="captions")],
                   revision_locks={"1":"both"})
        folder = self.folder / "versions" / production_runner.disk_key(base)
        folder.mkdir(parents=True)
        for n, scene in enumerate(self.scenes,1):
            source = folder / f"s{n}.ppm"
            source.write_bytes(b"P6\n1 1\n255\nabc")
            scene.update(source_file=source.name,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),animated=False)
            self.original["shots"][n-1].update(kind="illustration",motion="",motion_value=0)
        self.original["style"] = "pastel"
        self.original["shots"][1].update(reference_shot=1,reference_moment="end")
        old = dict(scenes=self.scenes,story=self.original)
        (folder/"receipt.json").write_text(json.dumps(dict(manifest=old)),encoding="utf8")
        local = production_runner.LocalProduction(job,self.folder,self.folder/"status.json")
        project,_,_,_,prior,notes = local.inputs()
        self.assertEqual(notes[0]["scenes"],[2])
        self.assertEqual(project["revision_locks"],{"1":"both","2":"both"})
        with patch.object(production,"Graphics") as gfx, patch.object(production,"reference_frame") as regenerate:
            media,_ = production.make_media(dict(job,provider="ollama"),project,deepcopy(self.original),
                                            self.folder,self.folder,[],prior,notify=lambda *_:None)
            self.assertTrue(all(m["reused_source"] for m in media))
            gfx.return_value.draw.assert_not_called()
            regenerate.assert_not_called()
        source.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError,"2. sahnenin kaynak"):
            local.inputs()
