import socket
import unittest
from unittest.mock import patch

from markup_audit import audit_markup, inspect_markup


SITE = "https://example.test"


def html(*annotations):
    return "<head>" + "".join(
        f'<link rel="alternate" hreflang="{lang}" href="{target}">'
        for lang, target in annotations
    ) + "</head>"


def page(path, body="", *, status=200, state="done", reason="html", markup=True, **observation):
    url = SITE + path
    if markup:
        observation["markup"] = inspect_markup(body, url)
    return {"kind": "page", "url": url, "http_status": status, "state": state,
            "reason": reason, "observation": observation}


def records(result, path):
    return next(item for item in result["hreflang"]["pages"] if item["url"] == SITE + path)


class InspectMarkupTests(unittest.TestCase):
    def test_html_base_hreflang_json_ld_and_excluded_template(self):
        body = '''<html><head><base href="https://cdn.example.test/dir/">
<link rel="ALTERNATE canonical" hreflang="EN-us" href="../page#fragment">
<link rel="alternate" hreflang="x-default" href="/fallback">
<link rel="alternate" hreflang="bad_code" href="">
<template><link rel="alternate" hreflang="de" href="https://example.test/de">
<script type="application/ld+json">{"@type":"Invisible"}</script></template>
<script type="application/ld+json; charset=utf-8">
{"@context":{"@type":"@id"},"@graph":[{"@type":["Article","NewsArticle"],
"author":{"@type":"Person"}},{"@type":"Organization"}]}</script>
<script type="application/ld+json">[{"@type":"Article"},{"@type":"WebPage"}]</script>
<script type="application/ld+json">{"broken":}</script>
<script type="application/ld+json">{"price":NaN}</script>
<script type="application/ld+json">42</script>
</head></html>'''
        with patch.object(socket, "socket", side_effect=AssertionError("network attempted")):
            result = inspect_markup(body, SITE + "/en")
        self.assertEqual(len(result["hreflang"]), 3)
        first, default, malformed = result["hreflang"]
        self.assertEqual(first["target"], "https://cdn.example.test/page")
        self.assertEqual(first["language"], "en-us")
        self.assertIn("relative_href", first["issues"])
        self.assertIn("fragment_removed", first["issues"])
        self.assertEqual(first["html_locator"], {"line": 2, "column": 1})
        self.assertTrue(first["in_explicit_head"])
        self.assertEqual(default["language"], "x-default")
        self.assertIsNone(malformed["target"])
        self.assertEqual(set(malformed["issues"]), {"unrecognized_hreflang_format", "empty_href"})
        ld = result["json_ld"]
        self.assertEqual(ld["types"], ["Article", "NewsArticle", "Organization", "Person", "WebPage"])
        self.assertEqual(len(ld["scripts"]), 5)
        self.assertFalse(ld["types_complete"])
        self.assertEqual([script["valid_json"] for script in ld["scripts"]], [True, True, False, False, True])
        self.assertEqual(ld["scripts"][0]["root_kind"], "object")
        self.assertEqual(ld["scripts"][1]["root_kind"], "array")
        self.assertIn("root_not_object_or_array", ld["scripts"][4]["issues"])
        self.assertIsNotNone(ld["scripts"][2]["error"]["line"])

    def test_http_link_quoted_commas_relative_and_anchor(self):
        header = ('<https://example.test/fr?x=1,2>; rel="alternate"; hreflang="FR"; '
                  'title="French, \\"French\\""; anchor="/different", '
                  '</en>; rel="canonical alternate"; hreflang=en; hreflang="x-default", '
                  '<https://example.test/ignored>; rel=canonical; hreflang=en')
        result = inspect_markup("<head></head>", SITE + "/en", header)
        self.assertEqual(result["http_link_warnings"], [])
        self.assertEqual([row["language"] for row in result["hreflang"]], ["fr", "en", "x-default"])
        self.assertEqual(result["hreflang"][0]["target"], SITE + "/fr?x=1,2")
        self.assertIn("http_link_anchor_not_page", result["hreflang"][0]["issues"])
        self.assertEqual(result["hreflang"][1]["target"], SITE + "/en")
        self.assertIn("relative_href", result["hreflang"][1]["issues"])
        broken = inspect_markup("", SITE + "/en", '<https://example.test/fr>; rel="alternate')
        self.assertEqual(broken["hreflang"], [])
        self.assertEqual(broken["http_link_warnings"], ["malformed_link_header"])

    def test_invalid_json_ld_shapes_and_ignored_external_context(self):
        markup = '''<script type="application/ld+json">
{"@context":"https://remote.invalid/context", "@graph":[{"@type":123}]}
</script><script type="application/ld+json">[{"@type":"WebPage"},3]</script>'''
        with patch.object(socket, "socket", side_effect=AssertionError("network attempted")):
            result = inspect_markup(markup, SITE + "/")
        first, second = result["json_ld"]["scripts"]
        self.assertTrue(first["valid_json"])
        self.assertIn("type_value_not_string_or_string_array", first["issues"])
        self.assertEqual(second["types"], ["WebPage"])
        self.assertIn("root_array_contains_non_objects", second["issues"])

    def test_noscript_and_explicit_body_links_do_not_prove_self_reference(self):
        body = ('<head><noscript><link rel="alternate" hreflang="de" href="https://example.test/a">'
                '<script type="application/ld+json">{"@type":"Hidden"}</script></noscript></head>'
                '<body><link rel="alternate" hreflang="en" href="https://example.test/a"></body>')
        a = page("/a", body)
        result = audit_markup({a["url"]: a}, [])
        row = records(result, "/a")
        self.assertEqual(len(row["annotations"]), 1)
        self.assertIn("outside_explicit_head", row["annotations"][0]["issues"])
        self.assertEqual(row["self_reference"], "not_observed")
        self.assertEqual(row["annotations"][0]["reciprocity"], "invalid_annotation")
        self.assertEqual(result["json_ld"]["pages"][0]["script_count"], 0)


