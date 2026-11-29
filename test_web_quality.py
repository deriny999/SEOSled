from __future__ import annotations

import json
import unittest

from web_quality import MAX_ELEMENTS, MAX_EXAMPLES, MAX_HTML_BYTES, audit_accessibility, summarize_lighthouse


def lhr_fixture():
    return {
        "lighthouseVersion": "13.6.0",
        "fetchTime": "2026-11-26T10:35:23.123Z",
        "requestedUrl": "https://user:secret@example.test/page?private=secret#fragment",
        "finalDisplayedUrl": "https://example.test/page?private=secret",
        "configSettings": {"formFactor": "mobile", "throttlingMethod": "simulate"},
        "runWarnings": [],
        "categories": {"performance": {"id": "performance", "score": 0.0},
                       "accessibility": {"id": "accessibility", "score": 0.91}},
        "audits": {
            "first-contentful-paint": {"id": "first-contentful-paint", "score": 0.82,
                                       "scoreDisplayMode": "numeric", "numericValue": 1250.5,
                                       "numericUnit": "millisecond"},
            "cumulative-layout-shift": {"id": "cumulative-layout-shift", "score": 1.0,
                                        "scoreDisplayMode": "numeric", "numericValue": 0,
                                        "numericUnit": "unitless"},
            "irrelevant": {"details": {"screenshot": "SECRET_SCREENSHOT"}},
        },
    }


