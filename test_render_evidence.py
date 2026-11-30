"""Source/DOM evidence contract, including legacy and incomplete observations."""
import copy
import unittest

from render_evidence import inspect_render_evidence
from seo_evidence import has_complete_html


def page(data):
    return {"url":"https://fixture.test/","state":"done","reason":"html","http_status":200,
            "observation":data}


class RenderEvidenceTests(unittest.TestCase):
    def test_static_empty_field_is_not_unknown(self):
        row=page({"titles":["Static"],"descriptions":[]})
        observed=inspect_render_evidence(row)
        self.assertEqual(observed["source"]["fields"]["titles"],["Static"])
        self.assertEqual(observed["source"]["fields"]["descriptions"],[])
        self.assertIsNone(observed["source"]["fields"]["h1"])
        self.assertIsNone(observed["dom"])
        self.assertEqual(observed["dom_capture"]["state"],"not_run")

    def test_partial_dom_preserves_both_observations_but_not_full_coverage(self):
        row=page({"titles":["DOM"],"h1":["Observed heading"],"canonical":[],
                  "rendering":{"status":"partial","basis":"rendered_html",
                               "initial":{"titles":["Source"],"h1":[]},
                               "capture":{"reason":"captured"},
                               "blocked_resources":[{"type":"script"},{"type":"other"}],
                               "denied":[{"reason":"out_of_scope"}],"errors":[],
                               "events_truncated":False}})
        original=copy.deepcopy(row)
        observed=inspect_render_evidence(row)
        self.assertEqual(observed["source"]["fields"]["titles"],["Source"])
        self.assertEqual(observed["dom"]["fields"]["titles"],["DOM"])
        self.assertTrue(observed["changes"]["titles"])
        self.assertTrue(observed["changes"]["h1"])
        self.assertIsNone(observed["changes"]["canonical"])
        self.assertEqual(observed["dependency_coverage"],"limited")
        self.assertEqual(observed["diagnostics"]["blocked_types"],{"other":1,"script":1})
        self.assertEqual(observed["diagnostics"]["denied_reasons"],{"out_of_scope":1})
        self.assertEqual(observed["diagnostics"]["error_types"],{})
        self.assertFalse(has_complete_html(row))
        self.assertEqual(original,row)

    def test_fallback_exposes_source_and_capture_reason(self):
        row=page({"titles":["Source"],"rendering":{"status":"fallback","basis":"static_html",
                  "capture":{"reason":"document_url_changed","final_url":"https://fixture.test/new"}}})
        observed=inspect_render_evidence(row)
        self.assertEqual(observed["source"]["fields"]["titles"],["Source"])
        self.assertIsNone(observed["dom"])
        self.assertEqual(observed["dom_capture"]["state"],"unavailable")
        self.assertEqual(observed["dom_capture"]["reason"],"document_url_changed")
        self.assertEqual(observed["dom_capture"]["final_url"],"https://fixture.test/new")
        self.assertIsNone(observed["diagnostics"]["error_types"])

    def test_legacy_partial_does_not_fabricate_source(self):
        row=page({"titles":["DOM"],"rendering":{"status":"partial","basis":"rendered_html"}})
        observed=inspect_render_evidence(row)
        self.assertIsNone(observed["source"])
        self.assertIsNone(observed["changes"])
        self.assertEqual(observed["dom"]["fields"]["titles"],["DOM"])

    def test_capture_address_provenance_and_explicit_mismatch(self):
        row=page({"titles":["DOM"],"rendering":{"status":"partial","basis":"rendered_html",
            "initial":{"titles":["Source"]},"capture":{"reason":"captured","final_url":"https://fixture.test/"}}})
        e=inspect_render_evidence(row)
        self.assertEqual(e["dom_capture"]["address_verification"],"verified_same_url")
        self.assertIsNotNone(e["dom"])
        row["observation"]["rendering"].pop("capture")
        e=inspect_render_evidence(row)
        self.assertEqual(e["dom_capture"]["address_verification"],"legacy_unverified")
        self.assertIsNotNone(e["dom"])
        row["observation"]["rendering"]["capture"]={"reason":"captured","final_url":"https://fixture.test/other"}
        e=inspect_render_evidence(row)
        self.assertEqual(e["dom_capture"]["address_verification"],"different_url")
        self.assertIsNone(e["dom"])
        self.assertEqual(e["source"]["fields"]["titles"],["Source"])
        self.assertEqual(e["dependency_coverage"],"limited")

    def test_failed_body_never_claims_parsed_html(self):
        observed=inspect_render_evidence({"state":"failed","reason":"transport_error",
                                          "http_status":200,"observation":{"titles":[]}})
        self.assertEqual(observed["http_status"],200)
        self.assertIsNone(observed["source"])
        self.assertIsNone(observed["dom"])

    def test_complete_is_limited_to_isolation(self):
        row=page({"titles":["Same"],"rendering":{"status":"complete","basis":"rendered_html",
                                                "initial":{"titles":["Same"]}}})
        observed=inspect_render_evidence(row)
        self.assertEqual(observed["dependency_coverage"],"complete_within_isolation")
        self.assertFalse(observed["changes"]["titles"])


if __name__=="__main__":unittest.main()
