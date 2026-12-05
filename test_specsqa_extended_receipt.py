"""Receipt population and sample equality are not inferred from summary totals."""
import copy
from collections import Counter,defaultdict
import unittest
from unittest.mock import patch
from experiments import specsqa_extended_receipt as receipt


def fixture():
    selected={};prior={};rows=[];totals=Counter();groups=defaultdict(Counter)
    for i in range(2030):
        member=f"capture-{i:04d}"
        url="https://www.samsung.com/uk/product/"+str(i)
        category=f"category-{i%26}"
        sha=f"{i:064x}"
        item={"member":member,"url":url,"category":category,"layout":"A","sha256":sha,"size":100}
        selected[url]=item
        prior[member]={"sha256":sha,"anchor_occurrences":3,"same_origin_occurrences":2}
        c={"prior_field_checks":12,"json_ld_checks":1,"hreflang_raw_checks":1,
           "raw_anchor_multiplicity_checks":1,"prior_saved_link_projection_checks":1,
           "all_anchor_occurrences":3,"same_origin_occurrences":2,
           "simple_same_origin_link_checks":1,"other_raw_occurrences":2,
           "simple_same_origin_link_missing":0,"simple_same_origin_link_extra":0}
        rows.append({"member":member,"body_sha256":sha,"category":category,"layout":"A","counts":c,"differences":[]})
        totals.update(c);groups[category].update(c)
    summary={"engine":receipt.VERSION,"archive_sha256":receipt.ARCHIVE_SHA,
             "manifest_sha256":receipt.MANIFEST_SHA,"counts":dict(totals),
             "by_category":{k:dict(v) for k,v in sorted(groups.items())},
             "differences":{},"different_pages":0,"snapshots":2030,"categories":26,"live_requests":0}
    return selected,prior,rows,summary


class SpecsQAExtendedReceiptTests(unittest.TestCase):
    def test_reconciles_full_population_not_just_counts(self):
        selected,prior,rows,s=fixture()
        self.assertEqual(receipt.reconcile_rows(rows,selected,prior,s)["prior_field_checks"],24360)
        bad=rows[:-1]+[rows[0]]
        with self.assertRaisesRegex(ValueError,"population identity"):
            receipt.reconcile_rows(bad,selected,prior,s)
        bad=copy.deepcopy(rows);bad[0]["counts"]["other_raw_occurrences"]=1
        with self.assertRaisesRegex(ValueError,"denominator"):
            receipt.reconcile_rows(bad,selected,prior,s)
        bad=copy.deepcopy(rows);bad[0]["body_sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"lineage"):
            receipt.reconcile_rows(bad,selected,prior,s)

    def test_sample_must_equal_exact_rows_and_reconcile_counts(self):
        selected,prior,rows,s=fixture()
        chosen=list(selected.values())[:93]
        actual=copy.deepcopy(rows[:93])
        total=Counter()
        for r in actual:total.update(r["counts"])
        sample={"sample":93,"categories":26,"strata":33,"counts":dict(total),"differences":0,"rows":actual}
        with patch.object(receipt,"sample_rows",return_value=chosen):
            self.assertTrue(receipt.verify_sample(selected,rows,sample)["equal"])
            sample["rows"][0]["counts"]["other_raw_occurrences"]=0
            with self.assertRaisesRegex(ValueError,"interpreter sample mismatch"):
                receipt.verify_sample(selected,rows,sample)


if __name__=="__main__":unittest.main()
