"""Frozen runtime-script extension contracts; every request is mocked."""
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from io import StringIO
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments import react_docs_runtime_assets as p
from test_react_docs_assets import virtual_time

OPTIONAL = all(importlib.util.find_spec(name) for name in ("httpx", "protego", "lxml"))
BASE = p.base.source.BASE
PRIMARY = dict(sorted({
    **{BASE + f"/_next/static/chunks/initial-{i}.js": "script" for i in range(10)},
    BASE + "/_next/static/css/site.css": "stylesheet",
}.items()))
EXTRAS = {BASE + f"/_next/static/chunks/runtime-{i}.js": "script" for i in range(8)}
ALLOW = b"User-agent: *\nAllow: /\n"
FRESH = ALLOW + b"# fresh runtime policy\n"


@unittest.skipUnless(OPTIONAL, "optional research dependencies")
class RuntimeContracts(unittest.TestCase):
    @contextmanager
    def transport(self, responses, seen):
        import httpx
        real = httpx.Client
        def factory(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            self.assertEqual(kwargs["headers"]["User-Agent"], p.base.AGENT)
            def handle(request):
                url = str(request.url)
                seen.append(url)
                self.assertIn(url, responses)
                body, mime = responses[url]
                return httpx.Response(200, content=body, headers={"content-type": mime})
            return real(transport=httpx.MockTransport(handle), **kwargs)
        with patch.object(httpx, "Client", side_effect=factory), virtual_time(), redirect_stdout(StringIO()):
            yield

    def fixture(self, directory):
        folder = Path(directory)
        source, primary = folder / "source", folder / "primary"
        body = ('<html><head><title>React</title>' + ''.join(
            f'<script src="{u}"></script>' if kind == "script" else f'<link rel="stylesheet" href="{u}">'
            for u, kind in PRIMARY.items()
        ) + '</head><body><h1>React</h1><p>Sealed example.</p></body></html>').encode()
        responses = {p.base.source.ROBOTS: (ALLOW, "text/plain")}
        responses.update({u: (body, "text/html; charset=utf-8") for u in p.base.source.PAGES})
        seen = []
        with self.transport(responses, seen):
            p.base.source.capture(source)
        self.assertEqual(seen, [p.base.source.ROBOTS, *p.base.source.PAGES])
        source_sha = p.base.digest((source / "manifest.json").read_bytes())
        responses = {p.base.source.ROBOTS: (ALLOW, "text/plain")}
        responses.update({u: (b"sealed primary", "text/javascript" if kind == "script" else "text/css")
                          for u, kind in PRIMARY.items()})
        seen = []
        with self.transport(responses, seen):
            p.base.capture(source, primary, source_sha)
        self.assertEqual(seen, [p.base.source.ROBOTS, *PRIMARY])
        primary_sha = p.base.digest((primary / "manifest.json").read_bytes())
        reference = {
            page: {
                "address_verified": True,
                "served": {page: 1, **{u: 1 for u in PRIMARY}},
                "blocked": [{"url": u, "type": "script"} for u in EXTRAS]
                           + [{"url": "https://external.example/analytics.js", "type": "script"},
                              {"url": BASE + "/fonts/not-in-static.woff2", "type": "font"}],
            }
            for page in p.base.source.PAGES
        }
        reference_path = folder / "reference.json"
        reference_path.write_bytes(p.base.encoded(reference))
        reference_sha = p.base.digest(reference_path.read_bytes())
        return source, primary, reference_path, source_sha, primary_sha, reference_sha

    def acquire(self, fixture, runtime, policy=FRESH):
        source, primary, reference, source_sha, primary_sha, reference_sha = fixture
        responses = {p.base.source.ROBOTS: (policy, "text/plain"),
                     **{u: (b"sealed runtime", "text/javascript") for u in EXTRAS}}
        seen = []
        with self.transport(responses, seen):
            p.capture(source, primary, reference, runtime, source_sha, primary_sha, reference_sha)
        self.assertEqual(seen, [p.base.source.ROBOTS, *EXTRAS])
        return p.base.digest((runtime / "manifest.json").read_bytes())

    def test_fixed_extension_and_typed_union_preserves_parents(self):
        import httpx
        with tempfile.TemporaryDirectory() as temporary:
            f = self.fixture(temporary)
            source, primary, reference, source_sha, primary_sha, reference_sha = f
            previous = {path: path.read_bytes() for path in
                        (source / "manifest.json", primary / "manifest.json", reference)}
            runtime = Path(temporary) / "runtime"
            runtime_sha = self.acquire(f, runtime)
            with patch.object(httpx, "Client", side_effect=AssertionError("online replay")):
                records, pages, assets = p.load(
                    source, primary, reference, runtime, source_sha, primary_sha, reference_sha, runtime_sha)
            self.assertEqual(assets, dict(sorted({**PRIMARY, **EXTRAS}.items())))
            self.assertEqual(len(assets), 19)
            self.assertEqual(set(records), {p.base.source.ROBOTS, *pages, *assets})
            self.assertEqual(records[p.base.source.ROBOTS].body, FRESH)
            self.assertTrue(all(records[u].body == b"sealed primary" for u in PRIMARY))
            self.assertTrue(all(records[u].body == b"sealed runtime" for u in EXTRAS))
            for path, raw in previous.items():
                self.assertEqual(path.read_bytes(), raw)
            scope = json.loads((runtime / "scope.json").read_bytes())
            self.assertEqual(scope["primary_assets_manifest_sha256"], primary_sha)
            self.assertEqual(scope["reference_sha256"], reference_sha)
            self.assertEqual(scope["assets"], EXTRAS)
            self.assertEqual(scope["primary_assets"], PRIMARY)
            self.assertEqual(set(scope["robots_scope"]), {*pages, *assets})
            self.assertEqual((scope["request_limit"], scope["max_total"], scope["max_seconds"]),
                             (9, 16 * 1024**2, 240))
            self.assertEqual(p.base.MAX_ASSETS, 32)

    def test_reference_binding_attribution_population_and_disjointness(self):
        import httpx
        with tempfile.TemporaryDirectory() as temporary:
            f = self.fixture(temporary)
            source, primary, reference, source_sha, primary_sha, reference_sha = f
            original = json.loads(reference.read_bytes())
            with patch.object(httpx, "Client", side_effect=AssertionError("unapproved request")):
                with self.assertRaisesRegex(ValueError, "reference checksum"):
                    p.capture(source, primary, reference, Path(temporary) / "bad-hash",
                              source_sha, primary_sha, "0" * 64)
                for case in ("population", "unverified", "overlap", "typed", "extra", "already_served"):
                    value = deepcopy(original)
                    page = p.base.source.PAGES[0]
                    if case == "population":
                        del value[page]
                    elif case == "unverified":
                        value[page]["address_verified"] = False
                    elif case == "overlap":
                        value[page]["blocked"].append({"url": next(iter(PRIMARY)), "type": "script"})
                    elif case == "typed":
                        for row in value.values():
                            row["blocked"][0]["type"] = "stylesheet"
                    elif case == "extra":
                        value[page]["blocked"].append({"url": BASE + "/_next/static/chunks/unplanned.js",
                                                       "type": "script"})
                    else:
                        value[page]["served"][next(iter(EXTRAS))] = 1
                    reference.write_bytes(p.base.encoded(value))
                    target = Path(temporary) / ("bad-" + case)
                    with self.subTest(case=case), self.assertRaises(ValueError):
                        p.capture(source, primary, reference, target, source_sha, primary_sha,
                                  p.base.digest(reference.read_bytes()))
                    self.assertFalse(target.exists())

    def test_fresh_robots_checks_old_assets_new_scripts_and_documents(self):
        with tempfile.TemporaryDirectory() as temporary:
            f = self.fixture(temporary)
            source, primary, reference, source_sha, primary_sha, reference_sha = f
            denied_paths = ("/_next/static/chunks/initial-0.js",
                            "/_next/static/chunks/runtime-0.js", "/learn/")
            for index, denied in enumerate(denied_paths):
                target = Path(temporary) / f"denied-{index}"
                policy = ("User-agent: *\nDisallow: " + denied + "\n").encode()
                seen = []
                with self.transport({p.base.source.ROBOTS: (policy, "text/plain")}, seen):
                    with self.assertRaisesRegex(ValueError, "asset capture incomplete"):
                        p.capture(source, primary, reference, target, source_sha, primary_sha, reference_sha)
                self.assertEqual(seen, [p.base.source.ROBOTS])
                raw = (target / "manifest.json").read_bytes()
                self.assertFalse(json.loads(raw)["complete"])
                with self.assertRaisesRegex(ValueError, "asset capture history"):
                    p.load(source, primary, reference, target, source_sha, primary_sha,
                           reference_sha, p.base.digest(raw))

    def test_loader_rejects_parent_scope_type_and_body_tampering(self):
        with tempfile.TemporaryDirectory() as temporary:
            f = self.fixture(temporary)
            source, primary, reference, source_sha, primary_sha, reference_sha = f
            target = Path(temporary) / "runtime"
            runtime_sha = self.acquire(f, target)
            arguments = [source, primary, reference, target,
                         source_sha, primary_sha, reference_sha, runtime_sha]
            for index in range(4, 8):
                changed = list(arguments)
                changed[index] = "0" * 64
                with self.subTest(hash_index=index), self.assertRaises(ValueError):
                    p.load(*changed)
            scope_raw = (target / "scope.json").read_bytes()
            scope = json.loads(scope_raw)
            scope["primary_assets_manifest_sha256"] = "0" * 64
            (target / "scope.json").write_bytes(p.base.encoded(scope))
            with self.assertRaisesRegex(ValueError, "asset scope binding"):
                p.load(*arguments)
            (target / "scope.json").write_bytes(scope_raw)
            raw = (target / "manifest.json").read_bytes()
            manifest = json.loads(raw)
            manifest["responses"][1]["kind"] = "stylesheet"
            altered = p.base.encoded(manifest)
            (target / "manifest.json").write_bytes(altered)
            changed = [*arguments[:-1], p.base.digest(altered)]
            with self.assertRaisesRegex(ValueError, "asset response identity/type"):
                p.load(*changed)
            (target / "manifest.json").write_bytes(raw)
            manifest = json.loads(raw)
            (target / manifest["responses"][1]["body"]).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "asset body receipt"):
                p.load(*arguments)


if __name__ == "__main__":
    unittest.main()
