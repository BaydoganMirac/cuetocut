"""Google Images discovery via the configured Serper API. The publisher still supplies rights."""

import os
import re
from http.client import HTTPException
from urllib.parse import unquote, urldefrag, urlsplit

from . import image_sources, research, source_api


COMMONS_IMAGE_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
COMMONS_UPLOAD_PATH = re.compile(
    r"/wikipedia/commons/(?:(thumb)/)?([0-9a-f]/[0-9a-f]{2})/"
    r"([^/|?#<>\[\]{}\x00-\x1f]{1,240}\.(?i:jpe?g|png))(?:/([^/]+))?"
)


def source_url(value):
    if not isinstance(value, str) or len(value) > 1500:
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    host = parsed.hostname
    if parsed.scheme != "https" or not host or "." not in host or parsed.netloc != host:
        return None
    if any(host == domain or host.endswith("." + domain)
           for domain in ("google.com", "googleusercontent.com", "gstatic.com", "serper.dev")):
        return None
    return urldefrag(value)[0]


def commons_original_path(url):
    if not source_url(url):
        return None
    parsed = urlsplit(url)
    if parsed.netloc not in COMMONS_IMAGE_HOSTS:
        return None
    try:
        path = unquote(parsed.path, errors="strict")
    except UnicodeError:
        return None
    match = COMMONS_UPLOAD_PATH.fullmatch(path)
    if not match:
        return None
    thumb, folder, filename, variant = match.groups()
    if thumb and not re.fullmatch(r"[1-9]\d{0,4}px-" + re.escape(filename), variant or ""):
        return None
    if bool(thumb) != bool(variant):
        return None
    return f"/wikipedia/commons/{folder}/{filename}"


def commons_photos(originals):
    if not originals:
        return []
    filenames = dict.fromkeys(path.rsplit("/", 1)[1].replace("_", " ") for path in originals)
    titles = "|".join("File:" + filename for filename in filenames)
    pages = research.query("commons.wikimedia.org", titles=titles, fresh=True, **research.COMMONS_INFO)
    verified = [page for page in pages
                if commons_original_path((page.get("imageinfo") or [{}])[0].get("url")) in originals]
    return research.commons_media(verified)


def discover(term):
    key = os.environ.get(source_api.KEY_ENV["google_images"], "").strip()
    if not key:
        return [], {"state": "not_configured"}
    try:
        records = source_api.search_images(term, key)
    except source_api.SourceAccessError as error:
        return [], {"state": error.state}
    except (OSError, ValueError, HTTPException):
        return [], {"state": "unavailable"}
    commons_uploads = {}
    catalogs = []
    web = {}
    for result in records:
        if not isinstance(result, dict):
            continue
        page, image = (source_url(result.get(field)) for field in ("link", "imageUrl"))
        if not image:
            continue
        if urlsplit(image).hostname in COMMONS_IMAGE_HOSTS:
            if original := commons_original_path(image):
                commons_uploads[original] = None
            continue
        if not page or page.startswith("https://commons.wikimedia.org/"):
            continue
        if page.startswith(("https://www.flickr.com/photos/", "https://m.flickr.com/photos/")):
            catalogs.append(page)
        else:
            web.setdefault(page, set()).add(image)
    missing_commons = False
    try:
        commons = commons_photos(commons_uploads)
    except (OSError, ValueError, HTTPException):
        commons, missing_commons = [], True
    recorded, missing_catalog = research.resolve_media_leads(catalogs, fresh=True)
    photos, coverage = image_sources.web_photos(web, required_files=web)
    assets = [*commons, *recorded, *photos]
    return assets, {
        "state": "partial" if missing_commons or missing_catalog or coverage["unavailable"] else "checked",
        "pages": len(commons_uploads) + len(set(catalogs) | web.keys()),
        "eligible": len(assets),
    }
