"""Do not accept an agreed empty or unattached documentation DOM."""
from copy import deepcopy
import unittest

from experiments.react_docs_browser import accepted_comparison
from experiments.agenty_browser_review import FIELDS


def comparison():
    return {"counts": {"native_verified": 3, "reference_verified": 3,
                       "reference_react": 3, **{f + ":match": 3 for f in FIELDS}},
            "different_pages": 0}


class BrowserAcceptanceTests(unittest.TestCase):
    def test_empty_dom_agreement_is_not_acceptance(self):
        empty = comparison()
        empty["counts"]["reference_react"] = 0
        self.assertFalse(accepted_comparison(empty, 3, 0))
        self.assertFalse(accepted_comparison(comparison(), 3, 0))
        self.assertFalse(accepted_comparison(empty, 3, 3))
        self.assertTrue(accepted_comparison(comparison(), 3, 3))

    def test_attachment_does_not_override_missing_or_different_evidence(self):
        for field in ("native_verified", "reference_verified", "reference_react",
                      *[name + ":match" for name in FIELDS]):
            value = deepcopy(comparison())
            value["counts"][field] = 2
            with self.subTest(field=field):
                self.assertFalse(accepted_comparison(value, 3, 3))
        value = comparison()
        value["different_pages"] = 1
        self.assertFalse(accepted_comparison(value, 3, 3))
        self.assertFalse(accepted_comparison(comparison(), 0, 0))


if __name__ == "__main__":
    unittest.main()
