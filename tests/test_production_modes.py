import base64
import io
import json
import wave
from urllib.error import HTTPError
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import cuetocut_client as client
import production_runner
from cuetocut import config
from cuetocut.engine import director, providers, remote, voice


class ProductionModes(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.agent = client.JobAgent(client.LocalPlayback(client.Client("http://127.0.0.1:8765"),
                                                        folder / "index.json"), threading.Event())
        self.agent.root = Path(__file__).resolve().parents[1]
        self.channel = str(uuid4())
        self.agent.channels = [dict(id=self.channel, name="private name", concept="private concept",
                                    language="tr", preferences=["private note"], audience="private audience")]
        self.checks = {k: {"ready": k not in ("writer", "graphics")} for k in
                       ("engine", "ffmpeg", "disk", "writer", "graphics", "voice")}
        self.agent.readiness = dict(checks=self.checks, production_languages=[], edit_languages=[])
        self.addCleanup(remote.clear_worker_keys)
        self.guide = [dict(narration="Sarkaç yön değiştirir.", opening="Initially still.",
                           action="It swings.", method="pendulum") for _ in range(4)]
        self.guide[1]["narration"] = "Tam o an hızı sıfırdır."

    def queue(self, **changes):
        opts = dict(genre="factual", visual_style="technical", mode="hybrid", provider="codex",
                    confirmed_language="tr")
        return self.agent.create_local_job(self.channel, "Sarkaç nasıl çalışır?", 15, **{**opts, **changes})

    def test_studio_default_is_per_library_and_never_opts_in_or_installs_models(self):
        def restart():
            return client.JobAgent(self.agent.local, threading.Event())

        with (patch.object(client.JobAgent, "download_writer", side_effect=AssertionError),
              patch.object(client.JobAgent, "download_voice", side_effect=AssertionError),
              patch.object(client, "install_models", side_effect=AssertionError),
              patch.object(client.Client, "request", side_effect=AssertionError)):
            self.assertEqual(restart().studio_method, ("local", None))
            self.agent.set_cloud_codex(True)
            self.assertEqual(restart().studio_method, ("hybrid", "codex"))
            self.agent.set_studio_method("local", None)
            self.assertEqual(restart().studio_method, ("local", None))
            self.assertTrue(restart().cloud_codex)
            self.agent.set_cloud_codex(False)
            for mode in ("hybrid", "cloud"):
                for provider in remote.LABELS:
                    self.agent.set_studio_method(mode, provider)
                    self.assertEqual(restart().studio_method, (mode, provider))
                    self.assertFalse(restart().cloud_codex)
            other = client.LocalPlayback(self.agent.local.client, self.agent.local.path.with_name("other.json"))
            self.assertEqual(client.JobAgent(other, threading.Event()).studio_method, ("local", None))

    def test_studio_method_rejects_unknown_modes_and_corrupt_preferences(self):
        self.agent.set_cloud_codex(True)
        self.agent.set_studio_method("hybrid", "codex")
        for choice in (("local", "codex"), ("cloud", None), ("other", "codex"), ("hybrid", "bad")):
            with self.assertRaises(client.CloudError):
                self.agent.set_studio_method(*choice)
        self.assertEqual(self.agent.studio_method, ("hybrid", "codex"))
        for raw in (b"", b"hybrid:bad", b"\xff"):
            (self.agent.workspace / "studio-method").write_bytes(raw)
            self.assertEqual(self.agent.studio_method, ("local", None))

    def test_hybrid_pending_job_does_not_require_a_local_writer_or_graphics(self):
        with patch.object(director, "plan", return_value=self.guide) as plan:
            job = self.queue()
            self.queue(draft_id=job["id"])
            plan.assert_called_once()
        [queued] = self.agent.local_jobs()
        self.assertEqual((queued["provider"], queued["mode"]), ("codex", "hybrid"))
        self.assertNotIn("private", json.dumps(queued))
        self.assertNotIn("mode", queued["options"])
        self.assertIsNone(self.agent.language_wait(queued))
        self.checks["voice"]["ready"] = False
        self.assertTrue(self.agent.language_wait(queued))

    def test_model_selection_reaches_plan_and_worker_and_is_pinned(self):
        self.assertEqual(self.agent.codex_model, "")
        self.agent.set_codex_model("gpt-6.3-astra")
        with patch.object(director, "plan", return_value=self.guide) as plan:
            local = self.queue()
        self.assertEqual(plan.call_args.kwargs["model"], "gpt-6.3-astra")
        self.assertNotIn("codex_model", local["options"])
        self.agent.set_cloud_codex(True)
        cloud = dict(local, id=str(uuid4()), codex_model="gpt-6.2-sol")
        class Launched(Exception):
            pass
        def start(job, local):
            with (patch.object(self.agent, "python", return_value="python"),
                  patch.object(self.agent, "production_environment", return_value={}),
                  patch.object(client.subprocess, "Popen",side_effect=Launched) as popen,
                  self.assertRaises(Launched)):
                self.agent.execute(job, local_job=local)
            env = popen.call_args.kwargs["env"]
            self.assertEqual(env["HF_HUB_OFFLINE"], "1")
            self.assertEqual(env["TRANSFORMERS_OFFLINE"], "1")
            return env["CUETOCUT_CODEX_MODEL"]
        self.assertEqual(start(cloud,False), "gpt-6.3-astra")
        self.agent.set_codex_model("gpt-6.2-sol")
        self.assertEqual(start(cloud,False), "gpt-6.3-astra")
        self.assertEqual(start(local,True), "gpt-6.3-astra")
        self.assertEqual(start(dict(cloud,id=str(uuid4())),False), "gpt-6.2-sol")
        with self.assertRaises(ValueError):
            self.agent.set_codex_model("--invalid")
        self.agent.set_codex_model("")
        self.assertEqual(self.agent.codex_model, "")

    def test_hybrid_voice_is_a_pinned_local_preference(self):
        self.assertEqual(self.agent.hybrid_voice, "ema")
        with self.assertRaises(client.CloudError):
            self.agent.set_hybrid_voice("unknown")
        self.agent.set_hybrid_voice("pocket_male")
        with patch.object(director, "plan", return_value=self.guide):
            job = self.queue()
        for choice in ("pocket_male", "pocket_female"):
            self.agent.set_hybrid_voice(choice)
            with (patch.object(self.agent,"python",return_value="python"),
                  patch.object(self.agent,"production_environment",return_value={}),
                  patch.object(client.subprocess,"Popen",side_effect=RuntimeError("launched")) as start,
                  self.assertRaisesRegex(RuntimeError, "launched")):
                self.agent.execute(job,local_job=True)
            self.assertEqual(start.call_args.kwargs["env"]["STUDIO_TR_VOICE"], "pocket_male")
            self.assertNotIn("HF_HUB_OFFLINE", start.call_args.kwargs["env"])

    def test_unsupported_input_stops_before_any_external_call(self):
        with patch.object(director, "plan", side_effect=AssertionError):
            for changes in [dict(genre="fiction"), dict(script="Bunu açma."), dict(confirmed_language="en"),
                            dict(source="local-file.mp4"), dict(provider="unknown"), dict(mode="unknown")]:
                with self.subTest(changes=changes), self.assertRaises(client.CloudError):
                    self.queue(**changes)
        self.assertEqual(self.agent.local_jobs(), [])

    def test_cloud_requires_the_voice_key_before_spending_a_planning_call(self):
        with patch.object(self.agent,"ai_key",return_value=""), patch.object(director,"plan",side_effect=AssertionError):
            with self.assertRaisesRegex(client.CloudError,"Gemini"):
                self.queue(mode="cloud")
            with self.assertRaisesRegex(client.CloudError,"Claude"):
                self.queue(provider="claude")
        self.assertFalse(self.agent.local_jobs())

    @unittest.skipUnless(os.name=="nt","Windows DPAPI")
    def test_windows_saved_key_is_encrypted_and_not_in_job_or_local_environment(self):
        token = "test-secret-0123456789"
        self.agent.save_ai_key("claude",token)
        self.assertNotIn(token.encode(), self.agent.ai_key_path("claude").read_bytes())
        self.assertEqual(self.agent.ai_key("claude"),token)
        with patch.dict(os.environ, GEMINI_API_KEY=token), patch.object(director,"plan",return_value=self.guide):
            job = self.queue(mode="cloud", provider="claude")
            self.assertNotIn(token, self.agent.outbox(job).read_text(encoding="utf-8"))
            self.assertNotIn("GEMINI_API_KEY", self.agent.engine_environment())
            self.checks["voice"]["ready"] = False
            self.assertIsNone(self.agent.language_wait(job))
            self.checks["ffmpeg"]["ready"] = False
            self.assertTrue(self.agent.language_wait(job))
        with self.assertRaises(client.CloudError):
            self.agent.ai_key_path("../outside")

    def test_both_apis_plan_and_review_with_only_the_selected_key(self):
        frame = self.agent.local.path.parent / "frame.jpg"
        frame.write_bytes(b"sample")
        schema = providers.obj(visible={"type":"boolean"})
        for name in ("claude","gemini"):
            requests = []
            def accept(req,timeout):
                requests.append(req)
                hooks = [dict(angle="puzzle",line=self.guide[0]["narration"],next_line=self.guide[1]["narration"]),
                         dict(angle="demonstration",line="İşaret ilerliyor.",next_line="Sonra hızlanıyor."),
                         dict(angle="contrast",line="Öteki uç sabit kalıyor.",next_line="Buna rağmen salınıyor.")]
                text = json.dumps([{"hooks":hooks},{"shots":self.guide},{"visible":True}][len(requests)-1])
                parts = [dict(type="text",text=text)]
                response = (dict(stop_reason="end_turn",content=parts) if name=="claude" else
                            dict(status="completed",steps=[dict(type="model_output",content=parts)]))
                return io.BytesIO(json.dumps(response).encode())
            key = "private-key-" + name
            with (patch.dict(os.environ,{"CUETOCUT_KEY_"+name.upper():key}),
                  patch.object(self.agent,"ai_key",return_value=key),
                  patch.object(remote,"build_opener") as network, patch.object(providers,"ollama",side_effect=AssertionError)):
                network.return_value.open.side_effect=accept
                remote.take_worker_keys()
                self.assertNotIn("CUETOCUT_KEY_"+name.upper(),os.environ)
                job = self.queue(provider=name)
                self.assertEqual(job["scene_guide"],self.guide)
                self.assertTrue(providers.generate(name,"Check",schema,[frame])["visible"])
            self.assertEqual(len(requests),3)
            for req in requests:
                self.assertEqual(req.full_url,remote.ENDPOINTS[name])
                self.assertIn(key,req.headers.values())
                self.assertNotIn(key,req.data.decode())
                self.assertNotIn("private concept",req.data.decode())
            payload = json.loads(requests[2].data)
            if name=="claude":
                self.assertEqual(payload["messages"][0]["content"][0]["source"]["media_type"],"image/jpeg")
                self.assertEqual(payload["output_config"]["format"]["schema"],schema)
            else:
                self.assertFalse(payload["store"])
                self.assertEqual(payload["input"][0]["mime_type"],"image/jpeg")
                self.assertEqual(payload["response_format"]["schema"],schema)

    def test_cloud_voice_decodes_speech_without_local_synthesis(self):
        buf = io.BytesIO()
        with wave.open(buf,"wb") as audio:
            audio.setparams((1,2,24000,0,"NONE",""))
            audio.writeframes(bytes(48000))
        data = base64.b64encode(buf.getvalue()).decode()
        reply = dict(status="completed",steps=[dict(type="model_output",content=[dict(type="audio",data=data)])])
        root = self.agent.local.path.parent
        with (patch.object(remote,"post",return_value=reply) as request,
              patch.object(voice,"ema_voice",side_effect=AssertionError),
              patch.object(voice,"windows_english_voice",side_effect=AssertionError)):
            for lang in ("tr","en"):
                narrator = voice.Voice(lang, root, "gemini")
                output = narrator.speak("Hello")
                self.assertEqual(output,narrator.speak("Hello"))
                with wave.open(str(output),"rb") as wavefile:
                    self.assertEqual(wavefile.getframerate(),48000)
            self.assertEqual(request.call_count,2)
            self.assertFalse(request.call_args.args[1]["store"])
            reply["steps"][0]["content"][0]["data"]="no-wave"
            with self.assertRaises(ValueError):
                narrator.speak("Bad")

    def test_credentials_never_follow_redirects_or_appear_in_errors(self):
        self.assertIsNone(remote.NoRedirect().redirect_request(None,None,302,None,None,"https://example.org"))
        with patch.object(remote,"build_opener") as network:
            network.return_value.open.side_effect=HTTPError("https://example.org",429,"private",{},None)
            with self.assertRaisesRegex(ValueError,"429") as result:
                remote.post("claude",{},"private")
            self.assertNotIn("private",str(result.exception))

    def test_worker_routes_cloud_without_starting_models_and_rejects_missing_consent(self):
        root = self.agent.local.path.parent
        path = root/"job.json"
        with patch.object(self.agent,"ai_key",return_value="local-secret"), patch.object(
                director,"plan",return_value=self.guide):
            job = self.queue(mode="cloud",provider="claude")
        path.write_text(json.dumps(dict(job=job,scope=str(uuid4()),sources_only=True,started=time.time())))
        with (patch.object(config,"DATA",root),
              patch.dict(os.environ,LOCALAPPDATA=str(root),CUETOCUT_EXTERNAL_EDITOR="claude",
                         CUETOCUT_KEY_CLAUDE="key1",CUETOCUT_KEY_GEMINI="key2"),
              patch("cuetocut.engine.metrics.sample_resources",return_value={}),
              patch("cuetocut.engine.comfy.release",side_effect=AssertionError),
              patch.object(production_runner,"writer_service",side_effect=AssertionError),
              patch("cuetocut.engine.production.produce") as produce):
            production_runner.run(path)
            self.assertEqual(produce.call_args.args[0]["provider"],"claude")
            self.assertTrue(produce.call_args.args[0]["cloud_voice"])
            self.assertTrue(produce.call_args.kwargs["local"].sources_only)
            self.assertNotIn("CUETOCUT_KEY_GEMINI", os.environ)
            self.assertEqual(remote._worker_keys,{})
            del os.environ["CUETOCUT_EXTERNAL_EDITOR"]
            production_runner.run(path)
            produce.assert_called_once()
            self.assertEqual(json.loads((root/"status.json").read_text(encoding="utf8"))["state"],"failed")

    def test_readiness_loop_schedules_hybrid_without_advertising_local_models(self):
        with patch.object(director, "plan", return_value=self.guide):
            job = self.queue()
        self.assertFalse(self.agent.local_start_due(job))
        self.agent.local.online.set()
        with (patch.object(self.agent.local.client, "request",return_value={"channels":[], "job":None}) as request,
              patch.object(self.agent, "check_runtime", return_value=(False,"Local models offline")),
              patch.object(self.agent, "work_hold", return_value=None),
              patch.object(self.agent, "retry_visual_cleanup"),
              patch.object(self.agent, "start_local_job", return_value=True) as start,
              patch.object(self.agent.stop, "wait",side_effect=lambda _: self.agent.stop.set())):
            self.agent.serve()
        self.assertEqual(start.call_args.args[0],job)
        status = next(c for c in request.call_args_list if c.args[1] == "/api/v1/device/status")
        self.assertFalse(json.loads(status.args[2])["ready"])
        self.assertFalse(self.agent.ideas_ready)
        self.assertEqual(self.agent.production_languages,())

    def test_cloud_route_is_opt_in_and_forwards_only_an_eligible_brief(self):
        self.assertEqual(client.suggested_genre("3B güneş tutulması"),"factual")
        self.assertEqual(client.suggested_genre("3B uzay masalı"),"fiction")
        job = dict(id=str(uuid4()),project=str(uuid4()),kind="produce",channel=self.channel,language="tr",
                   topic="3B güneş tutulması", options=dict(style="auto",genre="factual",target_seconds=30),
                   provider="gemini",mode="cloud",scene_guide=self.guide,concept="private",
                   preferences=[dict(note="private"), dict(note="boundary",is_boundary=True,example="private")])
        self.assertIsNone(self.agent.hybrid_request(job))
        self.agent.set_cloud_codex(True)
        request = self.agent.hybrid_request(job)
        self.assertEqual((request["mode"],request["provider"],request["options"]["style"]),("hybrid","codex","technical"))
        self.assertNotIn("private",json.dumps(request))
        self.assertNotIn("scene_guide",request)
        self.agent.readiness["blender_ready"]=False
        self.assertIn("Blender",self.agent.language_wait(request))
        self.agent.readiness["blender_ready"]=True
        self.assertIsNone(self.agent.language_wait(request))
        self.assertEqual(request["preferences"],[dict(note="boundary",is_boundary=True)])
        for changes in (dict(media=dict(items=[1])),dict(base="previous"),dict(kind="revise"),
                        dict(options=dict(job["options"], script="script")),dict(options=dict(job["options"],genre="fiction"))):
            self.assertIsNone(self.agent.hybrid_request({**job,**changes}))
        self.agent.set_cloud_codex(False)
        self.assertIsNone(self.agent.hybrid_request(job))

    def test_cloud_queue_works_without_local_models_only_after_handshake(self):
        job = dict(id=str(uuid4()),project=str(uuid4()),kind="produce",title="3B",channel=self.channel,language="tr",
                   topic="3B yörünge",options=dict(style="technical",genre="factual",target_seconds=15))
        self.agent.set_cloud_codex(True)
        self.agent.local.online.set()
        self.agent.readiness["blender_ready"] = True
        def serve(method, url, body=None, headers=None):
            if url.endswith("/status"):
                self.assertFalse(json.loads(body)["ready"])
                self.assertEqual(headers["X-CueToCut-Hybrid-Languages"],"tr")
                self.assertEqual(headers["X-CueToCut-Blender"],"1")
                self.assertEqual(headers["X-CueToCut-Editorial"],"story-1")
                return {"hybrid_queue":True}
            if url.endswith("/claim"):
                self.assertEqual(headers["X-CueToCut-Hybrid"],"codex")
                return {"job":job}
            return {"job":None,"channels":[]}
        with (patch.object(self.agent.local.client, "request", side_effect=serve),
              patch.object(client.shutil,"which",return_value="codex"),
              patch.object(self.agent,"check_runtime",return_value=(False,"offline")),
              patch.object(self.agent,"work_hold",return_value=None),patch.object(self.agent,"retry_visual_cleanup"),
              patch.object(self.agent,"run_ready") as ready,
              patch.object(self.agent.stop,"wait",side_effect=lambda _:self.agent.stop.set())):
            self.agent.serve()
        ready.assert_called_once_with(job)

    def test_missing_skills_do_not_advertise_a_hybrid_device(self):
        self.agent.set_cloud_codex(True)
        with patch.object(client.shutil, "which", return_value="codex"):
            self.assertEqual(self.agent.hybrid_languages(), ("tr",))
            self.agent.root = self.agent.workspace
            self.assertEqual(self.agent.hybrid_languages(), ())

    def test_terminal_3d_failure_is_reported_once_without_relaunch_or_sleep(self):
        job = dict(id=str(uuid4()),project=str(uuid4()),kind="produce",channel=self.channel,language="tr",
                   topic="3B yörünge", options=dict(style="auto",genre="factual",target_seconds=15))
        self.agent.set_cloud_codex(True)
        failure = dict(state="failed",stage="Denetim",progress=24,error="Yön görünmüyor")
        state,_ = self.agent.job_paths(job)
        def finish():
            client.write_local(state/"status.json",json.dumps(failure).encode())
            return 1
        with (patch.object(self.agent, "production_environment",return_value={}),
              patch.object(self.agent, "python",return_value="python"),
              patch.object(self.agent, "send") as report,
              patch.object(self.agent.stop,"wait",return_value=True) as sleep,
              patch.object(client.subprocess, "Popen") as start):
            start.return_value.poll.side_effect = finish
            start.return_value.returncode = 1
            self.agent.execute(job)
            self.assertEqual(start.call_args.kwargs["env"]["CUETOCUT_EXTERNAL_EDITOR"],"codex")
            start.assert_called_once()
            sleep.assert_not_called()
            report.assert_called_once()
            self.assertEqual(report.call_args.args[2]["error"],failure["error"])
            self.assertIn("timing",report.call_args.args[2])

    def test_cloud_job_cannot_enable_a_remote_editor(self):
        with patch.object(director, "plan", return_value=self.guide):
            job = self.queue()
        class Launched(Exception):
            pass
        for local in (False, True):
            with (patch.object(self.agent, "production_environment",
                               return_value={"CUETOCUT_EXTERNAL_EDITOR":"untrusted"}),
                  patch.object(self.agent, "python", return_value="python"),
                  patch.object(client.subprocess, "Popen",side_effect=Launched) as start,
                  self.assertRaises(Launched)):
                self.agent.execute(job, local_job=local)
            env = start.call_args.kwargs["env"]
            self.assertEqual(env.get("CUETOCUT_EXTERNAL_EDITOR"), "codex" if local else None)
            if local:
                self.assertEqual(env["STUDIO_TR_VOICE"],"ema")
                record = json.loads((self.agent.job_paths(job)[0]/"job.json").read_text(encoding="utf-8"))
                self.assertTrue(record["sources_only"])
                self.assertFalse(record.get("existing_only"))

    def test_only_named_preview_is_visible_to_cli_and_failure_cannot_fall_back(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        preview = folder / "secret-filename.jpg"
        preview.write_bytes(b"picture")
        def cli(command, **kw):
            self.assertTrue(any(arg.startswith("--image=") for arg in command))
            self.assertNotIn("secret-filename", str(command))
            self.assertNotIn("ANTHROPIC_API_KEY", kw["env"])
            self.assertEqual((kw["cwd"]/"frame-0.jpg").read_bytes(), b"picture")
            self.assertIn("read-only",command)
            self.assertNotIn("my question",str(command))
            (kw["cwd"]/"plan.json").write_text('{"visible":true}')
            return type("Reply", (), {"returncode": 0})()
        schema = providers.obj(visible={"type":"boolean"})
        with (patch.object(providers,"ollama",side_effect=AssertionError),
              patch.dict(os.environ, ANTHROPIC_API_KEY="private"),
              patch.object(director.shutil,"which",return_value="codex"),
              patch.object(director.subprocess,"run",side_effect=cli)):
            self.assertEqual(providers.generate("codex","my question",schema,[preview]),dict(visible=True))
            with patch.object(director,"codex_json",side_effect=ValueError("quota")), self.assertRaises(
                    providers.ProviderUnavailable):
                providers.generate("codex","question",schema)

    def test_bad_evidence_cannot_reach_the_editor(self):
        schema = providers.obj(shots={**providers.array(providers.obj(
            frame={"type":"integer","minimum":1,"maximum":9},
            result={"type":"string","enum":["seen","uncertain"]}, score={"type":"number"})), "minItems":1})
        valid = dict(frame=1,result="seen",score=.5)
        self.assertTrue(providers.matches_schema(dict(shots=[valid]),schema))
        for row in [{},dict(valid,frame=True),dict(valid,frame=10),dict(valid,score=float("nan")),
                    dict(valid,result="approved"),dict(valid,extra=True)]:
            with patch.object(director,"codex_json",return_value={"shots":[row]}), self.assertRaises(
                    providers.IncompleteReply):
                providers.generate("codex","inspect",schema)
