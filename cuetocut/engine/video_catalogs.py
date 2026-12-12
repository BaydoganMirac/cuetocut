"""Discover public video leads and resolve downloadable media at its archive of origin."""

import json
import os
import re
from http.client import HTTPException
from urllib.parse import quote, urlencode, urlsplit

from . import primary_sources, research, source_api


ARCHIVE_ITEM = re.compile(r"https://archive\.org/details/([A-Za-z0-9_][A-Za-z0-9_.-]{0,99})")
YOUTUBE_VIDEO = re.compile(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})")
UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", re.I)
VIDEO_FILE = re.compile(r"^.+\.(?:mp4|webm|ogv)$", re.I)
IMAGE_FILE = re.compile(r"^.+\.(?:jpe?g|png)$", re.I)
CC = "https://creativecommons.org/"
PEERTUBE_LICENSES = {1: ("CC BY 4.0", CC + "licenses/by/4.0/"), 7: ("CC0", CC + "publicdomain/zero/1.0/")}
NETWORK_ERRORS = (OSError, ValueError, HTTPException)


def archive_item(identifier, *, fresh=False):
    record = json.loads(research.fetch("https://archive.org/metadata/" + identifier, fresh=fresh))
    meta = record.get("metadata") or {}
    if meta.get("identifier") != identifier or any(
        str(flag).casefold() in {"1", "true", "yes"}
        for flag in (record.get("is_dark"), meta.get("access-restricted-item"))
    ):
        return None
    licence = research.reuse_license(meta.get("licenseurl"))
    title, artist = (research.plain(meta[key]) if isinstance(meta.get(key), str) else ""
                     for key in ("title", "creator"))
    if not licence or not title or (licence[0].startswith("CC BY") and not artist):
        return None
    media_type = {"movies": "video", "image": "photo"}.get(meta.get("mediatype"))
    if not media_type:
        return None
    pattern = VIDEO_FILE if media_type == "video" else IMAGE_FILE
    files = [file for file in record.get("files", []) if isinstance(file.get("name"), str)
             and "\\" not in file["name"]
             and not any(part in {"", ".", ".."} for part in file["name"].split("/"))
             and str(file.get("private", "")).casefold() not in {"1", "true", "yes"}]
    originals = {file["name"] for file in files if file.get("source") == "original"}
    max_size = (40 if media_type == "video" else 24) * 1024 * 1024
    eligible = [file for file in files if pattern.fullmatch(file["name"])
                and (file["name"] in originals or file.get("original") in originals)
                and str(file.get("size", "")).isdigit() and 0 < int(file["size"]) <= max_size]
    if not eligible:
        return None
    file = max(eligible, key=lambda f: (f["name"] in originals, int(f["size"])))
    description = meta.get("description", "")
    return {"title": title[:200], "artist": artist[:900], "license": licence[0], "license_url": licence[1],
            "description": research.plain(description)[:1100] if isinstance(description, str) else "",
            "source": "https://archive.org/details/" + identifier,
            "download": "https://archive.org/download/" + identifier + "/" + quote(file["name"]),
            "media_type": media_type, "license_proof": "archive_item_metadata",
            "changes": "Excerpted or reframed for vertical video."}


def archive_candidates(aliases, links):
    subjects = list(dict.fromkeys(" ".join(re.findall(r"[\w.-]+", term)[:12]) for term in aliases))
    expression = " OR ".join(f'"{s}"' for s in subjects if s)
    ids = [m[1] for link in links if (m := ARCHIVE_ITEM.fullmatch(link))]
    failed = False
    if expression:
        params = urlencode({"q": f"(mediatype:movies OR mediatype:image) AND ({expression})",
                            "fl[]": "identifier", "rows": 12, "output": "json"})
        try:
            search = json.loads(research.fetch("https://archive.org/advancedsearch.php?" + params))
            ids.extend(item["identifier"] for item in search["response"]["docs"]
                       if isinstance(item.get("identifier"), str))
        except (*NETWORK_ERRORS, KeyError):
            failed = True
    assets = []
    for identifier in list(dict.fromkeys(ids))[:8]:
        if not ARCHIVE_ITEM.fullmatch("https://archive.org/details/" + identifier):
            continue
        try:
            item = archive_item(identifier)
        except NETWORK_ERRORS:
            failed = True
            continue
        if item:
            assets.append(item)
    return assets, failed


