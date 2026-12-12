"""Archive revision inputs without invoking production or any remote service."""

import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from uuid import uuid4
import zipfile

import archives
from cuetocut.engine.cut import voice_fingerprints


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ws = self.root / "workspaces" / "paired"
        self.project, first, second, comment = (str(uuid4()) for _ in range(4))
        self.base = archives.project_location(self.root, self.ws, self.project)
        self.wav = self.base / "work" / "voice" / ("a" * 64 + ".wav")
        self.wav.parent.mkdir(parents=True)
        self.wav.write_bytes(b"voice")
        self.words = self.wav.with_suffix(".words.json")
        self.words.write_bytes(b"[]")
        self.unused = self.wav.with_name("b" * 64 + ".wav")
        self.unused.write_bytes(b"unused")
        versions = []
        for identifier in (first, second):
            folder = self.base / "versions" / archives.disk_key(identifier)
            folder.mkdir(parents=True)
            (folder / "video.mp4").write_bytes(b"clip")
            self.source = folder / "source-1.jpg"
            self.source.write_bytes(b"image")
            self.scene = dict(number=1, source_file=self.source.name,
                              source_sha256=hashlib.sha256(b"image").hexdigest(),
                              voice_files=voice_fingerprints({1: self.wav}))
            self.proof = folder / "receipt.json"
            self.save_scene()
            versions.append(dict(id=identifier, size=4, details={"scenes": [{"number": 1}]}))
        versions[1].update(base=first, feedback=dict(comments=[comment], locks={"1":"both"}))
        versions[1]["details"]["preserved"] = {"1":"both"}
        self.snapshot = dict(schema_version=1, project=dict(id=self.project, title="Arşiv"), versions=versions,
                             comments=[dict(id=comment, version=first, scene=1, body="Altyazıyı büyüt.")])

    def save_scene(self):
        self.proof.write_text(json.dumps(dict(manifest=dict(scenes=[self.scene]))), encoding="utf8")

    def test_standard_backup_restores_indexed_voice_timing_and_revision(self):
        (self.wav.parent / "unfinished.part").touch()
        (self.base / "work" / "large-cache").touch()
        voices = set()
        expected = archives.check_versions(self.base, self.snapshot, for_archive=True, voices=voices)
        files = archives.archive_stream.media_files(self.base, voices=voices)
        self.assertEqual(set(files) & set((self.base / "work").rglob("*")), {self.wav, self.words})
        stream = io.BytesIO()
        archives.archive_stream.write_bundle(self.base, files, json.dumps(self.snapshot).encode(), stream,
                                             expected_hashes=expected)
        restored = self.root / "other"
        with zipfile.ZipFile(stream) as bundle:
            snapshot, _ = archives.restore_files(bundle, restored, self.project)
        self.assertEqual(snapshot, self.snapshot)
        self.assertEqual((restored / self.wav.relative_to(self.base)).read_bytes(), b"voice")
        archives.check_versions(restored, snapshot)

    def test_tampered_files_of_same_length_never_trigger_upload_or_cleanup(self):
        for path in (self.source, self.wav, self.words):
            original = path.read_bytes()
            with self.subTest(file=path.name):
                path.write_bytes(b"!" * len(original))
                target, confirm = Mock(), Mock()
                with self.assertRaisesRegex(archives.ArchiveError, "sahne kaynağı"):
                    archives.archive_project(self.root, self.ws, self.snapshot, target, free_local=confirm)
                target.run.assert_not_called()
                confirm.assert_not_called()
                self.assertTrue(self.base.exists())
            path.write_bytes(original)

    def test_dangling_or_mismatched_comment_and_lock_stop_restore(self):
        for field, value in [("scene", 2), ("version", self.snapshot["versions"][1]["id"]), ("id", "x")]:
            with self.subTest(field=field):
                note = self.snapshot["comments"][0] | {field:value}
                with self.assertRaisesRegex(archives.ArchiveError, "yorum"):
                    archives.check_versions(self.base, self.snapshot | {"comments":[note]})
        self.snapshot["versions"][1]["feedback"]["locks"] = {}
        with self.assertRaisesRegex(archives.ArchiveError, "yorum"):
            archives.check_versions(self.base, self.snapshot)

    def test_legacy_backups_are_readable_but_missing_source_proof_blocks_cleanup(self):
        del self.scene["source_sha256"]
        self.save_scene()
        archives.check_versions(self.base, self.snapshot)
        with self.assertRaises(archives.ArchiveError):
            archives.check_versions(self.base, self.snapshot, cleanup=True)
        self.proof.unlink()
        with self.assertRaises(archives.ArchiveError):
            archives.check_versions(self.base, self.snapshot, cleanup=True)

    def test_receipt_cannot_add_paths_outside_version_or_speech_directory(self):
        for patch in (dict(source_file="../source-1.jpg"), dict(voice_files={"../secret":"a"*64})):
            with self.subTest(keys=list(patch)):
                original = self.scene
                self.scene = self.scene | patch
                self.save_scene()
                with self.assertRaises(archives.ArchiveError):
                    archives.check_versions(self.base, self.snapshot)
                self.scene = original
