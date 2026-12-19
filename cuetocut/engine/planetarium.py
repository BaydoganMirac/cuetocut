"""Optional, source-checked WebGL takes on one shared camera path."""
import base64
import hashlib
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

# Time here is camera-path position, not presentation time. The narrator determines frame counts.
TAKES = {
    "earth_shadow": (0, 3.55, "Close Moon pulls back. Moon moves up into Earth's shadow, turning copper."),
    "solar_edge": (3.55, 7.35, "Push in to Earth's blue limb. A white light ray enters the atmosphere from the left."),
    "blue_scatter": (7.35, 10.65, "Blue light scatters away in many directions while the red component continues."),
    "red_moon": (10.65, 15, "Pull out. The refracted reddish beam reaches the Moon in shadow. Push into the copper disk."),
}
ROOT = "https://assets.science.nasa.gov/content/dam/science/cds/svs/a000000/"
MAPS = {
    "land": ("a002900/a002915/bluemarble-2048.png", "ae6214b078ed0864c96f74bcb10ae3021f6eb116f8059797efe0fa9ea8b89d35",
             "Blue Marble", "NASA GSFC / Reto Stöckli"),
    "stone": ("a004700/a004720/lroc_color_2k.jpg", "f7130a1822681fa7512d7dcfd40db8c10b9ba4f06777910348698260ed7a2170",
              "CGI Moon Kit · LROC", "Ernie Wright / NASA GSFC / Arizona State University"),
}


def offer(topic):
    return bool(re.search(r"\b(?:ay tutulma\w*|kanlı ay|kızıl ay|lunar eclipse\w*|blood moon)\b", topic, re.I))


def guidance():
    return ("\nFor a lunar eclipse the following optional web takes share a single planetarium camera, "
            "ocean palette, left-to-right sun rays and the same textured Earth and Moon. Prefer the "
            "sequence in order with cut joins if the claims match. Use only when supported by the cited "
            "evidence. Describe exactly what each take shows. This is an illustration, not to scale. "
            "Choose another medium if the claim needs different action. "
            + json.dumps({k:v[2] for k,v in TAKES.items()}))


def credits():
    return [dict(title=title, artist=artist, source=ROOT+url, asset_sha256=digest, role="texture",
                 license="NASA image credit", license_url="https://www.nasa.gov/nasa-brand-center/images-and-media/",
                 changes="Küre üzerinde aydınlatılmış yüzey dokusu olarak kullanıldı.")
            for url,digest,title,artist in MAPS.values()]


def texture(root, name):
    url, expected, *_ = MAPS[name]
    folder = Path(root) / "maps"
    folder.mkdir(exist_ok=True)
    dest = folder / expected
    limit = 3 * 1024**2
    if dest.is_file():
        with dest.open("rb") as f:
            data = f.read(limit+1)
    else:
        with urlopen(ROOT+url, timeout=12) as response:
            data = response.read(limit+1)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Yüzey dokusu doğrulanamadı.")
    if not dest.is_file():
        with NamedTemporaryFile(dir=folder, delete=False) as tmp:
            tmp.write(data)
        try:
            Path(tmp.name).replace(dest)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return base64.b64encode(data).decode("ascii")


def camera_ranges(beats):
    """Keep one continuous trajectory when the script describes an event a beat earlier."""
    for shot in beats:
        if shot.get("orbit_take") in TAKES:
            shot["camera_range"] = list(TAKES[shot["orbit_take"]][:2])
    for left, right in zip(beats, beats[1:]):
        pair = left.get("orbit_take"), right.get("orbit_take")
        text = left["narration"]
        if pair == ("solar_edge","blue_scatter") and re.search(r"\b(saçıl|saç[ıae]|dağıl|scatter)", text, re.I):
            boundary = 9.35
        elif pair == ("blue_scatter","red_moon") and re.search(r"\b(gölge|ulaş|reach|shadow)", text, re.I):
            boundary = 12.18
        else:
            continue
        left["camera_range"][1] = right["camera_range"][0] = boundary


def render(host, root, folder, name, frames, language, capture, interval=None):
    source = host.with_name("orbit.js")
    spec = dict(range=interval or TAKES[name][:2], lang=language)
    key = hashlib.sha256(host.read_bytes() + source.read_bytes() +
                         json.dumps([spec, frames, MAPS]).encode()).hexdigest()[:24]
    target = folder / ("orbit-" + key + ".mp4")
    if not target.exists():
        capture(dict(orbit=dict(spec, **{k:texture(root, k) for k in MAPS})), target, frames)
    return target
