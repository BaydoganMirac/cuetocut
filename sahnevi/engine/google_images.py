"""Google Images discovery via the configured Serper API. The publisher still supplies rights."""

import json
import os
from http.client import HTTPSConnection, HTTPException
from urllib.parse import urldefrag, urlsplit

from . import image_sources, research


def fetch_results(term, key):
    connection = HTTPSConnection("google.serper.dev", timeout=12)
    try:
        connection.request(
            "POST", "/images",
            body=json.dumps({"q": term[:140], "num": 10, "tbs": "il:cl"}).encode(),
            headers={"X-API-KEY": key, "Content-Type": "application/json", "Accept": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise OSError("Google Görseller arama sağlayıcısı yanıt vermedi.")
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("Google Görseller yanıtı okuma sınırını aştı.")
        data = json.loads(raw)
        records = data.get("images") if isinstance(data, dict) else None
        if not isinstance(records, list):
            raise ValueError("Google Görseller geçerli bir sonuç listesi döndürmedi.")
        return records[:10]
    finally:
        connection.close()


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
    key = os.environ.get("STUDIO_GOOGLE_IMAGES_SERPER_KEY", "").strip()
    if not key:
        return [], {"state": "not_configured"}
    try:
        records = fetch_results(term, key)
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
