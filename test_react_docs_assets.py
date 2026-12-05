"""Mocked asset scope, immutable replay and fail-closed capture contracts."""
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments import react_docs_assets as p

OPTIONAL = all(importlib.util.find_spec(name) for name in ("httpx", "protego", "lxml"))
SCRIPT = p.source.BASE + "/_next/static/chunks/pages/%5B%5B...markdownPath%5D%5D.js"
STYLE = p.source.BASE + "/_next/static/css/site.css"
FONT = p.source.BASE + "/_next/static/media/site.woff2"
ASSETS = dict(sorted({SCRIPT: "script", STYLE: "stylesheet", FONT: "font"}.items()))
BODY = (b'<html><head><title>React</title>'
        b'<script src="/_next/static/chunks/pages/%5B%5B...markdownPath%5D%5D.js"></script>'
        b'<link rel="stylesheet" href="/_next/static/css/site.css">'
        b'<link rel="preload" as="font" href="/_next/static/media/site.woff2">'
        b'</head><body><main><h1>React</h1></main></body></html>')
ALLOW = b"User-agent: *\nAllow: /\n"
CSP = "default-src 'self'; script-src 'self'"


@contextmanager
def virtual_time():
    tick = [1000.0]
    def wait(seconds):
        tick[0] += seconds
    with patch.object(p.time, "monotonic", side_effect=lambda: tick[0]), \
            patch.object(p.time, "sleep", side_effect=wait):
        yield


