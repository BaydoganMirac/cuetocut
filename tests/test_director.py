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
    return {"shots": [dict(narration=line, opening="A paper boat.", action="It floats.", method="video")
                      for line in ("Tekne suya iniyor.", "Kâğıt hemen ıslanıyor.", "Peki nasıl yüzüyor?", "İçi hâlâ kuru.")]}


class DirectorTests(unittest.TestCase):
    def test_extended_durations_keep_full_blender_and_eight_reviewable_shots(self):
        from cuetocut.engine import duration, scene_route
        for seconds, bounds in ((45, (39, 51)), (60, (54, 66))):
            with self.subTest(seconds=seconds):
                options = dict(target_seconds=seconds, genre="factual", style="technical")
                self.assertTrue(scene_route.hybrid_topic(dict(kind="produce", options=options)))
                project = dict(**options, brief="How a turbo works. Fully 3D Blender.")
                scene_route.configure(project, "codex", False, blender=True)
                self.assertTrue(project["construct_scene"])
                self.assertEqual(duration.DURATION_LIMITS[seconds], bounds)
                self.assertEqual(duration.DURATION_CHOICES[duration.duration_index(seconds)], seconds)
                self.assertEqual(len(director.validate({"shots": example()["shots"] * 2}, seconds)), 8)
                self.assertEqual(len(production_runner.script_passages("motor " * 110, seconds)), 8)
                with self.assertRaises(ValueError):
                    director.validate(example(), seconds)
        self.assertIn("45 saniye", client.local_script_error("motor " * 156, 30))
        self.assertIn("60 saniye", client.local_script_error("motorcycle " * 106, 45))
        self.assertIsNone(client.local_script_error("motorcycle " * 106, 60))
        self.assertEqual(client.JOB_HEADERS["X-CueToCut-Extended-Studio"], "1")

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

    def test_local_channel_full_3d_never_defaults_to_ordinary_local_render(self):
        self.channel.update(default_style="full3d", language="en")
        self.assertEqual(client.channel_style(self.channel), "technical")
        with patch.object(director, "plan", side_effect=AssertionError):
            with self.assertRaisesRegex(client.CloudError, "Tam 3D"):
                self.worker.create_local_job(self.channel["id"], "V-twin engines", 45, genre="factual")
        with patch.object(director, "plan", return_value=example()["shots"] * 2) as plan:
            job = self.worker.create_local_job(self.channel["id"], "V-twin engines", 45, genre="factual",
                                               mode="hybrid", provider="codex", confirmed_language="en")
        self.assertEqual(plan.call_args.args[1], "V-twin engines\nFully 3D Blender.")
        self.assertEqual(job["options"]["style"], "technical")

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
            hooks = [dict(angle="story", line="Tekne suya iniyor.", next_line="Kâğıt hemen ıslanıyor."),
                     dict(angle="puzzle", line="Tekne yüzer mi?", next_line="Ya kağıttansa?"),
                     dict(angle="contrast", line="Kâğıt suyu sever mi?", next_line="Bu tekne kâğıttan.")]
            spec = json.loads((kwargs["cwd"] / "schema.json").read_text(encoding="utf-8"))
            payload = dict(hooks=hooks) if "hooks" in spec["properties"] else example()
            (kwargs["cwd"] / "plan.json").write_text(json.dumps(payload), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)
        with (patch.dict(os.environ, {"OPENAI_API_KEY":"private"}),
              patch.object(director.shutil, "which", return_value="codex"),
              patch.object(director.subprocess, "run", side_effect=capture) as execute):
            job = self.create(codex=True)
            self.assertEqual(self.inputs(job)[0]["scene_guide"], example()["shots"])
            self.create(codex=True, draft_id=job["id"])
            self.assertEqual(execute.call_count,2)  # candidate and independent selection, no retry

    def test_explicit_model_is_checked_and_only_cli_metadata_is_recorded(self):
        model = "gpt-6.3-astra"
        receipt = self.root / "calls.jsonl"
        def cli(command, **kwargs):
            (kwargs["cwd"] / "plan.json").write_text('{"ok":true}')
            return subprocess.CompletedProcess(command, 0, stderr=b"model: gpt-6.3-astra\r\nreasoning effort: high\r\nprivate")
        with (patch.object(director, "model_receipt", receipt),
              patch.object(director.shutil,"which",return_value="codex"),
              patch.object(director.subprocess, "run",side_effect=cli) as run):
            director.codex_json("private", {}, model=model, drafting=True)
            command = run.call_args.args[0]
            self.assertEqual(command[command.index("--model")+1], model)
            self.assertIn('model_reasoning_effort="low"',command)
            self.assertEqual(json.loads(receipt.read_text()), dict(model=model, effort="high", design=True, images=0, ok=True))
            with self.assertRaisesRegex(ValueError, "farklı"):
                director.codex_json("private", {}, model="gpt-6.2-sol")
            with self.assertRaises(ValueError):
                director.codex_json("private", {}, model="--not-a-model")
            self.assertEqual(run.call_count,2)
            director.codex_json("private", {}, model="")
            self.assertNotIn("--model", run.call_args.args[0])

    def test_invalid_structure_and_injected_markup_fail_closed(self):
        for changes in [dict(method="shell"), dict(opening="<script>"), dict(action=""), dict(command="echo"),
                        dict(action="https://invalid.example/"), dict(narration="a"*271)]:
            invalid = example()
            invalid["shots"][1].update(changes)
            with self.assertRaises(ValueError):
                director.validate(invalid,15)
        with self.assertRaises(ValueError):
            director.validate(example(),30)

    def test_story_asks_for_short_takes_without_mechanical_footage(self):
        shot = director.schema(4, story=True)["properties"]["shots"]["items"]
        self.assertIn("alternate", shot["required"])
        self.assertIn("result", shot["required"])
        self.assertNotIn("compression", shot["properties"]["method"]["enum"])

    def test_only_known_mechanical_ids_are_offered_for_technical_plans(self):
        take = example()
        take["shots"][0]["method"] = "compression"
        self.assertEqual(director.validate(take, 15)[0]["method"], "compression")
        for catalog in ((), director.technical_takes()):
            schema = director.schema(4, catalog)
            choices = schema["properties"]["shots"]["items"]["properties"]["method"]["enum"]
            self.assertEqual("compression" in choices, bool(catalog))
            self.assertNotIn("shell", choices)
            self.assertEqual("alternate" in schema["properties"]["shots"]["items"]["required"], bool(catalog))
        take["shots"][0]["alternate"] = "<script>"
        with self.assertRaises(ValueError):
            director.validate(take, 15)

    def test_alternate_only_repairs_unchanged_take_and_must_keep_values(self):
        guide = [dict(narration="İki parça döner.", method="v_reveal", alternate="İki parça birlikte döner.")]
        shot = dict(narration=guide[0]["narration"], piston_view="v_reveal", references=["S1"])
        issues = [dict(scene=1, category="narration")]
        def repair():
            return editorial.repair_spoken_lines("ollama", {"shots":[shot]}, "Dönüş", issues,
                                                  [dict(id="S1", excerpt="Two pieces rotate.")], "tr", guide=guide)
        with patch.object(editorial, "generate", return_value={"edits":[]}) as writer:
            self.assertTrue(repair())
            self.assertEqual(shot["narration"], guide[0]["alternate"])
            writer.assert_not_called()
            self.assertFalse(repair())
            writer.assert_called_once()
            shot["narration"] = guide[0]["narration"] = "Dişli 5 tur döner."
            guide[0]["alternate"] = "Dişli 9 tur döner."
            self.assertFalse(repair())
            self.assertEqual(shot["narration"], guide[0]["narration"])

    def test_interrupted_frame_review_retries_once_without_accepting_stale_output(self):
        with tempfile.TemporaryDirectory() as work:
            image = Path(work) / "shot.jpg"
            image.write_bytes(b"review")
            attempts = []
            def invoke(command, **kwargs):
                folder = kwargs["cwd"]
                attempts.append(kwargs["timeout"])
                self.assertEqual((folder/"frame-0.jpg").read_bytes(), b"review")
                output = folder / "plan.json"
                self.assertFalse(output.exists())
                if len(attempts) == 1:
                    output.write_text('{"ok":false}')
                    raise subprocess.TimeoutExpired(command, 150)
                output.write_text('{"ok":true}')
                return subprocess.CompletedProcess(command, 0, stderr=b"")
            with (patch.object(director.shutil, "which", return_value="codex"),
                  patch.object(director.subprocess, "run", side_effect=invoke)):
                answer = director.codex_json("review", {"properties":{"ok":{}}}, [image])
            self.assertEqual(answer, {"ok":True})
            self.assertEqual(attempts, [150,150])
            with (patch.object(director.shutil, "which", return_value="codex"),
                  patch.object(director.subprocess, "run", side_effect=subprocess.TimeoutExpired("codex", 1)) as run):
                for spec,kwargs,n in (({}, {}, 2), ({"properties":{"source":{}}}, {}, 1), ({},{"timeout":2},1)):
                    with self.assertRaises(director.DirectorTimeout):
                        director.codex_json("review", spec, [image], **kwargs)
                    self.assertEqual(run.call_count, n)
                    run.reset_mock()

    def test_provider_failure_does_not_queue_or_downgrade(self):
        with (patch.object(director.shutil, "which", return_value="codex"),
              patch.object(director.subprocess,"run",side_effect=subprocess.TimeoutExpired("codex",1)),
              self.assertRaisesRegex(ValueError,"Taslağın")):
            self.create(codex=True)
        self.assertFalse(self.worker.local_jobs())

    def test_first_story_pass_preserves_action_and_opening_alongside_narration(self):
        project, profile, preferences, *_ = self.inputs(self.create())
        project["scene_guide"] = example()["shots"]
        raw = {"title":"Deniz", "style":"gouache",
               "shots":[dict(visual="Dock", motion="Stationary", visible_result="Stopped",
                             action_cue="Stationary", narration="Kıpırdamıyor.", reference_shot=0,
                             motion_value=2, transition="cut", sound="none") for _ in range(4)]}
        with patch.object(editorial, "generate", return_value=raw):
            shot = editorial.plan("ollama", project, profile, [], preferences)["shots"][0]
        self.assertEqual((shot["visual"], shot["motion"]), ("A paper boat.", "It floats."))
        self.assertEqual(shot["action_cue"], "")
        self.assertNotIn("Stopped", shot.get("visible_result", ""))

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
        def write(footage, ref="S4", visual="A mechanism", cue=""):
            reply = dict(title="İşleyiş", style="technical", shots=[dict(
                footage=footage, visual=visual, motion="It moves", narration="Parça hareket eder.", action_cue=cue,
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
        catalog_line = editorial.STROKE_ACTIONS["compression"]
        restored = write("diagram", visual=catalog_line, cue="compression")
        self.assertEqual(restored["piston_view"], "compression")
        self.assertEqual(restored["action_cue"], "")
        self.assertFalse(write("diagram", visual=catalog_line, cue="intake").get("piston_view"))
        self.assertEqual(write("intake", cue="hareket")["action_cue"], "hareket")
        project["scene_guide"] = example()["shots"]
        guided = write("intake", cue="hareket")
        self.assertEqual(guided["narration"], example()["shots"][0]["narration"])
        self.assertEqual(guided["references"], ["S4"])
        self.assertEqual(guided["action_cue"], "")
        project["scene_guide"][0]["method"] = "compression"
        bound = write("diagram")
        self.assertEqual(bound["piston_view"], "compression")
        self.assertEqual(bound["motion"], editorial.STROKE_ACTIONS["compression"])
        self.assertEqual(bound["narration"], example()["shots"][0]["narration"])
        with self.assertRaisesRegex(ValueError, "doğrulanmış kaynak"):
            write("intake", "S9")
        project.pop("scene_guide")
        project.update(brief="Güneş saati nasıl çalışır?")
        self.assertFalse(write("diagram", visual=catalog_line, cue="compression").get("piston_view"))
        with self.assertRaisesRegex(ValueError, "görüntü kaynağını"):
            write("intake")
        with self.assertRaisesRegex(ValueError, "doğrulanmış kaynak"):
            write("diagram", "S1")
        self.assertEqual(write("diagram")["references"], ["S4"])
        project["brief"] = "Dişliler nasıl çalışır?"
        with patch.object(editorial.spatial, "executable", return_value="blender"):
            self.assertEqual(write("mesh_gears")["spatial_view"], "mesh_gears")
        with patch.object(editorial.spatial, "executable", return_value=None):
            with self.assertRaisesRegex(ValueError, "görüntü kaynağını"):
                write("mesh_gears")

    def test_repair_uses_the_shot_instead_of_repeating_invented_feedback(self):
        story = {"shots": [dict(narration="Reddedilen anlatım.", motion="A spring unwinds.", references=["S1"])]}
        issues = [dict(scene=1, category="narration", detail="Uydurma terim kullan")]
        sources = [dict(id="S1", excerpt="The spring releases its energy.")]
        with patch.object(editorial, "generate", return_value={"edits":[dict(
                scene=1, narration="Yay açılırken enerjisini serbest bırakır.")]}) as writer:
            self.assertTrue(editorial.repair_spoken_lines("ollama", story, "Yay", issues, sources, "tr"))
        prompt = writer.call_args.args[1]
        self.assertIn("A spring unwinds.", prompt)
        self.assertIn("releases its energy", prompt)
        self.assertNotIn("Reddedilen anlatım", prompt)
        self.assertNotIn("Uydurma terim", prompt)

    def test_technical_repair_changes_only_the_reported_line_and_rechecks_values(self):
        project, profile, preferences, *_ = self.inputs(self.create())
        project.update(style="technical", genre="factual", brief="Dişli nasıl çalışır?")
        sources = [dict(id="S1", title="A gear", excerpt="Evidence for the gear"),
                   dict(id="S2", title="Other", excerpt="Unused excerpt")]
        old = dict(title="Dişli", style="technical", shots=[dict(narration="Dişli 5 tur spin eder.",
                   motion="It turns.", references=["S1"], action_cue="spin") for _ in range(4)])
        issues = [dict(scene=2, category="narration", detail="İngilizce terim")]
        def fix(n, line):
            return patch.object(editorial, "generate", return_value={"edits":[dict(scene=n, narration=line)]})
        with fix(2, "Dişli 5 tur döner.") as writer:
            corrected = editorial.plan("ollama", project, profile, sources, preferences,
                                       failures=[json.dumps(issues)], candidate=old)
        writer.assert_called_once()
        self.assertIn("Evidence for the gear", writer.call_args.args[1])
        self.assertNotIn("Unused excerpt", writer.call_args.args[1])
        self.assertEqual(corrected["shots"][1]["action_cue"], "")
        self.assertEqual(corrected["shots"][1]["narration"], "Dişli 5 tur döner.")
        self.assertEqual(corrected["shots"][0], old["shots"][1])
        for scene, replacement in [(2, "Dişli 9 tur döner."), (3, "Dişli 5 tur döner.")]:
            with fix(scene, replacement):
                self.assertFalse(editorial.repair_spoken_lines("ollama",old,project["brief"],issues,sources,"tr"))
        self.assertEqual(old["shots"][1]["action_cue"], "spin")

    def test_technical_review_separates_spoken_text_from_english_production_cues(self):
        shot = dict(narration="Dişli döner.", motion="The gear rotates.", visual="A gear", references=["S1"])
        story = dict(title="Aktarım", shots=[shot])
        with patch.object(editorial, "generate", return_value=dict(passed=True, issues=[], summary="Uygun")) as run:
            editorial.critique("ollama", story, [dict(id="S1",excerpt="The gear turns.")], [])
        prompt = run.call_args.args[1]
        self.assertIn('"spoken_line": "Dişli döner."', prompt)
        self.assertIn('"production_only": {"motion": "The gear rotates."', prompt)
        self.assertEqual(list(run.call_args.args[2]["properties"])[-1], "passed")
        self.assertEqual(run.call_args.kwargs["temperature"], 0)
        self.assertEqual(story["shots"][0]["motion"], "The gear rotates.")

    def test_measured_short_story_gets_one_more_beat(self):
        project, profile, preferences, *_ = self.inputs(self.create())
        draft = dict(title="Tekne", style="gouache", shots=[dict(visual="A boat", narration="Tekne ilerler.",
                     motion="It floats.", reference_shot=0, motion_value=2) for _ in range(4)])
        too_short = "Sesli plan 10.83 sn, hedef 15 sn. Sonucu ayrı bir detay çekiminde göster veya anlatımı genişlet."
        reply = {**draft, "shots":draft["shots"]+[draft["shots"][0].copy()]}
        with patch.object(editorial, "generate", return_value=reply) as writer:
            editorial.plan("ollama",project,profile,[],preferences,failures=[too_short],candidate=draft)
        self.assertEqual(writer.call_args.args[2]["properties"]["shots"]["minItems"], 5)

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
        self.assertEqual([shot["narration"] for shot in result["shots"]],
                         [shot["narration"] for shot in example()["shots"]])

    @unittest.skipUnless(os.environ.get("CUETOCUT_TEST_DIRECTOR") == "1", "Opt-in CLI and Ollama integration")
    def test_local_editor_and_live_cli(self):
        job = self.create(codex=True)
        project, profile, preferences, *_ = self.inputs(job)
        result = editorial.plan("ollama", project, profile, [], preferences)
        self.assertEqual(len(result["shots"]),4)
        self.assertEqual([s["narration"] for s in result["shots"]], [s["narration"] for s in job["scene_guide"]])
