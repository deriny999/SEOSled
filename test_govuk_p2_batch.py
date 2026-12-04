"""Offline contracts for the resumable GOV.UK P2 ledger."""
from collections import Counter
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    import httpx
    import scrapy
    import protego
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

if AVAILABLE:
    from experiments import govuk_p2_batch as batch


@unittest.skipUnless(AVAILABLE,"optional independent research dependencies")
class GovUKBatchTests(unittest.TestCase):
    def manifest(self,tmp):
        p=Path(tmp)/"candidates.json"
        raw=json.dumps([{"url":batch.SEED.rstrip("/")+g+"/sample-"+str(i),"group":g}
                        for g,n in batch.QUOTAS.items() for i in range(n)]).encode()
        p.write_bytes(raw)
        digest=sha256(raw).hexdigest()
        return p,digest,batch.candidates(p,digest)

    def fake_client(self,seen,*,blocked=None,rate=None,redirect=None,missing=None):
        actual=httpx.Client
        def handler(req):
            u=str(req.url)
            seen.append(u)
            self.assertEqual(req.method,"GET")
            self.assertEqual(req.headers["User-Agent"],batch.AGENT)
            if u==batch.ROBOTS:
                policy="User-agent: *\nDisallow: "+(blocked or "")+"\n"
                return httpx.Response(200,text=policy,headers={"content-type":"text/plain; charset=utf-8"})
            if u==rate:
                return httpx.Response(429,text="limited",headers={"retry-after":"3600"})
            if u==redirect:
                return httpx.Response(301,headers={"location":"/not-captured"})
            if u==missing:
                return httpx.Response(404,text="Not found",headers={"content-type":"text/html; charset=utf-8"})
            return httpx.Response(200,headers={"content-type":"text/html; charset=utf-8"},
                text='<html><head><title>Test</title><link rel="canonical" href="'+u+'"></head>'
                '<body><h1>Test</h1><a href="/browse">Link</a><a href="/browse">Link</a></body></html>')
        def factory(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            return actual(transport=httpx.MockTransport(handler),**kwargs)
        return factory

    def test_manifest_validation_and_balanced_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,h,rows=self.manifest(tmp)
            self.assertEqual(len(rows),1000)
            self.assertEqual(len({r["group"] for r in rows[:12]}),12)
            self.assertEqual(Counter(r["group"] for r in rows),batch.QUOTAS)
            p.write_bytes(p.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError,"checksum"):
                batch.candidates(p,h)

    def test_resume_and_offline_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"capture"
            seen=[]
            with patch.object(httpx,"Client",side_effect=self.fake_client(seen)),patch.object(batch,"INTERVAL",0):
                a=batch.collect(root,rows,h,12)
                b=batch.collect(root,rows,h,12)
            self.assertEqual((a["total"],b["total"]),(12,24))
            self.assertEqual(Counter(seen),Counter([batch.ROBOTS,batch.ROBOTS,*[r["url"] for r in rows[:24]]]))
            with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")),contextlib.redirect_stdout(io.StringIO()):
                s=batch.replay(root,Path(tmp)/"replay",rows,h)
            self.assertEqual(s["totals"]["saved"],24)
            self.assertEqual(s["totals"]["link_match_pages"],24)
            self.assertEqual(s["totals"]["native_links"],48)
            self.assertEqual(s["totals"]["fixture_attempts"],26)
            self.assertEqual(s["differences"],0)
            self.assertEqual(s["remaining"],976)

    def test_consecutive_batch_honors_previous_robots_delay(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"capture"
            ticks=[1000.]
            requests=[]
            robots_reads=[0]
            actual=httpx.Client
            def clock():
                return ticks[0]
            def wait(seconds):
                self.assertGreaterEqual(seconds,0)
                ticks[0]+=seconds
            def handler(req):
                u=str(req.url)
                requests.append((u,clock()))
                if u==batch.ROBOTS:
                    robots_reads[0]+=1
                    text="User-agent: *\nDisallow:\nCrawl-delay: 5\n" if robots_reads[0]==1 else "User-agent: *\nDisallow:\n"
                    return httpx.Response(200,text=text,headers={"content-type":"text/plain; charset=utf-8"})
                return httpx.Response(200,text="<html><title>Test</title></html>",headers={"content-type":"text/html; charset=utf-8"})
            def factory(**kwargs):
                return actual(transport=httpx.MockTransport(handler),**kwargs)
            with patch.object(httpx,"Client",side_effect=factory),patch.object(batch,"INTERVAL",2.5),patch.object(batch.time,"monotonic",side_effect=clock),patch.object(batch.time,"sleep",side_effect=wait):
                batch.collect(root,rows,h,1)
                batch.collect(root,rows,h,1)
            self.assertEqual([u for u,_ in requests],[batch.ROBOTS,rows[0]["url"],batch.ROBOTS,rows[1]["url"]])
            self.assertEqual([t for _,t in requests],[1000,1005,1010,1012.5])

    def test_robots_and_halt_no_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"capture"
            seen=[]
            blocked=rows[0]["url"].split("www.gov.uk",1)[1]
            with patch.object(httpx,"Client",side_effect=self.fake_client(seen,blocked=blocked,rate=rows[2]["url"])),patch.object(batch,"INTERVAL",0):
                with self.assertRaises(SystemExit):
                    batch.collect(root,rows,h,12)
                self.assertEqual(seen,[batch.ROBOTS,rows[1]["url"],rows[2]["url"]])
                with self.assertRaisesRegex(ValueError,"requires review"):
                    batch.collect(root,rows,h,12)
            self.assertEqual(len(seen),3)

    def test_tampered_body_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"capture"
            with patch.object(httpx,"Client",side_effect=self.fake_client([])),patch.object(batch,"INTERVAL",0):
                batch.collect(root,rows,h,1)
            with contextlib.closing(batch.connect(root,h)) as db,db:
                db.execute("UPDATE captures SET body=?",(b"tampered",))
            with self.assertRaisesRegex(ValueError,"checksum"):
                batch.replay(root,Path(tmp)/"replay",rows,h)

    def test_non_html_scope_and_robots_accounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"capture"
            seen=[]
            blocked=rows[0]["url"].split("www.gov.uk",1)[1]
            fake=self.fake_client(seen,blocked=blocked,redirect=rows[1]["url"],missing=rows[2]["url"])
            with patch.object(httpx,"Client",side_effect=fake),patch.object(batch,"INTERVAL",0):
                batch.collect(root,rows,h,12)
            self.assertEqual(len(seen),12)
            self.assertNotIn(batch.SEED+"not-captured",seen)
            with contextlib.redirect_stdout(io.StringIO()):
                result=batch.replay(root,Path(tmp)/"replay",rows,h)
            self.assertEqual(result["statuses"],{"200":9,"301":1,"404":1})
            self.assertEqual(result["first_fields"]["redirect_target:match"],1)
            self.assertEqual(result["totals"]["blocked"],1)
            self.assertEqual(result["totals"]["saved"],9)
            self.assertEqual(result["totals"]["fixture_attempts"],10)
            self.assertEqual(result["differences"],0)

    def test_interrupted_attempt_refuses_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"capture"
            with contextlib.closing(batch.connect(root,h,True)) as db,db:
                i=db.execute("INSERT INTO batches(state) VALUES('running')").lastrowid
                db.execute("INSERT INTO captures(url,grp,batch_id,state) VALUES(?,?,?,'attempting')",
                           (rows[0]["url"],rows[0]["group"],i))
            with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
                with self.assertRaisesRegex(ValueError,"requires review"):
                    batch.collect(root,rows,h,12)

    def test_derived_offline_ledger_refuses_live_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"derived"
            root.mkdir()
            (root/"OFFLINE_ONLY").write_text("derived",encoding="utf-8")
            with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
                with self.assertRaisesRegex(ValueError,"derived offline ledger"):
                    batch.collect(root,rows,h,12)
            self.assertFalse((root/"collector.lock").exists())
            self.assertFalse((root/"capture.sqlite").exists())

    def test_persistent_offline_identity_refuses_collection_without_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"derived"
            with contextlib.closing(batch.connect(root,h,True)) as db,db:
                db.execute("INSERT INTO meta VALUES('offline_only','1')")
            with contextlib.closing(batch.connect(root,h)) as db:
                self.assertEqual(db.execute("SELECT v FROM meta WHERE k='offline_only'").fetchone()[0],"1")
            with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
                with self.assertRaisesRegex(ValueError,"derived offline ledger"):
                    batch.collect(root,rows,h,12)
            self.assertFalse((root/"collector.lock").exists())

    def test_existing_lock_refuses_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,h,rows=self.manifest(tmp)
            root=Path(tmp)/"capture"
            with batch.collector_lock(root):
                with self.assertRaises(FileExistsError):
                    batch.collect(root,rows,h,1)


if __name__=="__main__":
    unittest.main()
