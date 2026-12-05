"""Aggregate receipt contracts: observed acceptance is not full response coverage."""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from experiments import agenty_scale_continuation_receipt as receipt
from experiments.agenty_capture import digest
from experiments.agenty_browser_review import FIELDS


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class FinalContinuationReceiptTests(unittest.TestCase):
    """Exercise receipt aggregation; inner capture/browser validators are mocked."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.capture = self.root / "capture"
        self.reviews = self.root / "reviews"
        self.base = {k: {} for k in receipt.GROUPS}
        self.base.update(accepted_observed_subset=True, observed_pages=86,
                         reviewed_pages=86, unresolved_attempts=1,
                         never_attempted_pages=113, capture_state_sha256="old-state",
                         halt_manifest_sha256="old-halt", actual_capture_requests=110,
                         actual_capture_bytes=1000)
        self.base["counts"] = {f + ":match": 86 for f in FIELDS}
        self.base["products"] = {"structural_match": 86}
        self.plan = {"original": {"capture_state_sha256": "old-state",
                                  "halt_manifest_sha256": "old-halt"},
                     "assets": {"asset": {}}, "batches": []}
        build = self.capture / "build" / "manifest.json"
        write(build, {"complete": True, "halt": None, "attempts": ["robots", "asset"], "bytes": 2})
        self.state = {"complete": True, "halt": None, "plan_sha256": "new-plan",
                      "build_sha256": digest(build.read_bytes()), "completed_batches": [],
                      "requests": 121, "bytes": 121}
        self.batches = {}
        for n, size in enumerate((13, 20, 20, 20, 20, 20), 1):
            pages = [f"fixture-{n}-{i}" for i in range(size)]
            self.plan["batches"].append(pages)
            self.state["completed_batches"].append({"batch": n})
            m = {"attempts": ["robots", *pages], "bytes": size + 1}
            lineage = {"batch_sha256": f"batch-{n}"}
            rows, stats = self.projection(pages)
            folder = self.reviews / f"batch-{n:02d}"
            write(folder / "summary.json", {"engine": receipt.VERSION, "batch": n,
                  "pages": size, "live_requests": 0, "native": {}, **lineage, **stats})
            write(folder / "rows.json", rows)
            write(folder / "reference.json", {})
            write(folder / "snapshot.json", {})
            self.batches[n] = ({}, pages, {}, m, lineage)
        write(self.capture / "state.json", self.state)
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(receipt, "verify_observed", return_value=self.base))
        stack.enter_context(patch.object(receipt, "completed_remaining", return_value=(self.plan, self.state)))
        stack.enter_context(patch.object(receipt, "load_remaining", side_effect=lambda a,b,c,n: self.batches[n]))
        stack.enter_context(patch.object(receipt, "read_records"))
        stack.enter_context(patch.object(receipt, "summarize", side_effect=lambda a,p,*rest: self.projection(p)))

    @staticmethod
    def projection(pages):
        rows = [{"url": p, "native_verified": True, "reference_verified": True,
                 "field_states": {f: "match" for f in FIELDS}, "native_status": "partial"}
                for p in pages]
        stats = {k: {} for k in receipt.GROUPS}
        stats["counts"] = {f + ":match": len(pages) for f in FIELDS}
        stats["products"] = {"structural_match": len(pages)}
        stats["render_states"] = {"partial": len(pages)}
        return rows, stats

    def verify(self):
        return receipt.verify(self.root, self.root, self.root, self.root,
                              self.capture, self.reviews)

    def test_accounted_population_is_not_full_response_coverage(self):
        result = self.verify()
        self.assertTrue(result["accepted_observed_subset"])
        self.assertTrue(result["all_candidates_accounted"])
        self.assertEqual(result["reviewed_pages"], 199)
        self.assertEqual(result["original_unresolved_attempts"], 1)
        self.assertFalse(result["full_200_responses"])
        self.assertFalse(result["live_resume_authorized"])
        self.assertEqual(result["live_requests"], 0)

    def test_missing_review_prevents_observed_acceptance(self):
        (self.reviews / "batch-06" / "summary.json").unlink()
        result = self.verify()
        self.assertTrue(result["all_candidates_accounted"])
        self.assertEqual(result["reviewed_pages"], 179)
        self.assertFalse(result["accepted_observed_subset"])

    def test_review_rows_tampering_rejected(self):
        write(self.reviews / "batch-02" / "rows.json", [])
        with self.assertRaisesRegex(ValueError, "continuation review receipt"):
            self.verify()

    def test_capture_request_total_mismatch_rejected(self):
        self.state["requests"] += 1
        with self.assertRaisesRegex(ValueError, "final continuation accounting"):
            self.verify()

    def test_duplicate_continuation_url_rejected(self):
        self.batches[2][1][0] = self.batches[1][1][0]
        with self.assertRaisesRegex(ValueError, "duplicate continuation capture"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
