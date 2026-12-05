"""Offline React source pilot contracts; no real HTTP or browser requests."""
from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from crawler import Response
from experiments import react_docs_pilot as p

AVAILABLE = all(importlib.util.find_spec(name) for name in ("httpx", "protego", "lxml", "scrapy"))
BODY = b"""<html><head><title>React</title>
<script src="/_next/static/main.js"></script>
<script src="/_next/static/chunks/%5B%5B...path%5D%5D.js"></script>
<link rel="stylesheet" href="/_next/static/style.css">
<link rel="preload" as="font" href="/_next/static/media/font.woff2">
<link rel="modulepreload" href="/_next/static/module.mjs">
<script src="https://cdn.example/script.js"></script>
<script src="/_next/static/query.js?v=1"></script>
<script src="/api/script.js"></script>
<script src="/_next/static/mismatch.css"></script>
<link rel="canonical" href="/learn/your-first-component">
<script>window.example = true;</script>
</head><body><h1>React</h1><p>Known source content.</p>
<iframe src="/sandbox"></iframe><iframe srcdoc="inline"></iframe>
<a href="/learn/your-first-component">Learn</a></body></html>"""


class ReactPilotTests(unittest.TestCase):
    def test_literal_static_asset_scope(self):
        for path, kind in (
            ("/_next/static/a.js", "script"),
            ("/_next/static/%5B%5B...path%5D%5D.mjs", "script"),
            ("/_next/static/a.css", "stylesheet"),
            ("/_next/static/font.woff2", "font"),
        ):
            self.assertEqual(p.asset_kind(p.BASE + path), kind)
        for url in (
            None, "https://elsewhere.example/_next/static/a.js",
            p.BASE + "/_next/static/a.js?", p.BASE + "/_next/static/a.js#",
            p.BASE + "/_next/static/a.js?v=1", p.BASE + "/_next/static/a.js#x",
            p.BASE + "/_next/static/%2e%2e/a.js", p.BASE + "/_next/static/../a.js",
            p.BASE + "/_next/static/%255B/a.js", p.BASE + "/_next/static/a.svg",
            p.BASE + "/assets/a.js", p.BASE + "/_next/static/a\tb.js",
        ):
            with self.subTest(url=url):
                self.assertIsNone(p.asset_kind(url))

    @unittest.skipUnless(AVAILABLE, "optional research dependencies")
    def test_inventory_retains_occurrences_and_exclusions(self):
        corpus = {url: Response(200, BODY, {"content-type": "text/html; charset=utf-8"})
                  for url in p.PAGES}
        result = p.dependency_inventory(corpus)
        self.assertEqual(result["declared_occurrences"], 33)
        self.assertEqual(len(result["eligible"]), 5)
        self.assertEqual(result["eligible"][p.BASE + "/_next/static/chunks/%5B%5B...path%5D%5D.js"],
                         "script")
        self.assertEqual(result["excluded_by_reason"], {
            "outside_origin": 3, "outside_static_asset_scope": 3,
            "query_or_fragment": 3, "type_extension_mismatch": 3,
            "unsupported_declaration": 6,
        })
        self.assertEqual(result["assets_fetched"], 0)
        self.assertEqual(result["network_requests"], 0)
        self.assertEqual(result["render_claim"], "not_tested")
        row = result["pages"][p.PAGES[0]]
        self.assertEqual(row["eligible_occurrences"], 5)
        self.assertEqual(row["inline_scripts"], 1)
        self.assertEqual(row["srcdoc_frames"], 1)
        self.assertTrue(all("origin" in d and "resource_type" in d for d in row["declarations"]))
        corpus[p.PAGES[0]] = Response(200, b'<html><head><base href="https://other.example"></head></html>', {})
        with self.assertRaisesRegex(ValueError, "document base"):
            p.dependency_inventory(corpus)

    @unittest.skipUnless(AVAILABLE, "optional research dependencies")
    def test_fixed_capture_offline_replay_csp_and_tamper(self):
        import httpx
        real = httpx.Client
        seen = []

        def factory(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            self.assertEqual(kwargs["headers"]["User-Agent"], p.collector.AGENT)

            def handle(request):
                url = str(request.url)
                self.assertEqual(request.method, "GET")
                seen.append(url)
                if url == p.ROBOTS:
                    return httpx.Response(200, content=b"User-agent: *\nAllow: /\n",
                                          headers={"content-type": "text/plain"})
                self.assertIn(url, p.PAGES)
                return httpx.Response(200, content=BODY, headers=[
                    ("content-type", "text/html; charset=utf-8"),
                    ("content-security-policy", "default-src 'self'"),
                    ("content-security-policy", "frame-src https://sandbox.example"),
                    ("content-security-policy-report-only", "script-src 'self'"),
                ])
            return real(transport=httpx.MockTransport(handle), **kwargs)

        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()):
            root = Path(temporary) / "capture"
            out = Path(temporary) / "review"
            with patch.object(httpx, "Client", side_effect=factory), \
                    patch.object(p.collector.time, "sleep", return_value=None):
                p.capture(root)
            self.assertEqual(seen, [p.ROBOTS, *p.PAGES])
            manifest_raw = (root / "manifest.json").read_bytes()
            _, corpus = p.load(root)
            self.assertEqual(corpus[p.PAGES[0]].header_lines["content-security-policy"],
                             ("default-src 'self'", "frame-src https://sandbox.example"))
            self.assertEqual(corpus[p.PAGES[0]].header_lines["content-security-policy-report-only"],
                             ("script-src 'self'",))
            with patch.object(httpx, "Client", side_effect=AssertionError("network replay")):
                p.replay(root, out)
            self.assertEqual((root / "manifest.json").read_bytes(), manifest_raw)
            receipt = json.loads((out / "acceptance.json").read_bytes())
            self.assertTrue(receipt["accepted"])
            self.assertEqual(receipt["html"], 3)
            self.assertEqual(receipt["eligible_unique_dependencies"], 5)
            self.assertEqual(receipt["assets_fetched"], 0)
            self.assertEqual(receipt["render_claim"], "not_tested")
            (root / "bodies" / "01.body").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "body receipt"):
                p.load(root)

    @unittest.skipUnless(AVAILABLE, "optional research dependencies")
    def test_fresh_robots_denial_prevents_page_requests(self):
        import httpx
        real = httpx.Client
        seen = []

        def factory(**kwargs):
            def handle(request):
                seen.append(str(request.url))
                return httpx.Response(200, content=b"User-agent: *\nDisallow: /reference/\n",
                                      headers={"content-type": "text/plain"})
            return real(transport=httpx.MockTransport(handle), **kwargs)

        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(StringIO()):
            root = Path(temporary) / "capture"
            with patch.object(httpx, "Client", side_effect=factory):
                with self.assertRaisesRegex(ValueError, "capture incomplete"):
                    p.capture(root)
            self.assertEqual(seen, [p.ROBOTS])
            with self.assertRaises(ValueError):
                p.load(root)


if __name__ == "__main__":
    unittest.main()
