"""Small public catalog requests shared by source setup and production."""

import json
import time
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection
from urllib.parse import urlencode


KEY_ENV = {"google_images": "STUDIO_GOOGLE_IMAGES_SERPER_KEY", "youtube": "STUDIO_YOUTUBE_API_KEY"}
SOURCE_CONNECTION_STATES = frozenset({"authorization", "quota"})


class SourceAccessError(OSError):
    def __init__(self, message, *, state="unavailable", retry_after=None):
        super().__init__(message)
        self.state = state
        self.retry_after = retry_after


def short_retry_delay(response):
    if response.status not in (408, 500, 502, 503, 504):
        return None
    retry = response.getheader("Retry-After")
    if not retry:
        return 1
    try:
        delay = float(retry) if retry.isdigit() else parsedate_to_datetime(retry).timestamp() - time.time()
    except (TypeError, ValueError, OverflowError):
        return None
    return max(1, delay) if delay <= 5 else None


def catalog_list(connection, method, path, *, headers, field, body=None):
    for attempt in range(2):
        try:
            return read_catalog(connection, method, path, headers=headers, field=field, body=body)
        except (SourceAccessError, TimeoutError, ConnectionError) as error:
            delay = error.retry_after if isinstance(error, SourceAccessError) else 1
            if attempt or delay is None:
                raise
            time.sleep(delay)


def read_catalog(connection, method, path, *, headers, field, body):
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
                "quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded",
                "dailyLimitExceeded402", "quotaExceeded402",
            ) for item in errors)
            if response.status == 400 and connection.host == "google.serper.dev":
                message = result.get("message") if isinstance(result, dict) else raw.decode("utf-8", errors="replace")
                quota = quota or (isinstance(message, str) and message.strip().casefold().rstrip(".") == "not enough credits")
            if response.status in (402, 429) or quota:
                raise SourceAccessError("Kaynağın arama sınırına ulaşıldı. Sağlayıcıdaki kotanı kontrol et.", state="quota")
            if response.status in (401, 403):
                raise SourceAccessError("Kaynak bağlantıyı kabul etmedi. Anahtarı ve izinleri sağlayıcıdan kontrol et.",
                                        state="authorization")
            raise SourceAccessError("Kaynak şu anda yanıt vermiyor. Daha sonra tekrar dene.",
                                    retry_after=short_retry_delay(response))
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
