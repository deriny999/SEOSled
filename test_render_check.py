from __future__ import annotations

import base64
import json
import os
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from crawler import Response
from render_check import (MAX_SCRIPTS_PER_PAGE, _browser_executable, _entry, _next_image_source, _run_browser, render_check,
                          select_sample)


SITE = "https://example.test"
HTML = {"content-type": "text/html; charset=utf-8"}
JS = {"content-type": "application/javascript; charset=utf-8"}


class FakeTransport:
    user_agent = "SeoAuditCrawler/0.1.2"

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, claim, *, deadline_seconds=None):
        self.calls.append((claim.kind, claim.url, deadline_seconds))
        return self.responses.get(claim.url, Response(404))


class SelectionAndPolicyTests(unittest.TestCase):
    def setUp(self):
        capability = patch("render_check.importlib.util.find_spec", return_value=True)
        capability.start()
        self.addCleanup(capability.stop)

    def test_deterministic_selection_and_scope(self):
        report = {"profile": {"seed": SITE + "/"}, "tasks": [
            {"kind": "page", "state": "done", "reason": "html", "url": SITE + "/z"},
            {"kind": "page", "state": "done", "reason": "html", "url": SITE + "/a"},
            {"kind": "page", "state": "pending", "reason": "html", "url": SITE + "/b"},
        ]}
        self.assertEqual(select_sample(SITE, crawl_report=report, limit=1), [SITE + "/a"])
        self.assertEqual(select_sample(SITE, paths=["/z", "/a", "/z"]), [SITE + "/z", SITE + "/a"])
        with self.assertRaises(ValueError):
            select_sample(SITE, paths=["https://other.test/"])
        with self.assertRaises(ValueError):
            select_sample(SITE, crawl_report=report, limit=11)

    def test_robots_failure_is_fail_closed(self):
        fetch = FakeTransport({SITE + "/robots.txt": Response(429, headers={"retry-after": "100"})})
        result = render_check(SITE, [SITE + "/page"], fetch, interval=0.001, max_seconds=2)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["robots"]["reason"], "robots_unavailable")
        self.assertEqual(result["pages"][0]["reason"], "robots_unavailable")
        self.assertEqual([call[0] for call in fetch.calls], ["robots"])

    def test_robots_redirect_and_script_allowlist(self):
        body = b'''<script src="/ok.js"></script><script src="/secret.js"></script>
        <script src="https://other.test/x.js"></script><script src="/api"></script>
        <template><script src="/not-executed.js"></script></template>'''
        fetch = FakeTransport({
            SITE + "/robots.txt": Response(302, headers={"location": "/policy"}),
            SITE + "/policy": Response(200, b"User-agent: *\nDisallow: /secret.js\n"),
            SITE + "/page": Response(200, body, HTML),
            SITE + "/ok.js": Response(302, headers={"location": "/redirected.js"}),
        })
        snapshot = {"title": "", "descriptions": [], "h1": [], "canonical": [],
                    "meta_robots": [], "same_origin_links": []}
        browser = {"static": snapshot, "rendered": snapshot, "blocked_resources": [], "errors": []}
        with patch("render_check._run_browser", return_value=(browser, "")) as run:
            result = render_check(SITE, [SITE + "/page"], fetch, interval=0.001, max_seconds=2)
        self.assertEqual([call[1] for call in fetch.calls],
                         [SITE + "/robots.txt", SITE + "/policy", SITE + "/page", SITE + "/ok.js"])
        self.assertEqual(run.call_args.args[0]["scripts"], [])
        self.assertEqual({x["reason"] for x in result["pages"][0]["blocked_resources"]},
                         {"http_status", "robots", "out_of_scope", "script_extension"})
        self.assertEqual(result["status"], "partial")

    def test_budget_and_redirected_document_never_reach_browser(self):
        fetch = FakeTransport({SITE + "/robots.txt": Response(404),
                               SITE + "/a": Response(302, headers={"location": "/b"})})
        with patch("render_check._run_browser") as run:
            result = render_check(SITE, [SITE + "/a", SITE + "/b"], fetch,
                                  interval=0.001, max_seconds=2, max_requests=2)
        run.assert_not_called()
        self.assertEqual([p["reason"] for p in result["pages"]], ["http_status", "request_budget"])
        self.assertEqual(len(result["requests"]), 2)

    def test_missing_optional_dependency_makes_no_requests(self):
        fetch = FakeTransport({})
        with patch("render_check.importlib.util.find_spec", return_value=None):
            result = render_check(SITE, [SITE + "/page"], fetch, interval=0.001, max_seconds=2)
        self.assertEqual(result["pages"][0]["reason"], "playwright_not_installed")
        self.assertEqual(fetch.calls, [])

    def test_script_limit_counts_failed_fetches(self):
        body = "".join(f'<script src=\"/{i}.js\"></script>' for i in range(20)).encode()
        fetch = FakeTransport({SITE + "/robots.txt": Response(404),
                               SITE + "/page": Response(200, body, HTML)})
        snapshot = {"title": "", "descriptions": [], "h1": [], "canonical": [],
                    "meta_robots": [], "same_origin_links": []}
        with patch("render_check._run_browser", return_value=(
            {"static": snapshot, "rendered": snapshot, "blocked_resources": [], "errors": []}, "")):
            result = render_check(SITE, [SITE + "/page"], fetch, interval=0.001, max_seconds=3)
        self.assertEqual(len([call for call in fetch.calls if call[0] == "script"]), MAX_SCRIPTS_PER_PAGE)
        self.assertEqual(sum(row["reason"] == "script_limit"
                             for row in result["pages"][0]["blocked_resources"]), 4)