class SavedMarkupAuditTests(unittest.TestCase):
    def test_reciprocal_self_conflicts_target_status_and_unknowns(self):
        source = page("/en", html(
            ("en", SITE + "/en"), ("EN", SITE + "/en"), ("en", SITE + "/different"),
            ("fr", SITE + "/fr"), ("de", SITE + "/missing-return"),
            ("es", SITE + "/old"), ("it", SITE + "/gone"),
            ("ja", SITE + "/blocked"), ("pt", SITE + "/unobserved"),
            ("ko", "https://other.example.test/ko"), ("zh", SITE + "/pending"),
            ("x-default", SITE + "/en"),
        ))
        pages_list = [source,
                      page("/fr", html(("fr", SITE + "/fr"), ("en", SITE + "/en"))),
                      page("/different"), page("/missing-return"), page("/old", markup=False),
                      page("/gone", status=404, reason="http_response", markup=False),
                      page("/blocked", noindex=True, canonical=[SITE + "/canonical"]),
                      page("/pending", status=503, state="pending", reason="retryable_http_response", markup=False)]
        pages = {entry["url"]: entry for entry in pages_list}
        with patch.object(socket, "socket", side_effect=AssertionError("network attempted")):
            result = audit_markup(pages, [])
        source_result = records(result, "/en")
        self.assertEqual(source_result["self_reference"], "present")
        self.assertEqual(source_result["self_reference_languages"], ["en", "x-default"])
        self.assertEqual(source_result["self_reference_by_method"],
                         {"html": "present", "http_link": "no_annotations", "sitemap": "unavailable"})
        self.assertEqual(source_result["duplicates"][0]["count"], 2)
        self.assertEqual(source_result["conflicts"], [{"language": "en", "targets": [SITE + "/different", SITE + "/en"]}])
        rows = {row["language"]: row for row in source_result["annotations"] if row["language"] != "en"}
        self.assertEqual(rows["fr"]["reciprocity"], "observed")
        self.assertEqual(rows["fr"]["same_method_reciprocity"], "observed")
        self.assertEqual(rows["de"]["reciprocity"], "not_observed")
        self.assertEqual(rows["de"]["same_method_reciprocity"], "not_observed")
        self.assertEqual(rows["es"]["reciprocity"], "unavailable")
        self.assertEqual(rows["it"]["target_observation"]["http_status"], 404)
        self.assertTrue(rows["it"]["target_observation"]["non_200"])
        self.assertTrue(rows["ja"]["target_observation"]["noindex"])
        self.assertTrue(rows["ja"]["target_observation"]["canonical_points_elsewhere"])
        self.assertEqual(rows["pt"]["target_observation"]["state"], "unobserved")
        self.assertEqual(rows["ko"]["target_observation"]["state"], "external_unobserved")
        self.assertEqual(rows["zh"]["target_observation"]["state"], "unobserved")
        self.assertIsNone(rows["zh"]["target_observation"]["http_status"])
        self.assertIsNone(rows["zh"]["target_observation"]["non_200"])
        self.assertIn(SITE + "/old", result["coverage"]["json_ld_unavailable"])
        self.assertEqual(records(result, "/old")["self_reference"], "unavailable")

    def test_sitemap_evidence_legacy_canonical_and_no_new_requests(self):
        a = page("/a", html(("fr", SITE + "/b"), ("de", SITE + "/old")))
        old = page("/old", markup=False)
        pages = {item["url"]: item for item in (a, old)}
        edges = [
            {"source": SITE + "/sitemap.xml", "source_kind": "sitemap", "relation": "sitemap_alternate",
             "raw": SITE + "/a", "target": SITE + "/a", "context": {"page": SITE + "/b", "lang": "en"}},
            {"source": SITE + "/sitemap.xml", "source_kind": "sitemap", "relation": "sitemap_alternate",
             "raw": "", "target": "", "context": {"page": SITE + "/b", "lang": "fr"}},
            {"source": SITE + "/old", "source_kind": "page", "relation": "canonical", "target": SITE + "/other"},
        ]
        with patch.object(socket, "socket", side_effect=AssertionError("network attempted")):
            result = audit_markup(pages, edges)
        a_rows = records(result, "/a")["annotations"]
        self.assertEqual(a_rows[0]["target_observation"]["state"], "unobserved")
        self.assertEqual(a_rows[0]["reciprocity"], "observed")
        self.assertEqual(a_rows[0]["same_method_reciprocity"], "unavailable")
        self.assertEqual(a_rows[0]["reciprocity_evidence"][0]["sitemap"], SITE + "/sitemap.xml")
        self.assertTrue(a_rows[1]["target_observation"]["canonical_points_elsewhere"])
        self.assertEqual(result["coverage"]["sitemap_annotations"], 2)
        b = records(result, "/b")
        self.assertEqual(b["self_reference"], "unavailable")
        self.assertIn("empty_href", b["annotations"][1]["issues"])
        self.assertEqual(b["annotations"][1]["reciprocity"], "invalid_annotation")

    def test_json_ld_inventory_and_malformed_legacy_evidence_is_unknown(self):
        a = page("/a", '<script type="application/ld+json">{"@type":"Article"}</script>')
        b = page("/b", '<script type="application/ld+json">{"@type":"Article"}</script>'
                       '<script type="application/ld+json">not json</script>')
        legacy = page("/legacy", markup=False, markup_observation="unused")
        legacy["observation"]["markup"] = {"hreflang": [{"language": "en", "target": []}]}
        pages = {item["url"]: item for item in (a, b, legacy)}
        result = audit_markup(pages, [])
        self.assertEqual(result["json_ld"]["types"], [
            {"type": "Article", "pages_count": 2, "urls": [SITE + "/a", SITE + "/b"]}])
        b_result = next(row for row in result["json_ld"]["pages"] if row["url"] == SITE + "/b")
        self.assertEqual((b_result["script_count"], b_result["invalid_json_count"]), (2, 1))
        self.assertFalse(b_result["types_complete"])
        self.assertIn(SITE + "/legacy", result["coverage"]["hreflang_unavailable"])
        self.assertIn(SITE + "/legacy", result["coverage"]["json_ld_unavailable"])

    def test_incomplete_http_header_and_anchor_fragment_are_not_negative_proof(self):
        a = page("/a", html(("fr", SITE + "/b")))
        b = page("/b")
        b["observation"]["markup"] = inspect_markup("<head></head>", SITE + "/b",
                                                    '<https://example.test/a>; rel="alternate')
        pages = {item["url"]: item for item in (a, b)}
        result = audit_markup(pages, [])
        a_row = records(result, "/a")["annotations"][0]
        self.assertEqual(a_row["reciprocity"], "unavailable")
        b_result = records(result, "/b")
        self.assertFalse(b_result["html_and_http_complete"])
        self.assertEqual(b_result["self_reference_by_method"]["html"], "no_annotations")
        self.assertEqual(b_result["self_reference_by_method"]["http_link"], "unavailable")
        self.assertEqual(b_result["self_reference"], "unavailable")
        self.assertEqual(b_result["http_link_warnings"], ["malformed_link_header"])
        annotated = inspect_markup("", SITE + "/a",
                                   '<https://example.test/a>; rel=alternate; hreflang=en; anchor="#part"')
        self.assertIn("http_link_anchor_not_page", annotated["hreflang"][0]["issues"])


if __name__ == "__main__":
    unittest.main()
