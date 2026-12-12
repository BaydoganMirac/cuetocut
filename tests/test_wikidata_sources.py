import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cuetocut.engine import primary_sources, research, wikidata


def file_page(name, license_name="CC BY 4.0", artist="Photo creator", license_url=None, **fields):
    if license_url is None:
        license_url = ("https://creativecommons.org/publicdomain/zero/1.0/" if license_name == "CC0"
                       else "https://creativecommons.org/licenses/by/4.0/")
    metadata = {"LicenseShortName": license_name, "Artist": artist,
                "LicenseUrl": license_url, "ImageDescription": "The subject as recorded by the archive.", **fields}
    return {"title": f"File:{name}", "imageinfo": [{"mime": "image/jpeg",
            "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{name}",
            "url": f"https://upload.wikimedia.org/wikipedia/commons/a/ab/{name}",
            "extmetadata": {key: {"value": value} for key, value in metadata.items()}}]}


def claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


class PublisherDirectoryTests(unittest.TestCase):
    def test_exact_identity_and_manufacturer_site_only(self):
        with patch.object(wikidata, "wikidata_request", side_effect=[
            {"search":[{"id":"Q12", "label":"Camera X2"}]},
            {"entities":{"Q12":{"claims":{"P176":[claim({"id":"Q23"}),claim({"id":"Q45"}, "deprecated")]}}}},
            {"entities":{"Q23":{"claims":{"P856":[claim("http://other.example"), claim("https://owner.example/")]}}}},
        ]) as requests:
            self.assertEqual(wikidata.publisher_sites(["Camera X2"], "en"), ["https://owner.example/"])
            self.assertEqual(requests.call_args.kwargs["ids"], "Q23")
        with patch.object(wikidata, "exact_claims", return_value={"P176":[claim({"id":"Q4"}), claim({"id":"Q7"})]}):
            self.assertEqual(wikidata.publisher_sites(["Mixed"], "en"), [])

    def test_two_product_families_skip_wrong_year_or_variant_before_model_sees_a_page(self):
        from email.message import Message
        for family, model in (("Touring", "V2 S"), ("Camera", "X3")):
            with self.subTest(family=family):
                rules = dict(family=family, model=model, year="2026")
                title = f"2026 {family} {model}"
                host = "https://catalog.example"
                directory = (f'<title>All products</title><a href="/old">2024 {family} {model}</a>'
                             f'<a href="/another">2026 {family} A9</a>'
                             f'<a href="https://unrelated.example/item">{title}</a>'
                             f'<a href="/wrong-page">{title}</a>'
                             f'<a href="/good"><em>{title}</em></a>')
                html = {host:directory, host+"/wrong-page":f"<title>2025 {family} {model}</title>{title}",
                        host+"/good":f"<title>{title}</title><p>Measured mass 20 kg</p>"}
                def read(url, accept, limit, *, same_host):
                    self.assertTrue(same_host)
                    headers = Message()
                    headers["Content-Type"] = "text/html"
                    return url, headers, html[url].encode()
                with (patch.object(wikidata, "publisher_sites", return_value=[host]),
                      patch.object(primary_sources, "read_public", side_effect=read) as access,
                      patch.object(primary_sources.providers, "generate", return_value={
                          "url":"https://invented.example", "phrases":[title, "Measured mass 20 kg", "999 kg"]
                      }) as writer):
                    sources = primary_sources.discover(title, "ollama", terms=[family], rules=rules)
                    self.assertEqual([c.args[0] for c in access.call_args_list], list(html))
                    writer.assert_called_once()
                    self.assertEqual([s["url"] for s in sources], [host+"/good"])
                    self.assertNotIn("999", sources[0]["excerpt"])
                    self.assertEqual(len(sources[0]["page_text_sha256"]), 64)
                    self.assertNotIn("media_license", sources[0])

    def test_trailing_slash_and_language_alias_are_not_additional_evidence(self):
        host = "https://maker.example"
        def page(url, *, directory):
            directory.update({"/":"Camera X2", "/en":"Camera X2"})
            return url, "Camera X2", "Camera X2 technical description"
        with (patch.object(wikidata, "publisher_sites", return_value=[host]),
              patch.object(primary_sources, "read_page", side_effect=page) as reader):
            pages = list(primary_sources.directory_pages(["Camera X2"], "en", {}))
        self.assertEqual(len(pages), 1)
        self.assertEqual([call.args[0] for call in reader.call_args_list], [host, host + "/en"])

    def test_unavailable_or_unknown_directory_never_invites_guessed_urls(self):
        with (patch.object(wikidata, "publisher_sites", return_value=[]) as sites,
              patch.object(primary_sources.providers, "generate", side_effect=AssertionError("No page to read")),
              patch.object(primary_sources, "read_page", side_effect=OSError("offline"))):
            self.assertEqual(primary_sources.discover("Camera X2", "ollama", terms=["Camera X2"]), [])
            sites.return_value = ["https://catalog.example"]
            with self.assertRaises(OSError):
                primary_sources.discover("Camera X2", "ollama", terms=["Camera X2"])


