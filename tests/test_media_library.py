"""Offline checks for the verified library. Never generate or open a video."""
import unittest
from unittest.mock import patch

from production_runner import review_sources, media_index
from cuetocut.engine import production, research, video_catalogs


class MediaLibraryTests(unittest.TestCase):
    def setUp(self):
        self.url = "https://archive.org/details/alba-x2"
        self.credit = dict(scene=1, title="Alba X2 2025", source=self.url, sha256="a"*64, media_type="video",
                           license="CC BY 4.0", artist="A", license_checked_on="2026-01-01",
                           license_url="https://creativecommons.org/licenses/by/4.0/", license_proof="archive_item_metadata")
        self.manifest = dict(story=dict(shots=[dict(subject_view="exterior")]), credits=[self.credit],
                             scenes=[dict(number=1, source_method="catalog", source_sha256="a"*64)],
                             brief_rules=dict(model="X2", year="2025", family="Alba"))

    def test_verified_original_is_indexed_by_its_position_even_for_excerpts(self):
        self.credit.update(footage_range=[2, 4], excerpt_sha256="b"*64)
        self.manifest["scenes"][0]["source_sha256"] = "b"*64
        records = review_sources(self.manifest)
        index = media_index(self.manifest, [dict(kind="reference"), *records])
        self.assertEqual(index, {"2": dict(type="video", view="exterior", sha256="a"*64, variant="Alba X2 2025")})
        self.credit["title"] = "Alba X2 2024"
        self.assertNotIn("variant", media_index(self.manifest, review_sources(self.manifest))["1"])

    def test_wrong_digest_missing_artist_and_upload_are_not_indexed(self):
        for override in [dict(sha256="c"*64), dict(artist=""), dict(license_checked_on="bad"), dict(media_type=None),
                         dict(source="Kullanıcı yüklemesi")]:
            manifest = dict(self.manifest, credits=[dict(self.credit, **override)])
            self.assertFalse(media_index(manifest, review_sources(manifest)))

    def test_catalog_link_and_digest_blocks_apply_even_to_fresh_search(self):
        with patch.object(research, "download", return_value=("path", self.credit)) as get:
            with self.assertRaises(research.RepeatedMedia):
                research.checked_download(self.credit, None, {"recent":[self.url]})
            get.assert_not_called()
            for history in ({"digests":["a"*64]}, {"expected":{self.url:"b"*64}}):
                with self.assertRaises(research.RepeatedMedia):
                    research.checked_download(self.credit, None, history)
            self.assertEqual(research.checked_download(self.credit, None, {"expected":{self.url:"a"*64}})[0], "path")

    def test_automatic_retry_chooses_another_eligible_clip(self):
        other = dict(self.credit, source=self.url+"-new", sha256="b"*64)
        with patch.object(production, "generate", return_value={"index":0}), \
             patch.object(research,"download",side_effect=lambda candidate, folder: ("path",candidate)), \
             patch.object(research,"commons_candidates") as catalog:
            _, picked = production.documentary_media("ollama", {"query":"Alba"}, None, [self.credit,other],
                                                       {"digests":["a"*64]})
        self.assertEqual(picked, other)
        catalog.assert_not_called()

    def test_archive_source_must_pass_fresh_rights_check(self):
        with patch.object(video_catalogs, "archive_item", return_value=None) as item:
            self.assertEqual(research.resolve_media_leads([self.url],fresh=True), ([],False))
            item.assert_called_once_with("alba-x2",fresh=True)
        for url in (self.url+"?a=1", self.url+"/download", self.url.replace("archive.org","malicious.archive.org")):
            with self.assertRaises(ValueError):
                research.media_link(url, fresh=True)
