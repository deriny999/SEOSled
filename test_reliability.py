"""Reliability regressions; all traffic is synthetic or mocked."""
import csv
import gzip
import io
import itertools
import re
import tempfile
import time
import unittest
from pathlib import Path

import httpx

from audit import audit_report
from compare import compare_reports
from crawler import (Claim, Crawl, Profile, Response, MAX_DOCUMENT_BYTES,
                     MAX_SITEMAP_BYTES, decode_document, inspect_response)
from dashboard import build_dashboard
from http_transport import HttpTransport
from report_export import write_table
from robots_rfc9309 import Rule, RobotsPolicy
from site_audit import _indexability
from sitemap_export import build_sitemap
from url_resolution import remove_dot_segments, resolve_reference
from test_http_transport import Resolver

SITE = "https://fixture.test"
HTML = {"content-type": "text/html"}


def claim(path="/", kind="page"):
    return Claim(1, kind, SITE + path, 1, "fixture")


def snapshot(observation, *, status=200, state=None, reason=None, url=SITE + "/"):
    return {"kind": "page", "url": url, "state": state or observation.state,
            "reason": reason or observation.reason, "http_status": status, "observation": observation.data}


def report(tasks, links=()):
    return {"profile": {"seed": SITE + "/"}, "tasks": tasks, "links": list(links),
            "complete": True, "ready_for_analysis": True, "coverage": {"limited": False}, "sitemap_gaps": []}


def edge(source, target):
    return {"source": source, "target": target, "relation": "link", "source_kind": "page",
            "raw": target, "in_scope": True}


