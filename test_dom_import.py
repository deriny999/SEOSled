import json
import unittest
from argparse import Namespace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from crawler import Response
from crawler_cli import dom_entries, run_live


SEED = "https://site.example/"


def render_report(*urls):
    return {
        "kind": "javascript_comparison",
        "scope": SEED,
        "pages": [{"url": SEED, "rendered": {"title": "Observed"}, "dom_only_links": list(urls)}],
    }


class DomImportTests(unittest.TestCase):
    def test_import_deduplicates_preserves_path_and_limits_entries(self):
        urls = [SEED + "z", SEED + "a%2Fb?b=2&a=1", SEED + "a%2Fb?b=2&a=1#section", SEED + "b"]
        self.assertEqual(dom_entries(render_report(*urls), SEED, 2),
                         [SEED + "a%2Fb?b=2&a=1", SEED + "b"])

    def test_import_refuses_scope_or_credential_changes(self):
        for url in ("http://site.example/path", "https://outside.example/", "https://user@site.example/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                dom_entries(render_report(url), SEED, 10)
        with self.assertRaises(ValueError):
            dom_entries(render_report(SEED), "https://outside.example/", 10)

    def test_import_skips_pages_without_a_rendered_observation(self):
        report = render_report(SEED + "new")
        report["pages"][0]["rendered"] = None
        self.assertEqual(dom_entries(report, SEED, 10), [])

    def test_an_imported_url_flows_through_the_normal_crawl_queue(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            incoming, outgoing = folder / "dom.json", folder / "crawl.json"
            incoming.write_text(json.dumps(render_report(SEED + "dom-only")), encoding="utf-8")
            args = Namespace(seed=SEED, db=folder / "crawl.sqlite", output=outgoing, entry=[],
                             dom_report=incoming, dom_entry_limit=10, interval=0.001, timeout=1,
                             max_attempts=2, max_discovered=100, max_requests=10, max_seconds=2)
            seen = []

            def answer(claim, **_):
                seen.append(claim.url)
                if claim.kind == "robots":
                    return Response(404)
                return Response(200, b"<title>Example</title>", {"content-type": "text/html"})

            with patch("http_transport.HttpTransport") as transport:
                transport.return_value.__enter__.return_value.side_effect = answer
                self.assertEqual(run_live(args), 0)
            self.assertEqual(seen, [SEED + "robots.txt", SEED, SEED + "dom-only"])
            report = json.loads(outgoing.read_text(encoding="utf-8"))
            self.assertTrue(report["complete"])
            self.assertEqual(report["invocation"]["dom_entries_imported"], 1)
