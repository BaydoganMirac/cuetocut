import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from cuetocut.engine import google_images, primary_sources, research, source_api, video_catalogs


def response(status, data, retry_after=None):
    result = Mock(status=status)
    result.read.return_value = json.dumps(data).encode()
    result.getheader.return_value = retry_after
    return result


class SourceApiTests(unittest.TestCase):
    def test_long_lead_is_limited_locally_after_the_last_complete_step(self):
        a = "An opening step. " * 82
        b = "The motor opens the switch at the end of the process."
        page = dict(fullurl="https://en.wikipedia.org/wiki/Motor", title="Motor",
                    extract=a.strip()+"\n"+b+"\n"+"Explanatory detail "*50)
        with (patch.object(research, "query", return_value=[page]) as query,
              patch.object(research, "fetch", return_value=b'{"message":{"items":[]}}')):
            sources = research.evidence("motor switch", "en")
        self.assertNotIn("exchars", query.call_args.kwargs)
        self.assertEqual(query.call_args.kwargs["exintro"], 1)
        self.assertEqual(sources[0]["excerpt"], a+b)

    def test_short_mechanism_sources_keep_the_original_sequence(self):
        a = "The first step sets the mechanism in motion."
        b = "The final step opens the switch and stops the motor when it reaches the limit."
        pages = [dict(fullurl="https://en.wikipedia.org/wiki/Motor", title="Motor", extract=a+"\n"+b)]
        with (patch.object(research, "query", return_value=pages),
              patch.object(research, "fetch", return_value=b'{"message":{"items":[]}}')):
            sources = research.evidence("motor switch", "en")
        self.assertEqual(sources[0]["excerpt"], a+" "+b)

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

    def test_linked_catalog_images_must_match_the_requested_variant(self):
        project = {"title": "Model M 2025", "brief": "Gerçek görüntü göster.", "language": "tr"}
        requested = {"queries": ["Model M 2025"], "visual_query": project["title"], "original_request": "Gerçek görüntü"}
        different = {
            "title": "Model M 2024", "description": "The previous model year.", "license": "CC0",
            "source": "https://commons.wikimedia.org/wiki/File:Model_M_2024.jpg",
        }
        exact = {**different, "title": "Model M 2025", "description": "The requested model year.",
                 "source": "https://commons.wikimedia.org/wiki/File:Model_M_2025.jpg"}
        specs = {"title": exact["title"], "url": "https://maker.example/model-m-2025", "excerpt": "2025 specifications."}
        for cached, linked, options in ((False, different, [exact]), (True, different, []), (False, exact, [])):
            linked_matches = linked is exact
            query = {**requested, "visual_query": ""} if cached else requested
            answers = [query, {"ids": ["S2"]}, {"indices": [0] if linked_matches else []}]
            if cached:
                answers.insert(0, {"indices": []})
            if options:
                answers.append({"indices": [0]})
            reference = {"title": linked["title"], "url": linked["source"], "excerpt": linked["description"]}
            with (self.subTest(cached=cached, linked_matches=linked_matches), tempfile.TemporaryDirectory() as folder,
                  patch.object(research, "linked_works", return_value=[(reference, linked)]),
                  patch.object(research, "media_link", return_value=different),
                  patch.object(research, "evidence", return_value=[specs]),
                  patch.object(research, "commons_candidates", return_value=options) as commons,
                  patch.object(research, "openverse_candidates", return_value=[]),
                  patch.object(primary_sources, "media_leads", return_value=([], None)),
                  patch("cuetocut.engine.wikidata.discover", return_value=[]),
                  patch.object(video_catalogs, "discover", return_value=([], [])),
                  patch.object(google_images, "discover", return_value=([], {"state": "not_configured"})),
                  patch("cuetocut.engine.providers.generate", side_effect=answers)):
                current = project.copy()
                receipt = Path(folder) / "sources.json"
                if cached:
                    receipt.write_text(json.dumps({
                        "topic": [project["title"], project["brief"], project["language"]],
                        "sources": [specs], "assets": [different],
                        "visual_search_version": 9,
                        "footage_search": {"query": project["title"], "state": "matched", "requested_scenes": [0]},
                    }), encoding="utf-8")
                sources, assets = research.project_evidence(current, "ollama", receipt)
                matched = bool(options) or linked_matches
                self.assertEqual([asset["source"] for asset in assets], [exact["source"]] if matched else [])
                self.assertEqual([source["url"] for source in sources], [specs["url"]])
                coverage = current["footage_search"]
                self.assertEqual(coverage["query"], project["title"])
                self.assertEqual(coverage["requested_scenes"], [0])
                self.assertEqual(coverage["state"], "matched" if matched else "no_match")
                if linked_matches:
                    commons.assert_not_called()
                else:
                    commons.assert_called()
                self.assertEqual(research.project_evidence(project.copy(), "ollama", receipt)[1], assets)
