"""Discover Commons files linked to an exact Wikidata item."""

import json
import re
from urllib.parse import urlencode

from .research import COMMONS_INFO, commons_media, fetch, query


def wikidata_request(action, **params):
    url = "https://www.wikidata.org/w/api.php?" + urlencode({"action": action, "format": "json", **params})
    data = json.loads(fetch(url))
    if not isinstance(data, dict) or "error" in data:
        raise OSError("Wikidata arama isteğini tamamlayamadı.")
    return data


def normalize(value):
    return " ".join(value.split()).casefold() if isinstance(value, str) else ""


def media_claims(claims, key):
    usable = []
    for claim in claims.get(key, []):
        rank = claim.get("rank")
        value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if rank in {"preferred", "normal"} and isinstance(value, str) and 0 < len(value) <= 240:
            if not re.search(r"[|<>\[\]{}\x00-\x1f]", value):
                usable.append((rank, value))
    preferred = any(rank == "preferred" for rank, _ in usable)
    return list(dict.fromkeys(value for rank, value in usable if not preferred or rank == "preferred"))


def exact_claims(term, language):
    """Only accept an unambiguous label or alias."""
    label = normalize(term)
    if not label:
        return {}
    for locale in dict.fromkeys(("tr" if language == "tr" else "en", "en")):
        response = wikidata_request("wbsearchentities", language=locale, search=term[:140], limit=5, type="item")
        rows = response.get("search")
        if not isinstance(rows, list):
            raise ValueError("Wikidata geçerli bir sonuç listesi döndürmedi.")
        items = {row["id"] for row in rows if isinstance(row, dict) and re.fullmatch(r"Q[1-9]\d{0,11}", str(row.get("id")))
                 and label in {normalize(row.get("label")), normalize((row.get("match") or {}).get("text"))}}
        if items:
            break
    if len(items) != 1:
        return {}

    item = next(iter(items))
    data = wikidata_request("wbgetentities", ids=item, props="claims")
    return data.get("entities", {}).get(item, {}).get("claims", {})


def publisher_sites(terms, language):
    """Follow the official website or the listed manufacturer's website. Neither grants media rights."""
    for term in list(dict.fromkeys(terms))[:2]:
        claims = exact_claims(term, language)
        urls = media_claims(claims, "P856")
        manufacturers = []
        for row in claims.get("P176", []):
            value = row.get("mainsnak", {}).get("datavalue", {}).get("value")
            if (row.get("rank") in {"preferred", "normal"} and isinstance(value, dict)
                    and re.fullmatch(r"Q[1-9]\d{0,11}", str(value.get("id")))):
                manufacturers.append(value["id"])
        if not urls and len(set(manufacturers)) == 1:
            owner = manufacturers[0]
            data = wikidata_request("wbgetentities", ids=owner, props="claims")
            urls = media_claims(data.get("entities", {}).get(owner, {}).get("claims", {}), "P856")
        sites = [url for url in urls if url.startswith("https://")]
        if sites:
            return sites[:2]
    return []


def discover(term, language):
    """Treat the item association as a lead and read rights only from Commons."""
    claims = exact_claims(term, language)
    files = media_claims(claims, "P18")[:4]
    categories = media_claims(claims, "P373")[:1]
    lookups = []
    if files:
        lookups.append({"titles": "|".join(f"File:{file}" for file in files), "redirects": 1})
    if categories:
        category = categories[0].removeprefix("Category:")
        lookups.append({"generator": "categorymembers", "gcmtitle": f"Category:{category}",
                        "gcmnamespace": 6, "gcmtype": "file", "gcmlimit": 8})
    assets = {}
    failure = None
    for lookup in lookups:
        try:
            pages = query("commons.wikimedia.org", **lookup, **COMMONS_INFO)
        except (OSError, ValueError) as error:
            failure = error
            continue
        for asset in commons_media(pages):
            if asset["source"]:
                assets.setdefault(asset["source"], asset)
    if not assets and failure:
        raise failure
    return list(assets.values())
