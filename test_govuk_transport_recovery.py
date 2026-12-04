"""Offline contracts for explicit source-bound transport continuation."""
from contextlib import closing, redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tempfile
import time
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
    from experiments.govuk_completed_prefix import file_hash
    import test_govuk_p2_batch as fixture


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class TransportRecoveryTests(unittest.TestCase):
    def prepare(self,tmp):
        helper=fixture.GovUKBatchTests()
        manifest,h,rows=helper.manifest(tmp)
        root=Path(tmp)/"source"
        body=b"<title>Page</title>"
        headers=json.dumps({"content-type":["text/html; charset=utf-8"]})
        robots=b"User-agent: *\nDisallow:\n"
        rh=sha256(robots).hexdigest()
        with closing(batch.connect(root,h,True)) as db,db:
            db.execute("INSERT INTO batches VALUES(1,'done',?,?,?,NULL,2)",
                       (robots,rh,json.dumps({"content-type":["text/plain"]})))
            db.execute("INSERT INTO batches VALUES(2,'halt',?,?,?,'ReadError: [WinError 10054] reset',3)",
                       (robots,rh,json.dumps({"content-type":["text/plain"]})))
            for i,r in enumerate(rows[:2],1):
                db.execute("INSERT INTO captures VALUES(?,?,?,'observed',200,?,?,?,NULL)",
                           (r["url"],r["group"],i,headers,body,sha256(body).hexdigest()))
            r=rows[2]
            db.execute("INSERT INTO captures(url,grp,batch_id,state) VALUES(?,?,2,'attempting')",
                       (r["url"],r["group"]))
        p=root/"capture.sqlite"
        old=time.time()-recovery.COOLDOWN-60
        os.utime(p,(old,old))
        return helper,root,manifest,h,rows,file_hash(p)

    def test_only_unattempted_addresses_and_immutable_original(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            helper,root,m,h,rows,source=self.prepare(tmp)
            r,remaining=recovery.review(root,m,h,source)
            self.assertEqual(remaining,rows[3:])
            self.assertEqual(r["uncertain_not_retried"],1)
            self.assertEqual(r["remaining_unattempted"],997)
            self.assertNotEqual(r["continuation_scope_sha256"],h)
            with self.assertRaisesRegex(ValueError,"pilot only"):
                recovery.recover(root,m,h,source,13,live=True)
            seen=[]
            with patch.object(httpx,"Client",side_effect=helper.fake_client(seen)),patch.object(batch.time,"sleep",return_value=None):
                a=recovery.recover(root,m,h,source,12,live=True)
                b=recovery.recover(root,m,h,source,2,live=True)
            self.assertEqual((a["new"],b["total"]),(12,14))
            self.assertEqual(seen,[batch.ROBOTS,*[x["url"] for x in rows[3:15]],batch.ROBOTS,*[x["url"] for x in rows[15:17]]])
            self.assertEqual(file_hash(root/"capture.sqlite"),source)
            with closing(batch.connect(root,h)) as db:
                self.assertEqual(db.execute("SELECT state FROM batches WHERE id=2").fetchone()[0],"halt")
            out=root/("reviewed-recovery-"+source[:16])
            with self.assertRaisesRegex(ValueError,"capture identity"):
                with closing(batch.connect(out,h)):
                    pass

    def test_rejects_short_cooldown_source_change_and_rate_halt(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,root,m,h,_,source=self.prepare(tmp)
            with self.assertRaisesRegex(ValueError,"cooldown"):
                recovery.review(root,m,h,source,now=(root/"capture.sqlite").stat().st_mtime+20)
            with self.assertRaisesRegex(ValueError,"source receipt"):
                recovery.review(root,m,h,"0"*64)
            with closing(batch.connect(root,h)) as db,db:
                db.execute("UPDATE batches SET halt='ValueError: unexpected access/rate/outage response 429' WHERE id=2")
            p=root/"capture.sqlite"
            old=time.time()-recovery.COOLDOWN-60
            os.utime(p,(old,old))
            with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
                with self.assertRaisesRegex(ValueError,"not an eligible"):
                    recovery.recover(root,m,h,file_hash(p),12,live=True)

    def test_recovery_halts_without_retry_on_rate_response(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            helper,root,m,h,rows,source=self.prepare(tmp)
            seen=[]
            with patch.object(httpx,"Client",side_effect=helper.fake_client(seen,rate=rows[4]["url"])),patch.object(batch.time,"sleep",return_value=None):
                with self.assertRaises(SystemExit):
                    recovery.recover(root,m,h,source,12,live=True)
                with self.assertRaisesRegex(ValueError,"requires review"):
                    recovery.recover(root,m,h,source,12,live=True)
            self.assertEqual(seen,[batch.ROBOTS,rows[3]["url"],rows[4]["url"]])
            self.assertEqual(file_hash(root/"capture.sqlite"),source)


if __name__=="__main__":
    unittest.main()
