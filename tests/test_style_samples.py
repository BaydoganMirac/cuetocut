"""Measured examples only. Use mocked clip attributes, never a rendered video."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import cuetocut_client as app
from production_runner import style_sample


class StyleSamples(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.job = dict(channel=str(uuid4()),kind="produce",options=dict(genre="fiction",target_seconds=30))
        self.scene = dict(number=1,start=0,end=3,source_method="generated_video",animated=True)
        self.manifest = dict(story=dict(style="clay"),scenes=[self.scene],visual_observations={"1":{"risk":"none"}})
        self.summary = dict(quality_passed=True,release_checks=dict(action=[],continuity=[],source=[]),
                            scenes=[dict(number=1,start_ms=0,end_ms=3000)])

    def sample(self):
        return style_sample(self.job,self.manifest,self.summary,dict(elapsed_seconds=239))

    def test_no_claim_for_static_risky_or_unmeasured_work(self):
        self.assertEqual(self.sample()["style"],"clay")
        for extra in (dict(animated=False),dict(source_method="upload"),dict(end=.7),dict(flat_reframing=True)):
            with patch.dict(self.scene,extra):
                self.assertIsNone(self.sample())
        with patch.dict(self.manifest["visual_observations"]["1"],risk="unclear"):
            self.assertIsNone(self.sample())
        with patch.dict(self.job,kind="revise"):
            self.assertIsNone(self.sample())
        self.assertIsNone(style_sample(self.job,self.manifest,self.summary,{}))
        self.summary["release_checks"]["source"] = [1]
        self.assertIsNone(self.sample())

    def test_same_channel_target_and_genre_only_with_median_after_three(self):
        for count, elapsed in enumerate([140,99,300],1):
            identifier = str(uuid4())
            key = app.disk_key(identifier)
            job = self.workspace/"jobs"/key
            result = self.workspace/"projects"/key/"versions"/key
            job.mkdir(parents=True)
            result.mkdir(parents=True)
            (job/"job.json").write_text(json.dumps(dict(job=dict(self.job,id=identifier,project=identifier))))
            receipt = dict(summary=dict(self.summary,style_sample=dict(self.sample(),elapsed_seconds=elapsed)),
                           video_sha256="a"*64)
            (result/"receipt.json").write_text(json.dumps(receipt))
            def samples(channel=self.job["channel"],genre="fiction",seconds=30):
                return app.style_history(self.workspace,channel,genre,seconds)
            self.assertFalse(samples())
            original = Path.stat
            with patch.object(Path,"stat",lambda p,*a,**kw:original(p.with_name("receipt.json") if p.name=="video.mp4" else p,*a,**kw)):
                self.assertEqual(samples()["clay"]["estimate"], 140 if count==3 else None)
                self.assertFalse(samples(channel=str(uuid4())))
                self.assertFalse(samples(genre="factual"))
                self.assertFalse(samples(seconds=15))

    def test_clip_is_verified_again_before_open(self):
        path = self.workspace/"placeholder.txt"
        path.write_bytes(b"integrity test only")
        sample = dict(path=path,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(app.verified_style_clip(sample),path)
        path.write_bytes(b"changed")
        with self.assertRaises(app.CloudError):
            app.verified_style_clip(sample)
