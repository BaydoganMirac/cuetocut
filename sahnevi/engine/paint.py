"""Repaint an approved composition in opaque strokes when a gouache redraw still looks photographic."""

import tempfile
from pathlib import Path

from .media import digest


def gouache(source, cache):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    key = digest(source)
    target = cache / f"gouache-strokes-v1-{key}.png"
    if target.exists():
        return target
    image = cv2.imdecode(np.frombuffer(source.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None

    height, width = image.shape[:2]
    rng = np.random.default_rng(int(key[:16], 16))
    # Compress bright reflections and paper whites into the range of a matte pigment.
    base = cv2.bilateralFilter(image, 11, 39, 7)
    base = np.uint8(np.clip(base.astype(np.float32) * .83 + [20, 24, 29], 0, 255))
    canvas = cv2.GaussianBlur(base, (0, 0), 12)
    # A flat brush has an uneven tip. Align its long side with the local contour.
    tip = np.array([(-1, -.35), (-.72, -.87), (.43, -.95), (.98, -.77), (.82, -.23),
                    (1, .11), (.77, .75), (.33, 1.05), (-.71, .89), (-1, .45)])
    for size, threshold in ((10, 0), (5, 12), (2, 17)):
        smooth = cv2.GaussianBlur(base, (0, 0), size * .43)
        grey = cv2.cvtColor(smooth, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx = cv2.Sobel(grey, cv2.CV_32F, 1, 0)
        gy = cv2.Sobel(grey, cv2.CV_32F, 0, 1)
        cross = cv2.GaussianBlur(2 * gx * gy, (0, 0), size * .8)
        difference = cv2.GaussianBlur(gx * gx - gy * gy, (0, 0), size * .8)
        direction = np.arctan2(cross, difference) / 2 + np.pi / 2
        step = max(3, round(size * 1.28))
        centers = [(min(width - 1, x + rng.integers(step)), min(height - 1, y + rng.integers(step)))
                   for y in range(0, height, step) for x in range(0, width, step)]
        rng.shuffle(centers)
        for x, y in centers:
            color = smooth[y, x].astype(float)
            # Smaller marks restore silhouettes and details where the coarse paint lost them.
            if np.max(abs(canvas[y, x].astype(float) - color)) < threshold:
                continue
            angle = direction[y, x] + rng.uniform(-.21, .21)
            pigment = tuple(int(c) for c in np.clip(color + rng.uniform(-6, 6), 0, 255))
            along = np.array([np.cos(angle), np.sin(angle)]) * size * rng.uniform(1.4, 2.6)
            across = np.array([-np.sin(angle), np.cos(angle)]) * size * rng.uniform(.4, .8)
            points = np.array([x, y]) + tip[:, :1] * along + tip[:, 1:] * across
            cv2.fillPoly(canvas, [np.int32(np.rint(points))], pigment, cv2.LINE_AA)
    grain = rng.normal(0, 1.85, (height, width, 1))
    pixels = np.uint8(np.clip(canvas.astype(float) + grain, 0, 255))
    success, png = cv2.imencode(".png", pixels)
    if not success:
        return None
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        file = Path(folder) / "painting.png"
        file.write_bytes(png.tobytes())
        file.replace(target)
    return target