def peertube_video(url, identity):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.netloc != parsed.hostname or not UUID.fullmatch(identity):
        return None
    root = f"https://{parsed.hostname}"
    _, headers, raw = primary_sources.read_public(
        root + "/api/v1/videos/" + identity, "application/json", 2_000_000, same_host=True)
    if headers.get_content_type() != "application/json":
        return None
    item = json.loads(raw)
    if (item.get("uuid") != identity or item.get("isLocal") is not True or item.get("isLive")
            or item.get("downloadEnabled") is not True or (item.get("privacy") or {}).get("id") != 1
            or (item.get("aiUsage") or {}).get("id") in {3, 4}):
        return None
    licence = PEERTUBE_LICENSES.get((item.get("licence") or {}).get("id"))
    title = research.plain(item.get("name") or "")
    artist = research.plain((item.get("account") or {}).get("displayName") or "")
    if not licence or not title or (licence[0].startswith("CC BY") and not artist):
        return None
    files = [*item.get("files", []), *(f for p in item.get("streamingPlaylists", []) for f in p.get("files", []))]
    eligible = []
    for file in files:
        target = urlsplit(file.get("fileDownloadUrl") or "")
        if (target.scheme == "https" and target.netloc == parsed.hostname and target.path.startswith("/download/")
                and type(file.get("size")) is int and 0 < file["size"] <= 40 * 1024 * 1024):
            eligible.append(file)
    if not eligible:
        return None
    file = max(eligible, key=lambda f: f["size"])
    return {"title": title[:200], "artist": artist[:900], "license": licence[0], "license_url": licence[1],
            "description": research.plain(item.get("description") or "")[:1100],
            "source": root + "/videos/watch/" + identity, "download": file["fileDownloadUrl"],
            "media_type": "video", "license_proof": "peertube_api",
            "changes": "Excerpted and reframed for vertical video."}


def peertube_candidates(term):
    params = urlencode({"search": term, "count": 20, "nsfw": "false"})
    data = json.loads(research.fetch("https://sepiasearch.org/api/v1/search/videos?" + params))
    keywords = {word for word in re.findall(r"\w{4,}", term.casefold()) if not word.isdecimal()}
    assets, failed = [], False
    short_list = []
    for lead in data["data"]:
        text = " ".join((lead.get("name") or "", lead.get("description") or "")).casefold()
        if (lead.get("licence") or {}).get("id") in PEERTUBE_LICENSES and (
                sum(word in text for word in keywords) >= min(2, len(keywords))):
            short_list.append(lead)
    for lead in short_list[:5]:
        try:
            candidate = peertube_video(lead.get("url") or "", lead.get("uuid") or "")
        except NETWORK_ERRORS:
            failed = True
            continue
        if candidate:
            assets.append(candidate)
    return assets, failed


def youtube_licenses(ids):
    key = os.environ.get(source_api.KEY_ENV["youtube"], "").strip()
    if not key or not ids:
        return {}
    items = source_api.youtube_items("videos", key, part="status", id=",".join(ids), fields="items(id,status(license))")
    return {item["id"]: item["status"]["license"] for item in items}


def youtube_leads(links, matches, *, check_licenses):
    videos = {f"https://www.youtube.com/watch?v={identifier}": identifier for identifier in matches}
    videos.update({url: m[1] for url in links if (m := YOUTUBE_VIDEO.fullmatch(url))})
    licenses = {}
    license_problem = None
    if check_licenses:
        try:
            licenses = youtube_licenses(videos.values())
        except source_api.SourceAccessError as error:
            license_problem = error.state
        except (*NETWORK_ERRORS, KeyError, TypeError):
            license_problem = "unavailable"
    results = []
    for url, identifier in videos.items():
        title = matches.get(identifier)
        if not title:
            params = urlencode({"format": "json", "url": url})
            try:
                item = json.loads(research.fetch("https://www.youtube.com/oembed?" + params))
            except NETWORK_ERRORS:
                continue
            if not isinstance(item, dict) or item.get("type") != "video" or not isinstance(item.get("title"), str):
                continue
            title = item["title"]
        results.append({"url": url, "title": research.plain(title)[:200],
                        "license": licenses.get(identifier, "unverified")})
    return results, license_problem


def youtube_discovery(query, links, web_search):
    key = os.environ.get(source_api.KEY_ENV["youtube"], "").strip()
    matches = {}
    state = "not_configured"
    if key:
        try:
            items = source_api.youtube_items(
                "search", key, part="snippet", q=query[:140], type="video", videoLicense="creativeCommon",
                maxResults=5, fields="items(id/videoId,snippet/title)",
            )
            for item in items[:5]:
                identifier, title = item["id"]["videoId"], item["snippet"]["title"]
                if isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", identifier) and isinstance(title, str) and title:
                    matches[identifier] = title
            state = "discovery"
        except source_api.SourceAccessError as error:
            state = error.state
        except (*NETWORK_ERRORS, KeyError, TypeError):
            state = "unavailable"
    videos, license_problem = youtube_leads(links, matches, check_licenses=state not in source_api.SOURCE_CONNECTION_STATES)
    if license_problem and state == "discovery":
        state = license_problem
    if state == "unavailable" and videos:
        state = "partial"
    elif state == "not_configured" and (web_search or videos):
        state = "discovery"
    return {"name": "YouTube", "state": state, "videos": videos}


def discover(aliases, links, *, web_search):
    """Return production assets separately from watch pages used for discovery."""
    from concurrent.futures import ThreadPoolExecutor

    status = []
    assets = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        catalogs = [("Internet Archive", pool.submit(archive_candidates, aliases, links)),
                    ("PeerTube", pool.submit(peertube_candidates, aliases[0]))]
        youtube = pool.submit(youtube_discovery, aliases[0], links, web_search)
        for name, task in catalogs:
            try:
                found, failed = task.result()
            except (*NETWORK_ERRORS, KeyError):
                found, failed = [], True
            status.append({"name": name, "state": "partial" if failed else "checked", "eligible": len(found)})
            assets.extend(found)
        status.append(youtube.result())
    return assets, status