class ReliabilityTests(unittest.TestCase):
    def test_rep_matcher_matches_original_small_pattern_semantics(self):
        for length in range(1, 5):
            for chars in itertools.product("ab*", repeat=length):
                core = "/" + "".join(chars)
                for terminal in ("", "$"):
                    pattern = core + terminal
                    expected = re.compile("^" + ".*".join(re.escape(part) for part in core.split("*")) + terminal)
                    rule = Rule.make(False, pattern)
                    for n in range(5):
                        for target in itertools.product("ab", repeat=n):
                            path = "/" + "".join(target)
                            self.assertEqual(rule.matches(path), bool(expected.search(path)), (pattern, path))

    def test_many_wildcards_reject_without_backtracking(self):
        rule = Rule.make(False, "/" + "a*" * 100 + "b$")
        started = time.monotonic()
        self.assertFalse(rule.matches("/" + "a" * 8000))
        self.assertLess(time.monotonic() - started, 1.0)
        policy = RobotsPolicy.parse("User-agent: *\nDisallow: /a*\nAllow: /a*$\n", "Fixture")
        self.assertTrue(policy.can_fetch(SITE + "/abc"))

    def test_long_path_resolution_and_rfc_edges(self):
        examples = {"a/../b": "/b", "/a//../b": "/a/b", "/a//b/..": "/a//",
                    "../a": "a", "/a/./": "/a/", "/../": "/", "a/..": "/",
                    "/a%2Fb": "/a%2Fb", "a//b": "a//b", "//a/..": "//"}
        for path, expected in examples.items():
            self.assertEqual(remove_dot_segments(path), expected, path)
        path = "/a" * 32000 + "/../b"
        started = time.monotonic()
        self.assertEqual(remove_dot_segments(path), "/a" * 31999 + "/b")
        self.assertLess(time.monotonic() - started, 1.0)

    def test_long_reference_not_rewritten_into_seed(self):
        from crawler import origin
        raw = "/" + "x" * 9000
        self.assertEqual(resolve_reference(SITE + "/", raw), raw)
        self.assertIsNone(origin(SITE + raw))

    def test_html_encoding_bom_http_and_meta(self):
        title = "\u041f\u0440\u0438\u0432\u0435\u0442"
        for meta in ('<meta charset="windows-1251">', '<meta http-equiv="Content-Type" content="text/html; charset=windows-1251">'):
            html = meta + "<title>" + title + "</title>"
            parsed = inspect_response(claim(), Response(200, html.encode("cp1251"), HTML))
            self.assertEqual(parsed.data["title"], title)
        self.assertEqual(decode_document(title.encode("utf-16"), "text/html; charset=ascii"), title)
        self.assertEqual(decode_document(title.encode("cp1251"), "text/html; charset=windows-1251"), title)

    def test_scoped_meta_is_distinct_from_generic_and_affects_sitemap(self):
        obs = inspect_response(claim(), Response(200, b'<meta name="googlebot" content="nofollow noindex"><title>A</title>', HTML))
        self.assertFalse(obs.data["noindex"])
        agents = obs.data["robots_evidence"]["noindex_by_agent"]
        self.assertTrue(agents["googlebot"])
        self.assertFalse(agents["bingbot"])
        self.assertEqual(_indexability(SITE + "/", snapshot(obs))["status"], "conditional")
        with self.assertRaisesRegex(ValueError, "no technically eligible"):
            build_sitemap(report([snapshot(obs)]))

    def test_separate_http_robot_headers_reset_agent_scope(self):
        def handler(request):
            return httpx.Response(200, headers=[("content-type", "text/html"),
                                   ("x-robots-tag", "otherbot: nofollow, noindex"),
                                   ("x-robots-tag", "noindex")], stream=httpx.ByteStream(b"<title>A</title>"))
        with HttpTransport(SITE, resolver=Resolver(("8.8.8.8",)),
                           transport=httpx.MockTransport(handler)) as transport:
            response = transport(claim())
        self.assertEqual(len(response.header_values("x-robots-tag")), 2)
        obs = inspect_response(claim(), response)
        self.assertTrue(obs.data["noindex"])
        self.assertTrue(obs.data["robots_evidence"]["noindex_by_agent"]["googlebot"])

    def test_http_canonical_and_body_placement_are_distinct(self):
        obs = inspect_response(claim(), Response(200, b'<html><head><title>A</title></head><body><link rel="canonical" href="/body"></body></html>',
                                                {**HTML, "link": '</preferred>; rel="canonical"'}))
        self.assertEqual(obs.data["canonical"], [SITE + "/preferred"])
        self.assertEqual([x["applicable"] for x in obs.data["canonical_evidence"]], [False, True])
        self.assertEqual(_indexability(SITE + "/", snapshot(obs))["status"], "alternate")
        result = audit_report(report([snapshot(obs)]))
        self.assertIn("canonical_outside_head", result["seo"]["pages"][0]["issues"])
        self.assertEqual(result["seo"]["pages"][0]["canonical_target_checks"][0]["state"], "unobserved")

    def test_canonical_conflict_is_unknown_and_duplicate_attribute_uses_first(self):
        obs = inspect_response(claim(), Response(200, b'<link rel="canonical" href="/first" href="/second">',
                                                {**HTML, "link": '</third>; rel=canonical'}))
        self.assertEqual(obs.data["canonical"], [SITE + "/first", SITE + "/third"])
        self.assertEqual(_indexability(SITE + "/", snapshot(obs))["status"], "unknown")
        self.assertIn("canonical_conflicting_targets", audit_report(report([snapshot(obs)]))["seo"]["pages"][0]["issues"])

    def test_http_noindex_on_non_html_and_failed_body(self):
        obs = inspect_response(claim(), Response(200, b"%PDF-1.0", {"content-type": "application/pdf", "x-robots-tag": "noindex"}))
        self.assertTrue(obs.data["noindex"])
        self.assertEqual(_indexability(SITE + "/", snapshot(obs))["status"], "ineligible")
        with tempfile.TemporaryDirectory() as folder:
            with Crawl(Path(folder) / "crawl.sqlite", Profile(SITE + "/", request_interval=0)) as crawl:
                c, _ = crawl.claim(0)
                crawl.finish(c, Response(404), 1)
                c, _ = crawl.claim(1)
                crawl.finish(c, Response(200, headers={**HTML, "x-robots-tag": "googlebot: noindex"},
                                        error="response_too_large", retryable=False), 2)
                task = next(x for x in crawl.report()["tasks"] if x["kind"] == "page")
                self.assertEqual(task["state"], "failed")
                evidence = task["observation"]["fetch_evidence"]
                self.assertTrue(evidence["response_received"])
                self.assertEqual(evidence["body_status"], "unavailable")
                self.assertEqual(evidence["html_status"], "not_parsed")
                agents = task["observation"]["robots_evidence"]["noindex_by_agent"]
                self.assertTrue(agents["googlebot"])
                self.assertIsNone(agents["bingbot"])

    def test_terminal_http_failure_and_link_classes_with_exports(self):
        before = snapshot(inspect_response(claim(), Response(200, b"<title>A</title>", HTML)))
        failed = dict(before, state="failed", reason="retryable_http_response", http_status=500, observation={})
        changes = compare_reports(report([before]), report([failed]))["pages"]["changes"]
        self.assertEqual(changes[0]["fields"]["http_status"], {"before": 200, "after": 500})
        targets = [(404,"done","http_response"),(410,"done","http_response"),
                   (403,"done","http_response"),(429,"failed","retryable_http_response"),
                   (400,"done","http_response"),(500,"failed","retryable_http_response"),
                   (None,"failed","dns_failure"),(503,"pending","retryable_http_response")]
        tasks = [before]
        edges = []
        for number, (status,state,reason) in enumerate(targets):
            url = SITE + "/p" + str(number)
            tasks.append(dict(failed, url=url, http_status=status, state=state, reason=reason))
            edges.append(edge(SITE + "/", url))
        source = report(tasks, edges)
        audit = audit_report(source)
        expected = {"broken_404":1, "gone_410":1, "access_errors":2, "other_client_errors":1,
                    "server_errors":1, "network_errors":1, "redirects":0}
        self.assertEqual({key:len(val) for key,val in audit["links"].items()}, expected)
        stream = io.StringIO()
        self.assertEqual(write_table(stream, source, "link-issues"), 7)
        self.assertEqual(set(row["issue_type"] for row in csv.DictReader(io.StringIO(stream.getvalue()))),
                         {key for key, count in expected.items() if count})
        self.assertIn("410", build_dashboard(source, audit))

    def test_large_and_malformed_sitemap_preserve_usable_entries(self):
        body = ("<urlset>" + "".join(f"<url><loc>{SITE}/{'a'*50}{i}</loc></url>" for i in range(30000)) +
                "<url><loc></loc></url><url><loc>/relative</loc></url><url><loc>/relative</loc></url></urlset>").encode()
        self.assertGreater(len(body), MAX_DOCUMENT_BYTES)
        for payload in (body, gzip.compress(body)):
            obs = inspect_response(claim("/sitemap.xml", "sitemap"), Response(200, payload))
            self.assertEqual(obs.reason, "urlset")
            self.assertEqual(len(obs.references), 30002)
            self.assertEqual(obs.data["sitemap_diagnostics"], {"invalid_locations": 1, "relative_locations": 2, "duplicate_locations": 1})
        invalid = inspect_response(claim("/sitemap.xml","sitemap"), Response(200,b'<!DOCTYPE urlset [<!ENTITY x "x">]><urlset/>'))
        self.assertEqual(invalid.state, "failed")

    def test_transport_uses_sitemap_specific_limit(self):
        body = b"<urlset>" + b" " * (MAX_DOCUMENT_BYTES + 1) + b"</urlset>"
        def handler(request):
            return httpx.Response(200, stream=httpx.ByteStream(body))
        with HttpTransport(SITE, resolver=Resolver(("8.8.8.8",)), transport=httpx.MockTransport(handler)) as transport:
            self.assertEqual(transport(claim("/x","page")).error,"response_too_large")
            result = transport(claim("/x","sitemap"))
            self.assertEqual(result.status, 200)
            self.assertEqual(result.body, body)

    def test_validated_address_fallback_and_no_fallback_after_response(self):
        requests = []
        def handler(request):
            requests.append((request.url.host, request.headers["host"], request.extensions["sni_hostname"]))
            if request.url.host == "1.1.1.1":
                raise httpx.ConnectError("fixture", request=request)
            return httpx.Response(200, stream=httpx.ByteStream(b"ok"))
        with HttpTransport(SITE, resolver=Resolver(("1.1.1.1","8.8.8.8")), transport=httpx.MockTransport(handler)) as transport:
            result = transport(claim())
        self.assertEqual(result.status, 200)
        self.assertEqual(requests,[("1.1.1.1","fixture.test","fixture.test"),("8.8.8.8","fixture.test","fixture.test")])
        requests.clear()
        def returned(request):
            requests.append(request.url.host)
            return httpx.Response(503)
        with HttpTransport(SITE, resolver=Resolver(("1.1.1.1","8.8.8.8")), transport=httpx.MockTransport(returned)) as transport:
            self.assertEqual(transport(claim()).status, 503)
        self.assertEqual(requests,["1.1.1.1"])


