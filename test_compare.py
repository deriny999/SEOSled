from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from compare import compare_reports
from demo import run


SITE = "https://пример.test"
SECOND_SITE = "https://другой.test"


def page(url, *, status=200, state="done", reason="html", observation=None):
    if observation is None:
        observation = {
            "title": "Page", "canonical": [], "meta_robots": [],
            "x_robots_tag": [], "noindex": False,
        }
    return {
        "kind": "page", "url": url, "state": state, "http_status": status,
        "reason": reason, "observation": observation,
    }


def edge(source, target, *, relation="link", raw=None):
    return {
        "source": source, "source_kind": "page", "relation": relation,
        "raw": target if raw is None else raw, "target": target, "in_scope": True,
    }


def report(tasks, links=(), *, site=SITE):
    return {
        "profile": {
            "schema": 1, "seed": site + "/", "product_token": "TestCrawler", "max_attempts": 2,
            "lease_seconds": 30, "request_interval": 1, "max_discovered": 25000, "entry_urls": [],
        },
        "coverage": {"limited": False, "reasons": []},
        "complete": True, "ready_for_analysis": True, "sitemap_gaps": [],
        "tasks": list(tasks), "links": list(links),
    }


def by_url(entries):
    return {entry["url"]: entry["fields"] for entry in entries}


