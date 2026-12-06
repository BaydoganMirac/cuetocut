"""Small public catalog requests shared by source setup and production."""

import json
from http.client import HTTPSConnection
from urllib.parse import urlencode


KEY_ENV = {"google_images": "STUDIO_GOOGLE_IMAGES_SERPER_KEY", "youtube": "STUDIO_YOUTUBE_API_KEY"}


class SourceAccessError(OSError):
    pass


def catalog_list(connection, method, path, *, headers, field, body=None):
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise SourceAccessError("Kaynak beklenenden büyük bir yanıt verdi. Daha sonra tekrar dene.")
        try:
            result = json.loads(raw)
        except (UnicodeError, ValueError):
            result = None
        if response.status != 200:
            error = result.get("error") if isinstance(result, dict) else None
            errors = error.get("errors", []) if isinstance(error, dict) else []
            quota = isinstance(errors, list) and any(isinstance(item, dict) and item.get("reason") in (
                "quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"
            ) for item in errors)
            if response.status == 429 or quota:
                raise SourceAccessError("Kaynağın arama sınırına ulaşıldı. Sağlayıcıdaki kotanı kontrol et.")
            if response.status in (400, 401, 403):
                raise SourceAccessError("Kaynak anahtarı kabul etmedi. Anahtarı, izinleri ve kotayı sağlayıcıdan kontrol et.")
            raise SourceAccessError("Kaynak şu anda yanıt vermiyor. Daha sonra tekrar dene.")
        records = result.get(field) if isinstance(result, dict) else None
        if not isinstance(records, list):
            raise SourceAccessError("Kaynak doğrulanabilir bir yanıt vermedi. Daha sonra tekrar dene.")
        return records
    finally:
        connection.close()


def search_images(term, key, *, limit=10):
    return catalog_list(
        HTTPSConnection("google.serper.dev", timeout=12), "POST", "/images",
        body=json.dumps({"q": term[:140], "num": limit, "tbs": "il:cl"}).encode(), field="images",
        headers={"X-API-KEY": key, "Content-Type": "application/json", "Accept": "application/json"},
    )[:limit]


def youtube_items(resource, key, **params):
    return catalog_list(
        HTTPSConnection("youtube.googleapis.com", timeout=8), "GET", "/youtube/v3/" + resource + "?" + urlencode(params),
        headers={"X-Goog-Api-Key": key, "Accept": "application/json"}, field="items",
    )


def verify_key(provider, key):
    if provider == "google_images":
        search_images("lighthouse", key, limit=1)
    else:
        youtube_items("videos", key, part="id", chart="mostPopular", regionCode="US", maxResults=1, fields="items(id)")