class RobotsFreshnessTests(unittest.TestCase):
    def test_expired_policy_is_refetched_and_new_disallow_is_respected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "crawl.sqlite"
            profile = Profile(SITE + "/", request_interval=0, entry_urls=("/private",))
            with Crawl(path, profile) as crawl:
                c, _ = crawl.claim(0)
                crawl.finish(c, Response(404), 0)
                c, _ = crawl.claim(1)
                self.assertEqual(c.url, SITE + "/")
                crawl.finish(c, Response(200, b"<title>A</title>", HTML), 1)
            with Crawl(path, profile) as crawl:
                c, _ = crawl.claim(86400)
                self.assertEqual(c.url, SITE + "/robots.txt")
                self.assertEqual(c.attempt, 2)
                crawl.finish(c, Response(200, b"User-agent: *\nDisallow: /private\n"), 86400)
                self.assertEqual(crawl.claim(86401), (None, None))
                result = crawl.report()
                private = next(t for t in result["tasks"] if t["url"].endswith("/private"))
                self.assertEqual(private["state"], "skipped")
                self.assertEqual(result["robots_policy"]["generation"], 1)
                self.assertEqual(result["robots_policy_history"][0]["http_status"], 404)
                self.assertTrue(result["complete"])
                # A completed run does not start a new policy refresh.
                self.assertEqual(crawl.claim(200000), (None, None))

    def test_redirect_target_can_be_reused_in_new_generation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "crawl.sqlite"
            profile = Profile(SITE + "/", request_interval=0)
            with Crawl(path, profile) as crawl:
                root, _ = crawl.claim(0)
                crawl.finish(root, Response(301, headers={"location": "/policy"}), 0)
                policy, _ = crawl.claim(0)
                self.assertEqual(policy.url, SITE + "/policy")
                crawl.finish(policy, Response(200, b"User-agent: *"), 0)
                root, _ = crawl.claim(86400)
                self.assertEqual(root.url, SITE + "/robots.txt")
                crawl.finish(root, Response(301, headers={"location": "/policy"}), 86400)
                policy, _ = crawl.claim(86400)
                self.assertEqual(policy.url, SITE + "/policy")
                self.assertEqual(policy.attempt, 2)
                crawl.finish(policy, Response(200, b"User-agent: *"), 86400)
                page, _ = crawl.claim(86400)
                self.assertEqual(page.url, SITE + "/")
                crawl.finish(page, Response(404), 86400)
                result = crawl.report()
                self.assertTrue(result["complete"])
                self.assertEqual(len(result["robots_policy_history"]), 1)

    def test_refresh_waits_for_existing_retry_after(self):
        with tempfile.TemporaryDirectory() as folder:
            with Crawl(Path(folder) / "crawl.sqlite", Profile(SITE + "/", request_interval=0)) as crawl:
                c, _ = crawl.claim(0)
                crawl.finish(c, Response(404), 0)
                c, _ = crawl.claim(86399)
                crawl.finish(c, Response(503, headers={"retry-after": "100"}), 86399)
                self.assertEqual(crawl.claim(86400), (None, 86499.0))
                c, _ = crawl.claim(86499)
                self.assertEqual(c.url, SITE + "/robots.txt")
                crawl.finish(c, Response(404), 86499)
                page, _ = crawl.claim(86499)
                self.assertEqual(page.url, SITE + "/")
                self.assertEqual(page.attempt, 2)


