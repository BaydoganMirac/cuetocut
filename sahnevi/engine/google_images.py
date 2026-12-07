"""Google Images discovery via the configured Serper API. The publisher still supplies rights."""

import os
from http.client import HTTPException
from urllib.parse import urldefrag, urlsplit

from . import image_sources, research, source_api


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
    catalogs = []
    web = {}
    for result in records:
        if not isinstance(result, dict):
            continue
        page, image = (source_url(result.get(field)) for field in ("link", "imageUrl"))
        if not page or not image:
            continue
        if page.startswith(("https://commons.wikimedia.org/", "https://www.flickr.com/photos/",
                            "https://m.flickr.com/photos/")):
            catalogs.append(page)
        else:
            web.setdefault(page, set()).add(image)
    recorded, missing_catalog = research.resolve_media_leads(catalogs, fresh=True)
    photos, coverage = image_sources.web_photos(web, required_files=web)
    assets = [*recorded, *photos]
    return assets, {
        "state": "partial" if missing_catalog or coverage["unavailable"] else "checked",
        "pages": len(set(catalogs) | web.keys()),
        "eligible": len(assets),
    }
