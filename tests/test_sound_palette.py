"""Exercise sound tracks only. No visual rendering or model calls."""
import unittest
from pathlib import Path
from unittest.mock import patch

from production_runner import portable_production_record
from cuetocut.engine import editorial, providers, sound


class SoundPaletteTests(unittest.TestCase):
    def test_contacts_start_at_the_observed_event_and_decay_before_next_cut(self):
        results = []
        for cue in ("impact","metal"):
            pcm,_ = self.effects([cue,"none"],[dict(end=1,action=dict(target_seconds=.4)),dict(end=2)])
            self.assertFalse(any(pcm[:6400]))
            self.assertGreater(max(pcm[6400:7200]),100)
            self.assertFalse(any(pcm[11000:]))
            results.append(pcm)
        self.assertNotEqual(*results)

    def effects(self, names, timings=None):
        shots = [dict(sound=name) for name in names]
        with patch.object(sound,"write_mono") as save:
            extents = sound.write_effects(Path("unwritten.wav"),dict(shots=shots),
                                           timings or [dict(end=i+1) for i in range(len(names))])
        return save.call_args.args[1],extents

    def test_complete_package_checks_the_approved_audio_before_decoding(self):
        for name in sound.ASSETS:
            self.assertGreater(len(sound.read_mono(name,16000)),16000)
            with patch.object(Path,"read_bytes",return_value=b"changed"),patch("cuetocut.engine.media.command") as decoder:
                with self.assertRaisesRegex(ValueError,"doğrulanamadı"):
                    sound.read_mono(name,16000)
                decoder.assert_not_called()
        story = dict(shots=[dict(music="calm"),dict(music="reveal"),dict(sound="shore")])
        credits = sound.music_credits(story) + [dict(sound.SHORE_CREDIT,role="sound")]
        record = portable_production_record({},dict(credits=credits,story=story,scenes=[{}]*3))
        self.assertEqual({s["asset_sha256"] for s in record["sources"]},set(sound.ASSETS.values()))

    def test_visible_hit_wins_over_word_time_and_transition_starts_at_cut(self):
        pcm,extents = self.effects(["latch","wood","sweep","none"],
            [dict(end=1,action=dict(target_seconds=.36),effect_onset=.5),
             dict(end=2,effect_onset=.56),dict(end=3),dict(end=4)])
        for i,t in enumerate((.36,1.56,2)):
            self.assertAlmostEqual(extents[i]["start"],t,delta=.02)
            self.assertLessEqual(extents[i]["end"],t+.38)
        self.assertFalse(any(pcm[3*16000:]))
        self.assertIsNone(extents[3])
        self.assertLess(max(map(abs,pcm)),4000)

    def test_unknown_effect_fails_instead_of_playing_a_drop(self):
        with self.assertRaisesRegex(ValueError,"tanınmadı"):
            self.effects(["unknown"])

    def test_workshop_survives_a_cut_and_stops_for_silence(self):
        samples,tracks = self.effects(["workshop","workshop","none"])
        self.assertGreater(max(map(abs,samples[15950:16050])),60)
        self.assertFalse(any(samples[32000:]))
        self.assertEqual(samples,self.effects(["workshop","workshop","none"])[0])
        self.assertIsNone(tracks[-1])

    def test_new_music_uses_original_audio_only_and_fades_to_zero(self):
        story = dict(shots=[dict(music=cue) for cue in ["pulse","pulse","none","drift"]])
        with patch.object(sound,"write_mono") as output, patch.object(sound,"read_mono",side_effect=AssertionError):
            tracks = sound.write_music(Path("unwritten.wav"),story,[dict(end=i) for i in range(1,5)])
        self.assertEqual([i for i,row in tracks],[0,1,3])
        samples = output.call_args.args[1]
        self.assertTrue(any(samples[:32000]))
        self.assertTrue(any(samples[-32000:]))
        self.assertFalse(any(samples[64000:96000]))
        self.assertNotEqual(samples[:32000],samples[-32000:])
        self.assertLess(max(map(abs,samples)),4000)
        self.assertEqual((samples[0],samples[-1]),(0,0))
        self.assertEqual(sound.music_credits(story),[])

    def test_one_explicit_effect_wins_over_a_model_substitution(self):
        for text, expected in [("Makine uğultusu gelsin, müzik olmasın.","workshop"),
                              ("Ahşabın çarpma sesini duyalım.","wood"),
                              ("Mandal sesi duyulsun.","latch"),("Geçiş sesi koy.","sweep"),
                              ("Geçiş sesi koyma.",None),("Mandal sesi, onu kaldır.",None),("Mandal sesi yerine makine uğultusu.",None),
                              ("Ahşap vurma sesi olmasın.",None),("Bir şey duyulsun.",None)]:
            notes = [dict(channel="sound",scenes=[1],text=text)]
            with patch.object(editorial,"generate",return_value=dict(scene_1=dict(sound="room",music="none"))):
                result = editorial.presentation_edit("ollama",dict(shots=[dict(sound="none")]),notes)
            self.assertEqual(result["shots"][0]["sound"],expected or "room")

    def test_revision_keeps_sound_direction_local_to_the_requested_shot(self):
        shot = dict(narration="Kapağı aç.",sound="room",music="none")
        notes = [dict(channel="sound",scenes=[2],text="Burada mandal duyulsun, ritim başlasın.")]
        edit = dict(sound="latch",music="pulse")
        with patch.object(editorial,"generate",return_value=dict(scene_2=edit)):
            result = editorial.presentation_edit("ollama",dict(shots=[shot,shot]),notes)
        self.assertEqual(result["shots"],[shot,dict(shot,**edit)])
        for field, value in edit.items():
            self.assertIn(value,providers.SHOT["properties"][field]["enum"])