class ExtendedReplayPolicyTests(unittest.TestCase):
    @staticmethod
    def worker_result(discovered=(), *, changed=False):
        static = {"title": "Before", "descriptions": [], "h1": [], "h2": ["Old"],
                  "canonical": [], "meta_robots": [], "same_origin_links": [SITE + "/old"],
                  "image_count": 1, "body_text_length": 3, "body_text_fnv1a32": "11111111"}
        rendered = {**static}
        if changed:
            rendered.update(title="After", h2=["New"], same_origin_links=[SITE + "/old", SITE + "/new"],
                            image_count=2, body_text_length=7, body_text_fnv1a32="22222222")
        return {"static": static, "rendered": rendered, "errors": [], "blocked_resources": [],
                "discovered_resources": [{"url": url, "type": kind, "phase": "rendered"}
                                         for url, kind in discovered]}

    def test_typed_resources_and_dynamic_imports_are_checked_and_replayed(self):
        fetch = FakeTransport({
            SITE + "/robots.txt": Response(200, b"User-agent: *\nDisallow: /private.woff2\n"),
            SITE + "/page": Response(200, b"<title>Before</title>", HTML),
            SITE + "/main.js": Response(200, b"import('/chunk.mjs')", JS),
            SITE + "/style.css": Response(200, b"body{}", {"content-type": "text/css"}),
            SITE + "/wrong.css": Response(200, b"<html>wrong</html>", HTML),
            SITE + "/redirect.png": Response(302, headers={"location": "/other.png"}),
            SITE + "/chunk.mjs": Response(200, b"document.title='After'", JS),
        })
        outputs = iter([
            self.worker_result([(SITE + "/main.js", "script"), (SITE + "/style.css", "stylesheet"),
                                (SITE + "/wrong.css", "stylesheet"), (SITE + "/redirect.png", "image"),
                                (SITE + "/private.woff2", "font"), (SITE + "/api", "script"),
                                ("https://external.test/tracker.js", "script")]),
            self.worker_result([(SITE + "/chunk.mjs", "script")]),
            self.worker_result(changed=True),
        ])
        replay_assets = []

        def worker(payload, timeout):
            replay_assets.append({(entry["url"], entry["type"]) for entry in payload["assets"]})
            return next(outputs), ""

        with patch("render_check._run_browser", side_effect=worker), \
             patch("render_check.importlib.util.find_spec", return_value=True):
            result = render_check(SITE, [SITE + "/page"], fetch, mode="browser",
                                  interval=0.001, max_seconds=4)
        page = result["pages"][0]
        self.assertEqual(result["status"], "partial")
        self.assertEqual(page["replay_passes"], 3)
        self.assertEqual(page["dom_only_links"], [SITE + "/new"])
        self.assertEqual({row["field"] for row in page["changes"]},
                         {"title", "h2", "same_origin_links", "image_count", "body_text_length",
                          "body_text_fnv1a32"})
        self.assertEqual(replay_assets[0], set())
        self.assertEqual(replay_assets[1], {(SITE + "/main.js", "script"),
                                            (SITE + "/style.css", "stylesheet")})
        self.assertIn((SITE + "/chunk.mjs", "script"), replay_assets[2])
        self.assertEqual({item["reason"] for item in page["asset_discoveries"] if item["reason"]},
                         {"out_of_scope", "robots", "asset_extension", "asset_content_type", "http_status"})
        self.assertEqual([call[0] for call in fetch.calls], ["robots", "page"] + ["asset"] * 5)
        self.assertNotIn(SITE + "/api", [call[1] for call in fetch.calls])
        self.assertEqual(next(x for x in page["asset_discoveries"] if x["url"].endswith("chunk.mjs"))
                         ["first_seen_pass"], 2)

    def test_limits_apply_before_any_extra_fetch(self):
        fetch = FakeTransport({SITE + "/robots.txt": Response(404),
                               SITE + "/page": Response(200, b"page", HTML),
                               SITE + "/1.js": Response(200, b"111111", JS),
                               SITE + "/2.js": Response(200, b"222222", JS),
                               SITE + "/large.js": Response(200, b"x" * 11, JS)})
        outputs = iter([self.worker_result([(SITE + "/large.js", "script"),
                                            (SITE + "/1.js", "script"), (SITE + "/2.js", "script")]),
                        self.worker_result()])
        with patch("render_check._run_browser", side_effect=lambda *args: (next(outputs), "")), \
             patch("render_check.importlib.util.find_spec", return_value=True), \
             patch("render_check.MAX_ASSET_BYTES_PER_PAGE", 10):
            result = render_check(SITE, [SITE + "/page"], fetch, mode="browser",
                                  interval=0.001, max_seconds=3)
        by_url = {row["url"]: row for row in result["pages"][0]["asset_discoveries"]}
        self.assertEqual(by_url[SITE + "/large.js"]["reason"], "response_too_large")
        self.assertEqual(by_url[SITE + "/1.js"]["status"], "fetched")
        self.assertEqual(by_url[SITE + "/2.js"]["reason"], "asset_bytes_limit")

    def test_next_image_requires_declared_local_target_and_robots(self):
        valid = SITE + "/_next/image?url=%2Fimages%2Fphoto.jpg&w=640&q=75"
        private = SITE + "/_next/image?url=%2Fprivate%2Fphoto.jpg&w=640&q=75"
        remote = SITE + "/_next/image?url=https%3A%2F%2Fexternal.test%2Fphoto.jpg&w=640&q=75"
        dynamic = SITE + "/_next/image?url=%2Fimages%2Fdynamic.jpg&w=640&q=75"
        html = ("<base href='/sub/'>" + "".join(
            f'<img src="../_next/image?{url.split("?", 1)[1].replace("&", "&amp;")}">'
            for url in (valid, private, remote))).encode()
        fetch = FakeTransport({SITE + "/robots.txt": Response(200, b"User-agent: *\nDisallow: /private/\n"),
                               SITE + "/page": Response(200, html, HTML),
                               valid: Response(200, b"fixture", {"content-type": "image/webp"})})
        outputs = iter([self.worker_result([(url, "image") for url in (valid, private, remote, dynamic)]),
                        self.worker_result()])
        with patch("render_check._run_browser", side_effect=lambda *args: (next(outputs), "")), \
             patch("render_check.importlib.util.find_spec", return_value=True):
            result = render_check(SITE, [SITE + "/page"], fetch, mode="browser",
                                  interval=0.001, max_seconds=3)
        rows = {row["url"]: row for row in result["pages"][0]["asset_discoveries"]}
        self.assertEqual(rows[valid]["status"], "fetched")
        self.assertEqual(rows[private]["reason"], "robots")
        self.assertEqual(rows[remote]["reason"], "optimizer_parameters")
        self.assertEqual(rows[dynamic]["reason"], "optimizer_not_declared")
        self.assertEqual([call[1] for call in fetch.calls], [SITE + "/robots.txt", SITE + "/page", valid])
        for query in ("url=%2Fimg.jpg&w=640&q=75&q=1", "url=%2Fimg.jpg&w=9999&q=75",
                      "url=%2F..%2Fimg.jpg&w=640&q=75", "url=%2Fapi&w=640&q=75",
                      "url=%2Fimg.jpg%3Fv%3D1&w=640&q=75"):
            self.assertEqual(_next_image_source(SITE + "/_next/image?" + query), "")

    def test_replay_and_request_budget_bound_discovery(self):
        fetch = FakeTransport({SITE + "/robots.txt": Response(404),
                               SITE + "/page": Response(200, b"page", HTML),
                               SITE + "/1.js": Response(200, b"1", JS),
                               SITE + "/2.js": Response(200, b"2", JS)})
        outputs = iter([self.worker_result([(SITE + "/1.js", "script")]),
                        self.worker_result([(SITE + "/2.js", "script")]),
                        self.worker_result([(SITE + "/3.js", "script")])])
        with patch("render_check._run_browser", side_effect=lambda *args: (next(outputs), "")), \
             patch("render_check.importlib.util.find_spec", return_value=True), \
             patch("render_check.MAX_REPLAY_PASSES", 3):
            result = render_check(SITE, [SITE + "/page"], fetch, mode="browser",
                                  interval=0.001, max_seconds=3)
        self.assertEqual(result["pages"][0]["asset_discoveries"][-1]["reason"], "replay_limit")
        self.assertNotIn(SITE + "/3.js", [call[1] for call in fetch.calls])

        fetch = FakeTransport({SITE + "/robots.txt": Response(404),
                               SITE + "/page": Response(200, b"page", HTML)})
        with patch("render_check._run_browser", return_value=(
                self.worker_result([(SITE + "/1.js", "script")]), "")), \
             patch("render_check.importlib.util.find_spec", return_value=True):
            result = render_check(SITE, [SITE + "/page"], fetch, mode="browser", max_requests=2,
                                  interval=0.001, max_seconds=3)
        self.assertEqual(result["pages"][0]["asset_discoveries"][0]["reason"], "request_budget")
        self.assertEqual(len(fetch.calls), 2)


