"""Verify a halted acquisition remains intact; derived replay is separate."""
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
from experiments.govuk_completed_prefix import derive


class CompletedPrefixTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"capture"
        self.root.mkdir()
        self.out=Path(self.tmp.name)/"derived"
        self.manifest=Path(self.tmp.name)/"manifest.json"
        g="/guidance"
        h="/service-manual"
        urls=["https://www.gov.uk/guidance/"+x for x in "abc"]
        urls.append("https://www.gov.uk/service-manual/d")
        raw=json.dumps([{"url":u,"group":g if i<3 else h} for i,u in enumerate(urls)]).encode()
        self.manifest.write_bytes(raw)
        self.checksum=sha256(raw).hexdigest()
        self.dbpath=self.root/"capture.sqlite"
        with closing(sqlite3.connect(self.dbpath)) as db,db:
            db.executescript("""
                CREATE TABLE meta(k TEXT PRIMARY KEY,v TEXT);
                CREATE TABLE batches(id INTEGER PRIMARY KEY,state TEXT,robots_body BLOB,
                    robots_hash TEXT,robots_headers TEXT,halt TEXT,requests INTEGER);
                CREATE TABLE captures(url TEXT PRIMARY KEY,grp TEXT,batch_id INTEGER REFERENCES batches(id),
                    state TEXT,status INTEGER,headers TEXT,body BLOB,hash TEXT,reason TEXT);
            """)
            db.execute("INSERT INTO meta VALUES('candidates_sha256',?)",(self.checksum,))
            robots=b"User-agent: *\nDisallow:\n"
            rh=sha256(robots).hexdigest()
            db.execute("INSERT INTO batches VALUES(1,'done',?,?,'{}',NULL,3)",(robots,rh))
            db.execute("INSERT INTO batches VALUES(2,'halt',?,?,'{}','ReadError: reset',3)",(robots,rh))
            body=b"<title>Page</title>"
            headers=json.dumps({"content-type":["text/html"]})
            for u,group,batch in ((urls[0],g,1),(urls[3],h,1),(urls[1],g,2)):
                db.execute("INSERT INTO captures VALUES(?,?,?,'observed',200,?,?,?,NULL)",
                           (u,group,batch,headers,body,sha256(body).hexdigest()))
            db.execute("INSERT INTO captures VALUES(?,?,2,'attempting',NULL,NULL,NULL,NULL,NULL)",
                       (urls[2],g))
        p=patch.multiple(receipt,QUOTAS={g:3,h:1},TOTAL=4)
        p.start()
        self.addCleanup(p.stop)

    def test_preserves_halt_and_excludes_uncertain_attempt(self):
        before=self.dbpath.read_bytes()
        r=derive(self.root,self.manifest,self.checksum,self.out)
        self.assertEqual(r["completed_population"],2)
        self.assertEqual(r["excluded_states"],{"observed":1,"attempting":1})
        self.assertFalse(r["live_resume_authorized"])
        self.assertTrue((self.out/"OFFLINE_ONLY").is_file())
        self.assertEqual(before,self.dbpath.read_bytes())
        with closing(sqlite3.connect(self.out/"capture.sqlite")) as db:
            self.assertEqual(db.execute("SELECT id,state FROM batches").fetchall(),[(1,"done")])
            self.assertEqual(db.execute("SELECT count(*) FROM captures").fetchone()[0],2)
        with self.assertRaisesRegex(ValueError,"fresh derived output"):
            derive(self.root,self.manifest,self.checksum,self.out)

    def test_rejects_corrupted_halted_response(self):
        with closing(sqlite3.connect(self.dbpath)) as db,db:
            db.execute("UPDATE captures SET body=? WHERE batch_id=2 AND state='observed'",(b"changed",))
        with self.assertRaisesRegex(ValueError,"halted body checksum"):
            derive(self.root,self.manifest,self.checksum,self.out)
        self.assertFalse(self.out.exists())

    def test_rejects_active_collector(self):
        (self.root/"collector.lock").write_text("test",encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"collector active"):
            derive(self.root,self.manifest,self.checksum,self.out)
        self.assertFalse(self.out.exists())


if __name__=="__main__":
    unittest.main()
