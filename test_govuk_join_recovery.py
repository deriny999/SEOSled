"""Offline union must preserve the unresolved request and both source ledgers."""
from contextlib import closing, redirect_stdout
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

try:
    import scrapy,protego,httpx
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

if AVAILABLE:
    from experiments import govuk_p2_batch as batch
    from experiments import govuk_transport_recovery as recovery
    from experiments.govuk_completed_prefix import derive,file_hash
    from experiments.govuk_join_recovery import join
    from experiments.govuk_population_receipt import reconcile
    import test_govuk_transport_recovery as fixture


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class JoinedRecoveryTests(unittest.TestCase):
    def prepare(self,tmp):
        helper,root,m,h,rows,source=fixture.TransportRecoveryTests().prepare(tmp)
        observed=Path(tmp)/"observed"
        derive(root,m,h,observed,include_observed=True)
        with patch.object(httpx,"Client",side_effect=helper.fake_client([])),patch.object(batch.time,"sleep",return_value=None):
            recovery.recover(root,m,h,source,12,live=True)
        return root,m,h,rows,source,observed

    def test_combined_scope_gap_and_readonly_sources(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root,m,h,rows,source,observed=self.prepare(tmp)
            out=Path(tmp)/"combined"
            segment=root/("reviewed-recovery-"+source[:16])
            paths=[root/"capture.sqlite",observed/"capture.sqlite",segment/"capture.sqlite"]
            before=[file_hash(p) for p in paths]
            result=join(root,m,h,source,observed,out)
            self.assertEqual(result["uncertain_manifest_position"],3)
            self.assertEqual(result["selected"],14)
            self.assertEqual(result["segment_selected"],12)
            self.assertEqual(result["never_attempted"],985)
            self.assertEqual(result["actual_source_requests"],result["projected_requests"]+1)
            self.assertEqual([file_hash(p) for p in paths],before)
            r=reconcile(out,m,h,result["through_batch"])
            self.assertEqual(r["selected"],14)
            self.assertTrue(r["fixed_manifest_order_with_reviewed_gap"])
            self.assertEqual(r["unresolved_http_response"],1)
            self.assertFalse(r["all_candidate_outcomes_accounted"])
            self.assertEqual(r["never_attempted"],985)
            with self.assertRaisesRegex(ValueError,"unresolved HTTP"):
                reconcile(out,m,h,result["through_batch"],require_complete=True)
            with closing(sqlite3.connect(out/"capture.sqlite")) as db:
                actual=[x[0] for x in db.execute("SELECT url FROM captures ORDER BY batch_id,rowid")]
                self.assertEqual(actual,[r["url"] for r in rows[:2]+rows[3:15]])
                self.assertEqual(db.execute("SELECT v FROM meta WHERE k='offline_only'").fetchone()[0],"1")
            with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
                with self.assertRaisesRegex(ValueError,"derived offline ledger"):
                    batch.collect(out,rows,h,1)

    def test_rejects_changed_segment_or_projection(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root,m,h,rows,source,observed=self.prepare(tmp)
            segment=root/("reviewed-recovery-"+source[:16])
            out=Path(tmp)/"combined"
            with closing(sqlite3.connect(segment/"capture.sqlite")) as db,db:
                db.execute("UPDATE captures SET body=? WHERE url=?",(b"changed",rows[3]["url"]))
            with self.assertRaisesRegex(ValueError,"invalid continuation response"):
                join(root,m,h,source,observed,out)
            self.assertFalse(out.exists())


if __name__=="__main__":
    unittest.main()
