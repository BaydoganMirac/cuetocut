"""Optional local React renderer. The director supplies data, never an entry point or JSX."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import hyperframes

VERSION = "4.0.551"
ENV = "CUETOCUT_REMOTION_ROOT"
FILES = ("package.json", "package-lock.json", "src/index.jsx", "run.cjs")
BUNDLED = Path(__file__).parent / "assets" / "remotion"
CACHE_TAG = "-remotion-" + VERSION + "-v1"


def installed(root, bundled=BUNDLED):
    try:
        for name in FILES:
            if (root / name).read_bytes().replace(b"\r\n", b"\n") != (bundled / name).read_bytes().replace(b"\r\n", b"\n"):
                return False
        versions = json.loads((bundled / "package.json").read_bytes())["dependencies"]
        return all(json.loads((root / "node_modules" / name / "package.json").read_bytes())["version"] == version
                   for name, version in versions.items())
    except (OSError, ValueError, TypeError, KeyError):
        return False


def environment():
    return {**hyperframes.environment(), "REMOTION_DISABLE_TELEMETRY": "1", "CI": "1"}


def install(root, bundled=BUNDLED):
    node = shutil.which("node")
    if not node or not hyperframes.browser():
        raise ValueError("Remotion için Node.js ve Chrome veya Edge gerekiyor.")
    if installed(root, bundled):
        return
    if root.exists():
        raise ValueError("Bu klasörde uyumlu bir CueToCut Remotion kurulumu bulunamadı. Mevcut dosyalar korundu.")
    npm = Path(node).parent / "node_modules/npm/bin/npm-cli.js"
    if not npm.is_file():
        raise ValueError("Node.js ile birlikte npm kurulmalı.")
    root.parent.mkdir(exist_ok=True, parents=True)
    if any(shutil.disk_usage(p).free < 1024**3 for p in (root.parent, tempfile.gettempdir())):
        raise ValueError("Remotion için kurulum ve geçici dosya disklerinde en az 1 GB boş alan gerekiyor.")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix="ctc-remotion-") as tmp:
        stage = Path(tmp) / "project"
        (stage / "src").mkdir(parents=True)
        for name in FILES:
            shutil.copyfile(bundled / name, stage / name)
        result = subprocess.run([node, str(npm), "ci", "--ignore-scripts", "--no-audit", "--no-fund",
                                 "--cache", str(stage / "npm-cache")],
                                cwd=stage, env=environment(), capture_output=True, timeout=600,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode or not installed(stage, bundled):
            raise ValueError("Remotion kurulamadı. npm, internet bağlantısı ve disk alanını denetle.")
        stage.rename(root)


def props(design, palette, fps):
    colors = {design["background"], *(layer["color"] for layer in design["layers"])}
    if any(not re.fullmatch("[0-9A-Fa-f]{6}", palette.get(color, "")) for color in colors):
        raise ValueError("Remotion renkleri geçersiz.")
    # Project onto the local component's schema. Keep unrelated plan data outside Chromium.
    layers = []
    for item in design["layers"]:
        points = {k: [dict(x=p["x"], y=p["y"]) for p in item[k]] for k in ("points", "end_points")}
        layers.append(dict(shape=item["shape"], phase=item.get("phase", "action"), color=item["color"],
                           text=item["text"] if item["shape"] == "label" else "", **points))
    return dict(design=dict(layers=layers, background=design["background"], ending=design["ending"]),
                colors={key: palette[key] for key in sorted(colors)}, fps=fps, frames=4 * fps, preview=False)


def render(root, design, palette, target, fps):
    from .media import media_scratch
    node, browser = shutil.which("node"), hyperframes.browser()
    if not node or not browser or not installed(root):
        raise ValueError("Remotion projesi, Node.js veya tarayıcı hazır değil.")
    data = json.dumps(props(design, palette, fps), allow_nan=False).encode()
    env = environment()

    def run(command, timeout, stdin=None):
        result = subprocess.run(command, cwd=root, env=env, input=stdin, capture_output=True, timeout=timeout,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8", "replace")[-800:] or "Remotion adımı başarısız.")
        return result.stdout

    with media_scratch(target.parent, reserve=110) as tmp:
        output = Path(tmp).resolve() / "output.mp4"
        run([node, "run.cjs", str(output), browser], 180, data)
        hyperframes.publish(output, target, fps, run)
