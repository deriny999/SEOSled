"""Reject incomplete or inconsistent batch receipts before aggregation."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from experiments import vendure_browser_batch_summary as lab
from crawler_cli import VERSION

class BrowserBatchTests(unittest.TestCase):
    def test_receipt_reconciles_rows_and_rejects_missing_identity(self):
        expected=[{"url":f"http://127.0.0.1:18766/en/fixture/{i}"} for i in range(20)]
        rows=[{"url":r["url"],"native_status":"partial","native_address_verified":True,
               "reference_address_verified":True,"reference_react":True,
               "reference_blocked":1,"reference_errors":0,
               "field_states":dict.fromkeys(lab.FIELDS,"match")} for r in expected]
        summary={"engine":VERSION,"case":"scale","batch":0,"sample_manifest_sha256":"sample",
                 "asset_manifest_sha256":"asset","sample":20,
                 "field_counts":{f+":match":20 for f in lab.FIELDS},
                 "render_status":{"partial":20},"reference_verified":20,"native_verified":20,
                 "reference_react_witnesses":20,"reference_blocked_pages":20,"reference_error_pages":0}
        with TemporaryDirectory() as tmp:
            d=Path(tmp)
            def write():
                (d/"rows.json").write_text(json.dumps(rows),encoding="utf-8")
                (d/"summary.json").write_text(json.dumps(summary),encoding="utf-8")
            write()
            s,r=lab.summarize_batch(d,expected,0,"sample","asset")
            self.assertEqual(s["sample"],20);self.assertEqual(len(r["rows_sha256"]),64)
            rows[0]["native_address_verified"]=False;write()
            with self.assertRaisesRegex(ValueError,"without verified"):lab.summarize_batch(d,expected,0,"sample","asset")
            rows[0]["native_address_verified"]=True
            rows[0]["field_states"]["titles"]="different";write()
            with self.assertRaisesRegex(ValueError,"aggregate mismatch"):lab.summarize_batch(d,expected,0,"sample","asset")
            rows[0]["field_states"]["titles"]="match"
            rows[0]["url"]=rows[1]["url"];write()
            with self.assertRaisesRegex(ValueError,"identity or coverage"):lab.summarize_batch(d,expected,0,"sample","asset")

if __name__=="__main__":unittest.main()
