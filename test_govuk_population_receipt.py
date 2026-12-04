"""Offline tests for the independent fixed-population receipt."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from experiments import govuk_population_receipt as receipt


class PopulationReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.quotas={"/guidance":2,"/service-manual":1}
        self.a="https://www.gov.uk/guidance/a"
        self.b="https://www.gov.uk/guidance/b"
        self.c="https://www.gov.uk/service-manual/c"
        self.manifest=self.root/"manifest.json"
        raw=json.dumps([{"url":u,"group":g} for u,g in
                        ((self.a,"/guidance"),(self.b,"/guidance"),(self.c,"/service-manual"))]).encode()
        self.manifest.write_bytes(raw)
        self.checksum=sha256(raw).hexdigest()
        self.ledger=self.root/"capture.sqlite"
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.executescript("""
                CREATE TABLE meta(k TEXT PRIMARY KEY,v TEXT);
                CREATE TABLE batches(id INTEGER PRIMARY KEY,state TEXT,robots_body BLOB,
                    robots_hash TEXT,robots_headers TEXT,halt TEXT,requests INTEGER);
                CREATE TABLE captures(url TEXT PRIMARY KEY,grp TEXT,batch_id INTEGER REFERENCES batches(id),
                    state TEXT,status INTEGER,headers TEXT,body BLOB,hash TEXT,reason TEXT);
            """)
            db.execute("INSERT INTO meta VALUES('candidates_sha256',?)",(self.checksum,))
            robots=b"User-agent: *\nDisallow:\n"
            db.executemany("INSERT INTO batches VALUES(?,'done',?,?,?,NULL,?)",
                           [(1,robots,sha256(robots).hexdigest(),"{}",3),
                            (2,robots,sha256(robots).hexdigest(),"{}",1)])
            body=b"<title>Document</title>"
            headers=json.dumps({"content-type":["text/html; charset=utf-8"]})
            for u,g,status in ((self.a,"/guidance",200),(self.c,"/service-manual",404)):
                db.execute("INSERT INTO captures VALUES(?,?,1,'observed',?,?,?,?,NULL)",
                           (u,g,status,headers,body,sha256(body).hexdigest()))
            db.execute("INSERT INTO captures VALUES(?,?,2,'blocked',NULL,NULL,NULL,NULL,'robots')",
                       (self.b,"/guidance"))
        patcher=patch.multiple(receipt,QUOTAS=self.quotas,TOTAL=3)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_receipt(self,n=2,complete=False):
        return receipt.reconcile(self.root,self.manifest,self.checksum,n,require_complete=complete)

    def test_complete_manifest_and_prefix(self):
        before=self.ledger.read_bytes()
        r=self.run_receipt(complete=True)
        self.assertEqual((r["selected"],r["html"],r["requests"]),(3,1,4))
        self.assertEqual(r["statuses"],{"200":1,"404":1})
        self.assertEqual(r["states"],{"observed":2,"blocked":1})
        self.assertTrue(r["all_quotas_complete"])
        self.assertEqual(self.run_receipt(1)["remaining"],1)
        self.assertEqual(before,self.ledger.read_bytes())
        with self.assertRaisesRegex(ValueError,"additional batch"):
            self.run_receipt(1,True)

    def test_rejects_mismatched_body(self):
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("UPDATE captures SET body=? WHERE url=?",(b"changed",self.a))
        with self.assertRaisesRegex(ValueError,"response checksum"):
            self.run_receipt()

    def test_rejects_wrong_order(self):
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("UPDATE captures SET batch_id=2 WHERE url=?",(self.c,))
            db.execute("UPDATE captures SET batch_id=1 WHERE url=?",(self.b,))
            db.execute("UPDATE batches SET requests=2")
        with self.assertRaisesRegex(ValueError,"prefix"):
            self.run_receipt()

    def test_rejects_wrong_request_count_and_incomplete_batch(self):
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("UPDATE batches SET requests=99 WHERE id=1")
        with self.assertRaisesRegex(ValueError,"request accounting"):
            self.run_receipt()
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("UPDATE batches SET requests=3,state='running' WHERE id=1")
        with self.assertRaisesRegex(ValueError,"incomplete batch"):
            self.run_receipt()


if __name__=="__main__":
    unittest.main()
