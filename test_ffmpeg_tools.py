import io
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

if __package__:
    from . import ffmpeg_tools as tools
    from . import setup_download
else:
    import ffmpeg_tools as tools
    import setup_download


class VideoToolsInstallTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        payload = io.BytesIO()
        with ZipFile(payload, "w") as archive:
            for name in tools.FILES:
                archive.writestr(f"{tools.BUILD}/{name}", name)
            archive.writestr(f"{tools.BUILD}/bin/ffplay.exe", "not used by CueToCut")
        self.data = payload.getvalue()
        self.enterContext(patch.object(tools, "DOWNLOAD_BYTES", len(self.data)))
        self.enterContext(patch.object(tools, "DOWNLOAD_SHA256", sha256(self.data).hexdigest()))
        self.progress = Mock()
        self.stopped = Mock(return_value=False)

    def partial_path(self):
        return self.root / "video-tools" / f".{tools.BUILD}-{tools.DOWNLOAD_SHA256[:12]}.part"

    def range_response(self, offset, *, content_range=None):
        response = io.BytesIO(self.data[offset:])
        response.status = 206
        response.headers = {"Content-Range": content_range or f"bytes {offset}-{len(self.data) - 1}/{len(self.data)}"}
        return response

    def test_installs_and_reuses_the_verified_tools(self):
        with patch.object(setup_download, "urlopen", return_value=io.BytesIO(self.data)) as download:
            folder = tools.install_video_tools(self.root, self.progress, self.stopped)
            self.assertEqual(tools.install_video_tools(self.root, self.progress, self.stopped), folder)
        download.assert_called_once_with(tools.DOWNLOAD_URL, timeout=25)
        self.assertEqual({str(path.relative_to(folder.parent).as_posix()) for path in folder.parent.rglob("*") if path.is_file()},
                         set(tools.FILES))
        self.assertEqual({path.name for path in folder.parent.parent.iterdir()}, {tools.BUILD, "worker.lock"})
        self.progress.assert_called_with(len(self.data), len(self.data), True)

    def test_invalid_download_preserves_the_existing_preference_and_clears_the_invalid_archive(self):
        preference = self.root / "video-tools.json"
        preference.write_text('"existing"', encoding="utf-8")
        for data in (bytes(len(self.data)), self.data + b"x"):
            with self.subTest(size=len(data)), patch.object(setup_download, "urlopen", return_value=io.BytesIO(data)):
                with self.assertRaisesRegex(tools.VideoToolsError, "doğrulanamadı"):
                    tools.install_video_tools(self.root, self.progress, self.stopped)
            self.assertEqual({path.name for path in (self.root / "video-tools").iterdir()}, {"worker.lock"})
            self.assertEqual(preference.read_text(encoding="utf-8"), '"existing"')

    def test_download_resumes_on_the_same_disk_after_the_connection_stops(self):
        offset = len(self.data) // 2
        with patch.object(setup_download, "urlopen", return_value=io.BytesIO(self.data[:offset])):
            with self.assertRaisesRegex(tools.VideoToolsError, "yarım kaldı"):
                tools.install_video_tools(self.root, self.progress, self.stopped)
        self.assertEqual(self.partial_path().read_bytes(), self.data[:offset])
        self.assertIsNone(tools.installed_video_tools(self.root))
        with patch.object(setup_download, "urlopen", return_value=self.range_response(offset)) as download:
            tools.install_video_tools(self.root, self.progress, self.stopped)
        self.assertEqual(download.call_args.args[0].get_header("Range"), f"bytes={offset}-")
        self.progress.assert_any_call(offset, len(self.data), False)
        self.assertFalse(self.partial_path().exists())
        self.assertIsNotNone(tools.installed_video_tools(self.root))

    def test_cancelled_download_rejects_wrong_range_and_accepts_a_full_response(self):
        offset = len(self.data) // 2

        def stop_after_progress(done, _size, _checking):
            if done:
                self.stopped.return_value = True

        with patch.object(setup_download, "urlopen", return_value=io.BytesIO(self.data[:offset])):
            with self.assertRaisesRegex(tools.VideoToolsError, "durduruldu"):
                tools.install_video_tools(self.root, stop_after_progress, self.stopped)
        self.stopped.return_value = False
        self.assertEqual(self.partial_path().read_bytes(), self.data[:offset])
        with patch.object(setup_download, "urlopen", return_value=self.range_response(offset, content_range="bytes 0-1/2")):
            with self.assertRaisesRegex(tools.VideoToolsError, "kaldığı yerden"):
                tools.install_video_tools(self.root, self.progress, self.stopped)
        self.assertEqual(self.partial_path().read_bytes(), self.data[:offset])
        full = io.BytesIO(self.data)
        full.status = 200
        with patch.object(setup_download, "urlopen", return_value=full):
            tools.install_video_tools(self.root, self.progress, self.stopped)
        self.assertFalse(self.partial_path().exists())
        self.assertIsNotNone(tools.installed_video_tools(self.root))

    def test_checks_disk_space_and_cancels_without_installing(self):
        with (patch.object(setup_download, "urlopen", return_value=io.BytesIO(self.data)) as download,
              patch.object(tools.shutil, "disk_usage", return_value=Mock(free=0))):
            with self.assertRaisesRegex(tools.VideoToolsError, "boş yer"):
                tools.install_video_tools(self.root, self.progress, self.stopped)
        download.assert_not_called()
        self.stopped.side_effect = [False, False, True]
        with patch.object(setup_download, "urlopen", return_value=io.BytesIO(self.data)):
            with self.assertRaisesRegex(tools.VideoToolsError, "durduruldu"):
                tools.install_video_tools(self.root, self.progress, self.stopped)
        self.assertEqual({path.name for path in (self.root / "video-tools").iterdir()}, {"worker.lock"})
