"""Windows client regression tests without a Cloud service or installed AI models."""

import tempfile
import unittest
from pathlib import Path
from uuid import UUID

if __package__:
    from .cuetocut_client import BLOCK, Client, CloudError, LocalPlayback, disk_key
else:
    from cuetocut_client import BLOCK, Client, CloudError, LocalPlayback, disk_key


class LocalPlaybackTests(unittest.TestCase):
    def test_index_and_seek_without_making_another_media_copy(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        video = root / "original.mp4"
        content = b"\x00\x00\x00\x18ftypisom" + bytes(range(30))
        video.write_bytes(content)
        library = root / "index.json"
        client = Client("http://127.0.0.1:8765")
        playback = LocalPlayback(client, library)
        version, size = playback.index(video)
        self.assertEqual(size, len(content))
        self.assertEqual(playback.index(video), (version, size))
        request = {"version": version, "offset": 4, "length": 8}
        self.assertEqual(LocalPlayback(client, library).read(request), content[4:12])
        self.assertEqual(playback.read({**request, "length": BLOCK + 1}), "missing")
        self.assertEqual(playback.read({**request, "artifact": "../original.mp4"}), "missing")
        self.assertEqual({file.name for file in root.iterdir()}, {"original.mp4", "index.json"})
        video.write_bytes(content + b"x")
        self.assertEqual(playback.read(request), "missing")

    def test_remote_cloud_requires_https(self):
        for address in ("http://example.invalid", "https://user:pass@example.invalid", "https://example.invalid/path"):
            with self.subTest(address=address), self.assertRaises(CloudError):
                Client(address)
        self.assertEqual(Client("https://example.invalid").origin, "https://example.invalid")

    def test_windows_job_paths_use_a_compact_stable_uuid(self):
        value = UUID("bf688154-c213-4eea-b7b5-3d4313a3e6d0")
        key = disk_key(value.hex)
        self.assertRegex(key, r"^[a-zA-Z0-9_-]{22}$")
        self.assertEqual(key, disk_key(str(value)))
