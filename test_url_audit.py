import json
import unittest
from unittest.mock import patch

from url_audit import LONG_URL_CHARS, MAX_PARSE_CHARS, audit_urls


def task(state="done", reason="html", status=200):
    return {"kind": "page", "state": state, "reason": reason, "http_status": status, "observation": {}}


def link(source, target, raw, **kwargs):
    return {"source": source, "target": target, "raw": raw, "relation": "link", **kwargs}


class UrlAuditTests(unittest.TestCase):
    def test_paths_queries_preserve_order_and_discard_values(self):
        complex_url = "https://EXAMPLE.test/abc/abc/%41%5F%C3%A9%20x?id=secret1&id=secret2&ID=secret3&%69d=secret4&empty="
        lower_url = "https://UPPERCASE.test/lowercase"
        result = audit_urls({complex_url: task(), lower_url: task("skipped", "robots", None)}, [])
        items = {item["address"]["value"]: item for item in result["pages"]["items"]}
        item = items["https://example.test/abc/abc/%41%5F%C3%A9%20x"]
        self.assertTrue(item["address"]["query_omitted"])
        self.assertTrue(item["path"]["uppercase"])
        self.assertTrue(item["path"]["underscore"])
        self.assertTrue(item["path"]["non_ascii"])
        self.assertTrue(item["path"]["space"])
        self.assertEqual(item["path"]["repeated_segments"], [{"value": "abc", "truncated": False, "count": 2}])
        query = item["query"]
        self.assertEqual([part["value"] for part in query["names"]], ["id", "id", "ID", "%69d", "empty"])
        self.assertEqual(query["duplicate_names"], [{"value": "id", "truncated": False, "count": 2}])
        self.assertEqual(query["parts_count"], 5)
        self.assertFalse(items["https://uppercase.test/lowercase"]["path"]["uppercase"])
        self.assertEqual(items["https://uppercase.test/lowercase"]["state"], "skipped")
        for secret in ("secret1", "secret2", "secret3", "secret4"):
            self.assertNotIn(secret, json.dumps(result))

    def test_repetition_is_exact_and_escaped_slash_is_not_a_separator(self):
        url = "https://example.test/foo/%66oo/foo%2Ffoo/bar/BAR"
        item = audit_urls({url: task()}, [])["pages"]["items"][0]
        self.assertEqual(item["path"]["repeated_segments"], [])

    def test_encoded_characters_in_query_are_detected_without_outputting_values(self):
        url = "https://example.test/ascii?term=%D0%BF%D1%80%D0%B8%D0%B2%D0%B5%D1%82%20private"
        result = audit_urls({url: task()}, [])
        item = result["pages"]["items"][0]
        self.assertTrue(item["url_characters"]["non_ascii"])
        self.assertTrue(item["url_characters"]["space"])
        self.assertFalse(item["path"]["non_ascii"])
        self.assertFalse(item["path"]["space"])
        self.assertNotIn("private", json.dumps(result))
        self.assertNotIn("%D0%BF", json.dumps(result))

    def test_navigation_and_internal_fragments_use_saved_resolved_target_and_hide_queries(self):
        source = "https://example.test/a?session=sourceSECRET"
        target = "https://example.test/a?session=targetSECRET"
        insecure = "http://external.test/b?token=targetSECRET"
        other_base = "https://outside.test/a"
        links = [
            link(source, insecure, "http://external.test/b?token=rawSECRET", context={"html_line": "3", "html_column": "7"}),
            link(source, target, "?session=rawSECRET#details", context={"flags": "hidden", "html_line": "4", "html_column": "2"}),
            link(source, source, "#section:~:text=bodySECRET"),
            link(source, source, "#section?token=fragmentSECRET"),
            link(source, other_base, "#external-base"),
            link(source, target, None),
            link(source, target, "#ignored", source_kind="sitemap"),
            link("https://example.test/pending", insecure, "http://external.test/b"),
            {"source": source, "target": insecure, "raw": insecure, "relation": "canonical"},
        ]
        with patch("socket.create_connection", side_effect=AssertionError("network requested")):
            result = audit_urls({source: task(), target: task(), "https://example.test/pending": task("pending")}, links)
        self.assertEqual(result["https_to_http_navigation"]["count"], 1)
        nav = result["https_to_http_navigation"]["items"][0]
        self.assertEqual(nav["source"]["value"], "https://example.test/a")
        self.assertEqual(nav["target"]["value"], "http://external.test/b")
        self.assertEqual(nav["html_locator"], {"line": 3, "column": 7})
        self.assertEqual(result["internal_fragments"]["count"], 3)
        fragments = result["internal_fragments"]["items"]
        self.assertEqual([entry["fragment"]["value"] for entry in fragments], ["details", "section", "section"])
        self.assertEqual(fragments[0]["flags"], ["hidden"])
        self.assertTrue(fragments[1]["fragment"]["payload_omitted"])
        self.assertFalse(result["internal_fragments"]["anchor_targets_checked"])
        self.assertEqual(result["coverage"]["missing_raw_href"], 1)
        for secret in ("sourceSECRET", "targetSECRET", "rawSECRET", "bodySECRET", "fragmentSECRET"):
            self.assertNotIn(secret, json.dumps(result))

    def test_html_base_and_saved_reference_flow(self):
        from crawler import Claim, Response, inspect_response

        url = "https://example.test/catalog/page"
        body = b'<base href="/other/"><a href="#size">Size</a><a href="http://example.test/plain?key=secret">HTTP</a>'
        observed = inspect_response(Claim(1, "page", url, 1, "lease"), Response(200, body, {"content-type": "text/html"}))
        links = [{"source": url, "relation": ref.relation, "target": ref.target, "raw": ref.raw, "context": ref.context}
                 for ref in observed.references]
        pages = {url: {"state": observed.state, "reason": observed.reason, "http_status": 200}}
        result = audit_urls(pages, links)
        fragment = result["internal_fragments"]["items"][0]
        self.assertEqual(fragment["target"]["value"], "https://example.test/other/")
        self.assertEqual(fragment["fragment"]["value"], "size")
        self.assertEqual(result["https_to_http_navigation"]["count"], 1)
        self.assertNotIn("secret", json.dumps(result))

    def test_long_and_invalid_decoding_report_uncertainty(self):
        invalid = "https://example.test/%FF%5F"
        long_url = "https://example.test/" + "a" * (MAX_PARSE_CHARS + 200) + "?token=secret"
        result = audit_urls({invalid: task(), long_url: task()}, [])
        items = result["pages"]["items"]
        invalid_item = next(item for item in items if item["url_chars"] == len(invalid))
        long_item = next(item for item in items if item["url_chars"] == len(long_url))
        self.assertTrue(invalid_item["path"]["utf8_decode_error"])
        self.assertTrue(invalid_item["path"]["underscore"])
        self.assertIsNone(invalid_item["path"]["uppercase"])
        self.assertTrue(long_item["long_url"])
        self.assertGreater(len(long_url), LONG_URL_CHARS)
        self.assertFalse(long_item["path"]["complete"])
        self.assertIsNone(long_item["query"]["present"])
        self.assertNotIn("secret", json.dumps(result))

    def test_bounds_and_legacy_missing_raw_are_disclosed(self):
        urls = ["https://example.test/" + str(i) for i in range(3)]
        links = [link(urls[0], urls[1], "#x"), link(urls[0], urls[1], "#y"), link(urls[0], urls[1], None)]
        with patch("url_audit.MAX_ITEMS", 1):
            result = audit_urls({url: task() for url in urls}, links)
        self.assertEqual(result["pages"]["count"], 3)
        self.assertTrue(result["pages"]["items_truncated"])
        self.assertEqual(result["internal_fragments"]["count"], 2)
        self.assertTrue(result["internal_fragments"]["items_truncated"])
        self.assertEqual(result["coverage"]["missing_raw_href"], 1)


if __name__ == "__main__":
    unittest.main()
