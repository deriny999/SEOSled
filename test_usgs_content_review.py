"""Known source fixtures and disagreement rejection; no live requests."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

from crawler import Crawl, Profile, Response
from crawl_runner import run_crawl
from experiments.usgs_content_review import review

AVAILABLE = all(importlib.util.find_spec(name) for name in ("scrapy", "lxml"))
BASE = "https://store.example"
URL = BASE + "/product/1"
ROBOTS = BASE + "/robots.txt"
HEADERS = {"content-type": "text/html; charset=utf-8"}
BODY = b"""<!doctype html><html><head><title>Store</title>
<script type="application/ld+json">{"@type":"Product","offers":{"@type":"Offer"}}</script>
<link rel="alternate" hreflang="en" href="/product/1">
</head><body><main><h2>One</h2><p>Alpha beta gamma delta.</p><h2>Two</h2>
<img src="/a.png" alt="Map"><img src="/b.png" alt=""><img src="/c.png">
</main></body></html>"""


def html_response(body):
    return Response(200, body, HEADERS,
                    header_lines={k: (v,) for k, v in HEADERS.items()})


@unittest.skipUnless(AVAILABLE, "optional independent research dependencies")
class ContentReviewTests(unittest.TestCase):
    def fixture(self, folder, body):
        database = Path(folder) / "crawl.sqlite"
        corpus = {URL: html_response(body),
                  ROBOTS: Response(200, b"User-agent: *\nAllow: /\n",
                                   {"content-type": "text/plain"})}
        calls = []
        def fetch(claim, **kwargs):
            self.assertIn(claim.url, corpus)
            calls.append(claim.url)
            return corpus[claim.url]
        tick = [1000.0]
        def clock():
            return tick[0]
        def wait(seconds):
            tick[0] += seconds
        profile = Profile(BASE + "/", mode="list", entry_urls=(URL,),
                          product_token="SeoAuditCrawler", request_interval=0,
                          max_attempts=1, max_discovered=20, lease_seconds=90,
                          resources=False, canonical_targets=False, probe_sitemap=False)
        with Crawl(database, profile) as crawl:
            run_crawl(crawl, fetch, max_requests=5, deadline=clock()+600,
                      wall_clock=clock, monotonic_clock=clock, wait=wait)
        self.assertCountEqual(calls, [ROBOTS, URL])
        return corpus, database

    def test_positive_content_and_literal_markup(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus, database = self.fixture(tmp, BODY)
            before = database.read_bytes()
            result = review(corpus, (URL,), database)
            self.assertEqual(database.read_bytes(), before)
            s = result["summary"]
            self.assertEqual(s["page_count"], 1)
            self.assertEqual(s["differences"], 0)
            self.assertEqual(s["network_requests"], 0)
            self.assertEqual(s["totals"], {
                "h2": 2, "images": 3, "missing_alt": 1, "words": 6,
                "json_ld_scripts": 1, "valid_json_ld_scripts": 1,
                "invalid_json_ld_scripts": 0, "html_hreflang_occurrences": 1,
            })
            self.assertEqual(s["absence_only"], {"json_ld": False, "html_hreflang": False})
            for check in (*s["content_checks"].values(), *s["markup_checks"].values()):
                self.assertEqual(check, {"match": 1, "different": 0, "unavailable": 0})
            row = result["pages"][0]
            self.assertEqual(row["json_ld_types"], ["Offer", "Product"])
            self.assertNotIn("url", row)
            self.assertNotIn("body", row)

    def test_same_response_disagreements_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus, database = self.fixture(tmp, BODY)
            for field, changed in (
                ("h2_count", BODY.replace(b"<h2>", b"<h3>").replace(b"</h2>", b"</h3>")),
                ("json_ld_scripts", BODY.replace(b'"@type":"Product"', b'"@type":')),
            ):
                with self.subTest(field=field):
                    other = {**corpus, URL: html_response(changed)}
                    with self.assertRaisesRegex(ValueError, "comparison differences:.*" + field):
                        review(other, (URL,), database)

    def test_absence_has_no_positive_or_fingerprint_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus, database = self.fixture(tmp, b"<html><head><title>Empty</title></head><body></body></html>")
            s = review(corpus, (URL,), database)["summary"]
            self.assertEqual(s["positive_pages"], {
                "h2": 0, "images": 0, "text": 0, "json_ld": 0, "html_hreflang": 0,
            })
            self.assertEqual(s["absence_only"], {"json_ld": True, "html_hreflang": True})
            self.assertEqual(s["content_checks"]["text_sha256"],
                             {"match": 0, "different": 0, "unavailable": 1})
            self.assertEqual(s["totals"]["json_ld_scripts"], 0)
            self.assertEqual(s["totals"]["html_hreflang_occurrences"], 0)


if __name__ == "__main__":
    unittest.main()
