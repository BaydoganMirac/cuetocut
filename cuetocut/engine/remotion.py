"""Optional local React renderer. The director supplies data, never an entry point or JSX."""

import json
import hashlib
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


def overlay(root, settings, cache):
    """One short transparent layer. Reuse the installed diagram project without modifying it."""
    from .media import ff, media_scratch, probe, FPS
    palette = {key: settings["palette"][key] for key in ("ink","mint","orange","paper")}
    label, frames, sweep, index, count = (settings[k] for k in ("label", "frames", "sweep", "index", "count"))
    if (not isinstance(label, str) or len(label) > 36 or any(ord(c)<32 for c in label)
            or not all(type(n) is int for n in (frames, sweep, index, count))
            or not 4 <= frames <= 3*FPS or not 0 <= sweep <= min(12,frames)
            or not 1 <= index <= count <= 8 or settings["type"] not in ("title","accent","sweep")
            or not all(re.fullmatch("[a-fA-F0-9]{6}", v) for v in palette.values())):
        raise ValueError("Geçersiz hareketli yazı.")
    props = dict(label=label, frames=frames, fps=FPS, type=settings["type"], palette=palette,
                 index=index, count=count, sweep=sweep)
    data = json.dumps(props, sort_keys=True).encode()
    entry = BUNDLED / "overlay.cjs"
    key = hashlib.sha256(VERSION.encode() + data + entry.read_bytes() +
                         (BUNDLED / "src/overlay.jsx").read_bytes()).hexdigest()
    target = cache / ("overlay-" + key + ".mov")

    def validate(path):
        info = probe(path)["streams"][0]
        if (info["width"], info["height"], info["pix_fmt"], int(info["nb_frames"])) != (720,1280,"rgba",frames):
            raise ValueError("Hareketli yazının kare sayısı veya saydamlığı hatalı.")
        alpha = ff("-i", path, "-vf", "alphaextract,scale=90:160", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1")
        n = 90*160
        if (len(alpha) != frames*n or max(alpha) < 100 or len(set(alpha[i:i+n] for i in range(0,len(alpha),n))) < 3
                or max(alpha[-n:]) > 3 or any(sum(x>64 for x in alpha[i:i+n])>n//4 for i in range(0,len(alpha),n))):
            raise ValueError("Hareketli yazı görünmüyor veya görüntüyü kapatıyor.")

    if target.is_file():
        try:
            validate(target)
            return target
        except (ValueError, RuntimeError, KeyError, IndexError, OSError):
            pass
    node, browser = shutil.which("node"), hyperframes.browser()
    if not node or not browser or not installed(root):
        raise ValueError("Remotion projesini ve tarayıcıyı denetle.")
    with media_scratch(cache, reserve=130) as temp:
        work = Path(temp).resolve()
        process = subprocess.run([node, str(entry.resolve()), str(work), browser], input=data,
                                 cwd=root, env=environment(), capture_output=True, timeout=160,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if process.returncode:
            raise RuntimeError(process.stderr.decode("utf8", "replace")[-800:])
        output = work / "overlay.mov"
        ff("-framerate", str(FPS), "-i", "%d.png", "-c:v", "copy", "overlay.mov", cwd=work)
        validate(output)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as stage:
            partial = Path(stage.name)
        try:
            shutil.copyfile(output, partial)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    return target
