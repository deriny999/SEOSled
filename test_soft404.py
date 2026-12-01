"""Conservative soft-404 candidates: actual parser and versioned rule output."""
from __future__ import annotations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit import audit_report
from crawler import Crawl, Profile, Response
from findings import FAIL, NA, PASS, UNKNOWN, collect, compare_findings

SEED = "https://fixture.test/"
HTML = {"content-type": "text/html; charset=utf-8"}
RULE = "http.soft404_candidate"


def page(title, body="", robots=""):
    return ('<!doctype html><html><head><title>'+title+'</title>'
            + ('<meta name="robots" content="'+robots+'">' if robots else "")
            + '</head><body>'+body+'</body></html>').encode("utf-8")


class Soft404Tests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.seq = 0

    def snapshot(self, response):
        self.seq += 1
        with Crawl(self.root/f"{self.seq}.sqlite",
                   Profile(SEED, mode="list", entry_urls=(SEED,), request_interval=0,
                           max_attempts=1, max_discovered=20)) as crawl:
            robots, _ = crawl.claim(1000)
            crawl.finish(robots, Response(404), 1000)
            claim, _ = crawl.claim(1000)
            crawl.finish(claim, response, 1000)
            return crawl.report()

    def row(self, report):
        return next(x for x in collect(report, audit_report(report,profile="quick")).values()
                    if x["rule_id"]==RULE and x["url"]==SEED)

    def test_explicit_error_shell_in_three_languages(self):
        titles = ("Product Not Found | Test Shop", "Produkt nicht gefunden | Test Shop",
                  "\u0422\u043e\u0432\u0430\u0440 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d | Test Shop")
        for title in titles:
            with self.subTest(title=title):
                report=self.snapshot(Response(200,page(title,robots="noindex"),HTML))
                row=self.row(report)
                self.assertEqual(row["status"],FAIL)
                self.assertEqual(row["confidence"],"review")
                self.assertEqual(row["evidence"]["reason"],"missing_title_noindex_empty_content")
                self.assertIs(row["evidence"]["search_index_verified"],False)

    def test_short_main_error_template_without_noindex(self):
        report=self.snapshot(Response(200,page("404 - Test site",
                    "<main><h1>Page not found</h1></main>"),HTML))
        row=self.row(report)
        self.assertEqual(row["status"],FAIL)
        self.assertEqual(row["evidence"]["reason"],"missing_title_matching_primary_text")

    def test_normal_pages_are_not_flagged(self):
        cases=[
            page("Search results", "<main><h1>No products found</h1></main>", "noindex"),
            page("Product 404 | Shop", "<main><h1>Product 404</h1><p>In stock.</p></main>"),
            page("How to fix product not found errors", "<article><h1>Product not found</h1><p>Documentation.</p></article>"),
            page("Temporarily unavailable", "<main><h1>Out of stock</h1></main>","noindex"),
            page("Checkout","", "noindex"),
            page("Page loaded by JavaScript",'<script src="/app.js"></script>'),
        ]
        for body in cases:
            with self.subTest(body=body[:65]):
                self.assertEqual(self.row(self.snapshot(Response(200,body,HTML)))["status"],PASS)

    def test_title_only_and_long_article_are_uncertain(self):
        cases=[
            page("Product not found"),
            page("Product not found", "<main><h1>Popular product</h1></main>","noindex"),
            page("404 Not Found", "<article><h1>404 Not Found</h1><p>"+("Detailed documentation "*90)+"</p></article>"),
            page("Product not found", "<nav><h1>Product not found</h1></nav><main><p>Shopping.</p></main>"),
        ]
        for body in cases:
            with self.subTest(body=body[:60]):
                self.assertEqual(self.row(self.snapshot(Response(200,body,HTML)))["status"],UNKNOWN)

    def test_nonhtml_and_non200(self):
        for status,expected in [(404,PASS),(410,PASS),(301,NA),(500,NA)]:
            with self.subTest(status=status):
                headers={**HTML,**({"location":"https://elsewhere.test/"} if status==301 else {})}
                report=self.snapshot(Response(status,b"Missing",headers,retryable=False))
                self.assertEqual(self.row(report)["status"],expected)
        report=self.snapshot(Response(200,b"{}",{"content-type":"application/json"}))
        self.assertEqual(self.row(report)["status"],NA)

    def test_incomplete_render_and_legacy_evidence_never_pass(self):
        report=self.snapshot(Response(200,page("Product not found",robots="noindex"),HTML))
        item=next(x for x in report["tasks"] if x["kind"]=="page")
        obs=item["observation"]
        for status in ("partial","fallback","source_only"):
            obs["rendering"]={"status":status,"basis":"static_html"}
            self.assertEqual(self.row(report)["status"],UNKNOWN)
        obs.pop("rendering")
        saved=obs.pop("content")
        self.assertEqual(self.row(report)["status"],UNKNOWN)
        obs["content"]=saved
        saved["text"]["word_count"]=True
        self.assertEqual(self.row(report)["status"],UNKNOWN)

    def test_resolution_requires_explicit_reobservation(self):
        bad=self.snapshot(Response(200,page("Product Not Found | Shop",robots="noindex"),HTML))
        fixed=self.snapshot(Response(404,b"Not found",HTML,retryable=False))
        unknown=self.snapshot(Response(200,page("Product Not Found | Shop"),HTML))
        old=collect(bad,audit_report(bad,profile="quick"))
        candidate=self.row(bad)
        for report,state in ((fixed,"resolved"),(unknown,"not_rechecked")):
            new=collect(report,audit_report(report,profile="quick"))
            delta=compare_findings(bad,report,old,new)
            observed=next(x for x in delta["items"] if x["id"]==candidate["id"])
            self.assertEqual(observed["status"],state)

if __name__=="__main__":
    unittest.main()
