"""Offline admission controls for the final IKEA archive cohorts."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments import commoncrawl_ikea_full as f

class FullArchiveTests(unittest.TestCase):
    def setUp(self):
        self.root=Path("fixture")
        self.cohorts=[[{"url":f"https://example.test/{i}/{j}","length":100}
                       for j in range(n)] for i,n in enumerate((238,237,237),1)]
        self.prior={"cohort":1,"observed":250}
    def test_fixed_scope_and_byte_budget(self):
        p=f.make_plan(self.cohorts,2,self.prior,[])
        self.assertEqual(p["max_requests"],237)
        self.assertEqual(p["max_bytes"],23700)
        self.assertEqual(p["origin_requests"],0)
        self.assertEqual(p["cdx_api_requests"],0)
        self.assertEqual(p["minimum_interval"],1)
        self.assertEqual(p["candidates"],self.cohorts[1])
    def test_third_cohort_needs_verified_second_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.object(f,"anchor",return_value=({},[],self.cohorts,self.prior)), \
                    patch.object(f.w,"_load_plan",return_value=({}, {}, {}, {})):
                with self.assertRaisesRegex(ValueError,"complete second cohort"):f.plan(root,3)
            docs={r["url"]:None for r in self.cohorts[1]}
            with patch.object(f,"anchor",return_value=({},[],self.cohorts,self.prior)), \
                    patch.object(f.w,"_load_plan",return_value=({}, {}, docs,{"verified_html":237})), \
                    patch.object(f,"scope_lineage",return_value={"capture_manifest_sha256":"manifest"}), \
                    patch.object(f,"verify_pair",return_value={"valid":True}):
                with self.assertRaises(FileNotFoundError):f.plan(root,3)
                f.pair_path(root,2).write_bytes(b"invalid")
                with self.assertRaisesRegex(ValueError,"immutable second pair"):f.plan(root,3)
                f.pair_path(root,2).write_bytes(f.encoded({"valid":True}))
                p=f.plan(root,3)
                self.assertEqual(p["accepted_previous"][0]["cohort"],2)
    def test_existing_or_later_capture_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            f.capture_path(root,3).mkdir()
            with patch.object(f,"plan",return_value={}),patch.object(f.w,"_capture_plan") as collect:
                with self.assertRaisesRegex(ValueError,"already attempted"):f.capture(root,2)
                with self.assertRaisesRegex(ValueError,"already attempted"):f.capture(root,3)
                collect.assert_not_called()
    def test_receipt_difference_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            a=Path(folder)/"a";b=Path(folder)/"b";a.mkdir();b.mkdir()
            (a/"summary.json").write_bytes(b"1");(b/"summary.json").write_bytes(b"2")
            with self.assertRaisesRegex(ValueError,"cross-version receipt"):f.compare_files(a,b,["summary.json"])
            (b/"summary.json").write_bytes(b"1")
            self.assertEqual(f.compare_files(a,b,["summary.json"]),{"summary.json":f.w.digest(b"1")})
    def test_new_member_integrity_gap_stops_admission(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(f,"plan",return_value={}),patch.object(f.w,"_capture_plan"), \
                    patch.object(f.w,"_load_plan",return_value=({}, {}, {}, {"bad":1})):
                with self.assertRaisesRegex(ValueError,"record integrity gap"):f.capture(Path(folder),2)
if __name__=="__main__":unittest.main()