@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS") == "1" and _browser_executable(None),
                     "set SEO_CRAWLER_BROWSER_TESTS=1 and install Chrome or Edge")
class BrowserIsolationTests(unittest.TestCase):
    def test_extended_replay_dynamic_assets_and_network_isolation(self):
        connections = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                connections.append(self.path)
                self.send_response(200)
                self.end_headers()

            def do_POST(self):
                connections.append("POST " + self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        pixel = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
                                 "AAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                target = f"http://127.0.0.1:{server.server_port}"
                body = f'''<!doctype html><html lang="en"><head><title>Before</title>
                  <link rel="stylesheet" href="/style.css"><script type="module" src="/main.mjs"></script>
                  </head><body><h1>Before</h1><h2>Initial</h2><img src="/pixel.png">
                  <img src="/_next/image?url=%2Foriginal.png&amp;w=640&amp;q=75">
                  <a href="/old">Old</a><form action="{target}/post" method="post"></form><script>
                  fetch('/api.js').catch(() => {{}});
                  try {{ new XMLHttpRequest(); }} catch (_) {{}}
                  try {{ new WebSocket('ws://127.0.0.1:{server.server_port}/socket'); }} catch (_) {{}}
                  navigator.sendBeacon({json.dumps(target + '/beacon')}, 'x');
                  document.querySelector('form').submit();
                  let img = new Image(); img.src = {json.dumps(target + '/leak.png')}; document.body.appendChild(img);
                  let dyn = new Image(); dyn.src = '/_next/image?url=%2Fdynamic.png&w=640&q=75';
                  document.body.appendChild(dyn);
                  </script></body></html>'''.encode()
                responses = {
                    SITE + "/robots.txt": Response(404), SITE + "/page": Response(200, body, HTML),
                    SITE + "/style.css": Response(200, b'''@import url('/nested.css');
                        @font-face {font-family: TestFont;src: url('/test.woff2')}
                        body {font-family: TestFont; background-image: url('/bg.png')}''',
                        {"content-type": "text/css"}),
                    SITE + "/nested.css": Response(200, b"h1 { color: red }", {"content-type": "text/css"}),
                    SITE + "/test.woff2": Response(200, b"font fixture", {"content-type": "font/woff2"}),
                    SITE + "/bg.png": Response(200, pixel, {"content-type": "image/png"}),
                    SITE + "/pixel.png": Response(200, pixel, {"content-type": "image/png"}),
                    SITE + "/_next/image?url=%2Foriginal.png&w=640&q=75":
                        Response(200, pixel, {"content-type": "image/png"}),
                    SITE + "/main.mjs": Response(200, b"import {value} from '/part.mjs'; "
                        b"document.title=value; import('/late.mjs').then(m => m.update());", JS),
                    SITE + "/part.mjs": Response(200, b"export const value = 'After';", JS),
                    SITE + "/late.mjs": Response(200, b'''export function update() {
                        document.querySelector('h2').textContent = 'Dynamic';
                        document.body.insertAdjacentHTML('beforeend', '<a href="/js-only">New link</a><button></button>');
                    }''', JS),
                }
                fetch = FakeTransport(responses)
                result = render_check(SITE, [SITE + "/page"], fetch, mode="browser", accessibility=True,
                                      max_requests=30, interval=0.001, max_seconds=45, wait_seconds=0.15)
                self.assertEqual(result["status"], "partial", result)
                page = result["pages"][0]
                self.assertEqual(page["static"]["title"], "Before", result)
                self.assertEqual(page["rendered"]["title"], "After", result)
                self.assertEqual(page["rendered"]["h2"], ["Dynamic"], result)
                self.assertEqual(page["dom_only_links"], [SITE + "/js-only"])
                self.assertGreaterEqual(page["replay_passes"], 4)
                discoveries = {item["url"]: item for item in page["asset_discoveries"]}
                for url in ("/style.css", "/nested.css", "/test.woff2", "/bg.png", "/pixel.png",
                            "/main.mjs", "/part.mjs", "/late.mjs"):
                    self.assertEqual(discoveries[SITE + url]["status"], "fetched", result)
                self.assertGreater(discoveries[SITE + "/late.mjs"]["first_seen_pass"], 1)
                self.assertEqual(discoveries[target + "/leak.png"]["reason"], "out_of_scope")
                self.assertEqual(discoveries[SITE + "/_next/image?url=%2Foriginal.png&w=640&q=75"]
                                 ["status"], "fetched")
                self.assertEqual(discoveries[SITE + "/_next/image?url=%2Fdynamic.png&w=640&q=75"]
                                 ["reason"], "optimizer_not_declared")
                self.assertIn("fetch", {x["type"] for x in page["blocked_resources"]})
                self.assertIn("form.submit", {x["type"] for x in page["blocked_resources"]})
                self.assertIn("WebSocket", {x["type"] for x in page["blocked_resources"]})
                self.assertNotIn(SITE + "/api.js", [call[1] for call in fetch.calls])
                self.assertEqual(page["accessibility"]["provenance"]["source"], "isolated_rendered_dom")
                self.assertIn("button_no_name_hint", {x["rule"] for x in page["accessibility"]["findings"]})
                self.assertNotIn("<html", json.dumps(result).lower())
                self.assertEqual(connections, [])
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_dom_comparison_and_blocked_network_attempts(self):
        connections = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                connections.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"unexpected")

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                target = f"http://127.0.0.1:{server.server_port}/leak"
                body = f'''<!doctype html><html><head><title>Before</title>
                  <meta name="description" content="Original"><meta name="robots" content="index">
                  <link rel="canonical" href="/original"><script src="/allowed.js"></script></head>
                  <body><h1>Old heading</h1><a href="/old">Old</a><script>
                  fetch({json.dumps(target)}).catch(() => {{}});
                  try {{ new WebSocket('ws://127.0.0.1:{server.server_port}/socket'); }} catch (_) {{}}
                  let img = new Image(); img.src = {json.dumps(target)};
                  let external = document.createElement('script'); external.src = '/api.js';
                  document.body.appendChild(external);
                  </script></body></html>'''.encode()
                script = b'''document.addEventListener('DOMContentLoaded', () => {
                  document.title = 'After'; document.querySelector('h1').textContent = 'New heading';
                  document.querySelector('meta[name=description]').content = 'Changed';
                  document.querySelector('meta[name=robots]').content = 'noindex';
                  document.querySelector('link[rel=canonical]').href = '/updated';
                  document.querySelector('a').href = '/new';
                });'''
                fetch = FakeTransport({SITE + "/robots.txt": Response(404),
                                       SITE + "/page": Response(200, body, HTML),
                                       SITE + "/allowed.js": Response(200, script, JS)})
                result = render_check(SITE, [SITE + "/page"], fetch, max_seconds=30,
                                      interval=0.001, wait_seconds=0.2)
                self.assertEqual(result["status"], "partial", result)
                page = result["pages"][0]
                self.assertNotIn("accessibility", page)
                self.assertEqual(page["static"]["title"], "Before")
                self.assertEqual(page["rendered"]["title"], "After")
                self.assertEqual({row["field"] for row in page["changes"]},
                                 {"title", "descriptions", "h1", "canonical", "meta_robots", "same_origin_links"})
                self.assertIn("WebSocket", {row["type"] for row in page["blocked_resources"]})
                self.assertTrue(any(row["url"].endswith("/api.js") for row in page["blocked_resources"]))
                self.assertEqual([call[1] for call in fetch.calls],
                                 [SITE + "/robots.txt", SITE + "/page", SITE + "/allowed.js"])
                self.assertEqual(connections, [])
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_infinite_javascript_is_killed_on_deadline(self):
        response = Response(200, b"<html><script>while(true) {}</script></html>", HTML)
        payload = {"document": _entry(SITE + "/hang", response), "scripts": [],
                   "wait_seconds": 0, "user_agent": "SeoAuditCrawler/0.1.2"}
        start = time.monotonic()
        result, error = _run_browser(payload, timeout=5)
        elapsed = time.monotonic() - start
        self.assertIsNone(result)
        self.assertEqual(error, "browser_timeout")
        self.assertLess(elapsed, 9)

    def test_infinite_getter_during_dom_extraction_is_killed(self):
        body = b"<html><title>Before</title><script>Object.defineProperty(document, 'title', {get() { while(true) {} }});</script></html>"
        payload = {"document": _entry(SITE + "/hang", Response(200, body, HTML)), "scripts": [],
                   "wait_seconds": 0, "user_agent": "SeoAuditCrawler/0.1.2"}
        start = time.monotonic()
        result, error = _run_browser(payload, timeout=5)
        self.assertIsNone(result)
        self.assertEqual(error, "browser_timeout")
        self.assertLess(time.monotonic() - start, 9)

    def test_content_security_policy_is_preserved(self):
        body = b"<title>Before</title><script>document.title = 'After'</script>"
        response = Response(200, body, {**HTML, "content-security-policy": "script-src 'none'"})
        payload = {"document": _entry(SITE + "/csp", response), "scripts": [],
                   "wait_seconds": 0, "user_agent": "SeoAuditCrawler/0.1.2"}
        result, error = _run_browser(payload, timeout=15)
        self.assertFalse(error, (result, error))
        self.assertEqual(result["static"]["title"], "Before")
        self.assertEqual(result["rendered"]["title"], "Before")
        self.assertTrue(result["errors"])

    def test_blocked_resource_diagnostic_does_not_hide_javascript_errors(self):
        text = "Failed to load resource: net::ERR_BLOCKED_BY_CLIENT.Inspector"
        body = ("<title>Original</title><img src='/pixel.png'><script>"
                + "console.error(" + json.dumps(text) + ");throw new Error('fixture-error')"
                + "</script>").encode()
        payload = {"document": _entry(SITE + "/", Response(200, body, HTML)), "scripts": [],
                   "wait_seconds": 0.1, "user_agent": "SeoAuditCrawler/0.1.2"}
        result, error = _run_browser(payload, timeout=15)
        self.assertFalse(error, (result, error))
        self.assertEqual(sum(item["message"] == text for item in result["errors"]), 1)
        self.assertTrue(any(item["type"] == "javascript" and item["message"] == "fixture-error"
                            for item in result["errors"]))
        self.assertEqual(len(result["blocked_resources"]), 2)


if __name__ == "__main__":
    unittest.main()
