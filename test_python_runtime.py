import io
import tarfile
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock, patch

if __package__:
    from . import python_runtime as runtime, setup_download
else:
    import python_runtime as runtime
    import setup_download


def package(extra=None):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        files = [f"python/{name}" for name in runtime.REQUIRED_FILES]
        for name in files if extra is None else [*files, extra]:
            content = name.encode()
            entry = tarfile.TarInfo(name)
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
    return data.getvalue()


class InstalledPythonTests(unittest.TestCase):
    def setUp(self):
        self.profile = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.target = self.profile / "python-runtime" / runtime.RUNTIME_NAME
        self.progress = Mock()
        self.stop = Mock(return_value=False)

    def test_installs_verified_runtime_and_reuses_it(self):
        content = package()
        with (patch.object(runtime, "DOWNLOAD_BYTES", len(content)),
              patch.object(runtime, "DOWNLOAD_SHA256", sha256(content).hexdigest()),
              patch.object(setup_download, "urlopen", return_value=io.BytesIO(content)) as download,
              patch.object(runtime.subprocess, "run") as probe):
            self.assertIsNone(runtime.installed_python(self.profile))
            self.assertEqual(runtime.install_python(self.profile, self.progress, self.stop), self.target / "python.exe")
            self.assertEqual(runtime.installed_python(self.profile), self.target / "python.exe")
            self.assertEqual(runtime.install_python(self.profile, self.progress, self.stop), self.target / "python.exe")
        download.assert_called_once_with(runtime.DOWNLOAD_URL, timeout=25)
        probe.assert_called_once()
        self.assertEqual(probe.call_args.args[0][1:3], ["-I", "-c"])
        self.assertEqual(list(self.target.parent.iterdir()), [self.target])

    def test_verified_archive_cannot_escape_staging_directory(self):
        content = package("python/../../outside.txt")
        with (patch.object(runtime, "DOWNLOAD_BYTES", len(content)),
              patch.object(runtime, "DOWNLOAD_SHA256", sha256(content).hexdigest()),
              patch.object(setup_download, "urlopen", return_value=io.BytesIO(content)),
              patch.object(runtime.subprocess, "run") as probe):
            with self.assertRaisesRegex(runtime.PythonRuntimeError, "arşivi açılamadı"):
                runtime.install_python(self.profile, self.progress, self.stop)
        probe.assert_not_called()
        self.assertFalse((self.profile / "outside.txt").exists())
        self.assertIsNone(runtime.installed_python(self.profile))
        self.assertEqual(list(self.target.parent.iterdir()), [])