class LighthouseImportTests(unittest.TestCase):
    def test_import_preserves_real_zeros_units_and_provenance_without_raw_details(self):
        report = summarize_lighthouse({"lhr": lhr_fixture(), "artifacts": {"secret": "SECRET_ARTIFACT"}})
        self.assertEqual(report["kind"], "lighthouse_import")
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["provenance"]["source"], "user_supplied_lighthouse_json")
        self.assertFalse(report["provenance"]["authenticity_verified"])
        self.assertEqual(report["provenance"]["requested_url_without_query"], "https://example.test/page")
        self.assertEqual(report["categories"]["performance"]["score"], 0)
        self.assertEqual(report["score_scale"], "0..1")
        self.assertEqual(report["metrics"]["first-contentful-paint"]["numeric_value"], 1250.5)
        self.assertEqual(report["metrics"]["first-contentful-paint"]["numeric_unit"], "millisecond")
        self.assertEqual(report["metrics"]["cumulative-layout-shift"]["numeric_value"], 0)
        self.assertIn("largest-contentful-paint", report["unavailable_metrics"])
        output = json.dumps(report)
        for secret in ("secret", "private", "SECRET_SCREENSHOT", "SECRET_ARTIFACT"):
            self.assertNotIn(secret, output)

    def test_missing_invalid_and_unscored_values_are_not_converted_to_zero(self):
        lhr = lhr_fixture()
        lhr["categories"]["performance"]["score"] = None
        lhr["categories"]["accessibility"]["score"] = True
        lhr["audits"]["first-contentful-paint"].update(score=None, scoreDisplayMode="error", numericValue=99)
        lhr["audits"]["cumulative-layout-shift"]["numericValue"] = float("nan")
        report = summarize_lighthouse(lhr)
        self.assertEqual(report["status"], "partial")
        self.assertIsNone(report["categories"]["performance"]["score"])
        self.assertIsNone(report["categories"]["accessibility"]["score"])
        self.assertIsNone(report["metrics"]["first-contentful-paint"]["numeric_value"])
        self.assertIsNone(report["metrics"]["first-contentful-paint"]["score"])
        self.assertIsNone(report["metrics"]["cumulative-layout-shift"]["numeric_value"])
        self.assertIn("metric_error:first-contentful-paint", report["issues"])
        json.dumps(report, allow_nan=False)

    def test_runtime_error_and_warnings_prevent_claiming_a_clean_run(self):
        lhr = lhr_fixture()
        lhr["runtimeError"] = {"code": "NO_FCP", "message": "secret detail"}
        lhr["runWarnings"] = ["secret warning"]
        report = summarize_lighthouse(lhr)
        self.assertEqual(report["status"], "failed")
        self.assertFalse(report["usable"])
        self.assertEqual(report["runtime_error_code"], "NO_FCP")
        self.assertEqual(report["run_warnings_count"], 1)
        self.assertNotIn("secret", json.dumps(report))

    def test_custom_config_and_old_final_url_are_honestly_partial(self):
        lhr = lhr_fixture()
        del lhr["categories"]
        del lhr["finalDisplayedUrl"]
        lhr["finalUrl"] = "http://127.0.0.1:7000/?token=discard"
        report = summarize_lighthouse(lhr)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["provenance"]["final_url_without_query"], "http://127.0.0.1:7000/")
        self.assertIn("categories_unavailable", report["issues"])

    def test_shape_validation_rejects_unrelated_objects(self):
        for invalid in ([], {}, {"lhr": []}, {"lighthouseVersion": "13.6.0"},
                        {"lighthouseVersion": "not lighthouse", "audits": {}}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    summarize_lighthouse(invalid)

    def test_non_json_scalar_edge_cases_remain_safe_to_serialize(self):
        lhr = lhr_fixture()
        lhr["categories"]["performance"]["score"] = 10 ** 400
        lhr["audits"]["first-contentful-paint"]["scoreDisplayMode"] = []
        report = summarize_lighthouse(lhr)
        self.assertEqual(report["status"], "partial")
        self.assertIsNone(report["categories"]["performance"]["score"])
        self.assertIsNone(report["metrics"]["first-contentful-paint"]["numeric_value"])
        json.dumps(report, allow_nan=False)


def findings(result):
    return {entry["rule"]: entry for entry in result["findings"]}


class AccessibilityTests(unittest.TestCase):
    def test_potential_findings_and_locations_without_original_contents(self):
        html = '''<!doctype html><html><body>
        <img src="/photo?token=SECRET"><button></button><a href="/private"> </a>
        <input id="email"><input type="image" src="/send.png">
        </body></html>'''
        result = audit_accessibility(html, source="isolated_rendered_dom")
        self.assertEqual(result["status"], "complete")
        self.assertFalse(result["wcag_conformance_assessed"])
        self.assertEqual(result["provenance"]["source"], "isolated_rendered_dom")
        self.assertEqual(set(findings(result)), {"document_language_missing", "image_missing_alt_attribute",
                         "button_no_name_hint", "link_no_name_hint", "form_control_no_name_hint",
                         "image_input_no_name_hint"})
        self.assertEqual(findings(result)["image_missing_alt_attribute"]["examples"][0]["tag"], "img")
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertNotIn("/private", json.dumps(result))
        self.assertTrue(result["manual_checks"])
        self.assertTrue(any("replay" in line.lower() for line in result["limitations"]))

    def test_supported_name_hints_hidden_content_and_empty_alt(self):
        html = '''<html lang="ru"><body>
        <img alt=""><img role="presentation"><div hidden><img><button></button></div>
        <input id="after"><label for="after">Email</label>
        <label>Address<input></label><input aria-label="Name"><select title="Choice"></select>
        <button>Send</button><button aria-labelledby="possibly-missing"></button>
        <a href="/"><img alt="Home"></a><input type="hidden"><input type="submit">
        <template><button></button><img></template></body></html>'''
        result = audit_accessibility(html)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["findings"], [])
        self.assertTrue(any("empty findings" in line.lower() for line in result["limitations"]))

    def test_buttons_do_not_take_names_from_hidden_or_script_text(self):
        html = '''<html lang="en"><button><span hidden>Invisible</span>
        <script>var token = 'SECRET';</script></button>
        <a href="/"><img alt=""></a></html>'''
        result = audit_accessibility(html)
        self.assertEqual(findings(result)["button_no_name_hint"]["count"], 1)
        self.assertEqual(findings(result)["link_no_name_hint"]["count"], 1)
        self.assertNotIn("SECRET", json.dumps(result))

    def test_oversized_and_fragment_input_have_no_pass_claim(self):
        oversized = audit_accessibility("x" * (MAX_HTML_BYTES + 1))
        self.assertEqual(oversized["status"], "partial")
        self.assertEqual(oversized["reason"], "document_too_large")
        self.assertEqual(oversized["findings"], [])
        fragment = audit_accessibility("<img>", source="source_html")
        self.assertEqual(fragment["status"], "partial")
        self.assertEqual(fragment["reason"], "document_element_not_observed")
        self.assertTrue(findings(fragment)["image_missing_alt_attribute"]["count_is_lower_bound"])

    def test_element_limit_avoids_concluding_later_missing_label(self):
        html = "<html><input id='later'>" + "<img>" * MAX_ELEMENTS + "<label for='later'>Name</label></html>"
        result = audit_accessibility(html)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["reason"], "element_or_depth_limit")
        self.assertNotIn("form_control_no_name_hint", findings(result))
        image = findings(result)["image_missing_alt_attribute"]
        self.assertTrue(image["count_is_lower_bound"])
        self.assertTrue(image["examples_truncated"])
        self.assertEqual(len(image["examples"]), MAX_EXAMPLES)

    def test_bad_input_is_rejected(self):
        with self.assertRaises(ValueError):
            audit_accessibility(b"<html>")
        with self.assertRaises(ValueError):
            audit_accessibility("<html>", source="certified_wcag")
        with self.assertRaises(ValueError):
            audit_accessibility("<html>", source=[])


if __name__ == "__main__":
    unittest.main()
