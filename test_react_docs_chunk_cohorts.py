"""Deterministic bounded offline chunk diagnostic plan."""
from copy import deepcopy
import unittest
from experiments import react_docs_chunk_cohorts as c

def rows(n):
    u=next(v for v in c.diag.EXTRAS if "/921." in v)
    return [(f"https://react.dev/learn/test-{i}",{"errors":["Loading chunk 921 failed."],
             "blocked":[{"type":"script","url":u}]},"hash") for i in range(n)]

class ChunkCohortTests(unittest.TestCase):
    def test_partition_keeps_order_and_excludes_previous(self):
        r=rows(45);ex={r[i][0] for i in (1,3,5)}
        before=deepcopy(r);p=c.partition(r,ex)
        self.assertEqual([len(x["pages"]) for x in p["cohorts"]],[20,20,2])
        self.assertEqual([u for g in p["cohorts"] for u in g["pages"]],[x[0] for x in r if x[0] not in ex])
        self.assertEqual(p["remaining"],42);self.assertEqual(r,before)
    def test_no_errors_not_affected(self):
        r=rows(3);r[1][1]["errors"]=[]
        self.assertEqual(c.partition(r,set())["affected"],2)
    def test_unknown_error_refused(self):
        r=rows(1);r[0][1]["errors"].append("unknown")
        with self.assertRaisesRegex(ValueError,"unreviewed"):c.partition(r,set())
    def test_wrong_missing_chunk_refused(self):
        r=rows(1);r[0][1]["errors"]=["Loading chunk 834 failed."]
        with self.assertRaisesRegex(ValueError,"missing chunk witness"):c.partition(r,set())
    def test_duplicate_and_unknown_previous_refused(self):
        r=rows(2)
        with self.assertRaisesRegex(ValueError,"duplicate"):c.partition(r+r,set())
        with self.assertRaisesRegex(ValueError,"outside"):c.partition(r,{"https://react.dev/other"})
    def test_exact_empty_remainder(self):
        r=rows(1);p=c.partition(r,{r[0][0]})
        self.assertEqual(p["remaining"],0);self.assertEqual(p["cohorts"],[])

if __name__=="__main__":unittest.main()

