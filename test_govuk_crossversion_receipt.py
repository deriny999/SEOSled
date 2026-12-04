"""Cross-version aggregate comparisons fail closed on actual differences."""
import json
import unittest
from experiments.govuk_crossversion_receipt import compare_summaries


def raw(value):
    return json.dumps(value).encode()


class CrossVersionReceiptTests(unittest.TestCase):
    def test_equal_summaries_and_only_history_counters_ignored(self):
        a={"counts":{"html":2,"prior_batches_unchanged":1,"prior_pages_unchanged":1},"differences":0}
        b={"counts":{"html":2,"prior_batches_unchanged":0,"prior_pages_unchanged":0},"differences":0}
        self.assertEqual(compare_summaries(raw(a),raw(b),"markup"),
                         {"counts":{"html":2},"differences":0})
        with self.assertRaisesRegex(ValueError,"summary mismatch"):
            compare_summaries(raw(a),raw(b),"base")

    def test_equal_but_unresolved_discrepancies_rejected(self):
        value={"differences":1,"counts":{"html":2}}
        with self.assertRaisesRegex(ValueError,"unresolved independent discrepancy"):
            compare_summaries(raw(value),raw(value),"markup")

    def test_distinct_content_not_treated_as_bookkeeping(self):
        a={"counts":{"html":2},"differences":0,"fields":{"canonical:match":2}}
        b={"counts":{"html":2},"differences":0,"fields":{"canonical:match":1}}
        with self.assertRaisesRegex(ValueError,"summary mismatch"):
            compare_summaries(raw(a),raw(b),"markup")


if __name__=="__main__":
    unittest.main()
