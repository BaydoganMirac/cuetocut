"""A timeout can finish a saved edit but cannot authorize a new take or a post."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import cuetocut_client as client
import production_runner as runner
from cuetocut.engine import cut, production
from cuetocut.engine.review_stage import ReviewStage


class FinishWindowTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        stop = threading.Event()
        stop.wait = Mock(return_value=False)
        self.agent = client.JobAgent(client.LocalPlayback(client.Client("http://127.0.0.1:8765"),
                                                         root / "index.json"), stop)
        self.agent.send = Mock()
        self.agent.python = Mock(return_value=sys.executable)
        self.agent.cleanup_visual_job = Mock()
        self.job = dict(id=str(uuid4()), project=str(uuid4()), kind="produce")
        self.state, self.final = self.agent.job_paths(self.job)
        self.checkpoint = self.final.parent.parent / "staging" / self.final.name / "finish.json"
        self.definition = self.state / "job.json"
        self.clock = self.enterContext(patch.object(client.time, "time", return_value=1000.))
        self.start = self.enterContext(patch.object(subprocess, "Popen"))
        self.worker = self.start.return_value
        self.worker.returncode = 0

    def checkpoint_edit(self):
        runner.save(self.checkpoint, {"stage": "mix"})
        runner.save(self.state / "status.json", dict(progress=82, stage="Altyazı", state="running"))

    def finish(self):
        self.final.mkdir(parents=True)
        raw = b"0000ftyp00000000verified mp4"
        (self.final / "video.mp4").write_bytes(raw)
        runner.save(self.final / "receipt.json", {
            "video_sha256": hashlib.sha256(raw).hexdigest(),
            "summary": {"quality_passed": True, "duration_ms": 45000,
                        "publication_copy": {"instagram": "caption"}, "style_sample": {}}
        })

    def test_live_82_percent_edit_finishes_after_deadline_without_a_second_worker(self):
        def poll():
            if self.worker.poll.call_count == 1:
                self.checkpoint_edit()
                self.clock.return_value += client.JOB_LIMIT + 1
                return None
            if self.worker.poll.call_count == 2:
                self.finish()
            return 0
        self.worker.poll.side_effect = poll
        self.agent.execute(self.job)
        self.agent.execute(self.job, result_only=True)
        self.start.assert_called_once()
        self.worker.terminate.assert_not_called()
        for call in self.agent.send.call_args_list:
            self.assertEqual(call.args[:2], ("PUT", self.job["id"]))
            self.assertNotEqual(call.args[2]["state"], "failed")
        done = self.agent.send.call_args.args[2]
        self.assertEqual((done["state"], done["progress"]), ("done", 100))
        self.assertNotIn("publication_copy", done["video"])
        self.assertNotIn("style_sample", done["video"])
        self.assertEqual(done["video"]["duration_ms"], 45000)

    def test_crash_after_cut_reenters_only_finisher_and_never_loops(self):
        self.checkpoint_edit()
        runner.save(self.definition, dict(started=1000., job=self.job, scope=self.agent.scope))
        self.clock.return_value = 100000.
        self.worker.poll.return_value = 1
        self.worker.returncode = 1
        self.agent.execute(self.job)
        self.agent.execute(self.job)
        self.start.assert_called_once()
        self.assertEqual(self.start.call_args.kwargs["env"]["CUETOCUT_FINISH_ONLY"], "1")
        self.assertEqual(self.agent.send.call_args.args[2]["state"], "failed")

    def test_expired_recovery_window_is_not_reset_by_restart(self):
        self.checkpoint_edit()
        runner.save(self.definition, dict(started=1000., job=self.job, scope=self.agent.scope,
                                          finish_started=1000. + client.JOB_LIMIT))
        self.clock.return_value += client.JOB_LIMIT + client.FINISH_SECONDS + 1
        self.agent.execute(self.job)
        self.start.assert_not_called()
        failed = self.agent.send.call_args.args[2]
        self.assertTrue(failed["can_continue"])
        self.assertEqual(failed["timing"]["limit_seconds"], failed["timeout_report"]["limit_seconds"])
        self.assertEqual(failed["stage"], "Süre doldu")

    def test_abrupt_exit_at_layout_retries_once_without_running_production(self):
        first = Mock(returncode=74, poll=Mock(return_value=74))
        second = Mock(returncode=0, poll=Mock(return_value=0))
        def launch(*args, **kwargs):
            if self.start.call_count == 1:
                self.assertNotIn("CUETOCUT_FINISH_ONLY", kwargs["env"])
                self.checkpoint_edit()
                return first
            self.assertEqual(kwargs["env"]["CUETOCUT_FINISH_ONLY"], "1")
            self.finish()
            return second
        self.start.side_effect = launch
        self.agent.execute(self.job)
        self.assertEqual(self.start.call_count, 2)
        self.assertEqual(self.agent.send.call_args.args[2]["state"], "done")

    def test_delayed_receipt_with_extension_is_delivered_in_sync_only_mode(self):
        self.finish()
        self.agent.execute(dict(self.job, extension_seconds=900), result_only=True)
        self.start.assert_not_called()
        result = self.agent.send.call_args.args[2]
        self.assertEqual((result["state"], result["extension_seconds"]), ("done", 900))

    def test_percent_or_an_unverified_file_is_never_a_checkpoint(self):
        runner.save(self.definition, dict(started=1000., job=self.job, scope=self.agent.scope))
        runner.save(self.state / "status.json", dict(progress=82, stage="Altyazı", state="running"))
        self.final.mkdir(parents=True)
        (self.final / "video.mp4").write_bytes(b"partial")
        self.clock.return_value += client.JOB_LIMIT + 1
        self.agent.execute(self.job)
        self.start.assert_not_called()
        self.assertEqual(self.agent.send.call_args.args[2]["stage"], "Süre doldu")


class ReviewStageTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.base / "staging").mkdir()
        self.job = dict(workspace="local", project_id="project", id="job", kind="produce", provider="codex")
        self.local = Mock(job=dict(topic="Turbo", channel="channel", preferences=[{"note": "logo"}]))
        self.local.inputs.return_value = ({}, {}, [], [], None, [])
        self.enterContext(patch.object(production.config, "project_dir", return_value=self.base))
        self.enterContext(patch.dict(os.environ, CUETOCUT_FINISH_ONLY="1"))
        self.stage = ReviewStage(self.base, self.job, self.local)
        self.folder = self.stage.folder
        self.folder.mkdir()
        (self.folder / ".cuetocut-edit").write_text("job")
        self.out = self.folder / "revision"
        self.out.mkdir()
        mix = self.folder / "mix"
        mix.mkdir()
        self.clip, self.voice = mix / "shot.mp4", mix / "voice.wav"
        self.source = self.base / "source.mp4"
        for f in (self.clip, self.voice, self.source):
            f.write_bytes(f.name.encode())
        self.stage.inputs = dict(media=[dict(path=self.source)], audio=None)
        self.timeline = dict(videos=[self.clip], audios=[self.voice], scene_map=[dict(tracks=[])])
        self.stage.ready(self.timeline)

    def export(self):
        for name in ("video.mp4", "captions.srt", "cover.jpg"):
            (self.out / name).write_bytes(name.encode())
        self.stage.rendered(self.out / "video.mp4", {"1": {"risk": "none"}})
        self.stage.assembled([{"number": 1}], {"1": {}}, [{"passed": True}])

    def test_mix_checkpoint_reuses_voice_pictures_and_original_timeline(self):
        self.timeline["scene_map"][0]["tracks"].append({"kind": "effects"})
        self.stage.rendered(self.clip, {"1": {"risk": "none"}})
        stage = ReviewStage(self.base, self.job, self.local)
        with stage.editing(), patch.object(cut, "Voice", side_effect=AssertionError), patch.object(cut, "finish_mix") as mix:
            cut.assemble({}, [], self.out, self.base, "en", None, Mock(), checkpoint=stage)
            self.assertEqual(mix.call_args.kwargs["scene_map"][0]["tracks"], [])
            self.assertEqual(mix.call_args.kwargs["audios"][0].read_bytes(), b"voice.wav")
            self.assertEqual(stage.layout["1"]["risk"], "none")

    def test_final_mp4_survives_worker_restart_and_goes_through_review_only(self):
        self.export()
        self.assertFalse(self.clip.exists())
        def review(job, local, stage, folder, *args, **kwargs):
            self.assertEqual(stage.cut["scenes"], [{"number": 1}])
            self.assertEqual((folder / "revision" / "video.mp4").read_bytes(), b"video.mp4")
            return dict(version=job["id"])
        with patch.object(production, "finish_review", side_effect=review), patch.object(production, "assemble") as assemble:
            self.assertEqual(production.produce(self.job, self.local), dict(version="job"))
            assemble.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_tampering_and_channel_change_block_recovery_without_fallback(self):
        self.export()
        with patch.object(production, "finish_review") as finish:
            self.local.job["channel"] = "changed"
            with self.assertRaises(RuntimeError):
                production.produce(self.job, self.local)
            self.local.job["channel"] = "channel"
            (self.out / "video.mp4").write_bytes(b"wrong.mp4")
            with self.assertRaises(RuntimeError):
                production.produce(self.job, self.local)
            finish.assert_not_called()

    def test_missing_marker_does_not_fall_back_to_script_or_render(self):
        self.stage.record.unlink()
        with self.assertRaisesRegex(RuntimeError, "Yeni çekim başlatılmadı"):
            production.produce(self.job, self.local)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class TimelineIntegrationTests(unittest.TestCase):
    def test_actual_media_survives_layout_and_post_encode_interruptions(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "staging").mkdir()
        image, sound = root / "fixture.png", root / "voice.wav"
        for spec, target in (("color=c=0x426581:s=180x320:d=0.03", image),
                             ("sine=frequency=400:duration=2", sound)):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", spec, str(target)],
                           check=True, timeout=15)
        story = dict(title="", social_caption_layout=True,
                     shots=[dict(narration="Still moving.", sound="none", music="none", motion_value=0)])
        recording = dict(duration=2, groups=[[dict(text="Still moving.", start=0.1, end=1.5)]])
        local = Mock(job=dict(topic="fixture"))
        media = [dict(path=image, video=False)]
        for point in ("layout", "encoded"):
            with self.subTest(point=point):
                job = dict(id=point, workspace="test", project_id="movie", provider="codex")
                base = client.device_path(root)
                stage = ReviewStage(base, job, local)
                stage.inputs = dict(media=media, audio=sound)
                output = stage.folder / "revision"
                def layout(scenes):
                    if point == "layout":
                        raise TimeoutError()
                    return {}
                original = stage.rendered
                def stop_after_encode(video, observations):
                    original(video, observations)
                    raise TimeoutError()
                stage.rendered = stop_after_encode
                with self.assertRaises(TimeoutError), stage.editing():
                    cut.assemble(story, media, output, base, "en", sound, Mock(), recording,
                                 checkpoint=stage, inspect_layout=layout)
                restored = ReviewStage(base, job, local)
                self.assertTrue(restored.resuming)
                with (restored.editing(), patch.object(cut, "Voice", side_effect=AssertionError),
                      patch.object(cut, "render_video", side_effect=AssertionError),
                      patch.object(cut, "ff", wraps=cut.ff) as encode):
                    scenes = cut.assemble(story, media, output, base, "en", sound, Mock(), recording,
                                          checkpoint=restored, inspect_layout=lambda _: {})
                    self.assertEqual(encode.call_count, int(point == "layout"))
                    self.assertEqual(len(scenes), 1)
                    self.assertEqual(cut.digest(output / "video.mp4"), restored.encoded)
                    restored.assembled(scenes, {}, [])
                    self.assertFalse((stage.folder / "mix").exists())
