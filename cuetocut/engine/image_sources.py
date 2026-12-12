"""Read per-photo reuse terms from the publisher's own structured image metadata."""

import json
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urldefrag, urljoin, urlsplit

from . import primary_sources, research

SCHEMA = {"https://schema.org", "https://schema.org/", "http://schema.org", "http://schema.org/"}


class ImageMarkup(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.images = {}
        self.records = []
        self.script = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script" and (values.get("type") or "").casefold() == "application/ld+json":
            self.script = []
        if tag == "img":
            for field in ("src", "data-src"):
                if src := values.get(field):
                    self.images[self.absolute(src)] = values.get("alt") or ""
        if tag == "meta" and values.get("property") in {"og:image", "og:image:secure_url"}:
            if src := values.get("content"):
                self.images.setdefault(self.absolute(src), "")

    def absolute(self, value):
        return urldefrag(urljoin(self.url, value))[0]

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)

    def handle_endtag(self, tag):
        if tag != "script" or self.script is None:
            return
        try:
            self.records.append(json.loads("".join(self.script)))
        except (ValueError, RecursionError):
            pass
        self.script = None


def image_objects(records):
    pending = [(record, False) for record in records]
    while pending:
        entry, schema_context = pending.pop()
        if isinstance(entry, list):
            pending.extend((item, schema_context) for item in entry)
        elif isinstance(entry, dict):
            context = entry.get("@context")
            if context:
                values = context if isinstance(context, list) else [context]
                schema_context = any(isinstance(value, str) and value in SCHEMA for value in values)
            kind = entry.get("@type")
            types = kind if isinstance(kind, list) else [kind]
            if ("https://schema.org/ImageObject" in types or "http://schema.org/ImageObject" in types
                    or (schema_context and "ImageObject" in types)):
                yield entry
            pending.extend((item, schema_context) for key, item in entry.items()
                           if key != "@context" and isinstance(item, (dict, list)))


def string(value):
    return research.plain(value) if isinstance(value, str) else ""


def same_site(page_url, image_url):
    page = urlsplit(page_url)
    image = urlsplit(image_url)
    base = (page.hostname or "").removeprefix("www.")
    return bool(
        base and image.hostname and image.scheme == "https" and image.netloc == image.hostname
        and (image.hostname == base or image.hostname.endswith("." + base))
    )


def photos_from_page(page_url):
    url, headers, data = primary_sources.read_public(page_url, "text/html,application/xhtml+xml", 4_000_000)
    if headers.get_content_type() not in {"text/html", "application/xhtml+xml"}:
        return []
    parser = ImageMarkup(url)
    parser.feed(data.decode(headers.get_content_charset() or "utf-8", errors="replace"))
    parser.close()
    records = {}
    for photo in image_objects(parser.records):
        value = photo.get("contentUrl")
        if not isinstance(value, str):
            continue
        image = parser.absolute(value)
        if image not in parser.images or not same_site(url, image):
            continue
        records.setdefault(image, []).append(photo)
    assets = []
    for image, declarations in records.items():
        licenses = {research.reuse_license(photo.get("license")) for photo in declarations if photo.get("license")}
        if len(licenses) != 1 or None in licenses:
            continue
        label, license_url = licenses.pop()
        for photo in declarations:
            creator = photo.get("creator")
            artist = string(creator.get("name") if isinstance(creator, dict) else creator) or string(photo.get("creditText"))
            title = string(photo.get("name")) or string(photo.get("caption")) or string(parser.images[image])
            if not title or (label.startswith("CC BY") and not artist):
                continue
            assets.append({
                "title": title[:200], "description": string(photo.get("description"))[:1100],
                "artist": artist[:900], "license": label, "license_url": license_url,
                "source": url, "download": image, "media_type": "photo",
                "license_proof": "publisher_image_object", "changes": "Cropped and scaled for vertical video.",
            })
            break
    return assets


def web_photos(links, *, required_files=None):
    from concurrent.futures import ThreadPoolExecutor

    assets, unavailable = [], 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = {link: pool.submit(photos_from_page, link) for link in links}
        for link, result in results.items():
            try:
                found = result.result()
            except (OSError, ValueError, HTTPException, LookupError):
                unavailable += 1
                continue
            if required_files is not None:
                found = [asset for asset in found if asset["download"] in required_files[link]]
            assets.extend(found[:4])
    return assets, {"checked": len(links) - unavailable, "unavailable": unavailable, "eligible": len(assets)}
