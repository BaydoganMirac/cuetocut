import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import cuetocut_client as client
from cuetocut.engine import director, providers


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
        self.guide = [dict(narration="Sarkaç yön değiştirir.", opening="Initially still.",
                           action="It swings.", method="pendulum") for _ in range(4)]

    def queue(self, **changes):
        opts = dict(genre="factual", visual_style="technical", mode="hybrid", provider="codex",
                    confirmed_language="tr")
        return self.agent.create_local_job(self.channel, "Sarkaç nasıl çalışır?", 15, **{**opts, **changes})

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

    def test_unsupported_input_stops_before_any_external_call(self):
        with patch.object(director, "plan", side_effect=AssertionError):
            for changes in [dict(genre="fiction"), dict(script="Bunu açma."), dict(confirmed_language="en"),
                            dict(source="local-file.mp4"), dict(provider="unknown"), dict(mode="unknown")]:
                with self.subTest(changes=changes), self.assertRaises(client.CloudError):
                    self.queue(**changes)
        self.assertEqual(self.agent.local_jobs(), [])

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
