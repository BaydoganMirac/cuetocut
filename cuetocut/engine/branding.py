"""Verify pinned local artwork on the actual encoded files, separately from text review."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from . import channel_studio
from .media import ff, probe


def artwork():
    import cv2
    import numpy as np

    profile = channel_studio.CURRENT.get() or {}
    original = profile.get("logo", b"")
    if not original or hashlib.sha256(original).hexdigest() != profile.get("wordmark_sha256"):
        raise ValueError("Kanalın özgün logo dosyası doğrulanamadı.")
    mark = cv2.imdecode(np.frombuffer(original, np.uint8), cv2.IMREAD_UNCHANGED)
    if mark is None or mark.ndim != 3 or mark.shape[2] != 4 or mark[:, :, 3].max() < 200:
        raise ValueError("Kanal logosu boş veya okunamıyor. Özgün şeffaf PNG gerekli.")
    return mark


def verify_overlay(video, scenes):
    """Compare opaque interior colors with the original at the exact compositor placement."""
    import cv2
    import numpy as np
    from .quality import QualityFailure

    mark = artwork()
    info = next(s for s in probe(video)["streams"] if s["codec_type"] == "video")
    width = info["width"]
    w, h, x, y = channel_studio.placement(width)
    factor = min(w / mark.shape[1], h / mark.shape[0])
    w, h = (2 * max(1, round(n * factor) // 2) for n in (mark.shape[1], mark.shape[0]))
    ref = cv2.resize(mark, (w, h), interpolation=cv2.INTER_AREA)
    mask = ref[:, :, 3] > 220
    if mask.sum() < 12:
        raise ValueError("Kanal logosu çıktıda görünür büyüklükte olmalı.")
    # Sample at half-second intervals, including the first and last frame of every shot.
    frame_count = int(info["nb_frames"])
    from .render import FPS
    edge = {max(0, min(frame_count-1, round(scene[key]*FPS) - int(key == "end")))
            for scene in scenes for key in ("start", "end")}
    step = max(1, FPS // 2)
    selected = sorted(set(range(0, frame_count, step)) | edge)
    every = "+".join(f"eq(n,{i})" for i in sorted(edge))
    select = f"not(mod(n,{step}))" + ("+" + every if every else "")
    raw = ff("-i", video, "-an", "-vf",
             f"select='{select}',crop={w}:{h}:{x}:{y-h//2},format=bgr24",
             "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1")
    if len(raw) != len(selected) * w*h*3:
        raise QualityFailure("Kanal logosunu kontrol etmek için yeterli kare alınamadı.", category="technical")
    images = np.frombuffer(raw, np.uint8).reshape(len(selected), h, w, 3)
    diff = np.abs(images[:, mask].astype(np.int16) - ref[mask, :3])
    errors = np.median(diff.max(axis=2), axis=1)
    if errors.max() > 42:
        number = selected[int(errors.argmax())]
        raise QualityFailure(f"{number/FPS:.2f} sn · Kanal logosu özgün dosyayla eşleşmiyor.",
                             category="technical")


@contextmanager
def reference_sheet(sheet):
    """Supply a separate reference footer without altering the original video or its review sheet."""
    import cv2
    import numpy as np

    mark = artwork()
    grid = cv2.imdecode(np.fromfile(str(sheet), dtype=np.uint8), cv2.IMREAD_COLOR)
    if grid is None:
        raise ValueError("Logo denetimi için video kareleri okunamadı.")
    panel = np.full((174, grid.shape[1], 3), (28, 19, 12), np.uint8)
    ratio = min((panel.shape[1] - 32) / mark.shape[1], 84 / mark.shape[0])
    image = cv2.resize(mark, (max(1, round(mark.shape[1]*ratio)), max(1, round(mark.shape[0]*ratio))))
    alpha = image[:, :, 3:] / 255.
    cell = panel[45:45+len(image), 16:16+image.shape[1]]
    cell[:] = image[:, :, :3]*alpha + cell*(1-alpha)
    lines = ("Reference only / original channel artwork (separate from scene rows)",
             "Pinned PNG SHA256: " + channel_studio.CURRENT.get()["wordmark_sha256"])
    for y, text in zip((26, 155), lines):
        cv2.putText(panel, text, (15, y), cv2.FONT_HERSHEY_SIMPLEX, .49, (240, 239, 234), 1, cv2.LINE_AA)
    with TemporaryDirectory(dir=Path(sheet).parent) as tmp:
        attached = Path(tmp) / "review.jpg"
        attached.write_bytes(cv2.imencode(".jpg", np.vstack((grid, panel)), [cv2.IMWRITE_JPEG_QUALITY, 96])[1].tobytes())
        yield attached
