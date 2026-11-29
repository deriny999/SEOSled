from __future__ import annotations

import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import json
from argparse import Namespace
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from crawler import Crawl, LostLease, PageParser, Profile, Response
from crawler_cli import run_live
from demo import PROFILE, SITE, run, sitemap
from url_resolution import normalize_retrieval_url, resolve_reference


def drain(crawler, fetch):
    now = 0
    for _ in range(100):
        claim, next_poll = crawler.claim(now)
        if claim is not None:
            crawler.finish(claim, fetch(claim), now)
        elif next_poll is not None:
            now = next_poll
        else:
            return crawler.report()
    raise AssertionError("Fixture did not finish")


class CrawlTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.path = self.directory / "crawl.sqlite"

    def test_full_fixture_keeps_audit_evidence(self):
        report = run(self.path)
        self.assertTrue(report["complete"])
        self.assertTrue(report["ready_for_analysis"])
        pages = {item["url"]: item for item in report["tasks"] if item["kind"] == "page"}
        self.assertEqual(pages[SITE + "/catalog/a%2Fb"]["http_status"], 200)
        self.assertEqual(pages[SITE + "/catalog/a/b"]["http_status"], 404)
        self.assertEqual(pages[SITE + "/facet?b=2&a=1"]["http_status"], 200)
        self.assertEqual(pages[SITE + "/facet?a=1&b=2"]["http_status"], 410)
        self.assertIn(SITE + "/fleet//ships/about", pages)
        self.assertIn(SITE + "/sitemap-only", pages)
        self.assertEqual(pages[SITE + "/private"]["state"], "skipped")
        self.assertEqual(pages[SITE + "/private"]["attempts"], 0)
        self.assertEqual(report["sitemap_gaps"], [])
        root_attempts = [x["http_status"] for x in report["attempts"] if x["url"] == SITE + "/"]
        self.assertEqual(root_attempts, [429, 200])
        self.assertNotIn("https://outside.test/", pages)
        self.assertTrue(any(
            link["target"] == "https://outside.test/" and not link["in_scope"]
            for link in report["links"]
        ))

    def test_first_base_also_applies_to_earlier_links(self):
        parser = PageParser()
        parser.feed('<a href="before">Before</a><base href="/a//b/"><base href="/other/">')
        observation = parser.observation(SITE + "/folder/page")
        self.assertEqual([item.target for item in observation.references], [SITE + "/a//b/before"])

    def test_report_persists_context_and_timings_without_inventing_samples(self):
        with Crawl(self.path, PROFILE) as crawler:
            robots, _ = crawler.claim(0)
            crawler.finish(robots, Response(404, timings={"dns": 1.0, "tls": None, "response": 8.0}), 0)
            page, _ = crawler.claim(1)
            crawler.finish(page, Response(
                200, b'<main id="content"><a href="/article">Article</a></main>',
                {"Content-Type": "text/html"}, timings={"dns": 3.0, "tls": 4.2, "response": 6.0},
            ), 1)
            other, _ = crawler.claim(2)
            crawler.finish(other, Response(404), 2)
        with Crawl(self.path, PROFILE) as crawler:
            report = crawler.report()
        self.assertTrue(report["complete"])
        self.assertEqual(report["links"][0]["context"]["region"], "main")
        self.assertEqual(report["links"][0]["context"]["anchor"], "Article")
        self.assertEqual(report["timing_summary_ms"]["dns"], {"samples": 2, "median": 2.0, "p95": 3.0})
        self.assertEqual(report["timing_summary_ms"]["tls"]["samples"], 1)
        by_url = {attempt["url"]: attempt for attempt in report["attempts"]}
        self.assertIsNone(by_url[SITE + "/robots.txt"]["timings_ms"]["tls"])
        self.assertIsNone(by_url[SITE + "/article"]["timings_ms"])

    def test_empty_query_is_preserved_in_retrieval_identity(self):
        page = SITE + "/page?"
        self.assertEqual(normalize_retrieval_url(page), page)
        self.assertEqual(resolve_reference(SITE + "/", "/page?"), page)
        self.assertEqual(resolve_reference(page, "#fragment"), page)
        self.assertEqual(resolve_reference(page, "page"), SITE + "/page")

    def test_robots_distinguishes_an_empty_query_from_no_query(self):
        profile = Profile(SITE + "/", entry_urls=("/page?", "/page"))
        with Crawl(self.path, profile) as crawler:
            report = drain(crawler, lambda claim: Response(
                200, b"User-agent: *\nDisallow: /page?$\n",
            ) if claim.kind == "robots" else Response(404))
        pages = {task["url"]: task for task in report["tasks"] if task["kind"] == "page"}
        self.assertEqual(pages[SITE + "/page?"]["reason"], "robots")
        self.assertEqual(pages[SITE + "/page"]["http_status"], 404)

    def test_actual_terminated_worker_resumes_with_identical_report(self):
        partial = run(self.path, steps=4)
        self.assertFalse(partial["complete"])
        source = (
            "from pathlib import Path\n"
            "import os, sys\n"
            "from crawler import Crawl\n"
            "from demo import PROFILE\n"
            "crawler = Crawl(Path(sys.argv[1]), PROFILE)\n"
            "claim, _ = crawler.claim(100)\n"
            "assert claim is not None\n"
            "os._exit(73)\n"
        )
        child = subprocess.run(
            [sys.executable, "-B", "-c", source, str(self.path)], cwd=Path(__file__).parent, timeout=15
        )
        self.assertEqual(child.returncode, 73)
        with Crawl(self.path, PROFILE) as crawler:
            self.assertEqual(crawler.report()["counts"]["leased"], 1)
            self.assertEqual(crawler.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        resumed, fresh = run(self.path), run(self.directory / "fresh.sqlite")
        # Timestamps of actual observations differ across executions; the
        # remaining facts and coverage must be identical after recovery.
        for report in (resumed, fresh):
            report["robots_policy"].pop("checked_at")
            for task in report["tasks"]:
                evidence = task["observation"].get("fetch_evidence")
                if evidence is not None:
                    self.assertIsInstance(evidence.pop("observed_at"), (int, float))
        self.assertEqual(resumed, fresh)

    def test_expired_lease_cannot_commit_after_reclaim(self):
        with Crawl(self.path, PROFILE) as first, Crawl(self.path, PROFILE) as second:
            old, _ = first.claim(0)
            self.assertEqual(second.claim(3), (None, 15))
            new, _ = second.claim(15)
            self.assertEqual(new.task_id, old.task_id)
            self.assertNotEqual(new.token, old.token)
            with self.assertRaises(LostLease):
                first.finish(old, Response(404), now=15)
            second.finish(new, Response(404), now=15)
            self.assertEqual(len(second.report()["attempts"]), 1)

    def test_result_frontier_and_edges_commit_together(self):
        with Crawl(self.path, PROFILE) as crawler:
            claim, _ = crawler.claim(0)
            crawler.db.execute(
                """CREATE TEMP TRIGGER fail_edge BEFORE INSERT ON edge
                   BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END"""
            )
            body = f"User-agent: *\nSitemap: {SITE}/sitemap.xml\n".encode()
            with self.assertRaises(sqlite3.IntegrityError):
                crawler.finish(claim, Response(200, body), now=0)
            report = crawler.report()
            self.assertEqual(report["counts"]["leased"], 1)
            self.assertEqual(report["links"], [])
            self.assertEqual(report["attempts"], [])
            self.assertEqual(len(report["tasks"]), 2)
            crawler.db.execute("DROP TRIGGER fail_edge")
            crawler.finish(claim, Response(200, body), now=0)
            committed = crawler.report()
            self.assertEqual(len(committed["tasks"]), 3)
            self.assertEqual(len(committed["links"]), 1)
            self.assertEqual(len(committed["attempts"]), 1)

    def test_retry_after_pauses_the_origin_even_after_reopen(self):
        body = f"User-agent: *\nSitemap: {SITE}/a.xml\nSitemap: {SITE}/b.xml\n".encode()
        with Crawl(self.path, PROFILE) as crawler:
            claim, _ = crawler.claim(0)
            crawler.finish(claim, Response(200, body), now=0)
            claim, _ = crawler.claim(1)
            self.assertEqual(claim.url, SITE + "/a.xml")
            crawler.finish(claim, Response(429, headers={"Retry-After": "7"}), now=1)
        with Crawl(self.path, PROFILE) as crawler:
            self.assertEqual(crawler.claim(2), (None, 8))
            other, _ = crawler.claim(8)
            self.assertEqual((other.url, other.attempt), (SITE + "/b.xml", 1))
            crawler.finish(other, Response(200, sitemap("urlset", [])), now=8)
            # Retry-After remains origin-wide. After the bounded sitemap
            # burst, an eligible page gets a turn before retrying the map.
            page, _ = crawler.claim(9)
            self.assertEqual((page.url,page.kind), (SITE + "/","page"))
            crawler.finish(page,Response(404),now=9)
            retry, _ = crawler.claim(10)
            self.assertEqual((retry.url, retry.attempt), (SITE + "/a.xml", 2))

    def test_robots_fetch_failure_keeps_report_incomplete(self):
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: Response(None, error="simulated timeout"))
        self.assertFalse(report["complete"])
        self.assertEqual(report["counts"]["failed"], 1)
        self.assertEqual({item["kind"] for item in report["attempts"]}, {"robots"})
        self.assertEqual(len(report["attempts"]), PROFILE.max_attempts)

    def test_html_response_to_robots_does_not_release_page_requests(self):
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: Response(
                200, b"<!doctype html><title>Challenge</title>", {"Content-Type": "text/html"},
            ))
        self.assertFalse(report["complete"])
        self.assertEqual([attempt["reason"] for attempt in report["attempts"]], ["non_text_robots"])

    def test_retry_after_holds_other_tasks_even_when_response_body_fails(self):
        with Crawl(self.path, Profile(SITE + "/", entry_urls=("/other",))) as crawler:
            robots, _ = crawler.claim(0)
            crawler.finish(robots, Response(404), now=0)
            root, _ = crawler.claim(1)
            crawler.finish(root, Response(429, headers={"Retry-After": "10"},
                                          error="response_too_large", retryable=False), now=1)
            self.assertEqual(crawler.claim(2), (None, 11))
            other, _ = crawler.claim(11)
            self.assertEqual(other.url, SITE + "/other")

    def test_cli_passes_remaining_time_budget_to_active_request(self):
        output = self.directory / "report.json"
        arguments = Namespace(
            seed=SITE + "/", db=self.path, output=output, entry=[], interval=2, timeout=10,
            max_attempts=2, max_discovered=100, max_requests=5, max_seconds=1,
        )
        with patch("http_transport.HttpTransport") as transport, patch(
            "crawler_cli.monotonic", side_effect=[0, 0.25, 0.5, 1.0]
        ), patch("crawler_cli.time", return_value=100.0):
            request = transport.return_value.__enter__.return_value
            request.return_value = Response(404)
            self.assertEqual(run_live(arguments), 0)
        self.assertEqual(request.call_args.kwargs, {"deadline_seconds": 0.5})
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["coverage"]["reasons"], ["time_budget"])

    def test_sitemap_cycle_does_not_appear_complete(self):
        routes = {
            SITE + "/robots.txt": Response(200, f"Sitemap: {SITE}/a.xml".encode()),
            SITE + "/a.xml": Response(200, sitemap("sitemapindex", ["/b.xml"])),
            SITE + "/b.xml": Response(200, sitemap("sitemapindex", ["/a.xml"])),
            SITE + "/": Response(404),
        }
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: routes[claim.url])
        self.assertFalse(report["complete"])
        self.assertEqual(report["sitemap_gaps"], [SITE + "/a.xml", SITE + "/b.xml"])

    def test_a_finished_crawl_without_html_is_not_ready_for_site_analysis(self):
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: Response(404))
        self.assertTrue(report["complete"])
        self.assertFalse(report["ready_for_analysis"])
        self.assertEqual(report["html_pages"], 0)

    def test_idn_seeds_and_priority_entries_use_one_origin(self):
        base = "https://xn--e1afmkfd.test"
        profile = Profile("https://пример.test/", entry_urls=(
            "/articles", f"{base}/articles", "https://пример.test/instrumenty",
        ))
        paths = []
        def fetch(claim):
            paths.append(claim.url)
            return Response(404)
        with Crawl(self.path, profile) as crawler:
            report = drain(crawler, fetch)
        self.assertEqual(paths, [base + path for path in ("/robots.txt", "/", "/articles", "/instrumenty")])
        self.assertEqual(report["profile"]["entry_urls"], [base + "/articles", base + "/instrumenty"])
        with self.assertRaisesRegex(ValueError, "seed origin"):
            Crawl(self.directory / "other.sqlite", Profile(profile.seed, entry_urls=("https://outside.test/",)))

    def test_idn_normalization_keeps_distinct_hostnames_distinct(self):
        self.assertEqual(normalize_retrieval_url("https://faß.test/"), "https://xn--fa-hia.test/")
        with self.assertRaisesRegex(ValueError, "seed origin"):
            Crawl(self.path, Profile("https://faß.test/", entry_urls=("https://fass.test/",)))

    def test_robots_redirect_is_a_separate_request_and_rules_are_enforced(self):
        robots = SITE + "/robots.txt"
        redirected = SITE + "/policy"
        html = b'<a href="/private">Private</a>'
        routes = {
            robots: Response(302, headers={"location": "/policy"}),
            redirected: Response(200, b"User-agent: *\nDisallow: /private\n"),
            SITE + "/": Response(200, html, {"Content-Type": "text/html"}),
        }
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: routes[claim.url])
        self.assertTrue(report["complete"])
        self.assertEqual({a["url"] for a in report["attempts"]}, set(routes))
        self.assertEqual(report["counts"]["skipped"], 1)

    def test_seed_is_resolved_before_robots_policy_is_checked(self):
        with Crawl(self.path, Profile(SITE + "/allowed/../private")) as crawler:
            report = drain(crawler, lambda claim: Response(200, b"User-agent: *\nDisallow: /private\n"))
        self.assertEqual([attempt["kind"] for attempt in report["attempts"]], ["robots"])
        page = next(task for task in report["tasks"] if task["kind"] == "page")
        self.assertEqual((page["url"], page["reason"]), (SITE + "/private", "robots"))

    def test_robots_redirect_loop_blocks_page_requests(self):
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: Response(302, headers={"location": "/robots.txt"}))
        self.assertFalse(report["complete"])
        self.assertEqual(report["attempts"][0]["reason"], "robots_redirect_limit_or_loop")
        self.assertEqual(len(report["attempts"]), 1)

    def test_transport_rejection_preserves_redirect_evidence(self):
        routes = {
            SITE + "/robots.txt": Response(404),
            SITE + "/": Response(301, headers={"Location": "https://outside.test/"},
                                 error="redirect_out_of_scope", retryable=False),
        }
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: routes[claim.url])
        self.assertEqual(report["links"][0]["target"], "https://outside.test/")
        self.assertFalse(report["links"][0]["in_scope"])
        self.assertEqual(len(report["attempts"]), 2)

    def test_retry_replaces_redirect_observation_and_queues_verified_target(self):
        def fetch(claim):
            if claim.kind == "robots" or claim.url == SITE + "/new":
                return Response(404)
            if claim.attempt == 1:
                return Response(302, headers={"Location": "/not-verified"}, error="redirect_dns_failure")
            return Response(302, headers={"Location": "/new"})
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, fetch)
        self.assertTrue(report["complete"])
        self.assertEqual([link["target"] for link in report["links"]], [SITE + "/new"])
        self.assertEqual({task["url"] for task in report["tasks"]}, {SITE + "/", SITE + "/robots.txt", SITE + "/new"})

    def test_html_report_resolves_canonical_and_reads_generic_robots(self):
        markup = '<meta name="robots" content="none"><link rel="canonical" href="./é"><title>Été</title>'
        with Crawl(self.path, PROFILE) as crawler:
            report = drain(crawler, lambda claim: Response(404) if claim.kind == "robots" else Response(
                200, markup.encode("cp1252"),
                {"Content-Type": "text/html; charset=windows-1252", "X-Robots-Tag": "otherbot: noindex"},
            ))
        page = next(row for row in report["tasks"] if row["kind"] == "page")["observation"]
        self.assertEqual(page["title"], "Été")
        self.assertEqual(page["canonical"], [SITE + "/é"])
        self.assertTrue(page["noindex"])
        self.assertFalse(PageParser().observation(SITE, "otherbot: nofollow, noindex").data["noindex"])

    def test_discovery_limit_remains_partial_after_queue_is_processed(self):
        profile = Profile(SITE + "/", max_discovered=7)
        content = "".join(f'<a href="/{number}">Page</a>' for number in range(7)).encode()
        def fetch(claim):
            if claim.url == SITE + "/":
                return Response(200, content, {"Content-Type": "text/html"})
            return Response(404)
        with Crawl(self.path, profile) as crawler:
            report = drain(crawler, fetch)
        self.assertEqual(len(report["tasks"]), 7)
        self.assertEqual(report["counts"]["pending"], 0)
        self.assertFalse(report["complete"])
        self.assertEqual(report["coverage"]["reasons"], ["discovery_budget"])

    def test_unrelated_sqlite_database_is_rejected_without_creating_tables(self):
        connection = sqlite3.connect(self.path)
        try:
            connection.execute("CREATE TABLE unrelated(value TEXT)")
            with self.assertRaises(ValueError):
                Crawl(self.path, PROFILE)
            tables = connection.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall()
            self.assertEqual(tables, [("unrelated",)])
        finally:
            connection.close()

    def test_wire_path_with_a_local_http_server(self):
        paths = []
        fixtures = {
            "/robots.txt": (404, b""),
            "/": (
                200,
                b'<base href="/catalog//"><a href="a%2Fb">Encoded</a><a href="a/b">Unencoded</a>',
            ),
            "/catalog//a%2Fb": (200, b"<title>Encoded</title>"),
            "/catalog//a/b": (404, b""),
        }

        class FixtureHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                status, body = fixtures[self.path]
                self.send_response(status)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                profile = Profile(f"http://127.0.0.1:{server.server_port}/")

                def fetch(claim):
                    url = urlsplit(claim.url)
                    self.assertEqual((url.hostname, url.port), ("127.0.0.1", server.server_port))
                    request_target = url.path + (f"?{url.query}" if url.query else "")
                    connection = HTTPConnection(url.hostname, url.port, timeout=3)
                    try:
                        connection.request("GET", request_target)
                        response = connection.getresponse()
                        return Response(response.status, response.read(), dict(response.getheaders()))
                    finally:
                        connection.close()

                with Crawl(self.path, profile) as crawler:
                    report = drain(crawler, fetch)
                self.assertTrue(report["complete"])
                self.assertEqual(paths, ["/robots.txt", "/", "/catalog//a%2Fb", "/catalog//a/b"])
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
