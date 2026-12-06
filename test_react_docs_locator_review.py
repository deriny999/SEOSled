"""Reject arbitrary changes in the narrow batch-11 locator arbitration."""
import unittest
from copy import deepcopy
import json
from experiments import react_docs_locator_review as r

def fixture():
    u=r.URL
    images=[{"html_locator":{"line":99,"column":1350}},
            {"html_locator":{"line":118,"column":4872}},
            {"html_locator":{"line":118,"column":5060},"alt":""}]
    task={"kind":"page","url":u,"state":"done","reason":"html",
          "observation":{"content":{"images":{"items":images}},
                         "title":"Title","rendering":{"rendered_bytes":50402,
                             "capture":{"final_url":u,"reason":"captured"},"status":"partial"}}}
    edges=[("page",u,i,"link","/learn","https://react.dev/learn",1,
            json.dumps({"html_line":"118","html_column":str(5687+i),"anchor":"Link"}),
            "html > footer") for i in range(25)]
    left=([task],edges,[("page",u,1,200,"html","",None)])
    right=deepcopy(left)
    right[0][0]["observation"]["content"]["images"]["items"][2]["html_locator"]["column"]=5077
    right[0][0]["observation"]["rendering"]["rendered_bytes"]=50419
    for i,e in enumerate(right[1]):
        c=json.loads(e[7]);c["html_column"]=str(int(c["html_column"])+17)
        right[1][i]=(*e[:7],json.dumps(c),e[8])
    return left,right

class LocatorReviewTests(unittest.TestCase):
    def test_exact_delta_preserves_inputs(self):
        a,b=fixture();before=deepcopy((a,b))
        x=r.scoped_delta(a,b)
        self.assertEqual((x["edge_count"],x["image_count"],x["column_delta"]),(25,1,17))
        self.assertEqual((a,b),before)
    def test_other_task_field_rejected(self):
        a,b=fixture();b[0][0]["observation"]["title"]="changed"
        with self.assertRaisesRegex(ValueError,"other task field"):r.scoped_delta(a,b)
    def test_other_link_rejected(self):
        a,b=fixture();e=b[1][0];b[1][0]=(*e[:5],"https://react.dev/other",*e[6:])
        with self.assertRaisesRegex(ValueError,"edge identity"):r.scoped_delta(a,b)
    def test_other_context_rejected(self):
        a,b=fixture();e=b[1][0];c=json.loads(e[7]);c["anchor"]="changed";b[1][0]=(*e[:7],json.dumps(c),e[8])
        with self.assertRaisesRegex(ValueError,"other edge context"):r.scoped_delta(a,b)
    def test_wrong_shift_or_count_rejected(self):
        a,b=fixture();e=b[1][0];c=json.loads(e[7]);c["html_column"]="9999";b[1][0]=(*e[:7],json.dumps(c),e[8])
        with self.assertRaisesRegex(ValueError,"edge shift"):r.scoped_delta(a,b)
        a,b=fixture();b[1][0]=a[1][0]
        with self.assertRaisesRegex(ValueError,"changed edge count"):r.scoped_delta(a,b)
    def test_attempt_difference_rejected(self):
        a,b=fixture();b[2].clear()
        with self.assertRaisesRegex(ValueError,"attempt difference"):r.scoped_delta(a,b)
    def test_wrong_scope_refused(self):
        a,b=fixture()
        with self.assertRaisesRegex(ValueError,"scope"):r.review(".",12,"browser-01",a,b)
        with self.assertRaisesRegex(ValueError,"scope"):r.review(".",11,"browser-02",a,b)
    def test_unverified_raw_rejected(self):
        with self.assertRaisesRegex(ValueError,"raw size"):r.raw_variant(b"a",b"b")

if __name__=="__main__":unittest.main()

