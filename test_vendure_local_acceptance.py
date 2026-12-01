"""Offline contracts for the local sealed-corpus acceptance receipt."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments import vendure_local_acceptance as lab
from experiments.siteone_catalog_review import path_query


def complete_result():
    n=2
    first={f:{"match":n,"different":0,"unavailable":0,"not_applicable":0}
           for f in lab.FIRST_FIELDS}
    first["html_canonical_first"].update(match=0,unavailable=n)
    first["meta_robots_first"].update(match=0,unavailable=n)
    first["redirect_target"].update(match=0,not_applicable=n)
    source={"sample_urls":n,"shared_html":n,"population":{"shared":n},
            "extra_seosled_urls":0,"extra_external_urls":0,
            "strata":{"known_missing:en":{"urls":1},"known_missing:de":{"urls":1}},
            "field_counts":first,
            "all_value_counts":{f+":match":n for f in lab.FULL_FIELDS},
            "all_value_difference_count":0,"link_occurrence_difference_count":0,
            "link_occurrences":{"matching_pages":n,"native_occurrences":4,"reference_occurrences":4},
            "link_pairs":{"matched":2,"only_seosled":0,"only_external":0}}
    durable={"pages":n,"fixture_attempts":n+1,"complete":True,"stop":None,
             "quick_check":"ok","foreign_key_errors":0,
             "rule_states":{"http.page":{"PASS":n},"http.soft404_candidate":{"FAIL":n}},
             "missing_product_findings":[{"url":f"http://127.0.0.1:18766/{lang}/product/nonexistent-seosled-fixture",
                                         "rule":"http.soft404_candidate","status":"FAIL"}
                                        for lang in ("en","de")]}
    return source,durable


class ReceiptTests(unittest.TestCase):
    def test_applicable_and_unavailable_are_distinct(self):
        s,d=complete_result()
        result=lab.summarize(s,d,2)
        self.assertEqual(result["state"],"matched_within_declared_scope")
        self.assertEqual(result["source_first_fields"]["html_canonical_first"]["unavailable"],2)
        self.assertEqual(result["source_first_fields"]["html_canonical_first"]["match"],0)
        self.assertEqual(result["source_full_fields"]["html_canonicals"]["match"],2)
        self.assertEqual(result["comparison_discrepancies"],0)

    def test_difference_is_reported_not_hidden(self):
        s,d=complete_result()
        s["all_value_counts"]["h1:match"]=1
        s["all_value_counts"]["h1:different"]=1
        s["all_value_difference_count"]=1
        result=lab.summarize(s,d,2)
        self.assertEqual(result["state"],"review_required")
        self.assertEqual(result["comparison_discrepancies"],1)

    def test_missing_full_field_or_anchor_coverage_requires_review(self):
        for field in ("full","link"):
            with self.subTest(field=field):
                s,d=complete_result()
                if field=="full":del s["all_value_counts"]["titles:match"]
                else:s["link_occurrences"]["matching_pages"]=1
                result=lab.summarize(s,d,2)
                self.assertEqual(result["state"],"review_required")
                self.assertGreater(result["unavailable_full_field_or_link_checks"],0)

    def test_inconsistent_denominators_rejected(self):
        s,d=complete_result()
        s["field_counts"]["h1_first"]["match"]=1
        with self.assertRaisesRegex(ValueError,"denominator"):
            lab.summarize(s,d,2)

    def test_matching_links_and_positive_control_totals_must_reconcile(self):
        s,d=complete_result()
        s["link_occurrences"]["native_occurrences"]+=1
        with self.assertRaisesRegex(ValueError,"occurrence totals"):
            lab.summarize(s,d,2)
        s,d=complete_result()
        d["rule_states"]["http.soft404_candidate"]={"PASS":2}
        with self.assertRaisesRegex(ValueError,"aggregate rule counts"):
            lab.summarize(s,d,2)

    def test_incomplete_or_corrupt_durable_db_is_rejected(self):
        for key,value in (("complete",False),("stop","budget"),("foreign_key_errors",1),
                          ("quick_check","bad"),("fixture_attempts",2)):
            with self.subTest(key=key):
                s,d=complete_result()
                d[key]=value
                with self.assertRaisesRegex(ValueError,"durable replay"):
                    lab.summarize(s,d,2)

    def test_missing_positive_control_does_not_pass(self):
        s,d=complete_result()
        d["missing_product_findings"][0]["status"]="PASS"
        d["rule_states"]["http.soft404_candidate"]={"FAIL":1,"PASS":1}
        result=lab.summarize(s,d,2)
        self.assertEqual(result["state"],"review_required")
        self.assertEqual(result["known_missing_detected"],1)

    def test_query_identity_keeps_repetition_and_order(self):
        a="http://127.0.0.1:18766/en/search?facets=12&facets=3&q=Blue+shoe"
        b="http://127.0.0.1:18766/en/search?facets=3&facets=12&q=Blue%20shoe"
        self.assertEqual(path_query(a),"/en/search?facets=12&facets=3&q=Blue+shoe")
        self.assertNotEqual(path_query(a),path_query(b))

    def test_manifest_and_body_identity_fail_closed(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"bodies").mkdir()
            data=b"<html><title>Missing</title></html>"
            rows=[]
            for lang in ("en","de"):
                file=root/"bodies"/f"{lang}.body";file.write_bytes(data)
                rows.append({"url":f"http://127.0.0.1:18766/{lang}/product/nonexistent-seosled-fixture",
                             "status":200,"kind":"known_missing","body":f"bodies/{lang}.body",
                             "bytes":len(data),"sha256":sha256(data).hexdigest()})
            manifest={"completed":True,"bytes":2*len(data),"responses":rows}
            raw=json.dumps(manifest).encode();(root/"manifest.json").write_bytes(raw)
            spec={"sha":sha256(raw).hexdigest(),"pages":2,"bytes":2*len(data),"strata":{"known_missing":2}}
            with patch.dict(lab.CASES,{"synthetic":spec}):
                self.assertEqual(lab.manifest_check(root,"synthetic")["pages"],2)
                (root/"bodies"/"en.body").write_bytes(b"x"*len(data))
                with self.assertRaisesRegex(ValueError,"body identity"):
                    lab.manifest_check(root,"synthetic")
                (root/"bodies"/"en.body").write_bytes(data)
                (root/"manifest.json").write_bytes(raw+b" ")
                with self.assertRaisesRegex(ValueError,"manifest identity"):
                    lab.manifest_check(root,"synthetic")


if __name__=="__main__":unittest.main()
