"""The only opt-in live case sends a synthetic topic, never a saved project."""

import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import cuetocut_client as client
import production_runner
from cuetocut.engine import director, editorial


TOPIC = "Bir kâğıt teknenin su birikintisini geçmesi"


def example():
    return {"shots": [dict(narration="Tekne suya iniyor.", opening="A paper boat.", action="It floats.",
                           method="video") for _ in range(4)]}


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.worker = client.JobAgent(client.LocalPlayback(client.Client("http://127.0.0.1:8765"),
                                                           self.root / "index.json"), threading.Event())
        self.channel = dict(id=str(uuid4()), name="Private channel", concept="Never send", language="tr")
        self.worker.channels = [self.channel]
        self.worker.root = Path(__file__).resolve().parents[1]

    def create(self, **options):
        return self.worker.create_local_job(self.channel["id"], TOPIC, 15, visual_style="gouache", **options)

    def inputs(self, job):
        saved = json.loads(self.worker.outbox(job).read_text(encoding="utf-8"))
        self.assertNotIn("scene_guide", saved["options"])
        return production_runner.LocalProduction(saved, self.root, self.root / "state.json").inputs()

    def test_local_queue_does_not_trigger_an_external_call(self):
        with patch.object(director, "plan", side_effect=AssertionError):
            self.assertNotIn("scene_guide", self.create())
            with self.assertRaises(client.CloudError):
                self.create(codex=True, script="Üç kelimelik hazır anlatım")
            with self.assertRaises(client.CloudError):
                self.create(codex=True, confirmed_language="en")

    def test_explicit_cli_call_is_text_only_and_persisted_before_retry(self):
        def capture(command, **kwargs):
            self.assertIn("read-only", command)
            for flag in ("--ephemeral", "--ignore-user-config", "--output-schema"):
                self.assertIn(flag, command)
            self.assertNotIn(TOPIC, command)
            self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
            prompt = kwargs["input"].decode()
            self.assertIn(TOPIC, prompt)
            self.assertNotIn("Never send", prompt)
            self.assertNotIn("Private channel", prompt)
            self.assertNotIn(self.channel["id"], prompt)
            self.assertEqual([p.name for p in kwargs["cwd"].iterdir()], ["schema.json"])
            (kwargs["cwd"] / "plan.json").write_text(json.dumps(example()), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)
        with (patch.dict(os.environ, {"OPENAI_API_KEY":"private"}),
              patch.object(director.shutil, "which", return_value="codex"),
              patch.object(director.subprocess, "run", side_effect=capture) as execute):
            job = self.create(codex=True)
            self.assertEqual(self.inputs(job)[0]["scene_guide"], example()["shots"])
            self.create(codex=True, draft_id=job["id"])
            execute.assert_called_once()

    def test_invalid_structure_and_injected_markup_fail_closed(self):
        for changes in [dict(method="shell"), dict(opening="<script>"), dict(action=""), dict(command="echo"),
                        dict(action="https://invalid.example/"), dict(narration="a"*271)]:
            invalid = example()
            invalid["shots"][1].update(changes)
            with self.assertRaises(ValueError):
                director.validate(invalid,15)
        with self.assertRaises(ValueError):
            director.validate(example(),30)

    def test_provider_failure_does_not_queue_or_downgrade(self):
        with (patch.object(director.shutil, "which", return_value="codex"),
              patch.object(director.subprocess,"run",side_effect=subprocess.TimeoutExpired("codex",1)),
              self.assertRaisesRegex(ValueError,"Taslağın")):
            self.create(codex=True)
        self.assertFalse(self.worker.local_jobs())

    def test_fresh_outline_uses_only_the_original_brief_after_recurring_rejections(self):
        project, profile, preferences, *_ = self.inputs(self.create())
        draft = {"title":"Rejected title", "style":"gouache", "shots":[dict(visual="rejected prop",
                 motion="It floats", narration="Eski cümle", reference_shot=0, motion_value=2,
                 transition="cut", sound="none") for _ in range(4)]}
        fresh = {"title":"New title", "style":"gouache",
                 "shots":[dict(shot, visual="A boat", narration="Yeni cümle") for shot in draft["shots"]]}
        failures = [json.dumps([dict(scene=n, category=category) for n in (1,2)])
                    for category in ("pacing", "continuity", "narration")]
        with patch.object(editorial, "generate", return_value=fresh) as writer:
            result = editorial.plan("ollama", project, profile, [], preferences, failures=failures, candidate=draft)
        self.assertIn(TOPIC, writer.call_args.args[1])
        self.assertNotIn("rejected prop", writer.call_args.args[1])
        self.assertEqual(result["shots"][3]["narration"], "Yeni cümle")
        self.assertEqual(draft["shots"][3]["narration"], "Eski cümle")

    def test_local_technical_footage_follows_the_brief_and_uses_verified_sources(self):
        project, profile, preferences, *_ = self.inputs(self.create())
        project.update(style="technical", genre="factual", brief="Emme zamanında piston nasıl çalışır?")
        sources = [dict(id="S4", title="Cycle", excerpt="An explanation")]
        def write(footage, ref="S4"):
            reply = dict(title="İşleyiş", style="technical", shots=[dict(
                footage=footage, visual="A mechanism", motion="It moves", narration="Parça hareket eder.",
                motion_value=2, transition="cut", sound="none", references=[ref]) for _ in range(4)])
            with patch.object(editorial, "generate", return_value=reply) as writer:
                result = editorial.plan("ollama", project, profile, sources, preferences)
            schema = writer.call_args.args[2]["properties"]["shots"]
            self.assertEqual((schema["minItems"], schema["maxItems"]), (4, 4))
            self.assertEqual(next(iter(schema["items"]["properties"])), "footage")
            return result["shots"][0]
        shot = write("intake")
        with self.assertRaisesRegex(ValueError, "görüntü kaynağını"):
            write("v_exterior")
        self.assertEqual((shot["kind"], shot["piston_view"], shot["asset_number"]), ("diagram", "intake", 0))
        self.assertEqual(shot["motion"], editorial.STROKE_ACTIONS["intake"])
        project.update(brief="Güneş saati nasıl çalışır?")
        with self.assertRaisesRegex(ValueError, "görüntü kaynağını"):
            write("intake")
        with self.assertRaisesRegex(ValueError, "doğrulanmış kaynak"):
            write("diagram", "S1")
        self.assertEqual(write("diagram")["references"], ["S4"])

    def test_local_editor_uses_the_shot_guide(self):
        with patch.object(director, "plan", return_value=example()["shots"]):
            project, profile, preferences, *_ = self.inputs(self.create(codex=True))
        def respond(provider, prompt, schema, images, *, keep_alive):
            self.assertEqual(keep_alive, 30)
            self.assertIn("A paper boat.", prompt)
            self.assertEqual(schema["properties"]["shots"]["maxItems"],4)
            return {"title":"Tekne", "style":"gouache", "shots":[dict(visual="A boat",motion="It floats",
                    narration="Başka metin",reference_shot=0,motion_value=2,transition="cut",sound="none")
                    for _ in range(4)]}
        with patch.object(editorial,"generate",side_effect=respond):
            result = editorial.plan("ollama", project, profile, [], preferences)
        self.assertEqual([shot["narration"] for shot in result["shots"]],["Tekne suya iniyor."]*4)

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_DIRECTOR") == "1", "Opt-in CLI and Ollama integration")
    def test_local_editor_and_live_cli(self):
        job = self.create(codex=True)
        project, profile, preferences, *_ = self.inputs(job)
        result = editorial.plan("ollama", project, profile, [], preferences)
        self.assertEqual(len(result["shots"]),4)
        self.assertEqual([s["narration"] for s in result["shots"]], [s["narration"] for s in job["scene_guide"]])
