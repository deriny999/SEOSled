"""Contracts for the evidence projection and supported concurrency matrix."""
import copy
import unittest
from experiments import vendure_concurrency_review as lab

class VendureConcurrencyReviewTests(unittest.TestCase):
    def test_supported_lane_counts_and_memory_scope(self):
        self.assertEqual(lab.COUNTS,{"static":(1,2,4,8),"javascript":(1,2)})
        result=lab.memory_summary([1000,900,1100])
        self.assertEqual(result["max_available_drop_bytes"],100)
        self.assertEqual(result["samples"],3)
        self.assertIn("not per-process",result["basis"])
        self.assertIsNone(lab.memory_summary([])["min_available_bytes"])

    def test_projection_changes_are_not_masked(self):
        base={"pages":{"u":{"state":"done","reason":"html","status":200,
                "observation":{"titles":["Test"],"h1":["A"]}}},
              "render":{},"edges":["a"],"dependencies":{"b":1},"rules":["PASS"]}
        self.assertEqual(lab.compare_projections(base,base),
            {"changed_page_fields":{},"render_evidence_equal":True,
             "link_multisets_equal":True,"dependency_multisets_equal":True,"rule_rows_equal":True})
        altered=copy.deepcopy(base)
        altered["pages"]["u"]["observation"]["h1"]=["B"]
        altered["render"]["u"]="partial"
        altered["edges"]=[]
        altered["dependencies"]={"b":2}
        altered["rules"]=["UNKNOWN"]
        result=lab.compare_projections(base,altered)
        self.assertEqual(result["changed_page_fields"],{"observation.h1":1})
        self.assertFalse(any(v for k,v in result.items() if k!="changed_page_fields"))
        altered["pages"]["another"]=altered["pages"]["u"]
        with self.assertRaisesRegex(ValueError,"identity sets"):
            lab.compare_projections(base,altered)

if __name__=="__main__":unittest.main()
