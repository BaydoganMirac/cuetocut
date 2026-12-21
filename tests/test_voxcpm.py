import hashlib
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import cuetocut_client as client
from cuetocut.engine import cut, director, editorial, preservation, voice, vox_assets as pack, voxcpm
from production_runner import LocalProduction


def wav():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", ""))
        output.writeframes(b"\x00\x08\x00\xf8" * 48000)
    return buffer.getvalue()


def protect(data, encrypt):
    return data[::-1]


class TestVoxCPM(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.agent = client.JobAgent(client.LocalPlayback(client.Client("http://127.0.0.1:8765"),
                                                         self.folder / "index.json"), threading.Event())
        self.agent.root = Path(__file__).resolve().parents[1]
        self.channel = str(uuid4())
        self.agent.channels = [dict(id=self.channel, name="test", concept="test", language="tr")]
        self.enterContext(patch.object(client, "protect", side_effect=protect))
        self.enterContext(patch.object(pack, "ready", return_value=True))
        self.sample = wav()
        self.agent.voice_profile.parent.mkdir(parents=True, exist_ok=True)
        self.agent.voice_profile.write_bytes(protect(self.sample, True))
        self.agent.set_personal_voice(True)

    def session(self):
        return voxcpm.session(self.agent.voice_session(self.agent.voice_pin()), protect)

    def test_service_folder_is_local_and_reversible(self):
        root = self.folder / "service"
        with patch.object(pack, "service_ready", return_value=True):
            self.agent.set_full_voice(root)
            self.assertEqual(self.agent.full_voice_root(), str(root))
            self.assertNotIn(str(root), self.agent.voice_session(self.agent.voice_pin()))
            with patch.dict(os.environ, {pack.FULL: str(root)}), self.session() as speaker:
                self.assertEqual(speaker.files, {pack.MATCHER: root / pack.MATCHER})
                self.assertEqual(speaker.sample, self.sample)
            self.agent.set_full_voice("")
            self.assertFalse(self.agent.full_voice_root())
            self.assertTrue(self.agent.personal_voice)

    def test_missing_full_service_never_uses_other_pack(self):
        pin = self.agent.voice_pin()
        with patch.dict(os.environ, {pack.FULL: str(self.folder)}), self.assertRaisesRegex(ValueError, "Tam VoxCPM2"):
            with voxcpm.session(self.agent.voice_session(pin),protect):
                self.fail()

    def test_local_plan_chooses_delivery_in_one_call(self):
        lines = ["Kim geldi?", "Kapıyı açtı.", "Kedi içeri koştu!", "Eve dönmüştü."]
        job = dict(base=None, kind="produce", project=str(uuid4()), channel=self.channel, title="Kedi",
                   topic="Kedi", channel_name="Öykü", concept="Kedi", language="tr",
                   options=dict(script="\n".join(lines), style="clay", language="tr", genre="fiction", target_seconds=15))
        p = LocalProduction(job, self.folder, self.folder / "status.json").inputs()[0]
        p["direct_voice"] = True
        reply = dict(title="Kedi", style="clay", shots=[dict(narration=t, visual="A cat walks",
                     motion_value=1, delivery=tone) for t,tone in zip(lines, ("curious","tense","excited","joyful"))])
        with patch.object(editorial, "generate", return_value=reply) as writer:
            story = editorial.plan("ollama", p, {}, [], [])
        writer.assert_called_once()
        prompt, schema = writer.call_args.args[1:3]
        fields = schema["properties"]["shots"]["items"]
        self.assertIn("delivery", fields["required"])
        self.assertEqual(set(fields["properties"]["delivery"]["enum"]), set(voxcpm.TONES))
        self.assertNotIn("delivery", editorial.SHOT["properties"])
        self.assertNotIn(self.agent.voice_pin(), prompt)
        self.assertNotIn(str(self.agent.voice_profile), prompt)
        self.assertEqual([s["delivery"] for s in story["shots"]], ["curious","tense","excited","joyful"])
        self.assertEqual([s["narration"] for s in story["shots"]], lines)

    def test_reference_and_seed_are_fixed_and_not_exposed_to_cli_or_provider(self):
        seen = []
        def run(args, **kw):
            folder = kw["cwd"]
            self.assertIn("--offline", args)
            self.assertNotIn("GEMINI_API_KEY", kw["env"])
            self.assertNotIn(str(self.agent.voice_profile), args)
            self.assertEqual((folder/args[args.index("--tts-speaker-file")+1]).read_bytes(), self.sample)
            seen.append((args[args.index("-s")+1], (folder/"line.txt").read_text(encoding="utf-8"), folder))
            (folder/"take.wav").write_bytes(wav())
        with self.session() as speaker, patch.object(speaker,"similarity",side_effect=[.2,.83,.79]), \
                patch.dict(os.environ, GEMINI_API_KEY="example"), patch.object(subprocess,"run",side_effect=run):
            for tone in ("excited","sad"):
                speaker.synthesize("Neredesin bugün, neden eve gelmedin?",tone,self.folder/"out.wav")
        self.assertEqual([s[0] for s in seen], [str(voxcpm.SEED)]*3)
        for (seed,script,folder), tone in zip(seen, ["excited","neutral","sad"]):
            self.assertTrue(script.startswith("("+voxcpm.TONES[tone]+")"))
            self.assertFalse(folder.exists())
        with self.assertRaisesRegex(ValueError,"örneği"):
            voxcpm.current()

    def test_changed_or_missing_profile_cannot_take_over_a_job(self):
        context = self.session()
        self.agent.voice_profile.write_bytes(b"another")
        with self.assertRaisesRegex(ValueError, "değişmiş"), context:
            self.fail()
        self.agent.forget_voice()
        self.assertFalse(self.agent.voice_profile.exists())
        self.assertFalse(self.agent.personal_voice)
        with self.assertRaisesRegex(client.CloudError, "değişmiş"):
            self.agent.set_personal_voice(True)
        with self.assertRaisesRegex(client.CloudError, "izin"):
            self.agent.import_voice("not-a-recording", consent=False)

    def test_bad_takes_never_fall_back_to_another_voice(self):
        out = self.folder / "bad.wav"
        with self.session() as speaker, patch.object(speaker, "similarity",return_value=.1), \
                patch.object(speaker, "_run",side_effect=lambda folder: (folder/"take.wav").write_bytes(wav())) as run:
            with self.assertRaisesRegex(ValueError,"değiştirilmedi"):
                speaker.synthesize("Yine görüşmek güzel bir duygu.", "warm", out)
            self.assertEqual(run.call_count,2)
            self.assertFalse(out.exists())
            with self.assertRaisesRegex(ValueError, "geçersiz"):
                speaker.synthesize("deneme", "change speaker", out)

    def test_cache_distinguishes_emotion_and_voice_and_honors_locks(self):
        def synth(text, pace, staging, output, **kwargs):
            output.write_bytes(wav())
        s=dict(narration="Bir test.",delivery="excited")
        with self.session(), patch.object(voice.Voice,"_synthesize",side_effect=synth) as backend:
            v=voice.Voice("en",self.folder,pack.NARRATOR)
            first = list(cut.spoken_audio(v,s))[0][1]
            self.assertEqual(first,list(cut.spoken_audio(v,s))[0][1])
            second = list(cut.spoken_audio(v,{**s,"delivery":"sad"}))[0][1]
            self.assertNotEqual(first,second)
            self.assertEqual(backend.call_count,2)
            self.assertEqual(backend.call_args.kwargs["delivery"],"sad")
            self.agent.voice_profile.write_bytes(b"other reference")
            with self.session():
                other=voice.Voice("en",self.folder,pack.NARRATOR)
                other.protected_scene=1
                with self.assertRaisesRegex(RuntimeError,"eski ses"):
                    list(cut.spoken_audio(other,s))
        updated={"shots":[{**s,"delivery":"warm"}]}
        preservation.enforce(updated,{"shots":[s]}, {"1":"sound"})
        self.assertEqual(updated["shots"][0]["delivery"],"excited")

    def test_queue_pin_never_leaves_device_or_reaches_cloud_job(self):
        with patch.object(director,"plan",return_value=[]):
            job=self.agent.create_local_job(self.channel,"Kedim nerede?",15,mode="hybrid",provider="codex",
                                            genre="factual",visual_style="technical",confirmed_language="tr")
        self.assertEqual(job["voice_pin"],self.agent.voice_pin())
        self.assertNotIn(job["voice_pin"],json.dumps(job["options"]))
        self.agent.set_personal_voice(False)
        self.agent.set_cloud_codex(True)
        for local in (True,False):
            current={**job,"id":str(uuid4())}
            with patch.object(self.agent,"python",return_value="python"), \
                    patch.object(self.agent,"production_environment",return_value={}), \
                    patch.object(client.subprocess,"Popen",side_effect=RuntimeError("start")) as spawn, \
                    self.assertRaisesRegex(RuntimeError,"start"):
                self.agent.execute(current,local_job=local)
            env=spawn.call_args.kwargs["env"]
            self.assertEqual(pack.SESSION in env,local)
            self.assertEqual(env["STUDIO_TR_VOICE"],pack.NARRATOR if local else "ema")
        with patch.dict(os.environ,{pack.SESSION:"untrusted","STUDIO_TR_VOICE":pack.NARRATOR}):
            self.assertNotIn(pack.SESSION,self.agent.engine_environment())
            self.assertNotIn("STUDIO_TR_VOICE",self.agent.engine_environment())

    def test_planned_caption_does_not_orphan_the_last_word(self):
        text="Ya yine yanılıyorsam diye kapıyı yavaşça açtım."
        groups=cut.readable_cues([(0,72,text)],[text])
        self.assertEqual(groups[-1][-1],"kapıyı yavaşça açtım.")
        self.assertEqual(" ".join(row[2] for row in groups),text)

    def test_reference_bounds_and_silence(self):
        path=self.folder/"sample.wav"
        path.write_bytes(wav())
        for data in (bytes(6*32000), bytes(32000), b"\xff\x7f"*96000, bytes(31*32000)):
            with patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,data)), \
                    self.assertRaises(ValueError):
                pack.reference(path,"ffmpeg")
