import socket
import unittest
from unittest.mock import patch

from audit import audit_report
from compare import compare_reports
from crawler import PageParser


SITE = "https://example.test"


def page(path, status=200, *, state="done", reason="html", observation=None):
    if observation is None:
        observation = {"title": "Page", "titles": ["Page"], "descriptions": ["Text"],
                       "h1": ["Heading"], "canonical": []}
    return {"kind": "page", "url": SITE + path, "http_status": status,
            "state": state, "reason": reason, "observation": observation}


def edge(source, target, *, relation="link", raw=None, context=None, source_kind="page"):
    return {"source": SITE + source, "source_kind": source_kind, "relation": relation,
            "target": SITE + target, "raw": target if raw is None else raw, "context": context}


def context(region="nav", container="body > nav#mobileDrawer", anchor="Catalog", **extra):
    return {"region": region, "container": container, "anchor": anchor, **extra}


def report(pages, edges):
    return {"tasks": pages, "links": edges, "complete": True, "ready_for_analysis": True,
            "coverage": {"limited": False, "reasons": []}, "sitemap_gaps": []}


class SavedAuditTests(unittest.TestCase):
    def test_group_locations_across_pages_preserve_occurrences_and_exclude_manual_variants(self):
        pages = [page("/a"), page("/b"), page("/other", 200, reason="http_response"),
                 page("/bad", 404, reason="http_response"), page("/manual", 404, reason="http_response"),
                 page("/interim", 404, state="pending", reason="retryable_http_response")]
        edges = [
            edge("/a", "/bad", raw="/bad", context=context(html_line="3", html_column="5", html_tag="a")),
            edge("/a", "/bad", raw="https://example.test/bad", context=context(html_line="4", html_column="9", html_tag="a")),
            edge("/b", "/bad", raw="../bad", context=context(html_line="20", html_column="2", html_tag="a")),
            edge("/a", "/bad", context=context(region="main", container="main > p", anchor="Read")),
            edge("/a", "/bad", context=None), edge("/b", "/bad", context=None),
            edge("/other", "/manual", context=context()),
            edge("/a", "/manual", context=context(), source_kind="sitemap"),
            edge("/a", "/interim", context=context()),
        ]
        with patch.object(socket, "socket", side_effect=AssertionError("network attempted")):
            result = audit_report(report(pages, edges))
        groups = result["links"]["broken_404"]
        self.assertEqual(len(groups), 4)
        nav = next(group for group in groups if group["location"]["region"] == "nav")
        self.assertEqual((nav["target"], nav["http_status"]), (SITE + "/bad", 404))
        self.assertEqual((nav["source_pages_count"], nav["occurrences_count"]), (2, 3))
        self.assertEqual([item["href"] for item in nav["occurrences"]],
                         ["/bad", "https://example.test/bad", "../bad"])
        self.assertEqual(nav["occurrences"][0]["html_locator"], {"line": 3, "column": 5})
        self.assertEqual(nav["occurrences"][2]["anchor"], "Catalog")
        legacy = [group for group in groups if group["grouping"] == "source"]
        self.assertEqual(len(legacy), 2)
        self.assertTrue(all(group["source_pages_count"] == 1 for group in legacy))
        self.assertTrue(all(group["occurrences"][0]["html_locator"] is None for group in legacy))
        self.assertTrue(all(group["target"] == SITE + "/bad" for group in groups))

    def test_old_context_can_group_across_pages_without_coordinates(self):
        pages = [page("/a"), page("/b"), page("/bad", 404, reason="http_response")]
        result = audit_report(report(pages, [edge("/a", "/bad", context=context()),
                                             edge("/b", "/bad", context=context())]))
        group, = result["links"]["broken_404"]
        self.assertEqual((group["source_pages_count"], group["occurrences_count"]), (2, 2))
        self.assertTrue(all(item["html_locator"] is None for item in group["occurrences"]))

    def test_redirect_chain_observed_final_loop_external_invalid_and_pending(self):
        pages = [page("/a"), page("/first", 301, reason="redirect"),
                 page("/second", 302, reason="redirect"), page("/end", 404, reason="http_response"),
                 page("/loop-a", 301, reason="redirect"), page("/loop-b", 307, reason="redirect"),
                 page("/external", 302, reason="redirect_out_of_scope"),
                 page("/invalid", 301, state="failed", reason="redirect_invalid_location",
                      observation={"location": ""}),
                 page("/pending", 302, state="pending", reason="redirect_dns_failure")]
        edges = [edge("/a", path, context=context(anchor=path))
                 for path in ("/first", "/loop-a", "/external", "/invalid", "/pending")]
        edges += [edge("/first", "/second", relation="redirect"), edge("/second", "/end", relation="redirect"),
                  edge("/loop-a", "/loop-b", relation="redirect"), edge("/loop-b", "/loop-a", relation="redirect"),
                  {"source": SITE + "/external", "source_kind": "page", "relation": "redirect",
                   "target": "https://external.test/path", "raw": "https://external.test/path"}]
        groups = {group["target"]: group for group in audit_report(report(pages, edges))["links"]["redirects"]}
        self.assertEqual(len(groups), 4)
        chain = groups[SITE + "/first"]["redirect"]
        self.assertEqual(chain["outcome"], "final_http")
        self.assertEqual((chain["final_url"], chain["final_http_status"]), (SITE + "/end", 404))
        self.assertEqual([step["http_status"] for step in chain["chain"]], [301, 302, 404])
        loop = groups[SITE + "/loop-a"]["redirect"]
        self.assertEqual((loop["outcome"], loop["loop_at"], loop["final_http_status"]),
                         ("loop", SITE + "/loop-a", None))
        external = groups[SITE + "/external"]["redirect"]
        self.assertEqual((external["outcome"], external["unobserved_url"]),
                         ("unobserved", "https://external.test/path"))
        self.assertIsNone(external["final_http_status"])
        invalid = groups[SITE + "/invalid"]["redirect"]
        self.assertEqual((invalid["outcome"], invalid["chain"][0]["location"]), ("invalid_location", ""))
        self.assertNotIn(SITE + "/pending", groups)

    def test_seo_checks_and_legacy_unknowns_do_not_invent_problems(self):
        fresh = page("/a", observation={"title": "Same title", "titles": ["Same title", "Again"],
                     "descriptions": ["", "Two"], "h1": [], "canonical": [SITE + "/elsewhere"]})
        legacy = page("/b", observation={"title": "Same title", "canonical": []})
        other = page("/c", observation={"title": "Other", "titles": ["Other"],
                     "descriptions": ["Description"], "h1": ["First", "Second"], "canonical": []})
        edges = [edge("/a", "/elsewhere", relation="canonical", raw="/elsewhere"),
                 edge("/a", "/elsewhere", relation="canonical", raw="/elsewhere")]
        result = audit_report(report([fresh, legacy, other], edges))["seo"]
        by_url = {item["url"]: item for item in result["pages"]}
        issue = by_url[SITE + "/a"]
        self.assertEqual(set(issue["issues"]), {"title_multiple", "description_multiple", "description_empty",
                                                "h1_missing", "canonical_multiple"})
        self.assertEqual(issue["notes"], ["canonical_points_to_another_url"])
        self.assertEqual(issue["canonical_tag_count"], 2)
        self.assertEqual(by_url[SITE + "/b"]["issues"], ["canonical_missing"])
        self.assertIsNone(by_url[SITE + "/b"]["descriptions"])
        self.assertIsNone(by_url[SITE + "/b"]["h1"])
        self.assertEqual(result["unknown"], [{"url": SITE + "/b", "fields": ["titles", "descriptions", "h1"]}])
        self.assertIn("h1_multiple", by_url[SITE + "/c"]["issues"])
        self.assertEqual(result["duplicates"]["title"][0]["urls"], [SITE + "/a", SITE + "/b"])

    def test_canonical_missing_empty_invalid_and_old_edge_fallback(self):
        pages = [page("/a", observation={"title": "A", "titles": ["A"], "descriptions": [], "h1": [],
                                           "canonical": [SITE + "/a", "javascript:void(0)"]}),
                 page("/old", observation={"title": "Old"})]
        edges = [edge("/a", "/a", relation="canonical", raw=""),
                 {"source": SITE + "/a", "relation": "canonical", "target": "javascript:void(0)",
                  "raw": "javascript:void(0)"},
                 edge("/old", "/a", relation="canonical")]
        entries = {item["url"]: item for item in audit_report(report(pages, edges))["seo"]["pages"]}
        self.assertTrue({"canonical_multiple", "canonical_empty_href", "canonical_invalid_target"}
                        <= set(entries[SITE + "/a"]["issues"]))
        self.assertEqual(entries[SITE + "/old"]["canonical"], [SITE + "/a"])
        self.assertNotIn("canonical_missing", entries[SITE + "/old"]["issues"])

    def test_parser_extracts_metadata_and_line_column_from_static_html(self):
        parser = PageParser()
        parser.feed('''<html><head><title>One</title><title>Two</title>
<meta name="DESCRIPTION" content=" Exact  text "><meta name="description">
<template><base href="/wrong/"><meta name="description" content="No"><link rel="canonical" href="/no"></template>
</head><body><h1>First <span>part</span><br><img alt="Image"><script>bad()</script>
<template><h1>Ignored</h1></template> last</h1><h1>Second</h1>
  <nav id="drawer"><a href="/bad?x=1&amp;y=2">Link</a></nav></body></html>''')
        parser.close()
        observation = parser.observation(SITE + "/")
        self.assertEqual(observation.data["titles"], ["One", "Two"])
        self.assertEqual(observation.data["descriptions"], [" Exact  text ", ""])
        self.assertEqual(observation.data["h1"], ["First part Image last", "Second"])
        self.assertEqual(observation.data["canonical"], [])
        ref, = observation.references
        self.assertEqual((ref.context["html_line"], ref.context["html_column"]), ("6", "20"))
        self.assertEqual(ref.context["html_tag"], "a")
        self.assertEqual(ref.raw, "/bad?x=1&y=2")
        self.assertEqual(ref.target, SITE + "/bad?x=1&y=2")

    def test_compare_metadata_preserves_order_and_old_metadata_is_unknown(self):
        old = report([page("/a", observation={"title": "A"})], [])
        one = report([page("/a", observation={"title": "A", "titles": ["A"],
                                                "descriptions": ["One", "Two"], "h1": ["Heading"]})], [])
        two = report([page("/a", observation={"title": "A", "titles": ["A"],
                                                "descriptions": ["Two", "One"], "h1": []})], [])
        first = compare_reports(old, one)
        unavailable = first["pages"]["unavailable"][0]["fields"]
        self.assertEqual(unavailable["descriptions"], {"before": "unobserved", "after": "observed"})
        self.assertEqual(unavailable["h1"], {"before": "unobserved", "after": "observed"})
        second = compare_reports(one, two)
        fields = second["pages"]["changes"][0]["fields"]
        self.assertEqual(fields["descriptions"], {"before": ["One", "Two"], "after": ["Two", "One"]})
        self.assertEqual(fields["h1"], {"before": ["Heading"], "after": []})

    def test_missing_redirect_evidence_and_invalid_canonical_remain_unknown(self):
        pages = [page("/a", observation={"title": "A", "canonical": None}),
                 page("/redirect", 301, reason="redirect")]
        result = audit_report(report(pages, [edge("/a", "/redirect", context=context())]))
        redirect, = result["links"]["redirects"]
        self.assertEqual(redirect["redirect"]["outcome"], "unobserved_location")
        html_page = result["seo"]["pages"][0]
        self.assertIsNone(html_page["canonical"])
        self.assertNotIn("canonical_missing", html_page["issues"])
        self.assertIn("canonical", result["seo"]["unknown"][0]["fields"])


if __name__ == "__main__":
    unittest.main()
