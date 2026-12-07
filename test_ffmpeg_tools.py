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

    def test_installs_and_reuses_the_verified_tools(self):
        with patch.object(setup_download, "urlopen", return_value=io.BytesIO(self.data)) as download:
            folder = tools.install_video_tools(self.root, self.progress, self.stopped)
            self.assertEqual(tools.install_video_tools(self.root, self.progress, self.stopped), folder)
        download.assert_called_once_with(tools.DOWNLOAD_URL, timeout=25)
        self.assertEqual({str(path.relative_to(folder.parent).as_posix()) for path in folder.parent.rglob("*") if path.is_file()},
                         set(tools.FILES))
        self.assertEqual(list(folder.parent.parent.iterdir()), [folder.parent])
        self.progress.assert_called_with(len(self.data), len(self.data), True)

    def test_interrupted_or_incorrect_download_leaves_the_existing_preference_and_no_staged_files(self):
        preference = self.root / "video-tools.json"
        preference.write_text('"existing"', encoding="utf-8")
        for data, message in ((self.data[:-1], "yarım kaldı"), (bytes(len(self.data)), "doğrulanamadı"),
                              (self.data + b"x", "doğrulanamadı")):
            with self.subTest(message=message), patch.object(setup_download, "urlopen", return_value=io.BytesIO(data)):
                with self.assertRaisesRegex(tools.VideoToolsError, message):
                    tools.install_video_tools(self.root, self.progress, self.stopped)
            self.assertEqual(list((self.root / "video-tools").iterdir()), [])
            self.assertEqual(preference.read_text(encoding="utf-8"), '"existing"')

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
        self.assertEqual(list((self.root / "video-tools").iterdir()), [])
