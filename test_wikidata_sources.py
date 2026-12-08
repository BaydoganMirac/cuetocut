import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from sahnevi.engine import research, wikidata


def file_page(name, license_name="CC BY 4.0", artist="Photo creator"):
    metadata = {"LicenseShortName": license_name, "Artist": artist,
                "LicenseUrl": "https://creativecommons.org/licenses/by/4.0/",
                "ImageDescription": "The subject as recorded by the archive."}
    return {"title": f"File:{name}", "imageinfo": [{"mime": "image/jpeg",
            "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{name}",
            "url": f"https://upload.wikimedia.org/wikipedia/commons/a/ab/{name}",
            "extmetadata": {key: {"value": value} for key, value in metadata.items()}}]}


def claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


class WikidataSourceTests(unittest.TestCase):
    def test_exact_item_finds_files_and_category_but_only_accepts_verified_license(self):
        responses = [
            {"search": [{"id": "Q9", "label": "Model family"}]},
            {"search": [{"id": "Q9", "label": "Model family"}, {"id": "Q10", "label": "Example trim",
                         "match": {"text": "Exact model S"}}]},
            {"entities": {"Q10": {"claims": {"P18": [claim("Current.jpg", "preferred"), claim("Retired.jpg", "deprecated"),
                                                       claim("Related.jpg")],
                                             "P373": [claim("Example model S")]}}}},
        ]
        direct = file_page("Current.jpg")
        category = [direct, file_page("Licensed.jpg", "CC0"), file_page("Closed.jpg", "All rights reserved"),
                    file_page("NoCreator.jpg", artist="")]
        with (patch.object(wikidata, "fetch", side_effect=[json.dumps(row).encode() for row in responses]) as fetch,
              patch.object(wikidata, "query", side_effect=[[direct], category]) as commons):
            assets = wikidata.discover("Exact Model S", "tr")
        self.assertEqual([asset["title"] for asset in assets], ["File:Current.jpg", "File:Licensed.jpg"])
        self.assertEqual(assets[0]["artist"], "Photo creator")
        self.assertEqual(assets[0]["license_url"], "https://creativecommons.org/licenses/by/4.0/")
        self.assertTrue(all(asset["license_proof"] == "wikimedia_imageinfo" for asset in assets))
        first, second, item = [parse_qs(urlsplit(call.args[0]).query) for call in fetch.call_args_list]
        self.assertEqual((first["language"], second["language"], item["ids"]), (["tr"], ["en"], ["Q10"]))
        self.assertTrue(all(research.allowed(call.args[0]) for call in fetch.call_args_list))
        self.assertEqual(commons.call_args_list[0].kwargs["titles"], "File:Current.jpg")
        self.assertEqual(commons.call_args_list[1].kwargs["gcmtitle"], "Category:Example model S")

    def test_ambiguous_items_do_not_scan_unrelated_commons_records(self):
        matches = {"search": [{"id": "Q10", "label": "Reference M"}, {"id": "Q11", "label": "Reference M"}]}
        with (patch.object(wikidata, "wikidata_request", return_value=matches) as api,
              patch.object(wikidata, "query") as commons):
            self.assertEqual(wikidata.discover("Reference M", "en"), [])
        api.assert_called_once()
        commons.assert_not_called()

    def test_a_verified_file_survives_category_outage(self):
        match = {"search": [{"id": "Q10", "label": "Reference M"}]}
        item = {"entities": {"Q10": {"claims": {"P18": [claim("Reference.jpg")], "P373": [claim("Reference M")]}}}}
        with (patch.object(wikidata, "wikidata_request", side_effect=[match, item]),
              patch.object(wikidata, "query", side_effect=[[file_page("Reference.jpg")], OSError("Temporarily unavailable")])):
            self.assertEqual([row["title"] for row in wikidata.discover("Reference M", "en")], ["File:Reference.jpg"])

    def test_real_image_request_rechecks_old_no_match_and_uses_verified_candidate(self):
        project = {"title": "Reference M", "brief": "Reference M için gerçek görüntü kullan.", "language": "tr"}
        source = {"title": "Reference M", "url": "https://en.wikipedia.org/wiki/Reference_M", "excerpt": "The measured device."}
        terms = {"queries": ["Reference M"], "visual_query": "Reference M", "original_request": "gerçek görüntü kullan"}
        original, = research.commons_media([file_page("Reference.jpg")])
        with tempfile.TemporaryDirectory() as folder:
            receipt = Path(folder) / "sources.json"
            previous = {"topic": [project["title"], project["brief"], project["language"]], "sources": [source], "assets": [],
                        "visual_search_version": 8, "footage_search": {"state": "no_match", "requested_scenes": [0]}}
            receipt.write_text(json.dumps(previous), encoding="utf-8")
            with (patch.object(research, "evidence", return_value=[source]), patch.object(research, "commons_candidates", return_value=[]),
                  patch.object(wikidata, "discover", return_value=[original]) as linked, patch.object(research, "openverse_candidates") as indexed,
                  patch("sahnevi.engine.providers.generate", side_effect=[terms, {"ids": ["S1"]}, {"indices": [0]}])):
                _, assets = research.project_evidence(project, "ollama", receipt)
            linked.assert_called_once_with("Reference M", "tr")
            indexed.assert_not_called()
            self.assertEqual(assets[0]["source"], original["source"])
            self.assertTrue(assets[0]["license_checked_on"])
            saved = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(saved["visual_search_version"], research.VISUAL_SEARCH_VERSION)
            self.assertEqual(saved["footage_search"]["state"], "matched")
            different_url = "https://commons.wikimedia.org/wiki/File:Reference_L.jpg"
            wrong_source = {"url": different_url, "title": "Reference L", "excerpt": "Another device.", "media_license": "CC0"}
            wrong_asset = {**original, "source": different_url, "title": "Reference L"}
            receipt.write_text(json.dumps({
                **saved, "visual_search_version": 8, "sources": [*saved["sources"], wrong_source], "assets": [*assets, wrong_asset],
            }), encoding="utf-8")
            with (patch("sahnevi.engine.providers.generate", return_value={"indices": [0]}) as generate,
                  patch.object(research, "evidence", side_effect=AssertionError("Do not fetch the verified sources again"))):
                sources, accepted = research.project_evidence(project.copy(), "ollama", receipt)
                self.assertEqual(accepted, assets)
                self.assertNotIn("media_license", next(row for row in sources if row["url"] == different_url))
                self.assertEqual(research.project_evidence(project.copy(), "ollama", receipt)[1], assets)
            generate.assert_called_once()
            self.assertEqual(json.loads(receipt.read_text(encoding="utf-8"))["visual_search_version"],
                             research.VISUAL_SEARCH_VERSION)