@unittest.skipUnless(OPTIONAL, "optional research dependencies")
class AssetContracts(unittest.TestCase):
    def source_fixture(self, directory, body=BODY):
        import httpx
        real = httpx.Client
        root = Path(directory) / "source"
        seen = []
        def factory(**kwargs):
            def handle(request):
                url = str(request.url)
                seen.append(url)
                if url == p.source.ROBOTS:
                    return httpx.Response(200, content=ALLOW, headers={"content-type": "text/plain"})
                self.assertIn(url, p.source.PAGES)
                return httpx.Response(200, content=body, headers={
                    "content-type": "text/html; charset=utf-8",
                    "content-security-policy": CSP,
                    "content-security-policy-report-only": "default-src 'self'",
                })
            return real(transport=httpx.MockTransport(handle), **kwargs)
        with patch.object(httpx, "Client", side_effect=factory), virtual_time(), redirect_stdout(StringIO()):
            p.source.capture(root)
        self.assertEqual(seen, [p.source.ROBOTS, *p.source.PAGES])
        return root, sha256((root / "manifest.json").read_bytes()).hexdigest()

    @contextmanager
    def asset_transport(self, seen, policy=ALLOW, failure=None):
        import httpx
        real = httpx.Client
        def factory(**kwargs):
            self.assertFalse(kwargs["trust_env"])
            self.assertFalse(kwargs["follow_redirects"])
            self.assertEqual(kwargs["timeout"], 12)
            self.assertEqual(kwargs["headers"]["User-Agent"], p.AGENT)
            self.assertEqual(kwargs["headers"]["Accept-Encoding"], "identity")
            def handle(request):
                url = str(request.url)
                seen.append(url)
                self.assertEqual(request.method, "GET")
                self.assertNotIn("cookie", request.headers)
                if url == p.source.ROBOTS:
                    return httpx.Response(200, content=policy, headers={
                        "content-type": "text/plain", "set-cookie": "scope=robots",
                    })
                self.assertIn(url, ASSETS)
                kind = ASSETS[url]
                mime = {"script": "text/javascript", "stylesheet": "text/css", "font": "font/woff2"}[kind]
                headers = {"content-type": mime}
                status = 200
                if failure == "mime":
                    headers["content-type"] = "text/html"
                elif failure == "encoding":
                    headers["content-encoding"] = "gzip"
                elif failure == "rate":
                    status = 429
                    headers["retry-after"] = "60"
                return httpx.Response(status, headers=headers, stream=httpx.ByteStream(b"sealed asset"))
            return real(transport=httpx.MockTransport(handle), **kwargs)
        with patch.object(httpx, "Client", side_effect=factory), virtual_time(), redirect_stdout(StringIO()):
            yield

    def acquire(self, source, expected, target):
        seen = []
        with self.asset_transport(seen):
            p.capture(source, target, expected)
        self.assertEqual(seen, [p.source.ROBOTS, *ASSETS])
        return sha256((target / "manifest.json").read_bytes()).hexdigest()

    def test_exact_capture_and_offline_typed_join(self):
        import httpx
        with tempfile.TemporaryDirectory() as temporary:
            source, expected = self.source_fixture(temporary)
            target = Path(temporary) / "assets"
            receipt = self.acquire(source, expected, target)
            source_raw = (source / "manifest.json").read_bytes()
            asset_raw = (target / "manifest.json").read_bytes()
            with patch.object(httpx, "Client", side_effect=AssertionError("live replay")):
                records, pages, assets = p.load(source, target, expected, receipt)
            self.assertEqual(set(records), {p.source.ROBOTS, *p.source.PAGES, *ASSETS})
            self.assertEqual(pages, p.source.PAGES)
            self.assertEqual(assets, ASSETS)
            self.assertEqual(records[pages[0]].headers["content-security-policy"], CSP)
            self.assertIn("content-security-policy-report-only", records[pages[0]].headers)
            self.assertEqual((source / "manifest.json").read_bytes(), source_raw)
            self.assertEqual((target / "manifest.json").read_bytes(), asset_raw)
            manifest = json.loads(asset_raw)
            self.assertEqual(manifest["attempt_started"], [0.0, 5.0, 10.0, 15.0])
            self.assertTrue(all(row["body_complete"] for row in manifest["responses"]))
            self.assertEqual(manifest["scope_sha256"], p.digest((target / "scope.json").read_bytes()))

    def test_source_manifest_and_body_tampering_prevents_requests(self):
        import httpx
        with tempfile.TemporaryDirectory() as temporary:
            source, expected = self.source_fixture(temporary)
            target = Path(temporary) / "assets"
            with patch.object(httpx, "Client", side_effect=AssertionError("unapproved request")):
                with self.assertRaisesRegex(ValueError, "source manifest checksum"):
                    p.capture(source, target, "0" * 64)
                manifest = json.loads((source / "manifest.json").read_bytes())
                (source / manifest["responses"][1]["body"]).write_bytes(b"tampered")
                with self.assertRaisesRegex(ValueError, "body receipt"):
                    p.capture(source, target, expected)
            self.assertFalse(target.exists())

    def test_asset_population_bound_prevents_requests(self):
        import httpx
        body = b"<html><head>" + b"".join(
            f'<script src="/_next/static/chunks/{i}.js"></script>'.encode() for i in range(33)
        ) + b"</head><body>React</body></html>"
        with tempfile.TemporaryDirectory() as temporary:
            source, expected = self.source_fixture(temporary, body)
            target = Path(temporary) / "assets"
            with patch.object(httpx, "Client", side_effect=AssertionError("unapproved request")):
                with self.assertRaisesRegex(ValueError, "declared typed asset scope"):
                    p.capture(source, target, expected)
            self.assertFalse(target.exists())

    def test_fresh_robots_must_allow_documents_and_assets(self):
        for denied in (b"/_next/static/", b"/learn/"):
            with self.subTest(denied=denied), tempfile.TemporaryDirectory() as temporary:
                source, expected = self.source_fixture(temporary)
                target = Path(temporary) / "assets"
                seen = []
                with self.asset_transport(seen, b"User-agent: *\nDisallow: " + denied + b"\n"):
                    with self.assertRaisesRegex(ValueError, "robots denial"):
                        p.capture(source, target, expected)
                self.assertEqual(seen, [p.source.ROBOTS])
                raw = (target / "manifest.json").read_bytes()
                self.assertFalse(json.loads(raw)["complete"])
                with self.assertRaisesRegex(ValueError, "asset capture history"):
                    p.load(source, target, expected, p.digest(raw))

    def test_bad_response_headers_halt_without_body_or_retry(self):
        for failure in ("mime", "encoding", "rate"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temporary:
                source, expected = self.source_fixture(temporary)
                target = Path(temporary) / "assets"
                seen = []
                with self.asset_transport(seen, failure=failure):
                    with self.assertRaisesRegex(ValueError, "asset capture incomplete"):
                        p.capture(source, target, expected)
                self.assertEqual(seen, [p.source.ROBOTS, next(iter(ASSETS))])
                manifest = json.loads((target / "manifest.json").read_bytes())
                self.assertFalse(manifest["complete"])
                self.assertEqual(len(manifest["responses"]), 2)
                self.assertIsNone(manifest["responses"][1]["body"])
                self.assertFalse(manifest["responses"][1]["body_complete"])

    def test_replay_rejects_type_population_scope_and_body_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, expected = self.source_fixture(temporary)
            target = Path(temporary) / "assets"
            receipt = self.acquire(source, expected, target)
            raw = (target / "manifest.json").read_bytes()
            cases = ("kind", "incomplete", "missing", "spacing")
            for change in cases:
                manifest = json.loads(raw)
                if change == "kind":
                    manifest["responses"][1]["kind"] = "font"
                elif change == "incomplete":
                    manifest["complete"] = False
                elif change == "missing":
                    manifest["responses"].pop()
                else:
                    manifest["attempt_started"][1] = 4.0
                altered = p.encoded(manifest)
                (target / "manifest.json").write_bytes(altered)
                with self.subTest(change=change), self.assertRaises(ValueError):
                    p.load(source, target, expected, p.digest(altered))
            (target / "manifest.json").write_bytes(raw)
            plan = (target / "scope.json").read_bytes()
            value = json.loads(plan)
            value["max_seconds"] += 1
            (target / "scope.json").write_bytes(p.encoded(value))
            with self.assertRaisesRegex(ValueError, "asset scope binding"):
                p.load(source, target, expected, receipt)
            (target / "scope.json").write_bytes(plan)
            manifest = json.loads(raw)
            (target / manifest["responses"][1]["body"]).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "asset body receipt"):
                p.load(source, target, expected, receipt)


if __name__ == "__main__":
    unittest.main()