class DiscoveryTests(unittest.TestCase):
    def test_explicit_sitemap_and_canonical_targets_are_checked_in_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "crawl.sqlite"
            profile = Profile(SITE + "/", request_interval=0, sitemap_urls=("/custom.xml",), canonical_targets=True)
            with Crawl(path, profile) as crawl:
                c, _ = crawl.claim(0)
                crawl.finish(c, Response(404), 0)
                c, _ = crawl.claim(0)
                self.assertEqual(c.url, SITE + "/custom.xml")
                crawl.finish(c, Response(200, b"<urlset/>"), 0)
                c, _ = crawl.claim(0)
                self.assertEqual(c.url, SITE + "/")
                crawl.finish(c, Response(200, b'<link rel="canonical" href="/preferred"><body><link rel="canonical" href="/ignored">', HTML), 0)
                c, _ = crawl.claim(0)
                self.assertEqual(c.url, SITE + "/preferred")
                crawl.finish(c, Response(404), 0)
                result = crawl.report()
                self.assertTrue(result["complete"])
                issues = audit_report(result)["seo"]["pages"][0]["issues"]
                self.assertIn("canonical_target_missing", issues)
                self.assertFalse(any(t["url"].endswith("/ignored") for t in result["tasks"]))
            with self.assertRaisesRegex(ValueError, "seed origin"):
                Crawl(Path(folder) / "other.sqlite", Profile(SITE + "/", sitemap_urls=("https://outside.test/map.xml",)))

    def test_optional_sitemap_probe_absent_does_not_make_run_incomplete(self):
        with tempfile.TemporaryDirectory() as folder:
            with Crawl(Path(folder) / "crawl.sqlite", Profile(SITE + "/", request_interval=0, probe_sitemap=True)) as crawl:
                c, _ = crawl.claim(0)
                crawl.finish(c, Response(404), 0)
                c, _ = crawl.claim(0)
                self.assertEqual(c.url, SITE + "/sitemap.xml")
                crawl.finish(c, Response(404), 0)
                c, _ = crawl.claim(0)
                crawl.finish(c, Response(200, b"<title>A</title>", HTML), 0)
                result = crawl.report()
                self.assertTrue(result["complete"])
                self.assertEqual(result["sitemap_gaps"], [])
                self.assertTrue(any(t["reason"] == "sitemap_probe_absent" for t in result["tasks"]))


if __name__ == "__main__":
    unittest.main()
