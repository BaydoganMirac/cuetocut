"""Fetch and verify the published installer used by the local upgrade test."""

from pathlib import Path
from shutil import copyfileobj
import sys
from urllib.request import urlopen

from cuetocut_client import latest_windows_release, verify_windows_package


if __name__ == "__main__":
    version, destination = sys.argv[1:]
    release = latest_windows_release(portable=False, before=version)
    path = Path(destination)
    output = path.open("xb")
    try:
        with output, urlopen(release.download, timeout=30) as response:
            copyfileobj(response, output)
        verify_windows_package(path, release)
    except BaseException:
        path.unlink()
        raise
    print(f"Verified published installer {release.version} for upgrade to {version}.")
