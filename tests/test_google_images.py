import json
import unittest
from email.message import Message
from unittest.mock import Mock, patch

from cuetocut.engine import google_images


class GoogleImagesTest(unittest.TestCase):
    def test_missing_provider_key_leaves_other_sources_available(self):
        with patch.dict("os.environ", {"STUDIO_GOOGLE_IMAGES_SERPER_KEY": ""}), \
             patch.object(google_images.source_api, "HTTPSConnection") as connect:
            self.assertEqual(google_images.discover("2025 Model M"), ([], {"state": "not_configured"}))
        connect.assert_not_called()

    def test_image_search_verifies_the_exact_photo_on_its_original_page(self):
        page = "https://publisher.example.org/review"
        matching = "https://publisher.example.org/v2s.jpg"
        other = "https://publisher.example.org/logo.jpg"
        record = {
            "@context": "https://schema.org", "@type": "ImageObject", "contentUrl": matching,
            "license": "https://creativecommons.org/licenses/by/4.0/", "creator": {"name": "Photographer"},
        }
        header = Message()
        header["Content-Type"] = "text/html"
        markup = (f'<img src="{matching}" alt="2025 Model M V2 S"><img src="{other}" alt="Logo">'
                  '<script type="application/ld+json">' + json.dumps(record) + "</script>").encode()
        data = {"images": [{"link": page, "imageUrl": other}]}
        session = Mock()
        session.getresponse.return_value.status = 200
        session.getresponse.return_value.read.side_effect = lambda _: json.dumps(data).encode()
        with patch.dict("os.environ", {"STUDIO_GOOGLE_IMAGES_SERPER_KEY": "example-key"}), \
             patch.object(google_images.source_api, "HTTPSConnection", return_value=session), \
             patch.object(google_images.image_sources.primary_sources, "read_public",
                          return_value=(page, header, markup)):
            self.assertEqual(google_images.discover("2025 Model M")[0], [])
            data["images"].append({"link": page, "imageUrl": matching})
            assets, report = google_images.discover("2025 Model M")
        self.assertEqual(report, {"state": "checked", "pages": 1, "eligible": 1})
        self.assertEqual(assets[0]["download"], matching)
        self.assertEqual(assets[0]["artist"], "Photographer")
        self.assertEqual(session.request.call_args.args, ("POST", "/images"))
        self.assertEqual(json.loads(session.request.call_args.kwargs["body"])["q"], "2025 Model M")

    def test_commons_upload_results_read_rights_for_the_exact_original(self):
        upload = "https://upload.wikimedia.org/wikipedia/commons/"
        page = "https://commons.wikimedia.org/wiki/File:Model_M_V2_S_2025.jpg"
        original = upload + "a/a3/Model_M_V2_S_2025.jpg"
        preview = "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/a3/Model_M_V2_S_2025.jpg/480px-Model_M_V2_S_2025.jpg"

        def metadata(name, url, licence):
            license_url = ("https://creativecommons.org/publicdomain/zero/1.0/" if licence == "CC0"
                           else "https://creativecommons.org/licenses/by/4.0")
            return {"title": "File:" + name.replace("_", " "), "imageinfo": [{
                "url": url, "mime": "image/jpeg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:" + name,
                "extmetadata": {"LicenseShortName": {"value": licence}, "Artist": {"value": "Fotoğrafçı"},
                                 "LicenseUrl": {"value": license_url}},
            }]}

        records = [
            {"link": "https://wikipedia.org/article/Model_M", "imageUrl": preview},
            {"imageUrl": original + "?utm_source=commons"},
            {"link": page, "imageUrl": upload + "6/6b/Model_M_V2_S_2024.jpg"},
            {"link": page, "imageUrl": upload + "thumb/a/a3/Model_M_V2_S_2025.jpg/480px-Unrelated.jpg"},
            {"link": page, "imageUrl": upload + "a/a3/Model_M_V2_S_2023.jpg"},
            {"link": page, "imageUrl": "https://publisher.example.org/unrelated.jpg"},
        ]
        images = [metadata("Model_M_V2_S_2025.jpg", original + "?utm_content=original", "CC BY 4.0"),
                  metadata("Model_M_V2_S_2024.jpg", upload + "6/6b/Model_M_V2_S_2024.jpg", "All rights reserved"),
                  metadata("Model_M_V2_S_2023.jpg", upload + "f/f3/Model_M_V2_S_2023.jpg", "CC0")]
        images[0]["imageinfo"][0]["thumburl"] = preview

        with (patch.dict("os.environ", {"STUDIO_GOOGLE_IMAGES_SERPER_KEY": "test-only"}),
              patch.object(google_images.source_api, "search_images", return_value=records),
              patch.object(google_images.research, "query", return_value=images) as commons,
              patch.object(google_images.image_sources, "photos_from_page") as web):
            assets, report = google_images.discover("2025 Model M V2 S")

        web.assert_not_called()
        commons.assert_called_once_with("commons.wikimedia.org", fresh=True,
                                       titles="File:Model M V2 S 2025.jpg|File:Model M V2 S 2024.jpg|File:Model M V2 S 2023.jpg",
                                       **google_images.research.COMMONS_INFO)
        self.assertEqual(report, {"state": "checked", "pages": 3, "eligible": 1})
        self.assertEqual([(asset["source"], asset["artist"], asset["license"]) for asset in assets],
                         [(page, "Fotoğrafçı", "CC BY 4.0")])
        self.assertEqual(assets[0]["download"], preview)

    def test_constituent_catalogue_outage_preserves_other_candidate_photos(self):
        upload = "https://upload.wikimedia.org/wikipedia/commons/a/a3/Model_M.jpg"
        page = "https://publisher.example.org/review"
        photo = "https://publisher.example.org/model.jpg"
        licensed = {"source": page, "download": photo, "license": "CC BY 4.0"}
        with (patch.dict("os.environ", {"STUDIO_GOOGLE_IMAGES_SERPER_KEY": "test-only"}),
              patch.object(google_images.source_api, "search_images", return_value=[
                  {"imageUrl": upload}, {"link": page, "imageUrl": photo},
              ]),
              patch.object(google_images.research, "query", side_effect=OSError("Catalogue unavailable")),
              patch.object(google_images.image_sources, "photos_from_page", return_value=[licensed])):
            assets, report = google_images.discover("Model M")
        self.assertEqual(assets, [licensed])
        self.assertEqual(report, {"state": "partial", "pages": 2, "eligible": 1})