class CompareTests(unittest.TestCase):
    def test_changes_preserve_distinct_urls_and_record_redirects_and_inlinks(self):
        encoded, plain = SITE + "/a%2Fb", SITE + "/a/b"
        redirect, source = SITE + "/old", SITE + "/source"
        query_a, query_b = SITE + "/?a=1&b=2", SITE + "/?b=2&a=1"
        before_plain = page(plain)
        after_plain = page(plain, observation={
            "title": "Updated", "canonical": [SITE + "/canonical"],
            "meta_robots": ["noindex,follow"], "x_robots_tag": ["noindex"], "noindex": True,
        })
        before = report([
            page(encoded), before_plain, page(redirect, status=301, reason="redirect", observation={}),
            page(source), page(query_a), page(query_b), page(SITE + "/seen-before"),
        ], [edge(source, encoded), edge(redirect, SITE + "/one", relation="redirect", raw="/one")])
        after = report([
            page(encoded, status=404, reason="http_response", observation={}), after_plain,
            page(redirect, status=302, reason="redirect", observation={}), page(source),
            page(query_a), page(query_b), page(SITE + "/seen-after"),
        ], [edge(source, encoded), edge(source, encoded), edge(source, plain),
            edge(redirect, SITE + "/two", relation="redirect", raw="/two")])

        result = compare_reports(before, after)
        self.assertEqual(result["profile"]["status"], "matched")
        self.assertEqual(result["coverage"]["before"]["status"], "complete_within_crawl")
        self.assertEqual(result["pages"]["only_before"], [SITE + "/seen-before"])
        self.assertEqual(result["pages"]["only_after"], [SITE + "/seen-after"])
        self.assertEqual(result["pages"]["shared_count"], 6)
        changes = by_url(result["pages"]["changes"])
        self.assertEqual(changes[encoded]["http_status"], {"before": 200, "after": 404})
        self.assertNotIn("inlinks", changes[encoded])
        targets = {entry["url"]: entry for entry in result["graph"]["target_changes"]}
        self.assertEqual(targets[encoded]["before"]["occurrences"], 1)
        self.assertEqual(targets[encoded]["after"]["occurrences"], 2)
        self.assertEqual(targets[encoded]["after"]["sources"], [
            {"url": source, "occurrences": 2},
        ])
        self.assertEqual(result["graph"]["source_changes"], [{
            "url": source,
            "targets": [
                {"url": encoded, "before_occurrences": 1, "after_occurrences": 2},
                {"url": plain, "before_occurrences": 0, "after_occurrences": 1},
            ],
        }])
        self.assertEqual(changes[plain]["title"], {"before": "Page", "after": "Updated"})
        self.assertEqual(changes[plain]["canonical"], {"before": [], "after": [SITE + "/canonical"]})
        self.assertEqual(changes[plain]["noindex"], {"before": False, "after": True})
        self.assertIn("meta_robots", changes[plain])
        self.assertIn("x_robots_tag", changes[plain])
        self.assertEqual(changes[redirect]["http_status"], {"before": 301, "after": 302})
        self.assertEqual(changes[redirect]["location"], {"before": "/one", "after": "/two"})
        self.assertEqual(changes[redirect]["redirect_target"], {"before": SITE + "/one", "after": SITE + "/two"})
        self.assertNotIn(query_a, changes)
        self.assertNotIn(query_b, changes)
        unavailable = by_url(result["pages"]["unavailable"])
        self.assertEqual(unavailable[encoded]["title"], {"before": "observed", "after": "unobserved"})
        self.assertNotIn("title", changes[encoded])

    def test_partial_and_different_profiles_never_establish_removal(self):
        shared, missing = SITE + "/shared", SITE + "/only-before"
        before = report([page(shared), page(missing)])
        after = report([page(shared, status=None, state="pending", reason=None, observation={})])
        after["profile"]["product_token"] = "AnotherBot"
        after["coverage"] = {"limited": True, "reasons": ["request_limit"]}
        after["complete"] = False
        after["ready_for_analysis"] = False
        result = compare_reports(before, after)
        self.assertEqual(result["profile"]["status"], "mismatch")
        self.assertEqual(result["profile"]["differing_keys"], ["product_token"])
        self.assertEqual(result["coverage"]["after"]["status"], "limited")
        self.assertEqual(result["coverage"]["after"]["limit_reasons"], ["request_limit"])
        self.assertIn("profile_mismatch", result["limitations"])
        self.assertIn("after_coverage_limited", result["limitations"])
        self.assertIn("not_availability_or_index_status", result["limitations"])
        self.assertEqual(result["pages"]["only_before"], [missing])
        self.assertNotIn("removed", result["pages"])
        unavailable = by_url(result["pages"]["unavailable"])[shared]
        self.assertEqual(unavailable["http_status"], {"before": "observed", "after": "unobserved"})
        self.assertEqual(unavailable["noindex"], {"before": "observed", "after": "unobserved"})

    def test_legacy_report_uses_canonical_edges_and_marks_profile_unknown(self):
        url, canonical = SITE + "/page", SITE + "/preferred"
        old = report([page(url, observation={"title": "Old"})], [
            edge(url, canonical, relation="canonical"), edge(url, canonical, relation="canonical"),
        ])
        del old["profile"]
        del old["coverage"]
        new = report([page(url, observation={
            "title": "New", "canonical": [canonical], "noindex": False,
            "meta_robots": [], "x_robots_tag": [],
        })])
        result = compare_reports(old, new)
        self.assertEqual(result["profile"]["status"], "unknown")
        self.assertEqual(result["coverage"]["before"]["status"], "unknown")
        changes = by_url(result["pages"]["changes"])[url]
        self.assertEqual(changes["title"], {"before": "Old", "after": "New"})
        self.assertNotIn("canonical", changes)
        self.assertNotIn("noindex", changes)
        self.assertEqual(by_url(result["pages"]["unavailable"])[url]["noindex"]["before"], "unobserved")

    def test_different_personal_domains_are_a_profile_mismatch_offline(self):
        result = compare_reports(report([page(SITE + "/")]), report([page(SECOND_SITE + "/")], site=SECOND_SITE))
        self.assertEqual(result["profile"]["status"], "mismatch")
        self.assertEqual(result["profile"]["differing_keys"], ["seed"])
        self.assertEqual(result["pages"]["only_before"], [SITE + "/"])
        self.assertEqual(result["pages"]["only_after"], [SECOND_SITE + "/"])
        self.assertEqual(result["pages"]["shared_count"], 0)

    def test_noindex_unknown_and_interim_status_are_not_invented(self):
        url = SITE + "/page"
        first = report([page(url, observation={"title": "A", "noindex": None})])
        second = report([page(url, status=429, state="pending", reason="retryable_http_response", observation={})])
        second["complete"] = False
        second["ready_for_analysis"] = False
        result = compare_reports(first, second)
        self.assertEqual(result["coverage"]["after"]["status"], "incomplete")
        self.assertNotIn(url, by_url(result["pages"]["changes"]))
        self.assertEqual(result["pages"]["not_observed_after"], [url])
        self.assertEqual(by_url(result["pages"]["unavailable"])[url]["http_status"], {
            "before": "observed", "after": "unobserved",
        })
        self.assertEqual(by_url(result["pages"]["unavailable"])[url]["noindex"], {
            "before": "unobserved", "after": "unobserved",
        })

    def test_redirect_transition_and_invalid_redirect(self):
        url = SITE + "/page"
        redirect = report([page(url, status=301, reason="redirect", observation={})], [
            edge(url, SITE + "/destination", relation="redirect", raw="/destination"),
        ])
        ordinary = report([page(url)])
        fields = by_url(compare_reports(redirect, ordinary)["pages"]["changes"])[url]
        self.assertEqual(fields["location"], {"before": "/destination", "after": None})
        self.assertEqual(fields["redirect_target"], {"before": SITE + "/destination", "after": None})
        invalid = report([page(url, status=301, state="failed", reason="invalid_redirect", observation={})])
        invalid["complete"] = invalid["ready_for_analysis"] = False
        result = compare_reports(invalid, ordinary)
        self.assertEqual(by_url(result["pages"]["changes"])[url]["http_status"], {"before": 301, "after": 200})
        self.assertEqual(by_url(result["pages"]["unavailable"])[url]["location"]["before"], "unobserved")

    def test_failed_or_empty_crawl_and_robots_skips_are_visible(self):
        url = SITE + "/page"
        first = report([page(url)])
        second = report([page(url, status=None, state="skipped", reason="robots", observation={})])
        second["ready_for_analysis"] = False
        result = compare_reports(first, second)
        self.assertEqual(result["coverage"]["after"]["status"], "unavailable")
        self.assertIn("after_robots_skipped", result["limitations"])
        self.assertEqual(result["coverage"]["after"]["skipped_page_reasons"], {"robots": 1})
        self.assertEqual(by_url(result["pages"]["unavailable"])[url]["http_status"]["after"], "unobserved")

    def test_discovered_and_completed_urls_are_distinct_across_both_snapshots(self):
        shared = SITE + "/shared"
        first_pending, first_new = SITE + "/first-pending", SITE + "/first-new"
        absent, robots, pending, leased, failed = [
            SITE + "/" + name for name in ("absent", "robots", "pending", "leased", "failed")
        ]
        never, never_missing = SITE + "/never", SITE + "/never-missing"
        before = report([
            page(shared), page(first_pending, status=429, state="pending", reason="retryable_http_response"),
            page(absent), page(robots), page(pending), page(leased), page(failed),
            page(never, status=None, state="pending"), page(never_missing, status=None, state="pending"),
        ])
        after = report([
            page(shared, status=404, reason="http_response", observation={}), page(first_pending), page(first_new),
            page(robots, status=200, state="skipped", reason="robots"),
            page(pending, status=429, state="pending", reason="retryable_http_response"),
            page(leased, status=503, state="leased", reason="retryable_http_response"),
            page(failed, status=500, state="failed", reason="retryable_http_response"),
            page(never, status=None, state="pending"),
        ])
        result = compare_reports(before, after)
        pages = result["pages"]
        self.assertEqual(pages["observed_before_count"], 6)
        self.assertEqual(pages["observed_after_count"], 4)
        self.assertEqual(pages["shared_observed_count"], 2)
        self.assertEqual(pages["first_observed"], sorted([first_pending, first_new]))
        self.assertEqual(pages["not_observed_after"], sorted([absent, robots, pending, leased]))
        self.assertEqual(pages["unobserved_both"], sorted([never, never_missing]))
        self.assertEqual(pages["only_after"], [first_new])
        self.assertEqual(set(pages["only_before"]), {absent, never_missing})
        self.assertEqual(set(by_url(pages["changes"])), {shared, failed})
        self.assertEqual(by_url(pages["changes"])[failed]["http_status"], {"before": 200, "after": 500})
        self.assertEqual(by_url(pages["changes"])[shared]["http_status"], {"before": 200, "after": 404})
        for url in (robots, pending, leased):
            self.assertEqual(by_url(pages["unavailable"])[url]["http_status"], {
                "before": "observed", "after": "unobserved",
            })

    def test_only_common_html_sources_can_change_the_graph_and_not_the_target_page(self):
        source, target = SITE + "/source", SITE + "/target"
        new_source, old_source = SITE + "/new-source", SITE + "/old-source"
        before = report([
            page(source), page(target), page(new_source, status=None, state="pending"), page(old_source),
        ], [edge(source, target), edge(old_source, target)])
        after = report([
            page(source), page(target), page(new_source), page(old_source, status=503, state="failed"),
        ], [edge(source, target), edge(new_source, target), edge(new_source, target)])
        result = compare_reports(before, after)
        self.assertEqual(result["graph"]["status"], "partial")
        self.assertEqual(result["graph"]["shared_observed_html_sources_count"], 2)
        self.assertEqual(result["graph"]["only_before_observed_html_sources_count"], 1)
        self.assertEqual(result["graph"]["only_after_observed_html_sources_count"], 1)
        self.assertEqual(result["graph"]["source_changes"], [])
        self.assertEqual(result["graph"]["target_changes"], [])
        self.assertEqual(by_url(result["pages"]["changes"])[old_source]["http_status"], {"before": 200, "after": 503})
        self.assertNotIn(target, by_url(result["pages"]["changes"]))

        # One extra link from a source checked in both snapshots is a graph
        # difference attributed to that source, not a modification of target.
        after["links"].append(edge(source, target))
        result = compare_reports(before, after)
        self.assertEqual(by_url(result["pages"]["changes"])[old_source]["http_status"], {"before": 200, "after": 503})
        self.assertNotIn(target, by_url(result["pages"]["changes"]))
        self.assertEqual(result["graph"]["source_changes"], [{
            "url": source, "targets": [{"url": target, "before_occurrences": 1, "after_occurrences": 2}],
        }])
        self.assertEqual(result["graph"]["target_changes"], [{
            "url": target,
            "before": {"occurrences": 1, "sources": [{"url": source, "occurrences": 1}]},
            "after": {"occurrences": 2, "sources": [{"url": source, "occurrences": 2}]},
        }])

    def test_link_metadata_does_not_change_the_graph_between_format_versions(self):
        source, target = SITE + "/source", SITE + "/target"
        legacy = report([page(source), page(target)], [edge(source, target)])
        newer = copy.deepcopy(legacy)
        newer["links"][0].update({
            "context": {"anchor_text": "New descriptive text", "rel": ["nofollow"]},
            "anchor_text": "New descriptive text", "rel": ["nofollow"], "raw": "/target",
        })
        result = compare_reports(legacy, newer)
        self.assertEqual(result["graph"]["status"], "complete_within_crawl")
        self.assertEqual(result["graph"]["source_changes"], [])
        self.assertEqual(result["graph"]["target_changes"], [])
        self.assertEqual(result["pages"]["changes"], [])

    def test_incomplete_profiles_cannot_be_matched_and_graph_coverage_is_qualified(self):
        url = SITE + "/page"
        first, second = report([page(url)]), report([page(url)])
        for snapshot in (first, second):
            del snapshot["profile"]["product_token"]
            del snapshot["profile"]["entry_urls"]
        result = compare_reports(first, second)
        self.assertEqual(result["profile"]["status"], "unknown")
        self.assertEqual(result["profile"]["differing_keys"], [])
        self.assertEqual(result["profile"]["missing_or_invalid_keys"]["before"], ["entry_urls", "product_token"])
        self.assertEqual(result["graph"]["status"], "partial")
        self.assertIn("profile_unknown", result["limitations"])
        second["profile"]["max_attempts"] = 5
        result = compare_reports(first, second)
        self.assertEqual(result["profile"]["status"], "mismatch")
        self.assertEqual(result["profile"]["differing_keys"], ["max_attempts"])

        second = copy.deepcopy(first)
        second["profile"]["max_attempts"] = False
        result = compare_reports(first, second)
        self.assertEqual(result["profile"]["status"], "unknown")
        self.assertIn("max_attempts", result["profile"]["missing_or_invalid_keys"]["after"])

    def test_graph_unavailable_without_common_html_and_partial_with_robots_exclusion(self):
        url, robot = SITE + "/page", SITE + "/blocked"
        before = report([page(url), page(robot, status=None, state="skipped", reason="robots")])
        after = copy.deepcopy(before)
        result = compare_reports(before, after)
        self.assertEqual(result["coverage"]["before"]["status"], "complete_within_crawl")
        self.assertEqual(result["graph"]["status"], "partial")
        self.assertIn("before_robots_skipped", result["limitations"])
        after["tasks"][0] = page(url, status=404, reason="http_response", observation={})
        result = compare_reports(before, after)
        self.assertEqual(result["graph"]["status"], "unavailable")
        self.assertEqual(result["graph"]["source_changes"], [])
        self.assertEqual(result["graph"]["target_changes"], [])

    def test_graph_does_not_claim_full_coverage_with_unexplained_or_invalid_tasks(self):
        url, unexplained = SITE + "/page", SITE + "/unexplained"
        for task in (
            page(unexplained, status=None, state="skipped", reason=None),
            page(unexplained, status=None, state="done", reason=None),
        ):
            with self.subTest(state=task["state"]):
                snapshot = report([page(url), task])
                result = compare_reports(snapshot, snapshot)
                self.assertEqual(result["graph"]["status"], "partial")
                self.assertEqual(result["pages"]["unobserved_both"], [unexplained])

    def test_result_is_deterministic_and_does_not_mutate_inputs(self):
        first = report([page(SITE + "/a"), page(SITE + "/b")], [
            edge(SITE + "/a", SITE + "/b"), edge(SITE + "/b", SITE + "/a"),
        ])
        second = copy.deepcopy(first)
        second["tasks"][0]["observation"]["title"] = "Different"
        original_first, original_second = copy.deepcopy(first), copy.deepcopy(second)
        expected = compare_reports(first, second)
        self.assertEqual(first, original_first)
        self.assertEqual(second, original_second)
        first["tasks"].reverse()
        first["links"].reverse()
        second["tasks"].reverse()
        second["links"].reverse()
        self.assertEqual(compare_reports(first, second), expected)

    def test_actual_complete_and_paused_demo_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            complete = run(path / "complete.sqlite")
            paused = run(path / "paused.sqlite", steps=4)
        result = compare_reports(complete, paused)
        self.assertGreater(result["pages"]["before_count"], result["pages"]["after_count"])
        self.assertIn("after_coverage_incomplete", result["limitations"])
        self.assertTrue(result["pages"]["only_before"])
        self.assertNotIn("removed", result["pages"])

    def test_rejects_ambiguous_or_malformed_reports(self):
        url = SITE + "/page"
        with self.assertRaisesRegex(ValueError, "duplicate page task"):
            compare_reports(report([page(url), page(url)]), report([]))
        with self.assertRaisesRegex(ValueError, "tasks and links"):
            compare_reports({}, report([]))
        with self.assertRaisesRegex(ValueError, "each link"):
            compare_reports(report([], [{"relation": "link"}]), report([]))


if __name__ == "__main__":
    unittest.main()
