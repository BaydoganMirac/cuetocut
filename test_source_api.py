import json
import unittest
from unittest.mock import Mock, call, patch

from sahnevi.engine import google_images, source_api, video_catalogs


def response(status, data, retry_after=None):
    result = Mock(status=status)
    result.read.return_value = json.dumps(data).encode()
    result.getheader.return_value = retry_after
    return result


class SourceApiTests(unittest.TestCase):
    def test_temporary_failure_retries_the_same_read_request_once(self):
        connection = Mock()
        connection.getresponse.side_effect = [response(503, {}, "2"), response(200, {"images": []})]
        with (patch.object(source_api, "HTTPSConnection", return_value=connection),
              patch.object(source_api.time, "sleep") as delay):
            self.assertEqual(source_api.search_images("Fixture product", "fixture"), [])
        delay.assert_called_once_with(2)
        self.assertEqual(connection.request.call_count, 2)
        self.assertEqual(connection.request.call_args_list[0], connection.request.call_args_list[1])
        self.assertEqual(connection.close.call_count, 2)

    def test_no_automatic_retry_for_access_quota_or_long_provider_delay(self):
        limits = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
        for status, result, retry, expected in (
            (401, {}, None, "authorization"),
            (403, limits, None, "quota"),
            (429, {}, None, "quota"),
            (400, {"message": "Not enough credits"}, None, "quota"),
            (400, {"message": "Unknown input"}, None, "unavailable"),
            (503, {}, "120", "unavailable"),
        ):
            with self.subTest(status=status, expected=expected):
                connection = Mock(host="google.serper.dev")
                connection.getresponse.return_value = response(status, result, retry)
                with (patch.dict("os.environ", {source_api.KEY_ENV["google_images"]: "fixture"}),
                      patch.object(source_api, "HTTPSConnection", return_value=connection),
                      patch.object(source_api.time, "sleep") as delay):
                    self.assertEqual(google_images.discover("Fixture product"), ([], {"state": expected}))
                connection.request.assert_called_once()
                delay.assert_not_called()

    def test_serper_plain_credit_error_is_not_mistaken_for_a_key_error(self):
        connection = Mock(host="google.serper.dev")
        provider = response(400, {})
        provider.read.return_value = b"Not enough credits"
        connection.getresponse.return_value = provider
        with patch.object(source_api, "HTTPSConnection", return_value=connection):
            with self.assertRaises(source_api.SourceAccessError) as caught:
                source_api.search_images("Fixture product", "fixture")
        self.assertEqual(caught.exception.state, "quota")
        connection.request.assert_called_once()

    def test_youtube_watch_page_stays_unverified_when_license_lookup_is_denied(self):
        candidate = {"id": {"videoId": "D52Bh3Hh8xI"}, "snippet": {"title": "Fixture product"}}
        denied = source_api.SourceAccessError("Fixture denial", state="authorization")
        with (patch.dict("os.environ", {source_api.KEY_ENV["youtube"]: "fixture"}),
              patch.object(source_api, "youtube_items", side_effect=[[candidate], denied]) as catalog):
            report = video_catalogs.youtube_discovery("Fixture product", [], False)
        self.assertEqual(report["state"], "authorization")
        self.assertEqual(report["videos"][0]["license"], "unverified")
        self.assertEqual([item.args[:2] for item in catalog.call_args_list], [("search", "fixture"), ("videos", "fixture")])

    def test_youtube_exhausted_search_skips_the_already_unavailable_license_api(self):
        quota = source_api.SourceAccessError("Fixture quota", state="quota")
        page = "https://www.youtube.com/watch?v=D52Bh3Hh8xI"
        with (patch.dict("os.environ", {source_api.KEY_ENV["youtube"]: "fixture"}),
              patch.object(source_api, "youtube_items", side_effect=quota) as catalog,
              patch.object(video_catalogs.research, "fetch", return_value=b'{"title":"Fixture product","type":"video"}')):
            report = video_catalogs.youtube_discovery("Fixture product", [page], False)
        self.assertEqual(report["state"], "quota")
        self.assertEqual(report["videos"][0]["license"], "unverified")
        self.assertEqual(catalog.call_args_list, [call("search", "fixture", part="snippet", q="Fixture product",
                                                      type="video", videoLicense="creativeCommon", maxResults=5,
                                                      fields="items(id/videoId,snippet/title)")])
