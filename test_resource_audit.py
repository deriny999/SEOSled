from __future__ import annotations

import base64
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crawler import Crawl, Profile, Response
from resource_audit import audit_resources, extract_html_resources, image_dimensions


SITE = "https://example.test"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/aNsAAAAASUVORK5CYII="
)


class ResourceCrawlTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "crawl.sqlite"

    def drain(self, crawler, responses, now=0):
        requested = []
        for _ in range(200):
            claim, due = crawler.claim(now)
            if claim:
                requested.append((claim.kind, claim.url, now))
                self.assertIn(claim.url, responses)
                crawler.finish(claim, responses[claim.url], now)
            elif due is not None:
                now = due
            else:
                return crawler.report(), requested
        self.fail("fixture did not finish")

    def test_default_does_not_fetch_resources_and_legacy_profile_can_resume(self):
        profile = Profile(SITE + "/", request_interval=0)
        responses = {SITE + "/robots.txt": Response(404), SITE + "/": Response(
            200, b'<img src="/image.png"><script src="/app.js"></script>', {"Content-Type": "text/html"})}
        with Crawl(self.path, profile) as crawler:
            report, requested = self.drain(crawler, responses)
            saved = json.loads(crawler.db.execute("SELECT profile FROM run").fetchone()[0])
            del saved["resources"]
            crawler.db.execute("UPDATE run SET profile = ?", (json.dumps(saved),))
        self.assertEqual([kind for kind, _, _ in requested], ["robots", "page"])
        self.assertFalse(audit_resources(report)["enabled"])
        with Crawl(self.path, profile) as reopened:
            self.assertEqual(reopened.report()["profile"]["resources"], False)
        with self.assertRaises(ValueError):
            Crawl(self.path, Profile(SITE + "/", request_interval=0, resources=True))

    def test_opt_in_provenance_css_redirects_robots_and_reopen(self):
        html = b'''<html><head><link rel="stylesheet" href="main.css">
        <base href="/static/"><script src="/app.js"></script>
        <style>.hero { background: url(../inline.png) }</style></head><body>
        <img src="hero.png"><img src="hero.png">
        <source srcset="data:image/png;base64,AAAA 1x, hero2.png 2x, /private.png 3x">
        <img src="https://third-party.test/tracking.png">
        <img style="background-image:url('/styled')" src="/old.png">
        </body></html>'''
        css = b'''/* comment */ @import "nested.css";
        .x { background: url(/background) }
        @font-face {src: url("font.woff2") format("woff2")}
        .x { content: "url(/ignored.png)"; background: url(https://third-party.test/no.png) }
        .x { --picture: url(/custom.png); filter: url(/filter.svg#blur) }
        '''
        profile = Profile(SITE + "/", resources=True, request_interval=1)
        responses = {
            SITE + "/robots.txt": Response(200, b"User-agent: *\nDisallow: /private.png\n"),
            SITE + "/": Response(200, html, {"content-type": "text/html"}),
            SITE + "/static/main.css": Response(200, css, {"content-type": "text/css", "content-length": "11"}, wire_body_bytes=11),
            SITE + "/static/nested.css": Response(200, b".nested{background:url(nested.png)}", {"content-type": "text/css"}),
            SITE + "/static/nested.png": Response(200, PNG, {"content-type": "image/png", "content-length": str(len(PNG))}, wire_body_bytes=len(PNG)),
            SITE + "/static/hero.png": Response(200, PNG, {"content-type": "image/png"}, wire_body_bytes=42),
            SITE + "/static/hero2.png": Response(404, b"missing", {"content-length": "7"}, wire_body_bytes=7),
            SITE + "/inline.png": Response(200, PNG, {"content-type": "image/png"}),
            SITE + "/app.js": Response(200, b"console.log(1)", {"content-type": "text/javascript"}),
            SITE + "/styled": Response(200, PNG, {"content-type": "image/png"}),
            SITE + "/background": Response(200, PNG, {"content-type": "image/png"}),
            SITE + "/custom.png": Response(200, PNG, {"content-type": "image/png"}),
            SITE + "/static/font.woff2": Response(200, b"font", {"content-type": "font/woff2"}),
            SITE + "/old.png": Response(301, headers={"location": "/new.png"}),
            SITE + "/new.png": Response(200, PNG, {"content-type": "image/png"}),
        }
        with Crawl(self.path, profile) as crawler:
            robots, _ = crawler.claim(0)
            crawler.finish(robots, responses[robots.url], 0)
            page, due = crawler.claim(1)
            self.assertEqual(page.kind, "page")
            crawler.finish(page, responses[page.url], 1)
            asset, due = crawler.claim(2)
            self.assertEqual((asset.kind, asset.url), ("asset", SITE + "/static/main.css"))
            crawler.finish(asset, responses[asset.url], 2)
        with Crawl(self.path, profile) as crawler:
            report, requested = self.drain(crawler, responses, now=3)
        self.assertTrue(report["complete"])
        self.assertNotIn(SITE + "/private.png", [url for _, url, _ in requested])
        self.assertTrue(all("third-party.test" not in url for _, url, _ in requested))
        self.assertTrue(all(b[2] - a[2] >= 1 for a, b in zip(requested, requested[1:])))
        audit = audit_resources(report)
        rows = {item["url"]: item for item in audit["resources"]}
        hero = rows[SITE + "/static/hero.png"]
        self.assertEqual(hero["occurrences_count"], 2)
        self.assertEqual(hero["roles"], ["image"])
        self.assertEqual(hero["metadata"]["dimensions"], {"width": 1, "height": 1, "format": "png", "source": "file_header"})
        self.assertEqual(hero["metadata"]["decoded_bytes"], len(PNG))
        self.assertEqual(hero["metadata"]["wire_body_bytes"], 42)
        self.assertEqual(rows[SITE + "/static/hero2.png"]["http_status"], 404)
        self.assertEqual(rows[SITE + "/private.png"]["state"], "skipped")
        self.assertEqual(rows[SITE + "/static/font.woff2"]["roles"], ["font"])
        self.assertEqual(rows[SITE + "/static/nested.css"]["roles"], ["stylesheet"])
        self.assertEqual(rows[SITE + "/old.png"]["redirect_target"], SITE + "/new.png")
        self.assertEqual(rows[SITE + "/new.png"]["roles"], ["image"])
        self.assertEqual(rows[SITE + "/new.png"]["occurrences_count"], 0)
        self.assertEqual(audit["coverage"]["external_references_not_fetched"], 2)
        self.assertTrue(audit["coverage"]["partial"])
        self.assertIn(SITE + "/styled", rows)
        self.assertIn(SITE + "/background", rows)
        self.assertEqual(rows[SITE + "/custom.png"]["occurrences"][0]["role_basis"], "url_extension")
        self.assertNotIn(SITE + "/filter.svg", rows)
        self.assertNotIn(SITE + "/ignored.png", rows)
        for occurrence in hero["occurrences"]:
            self.assertEqual(occurrence["source"], SITE + "/")
            self.assertEqual(occurrence["html_tag"], "img")
            self.assertGreater(occurrence["html_locator"]["line"], 0)

    def test_incomplete_body_and_external_redirect_preserve_evidence(self):
        profile = Profile(SITE + "/", resources=True, request_interval=0)
        responses = {
            SITE + "/robots.txt": Response(404),
            SITE + "/": Response(200, b'<img src="/large"><img src="/external">', {"content-type": "text/html"}),
            SITE + "/large": Response(200, headers={"content-length": "5000000"}, error="response_too_large", retryable=False),
            SITE + "/external": Response(302, headers={"location": "https://outside.test/pixel"},
                                           error="redirect_out_of_scope", retryable=False),
        }
        with Crawl(self.path, profile) as crawler:
            report, requested = self.drain(crawler, responses)
        self.assertEqual(len(requested), 4)
        rows = {item["url"]: item for item in audit_resources(report)["resources"]}
        large = rows[SITE + "/large"]
        self.assertEqual(large["state"], "failed")
        self.assertEqual(large["http_status"], 200)
        self.assertEqual(large["metadata"]["response_error"], "response_too_large")
        self.assertEqual(large["metadata"]["content_length"], 5000000)
        self.assertIsNone(large["metadata"]["decoded_bytes"])
        self.assertIsNone(large["metadata"]["wire_body_bytes"])
        external = rows[SITE + "/external"]
        self.assertEqual(external["state"], "done")
        self.assertEqual(external["http_status"], 302)
        self.assertEqual(external["redirect_target"], "https://outside.test/pixel")
        self.assertIsNone(external["metadata"]["decoded_bytes"])

    def test_resource_result_and_discovery_are_atomic(self):
        profile = Profile(SITE + "/", resources=True, request_interval=0)
        with Crawl(self.path, profile) as crawler:
            robots, _ = crawler.claim(0)
            crawler.finish(robots, Response(404), 0)
            page, _ = crawler.claim(0)
            crawler.finish(page, Response(200, b'<link rel="stylesheet" href="/main.css">', {"content-type": "text/html"}), 0)
            asset, _ = crawler.claim(0)
            crawler.db.execute("""CREATE TEMP TRIGGER fail_resource BEFORE INSERT ON edge
                                WHEN NEW.source_id = %d BEGIN SELECT RAISE(ABORT, 'simulated'); END""" % asset.task_id)
            css = Response(200, b'.a{background:url("/next.png")}', {"content-type": "text/css"})
            with self.assertRaises(sqlite3.IntegrityError):
                crawler.finish(asset, css, 0)
            report = crawler.report()
            self.assertEqual(next(task for task in report["tasks"] if task["url"] == asset.url)["state"], "leased")
            self.assertFalse(any(task["url"] == SITE + "/next.png" for task in report["tasks"]))
            self.assertFalse(any(attempt["url"] == asset.url for attempt in report["attempts"]))
            crawler.db.execute("DROP TRIGGER fail_resource")
            crawler.finish(asset, css, 0)
            self.assertTrue(any(task["url"] == SITE + "/next.png" for task in crawler.report()["tasks"]))

    def test_discovery_and_reference_limits_are_visible(self):
        with patch("resource_audit.MAX_RESOURCE_REFERENCES", 1):
            found, truncated = extract_html_resources('<img src="/one"><img src="/two">', SITE + "/")
        self.assertEqual(len(found), 1)
        self.assertTrue(truncated)
        profile = Profile(SITE + "/", resources=True, request_interval=0)
        with patch("resource_audit.MAX_RESOURCE_REFERENCES", 1), Crawl(self.path, profile) as crawler:
            crawler.finish(crawler.claim(0)[0], Response(404), 0)
            crawler.finish(crawler.claim(0)[0], Response(200, b'<img src="/one"><img src="/two">', {"content-type": "text/html"}), 0)
            crawler.finish(crawler.claim(0)[0], Response(404), 0)
            truncated_report = crawler.report()
        self.assertFalse(truncated_report["complete"])
        self.assertEqual(truncated_report["coverage"]["reasons"], ["resource_discovery_truncated"])
        self.assertEqual(audit_resources(truncated_report)["coverage"]["truncated_sources"], [SITE + "/"])
        profile = Profile(SITE + "/", resources=True, request_interval=0, max_discovered=7)
        html = ''.join(f'<img src="/{i}.png">' for i in range(10)).encode()
        with Crawl(Path(self.directory.name) / "limited.sqlite", profile) as crawler:
            crawler.finish(crawler.claim(0)[0], Response(404), 0)
            crawler.finish(crawler.claim(0)[0], Response(200, html, {"content-type": "text/html"}), 0)
            report = crawler.report()
        self.assertTrue(report["coverage"]["limited"])
        self.assertTrue(audit_resources(report)["coverage"]["partial"])
        self.assertEqual(len(report["tasks"]), 7)
        self.assertTrue(any(item["state"] == "not_queued" for item in audit_resources(report)["resources"]))

    def test_common_image_headers_and_unsupported_data(self):
        self.assertEqual(image_dimensions(PNG)["width"], 1)
        self.assertEqual(image_dimensions(b"GIF89a\x03\x00\x02\x00\x00\x00\x00")["height"], 2)
        jpeg = b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\x02\x00\x03\x01\x01\x11\x00"
        self.assertEqual((image_dimensions(jpeg)["width"], image_dimensions(jpeg)["height"]), (3, 2))
        webp = b"RIFF" + (22).to_bytes(4, "little") + b"WEBPVP8X" + (10).to_bytes(4, "little") + b"\0\0\0\0\x02\0\0\x01\0\0"
        self.assertEqual((image_dimensions(webp)["width"], image_dimensions(webp)["height"]), (3, 2))
        self.assertIsNone(image_dimensions(b"<svg width='10' height='20'/ >"))
        self.assertIsNone(image_dimensions(b"\x89PNG\r\n\x1a\n"))
        corrupt = bytearray(PNG)
        corrupt[16] ^= 1
        self.assertIsNone(image_dimensions(bytes(corrupt)))


if __name__ == "__main__":
    unittest.main()
