"""Regression coverage for the directed edit and isolated browser."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cuetocut.engine import (captions, cut, film_look, finishing, hyperframes, planetarium,
                             production, quality, render, sound, studio, voice, web_scene)
from tests.test_web_scene import SOURCES, WEB, project, story_for


class DirectedEdit(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_real_word_starts_respect_spoken_terms_and_reading_limits(self):
        line = "Güneş ışığı Dünya’nın atmosferinden geçiyor."
        words = voice.Pronunciations([], "tr")
        with patch.object(finishing, "caption_starts", return_value=[0,.5,1.1,1.7,2.7]):
            cues = finishing.phrase_cues([(72,156,line)], {72:Path("a.wav")}, words)
        self.assertGreaterEqual(len(cues), 2)
        self.assertEqual(" ".join(c[2] for c in cues), line)
        self.assertEqual(cues, captions.fit_caption_cues(cues,156,1,24))
        self.assertTrue({c[0] for c in cues} <= {72,84,98,113,137})
        with patch.object(finishing,"caption_starts",return_value=[0,.5,.3,1.7,2.7]):
            self.assertIsNone(finishing.phrase_cues([(72,156,line)], {72:Path("a.wav")}, words))

    def test_mix_offset_detects_drift_and_rejects_missing_speech(self):
        import numpy as np
        samples = np.random.default_rng(3).normal(size=16000).astype("float32")
        noise = np.random.default_rng(4).normal(size=16000).astype("float32")
        for offset in (0,480,-504):
            mix = np.roll(samples,offset) + noise*.12
            self.assertEqual(finishing.voice_offset(samples,mix,8000),offset/8)
        self.assertIsNone(finishing.voice_offset(samples,noise,8000))

    def test_emphasis_keeps_srt_clean_and_mask_white(self):
        render.write_captions(self.folder, [(0,55,"Mavi ışık"), (56,100,"Kızıl Ay")],
                              "", (720,1280), colors=film_look.PALETTES["ocean"], social=True)
        script = (self.folder/"baslik-ve-altyazi.ass").read_text(encoding="utf8")
        self.assertIn(r"\1c", script)
        self.assertNotIn(r"\1c", captions.caption_mask(script))
        self.assertNotIn("{", (self.folder/"captions.srt").read_text(encoding="utf8"))

    def test_silence_request_and_stereo_score_match_frames(self):
        path = self.folder/"bed.wav"
        scenes = [dict(start=0,end=2),dict(start=2,end=4.375)]
        story = dict(finish="studio-v1",shots=[dict(music="none")]*2)
        self.assertEqual(sound.write_music(path,story,scenes), [])
        self.assertFalse(path.exists())
        story["shots"] = [dict(music="drift")]*2
        self.assertEqual(len(sound.write_music(path,story,scenes)),2)
        self.assertEqual(cut.seconds_wav(path),scenes[-1]["end"])

    def test_contiguous_camera_follows_narration_not_fixed_seconds(self):
        self.assertFalse(planetarium.offer("Ay sonu bütçesi"))
        self.assertTrue(planetarium.offer("Ay tutulmasında renkler"))
        beats = [dict(orbit_take=key,narration=text) for key,text in zip(
            planetarium.TAKES, ("Ay", "Mavi ışık saçılır.", "Gölgeye ulaşır.", "Sonuç"),strict=True)]
        planetarium.camera_ranges(beats)
        self.assertGreater(beats[1]["camera_range"][1], 9)
        for first,second in zip(beats,beats[1:]):
            self.assertEqual(first["camera_range"][1], second["camera_range"][0])
        with patch.object(planetarium,"urlopen") as fetch:
            fetch.return_value.__enter__.return_value.read.return_value = b"wrong"
            with self.assertRaises(ValueError):
                planetarium.texture(self.folder,"stone")
        self.assertFalse(list((self.folder/"maps").iterdir()))

    def test_narration_cache_and_legacy_voice_are_separate(self):
        self.assertEqual(voice.turkish_narrator({}),"pocket")
        self.assertEqual(voice.turkish_narrator(dict(narrator="pocket_male")), "pocket_male")
        with patch.object(voice.Voice,"_synthesize") as synth:
            files = {voice.Voice("tr", self.folder, key).speak("Bir cümle.") for key in voice.TURKISH_VOICES}
            self.assertEqual(len(files),4)
            self.assertEqual(synth.call_count,4)

    def test_a_bad_web_shot_triggers_a_local_retake(self):
        p = project("Tell me how a door works.")
        story = story_for(project())
        for shot in story["shots"]:
            shot["render_method"] = "web"
        with patch.object(web_scene,"take",side_effect=ValueError("Kare 42")), self.assertRaises(quality.MotionRetake) as ctx:
            production.make_media(dict(id="job",kind="produce",provider="codex"), p, story, self.folder,
                                  self.folder, [], None, sources=SOURCES, notify=lambda *_:None)
        self.assertEqual(ctx.exception.scene, 1)

    def test_keyframes_are_bounded_and_recover_without_untrusted_script(self):
        track = dict(id="dot",attribute="cx",initial=40,final=520,start=0,end=1)
        for bad in (dict(id="dot'"),dict(attribute="onclick"),dict(initial=float("nan")),dict(end=2)):
            with self.assertRaises(ValueError):
                web_scene.repair_tracks(WEB,dict(tracks=[dict(track,**bad)]))
        p = project()
        beat = studio.plan(p,story_for(p))[0]
        beat.pop("look")
        def draw(program, target, count):
            if "ease" not in program["js"]:
                raise ValueError("Kare 4 · Hatalı özellik")
            target.write_bytes(b"take")
        with (patch.object(web_scene,"render",side_effect=draw),
              patch.object(web_scene,"generate",side_effect=[WEB,WEB,dict(tracks=[track])]) as gen):
            path = web_scene.take("codex",p,beat,SOURCES,self.folder,lambda *_:None)
            self.assertIn("ease",json.loads(path.with_suffix(".json").read_text())["js"])
            self.assertEqual(gen.call_count,3)

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_HYPERFRAMES"), "Optional browser runtime")
    def test_real_light_camera_and_frame_diagnostics(self):
        with patch.dict(os.environ,{hyperframes.ENV:os.environ["CUETOCUT_TEST_HYPERFRAMES"]}):
            target = self.folder/"move.mp4"
            for code, reason in (("if(frame===4)attr('missing','cx',1)", "Kare 4.*missing"),
                                 ("attr('dot','onclick','x')", "SVG.*onclick"),
                                 ("attr('dot','r',0/0)", "Geçersiz")):
                with self.assertRaisesRegex(ValueError,reason):
                    web_scene.render(dict(WEB,js=code),target,8)
                self.assertFalse(target.exists())
            js = ("const p=ease(t); camera('art',360,530,1+.07*p); attr('dot','fill-opacity',.55+.45*p);"
                  "attr('dot','cx',mix(85,515,p)); shade('dot','#fffcee','#dd9966','#493636');"
                  "glow('dot','#ff7733',10);")
            web_scene.render(dict(WEB,js=js),target,12)
            stream = web_scene.probe(target)["streams"][0]
            self.assertEqual((stream["width"],stream["height"],int(stream["nb_frames"])), (1080,1920,12))