class WikidataSourceTests(unittest.TestCase):
    def test_commons_keeps_matching_rights_and_catalogue_attribution(self):
        public = file_page("Public.jpg", "Public domain", license_url="", Copyrighted="False")
        zero = file_page("Waived.jpg", "CC0", artist="", Copyrighted="True",
                         license_url="http://creativecommons.org/publicdomain/zero/1.0/deed.en")
        credited = file_page("Credited.jpg", artist="Uploader", Attribution="<b>Catalogue credit</b>")
        mismatch = file_page("Restricted.jpg", license_url="https://creativecommons.org/licenses/by-nc/4.0/")
        mixed = file_page("Mismatched.jpg", "CC0", license_url="https://creativecommons.org/licenses/by/4.0/")
        unknown = file_page("Unknown.jpg", license_url="")
        conflicting = file_page("Copyright.jpg", "Public domain", license_url="", Copyrighted="True")
        wrong_page = file_page("WrongPage.jpg")
        wrong_page["imageinfo"][0]["descriptionurl"] = "https://commons.wikimedia.org/wiki/File:Different.jpg"
        unrelated = file_page("OtherHost.jpg")
        unrelated["imageinfo"][0]["url"] = "https://images.metmuseum.org/unrelated.jpg"
        assets = research.commons_media([public, zero, credited, mismatch, mixed, unknown, conflicting, wrong_page, unrelated])
        self.assertEqual([asset["title"] for asset in assets], ["File:Public.jpg", "File:Waived.jpg", "File:Credited.jpg"])
        self.assertEqual(assets[1]["license_url"], "https://creativecommons.org/publicdomain/zero/1.0/")
        self.assertEqual(assets[2]["artist"], "Catalogue credit")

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
                  patch("cuetocut.engine.providers.generate", side_effect=[terms, {"ids": ["S1"]}, {"indices": [0]}])):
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
            with (patch("cuetocut.engine.providers.generate", return_value={"indices": [0]}) as generate,
                  patch.object(research, "media_link", side_effect=[original, ValueError("Licence no longer verified")]) as catalogue,
                  patch.object(research, "evidence", side_effect=AssertionError("Do not fetch the verified sources again"))):
                sources, accepted = research.project_evidence(project.copy(), "ollama", receipt)
                self.assertEqual(accepted, assets)
                self.assertNotIn("media_license", next(row for row in sources if row["url"] == different_url))
                self.assertEqual(research.project_evidence(project.copy(), "ollama", receipt)[1], assets)
            generate.assert_called_once()
            self.assertEqual([row.args for row in catalogue.call_args_list], [(original["source"],), (different_url,)])
            self.assertTrue(all(row.kwargs == {"fresh": True} for row in catalogue.call_args_list))
            self.assertEqual(json.loads(receipt.read_text(encoding="utf-8"))["visual_search_version"],
                             research.VISUAL_SEARCH_VERSION)
