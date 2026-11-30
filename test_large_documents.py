"""Large static document limits; no external network."""
import gzip,json,sqlite3,tempfile,time,unittest
from contextlib import contextmanager,closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import httpx
from crawler import Claim,Crawl,Profile,Response,MAX_DOCUMENT_BYTES,DOCUMENT_LIMITS,inspect_response
from crawl_runner import run_crawl
from compare import _profile_comparison
from audit import audit_report
from findings import collect,compare_findings,UNKNOWN
from http_transport import HttpTransport
from workspace_app.catalog import Workspace,sha256
from workspace_app.config import make_config,profile_for
from workspace_app.worker import process_one,default_fetch
from workspace_app.findings_store import recheck,results
from test_http_transport import Resolver,streamed,BodyStream
from test_workspace import SEED,OPTIONS,HTML,factory

MIB=1024*1024
LARGE=8*MIB
BODY=b'<!doctype html><html><head><title>Large page</title></head><body><main><h1>Large page</h1><!--'+b'x'*(3*MIB)+b'--><a href="/missing">Missing</a></main></body></html>'

class LargeDocumentTests(unittest.TestCase):
    def test_configuration_and_frozen_profile(self):
        self.assertEqual(make_config(SEED)["max_document_bytes"],2*MIB)
        for size in DOCUMENT_LIMITS:
            self.assertEqual(profile_for(SEED,make_config(SEED,{"max_document_bytes":size})).max_document_bytes,size)
        for size in (True,2.0*MIB,3*MIB,0,9*MIB):
            with self.assertRaises(ValueError):make_config(SEED,{"max_document_bytes":size})
            with self.assertRaises(ValueError):Crawl(Path(":memory:"),Profile(SEED,max_document_bytes=size))
        for extra in ({"rendering":"javascript","lease_seconds":120},{"concurrency":3}):
            with self.assertRaisesRegex(ValueError,"large documents"):
                Crawl(Path(":memory:"),Profile(SEED,max_document_bytes=LARGE,**extra))
        for extra in ({"rendering":"javascript"},{"concurrency":3}):
            with self.assertRaisesRegex(ValueError,"large documents"):
                make_config(SEED,{"max_document_bytes":LARGE,**extra})
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"crawl.sqlite"
            p=Profile(SEED,request_interval=0)
            with Crawl(path,p):pass
            # Old profile has no field: only the legacy default is compatible.
            with closing(sqlite3.connect(path)) as db:
                value=json.loads(db.execute("SELECT profile FROM run").fetchone()[0])
                value.pop("max_document_bytes")
                db.execute("UPDATE run SET profile=?",(json.dumps(value),));db.commit()
            with Crawl(path,p) as c:self.assertEqual(c.report()["profile"]["max_document_bytes"],2*MIB)
            with self.assertRaisesRegex(ValueError,"different profile"):
                Crawl(path,replace(p,max_document_bytes=LARGE),allow_operational_changes=True)

    def test_parser_does_not_claim_truncated_html(self):
        claim=Claim(1,"page",SEED,1,"fixture")
        response=Response(200,BODY,HTML)
        small=inspect_response(claim,response)
        self.assertEqual((small.state,small.reason),("failed","document_size_limit"))
        self.assertEqual(small.references,())
        big=inspect_response(claim,response,max_document_bytes=4*MIB)
        self.assertEqual((big.state,big.reason,big.data["title"]),("done","html","Large page"))
        self.assertEqual(big.data["content"]["text"]["word_count"],3)
        self.assertEqual([r.target for r in big.references if r.relation=="link"],[SEED+"missing"])
        robots=inspect_response(Claim(1,"robots",SEED+"robots.txt",1,"fixture"),
                                Response(200,b"x"*(3*MIB),{"content-type":"text/plain"}),max_document_bytes=LARGE)
        self.assertEqual(robots.reason,"document_size_limit")

    def test_transport_roles_and_compression_limits(self):
        for compressed in (False,True):
            data=gzip.compress(BODY) if compressed else BODY
            headers={"content-type":"text/html","content-length":str(len(data))}
            if compressed:headers["content-encoding"]="gzip"
            with self.subTest(compressed=compressed):
                with HttpTransport(SEED,resolver=Resolver(),transport=httpx.MockTransport(lambda _:streamed(data,headers)),
                     max_response_bytes=2*MIB,max_page_bytes=4*MIB,max_asset_bytes=2*MIB) as f:
                    self.assertEqual(f(Claim(1,"page",SEED,1,"fixture")).body,BODY)
                    for kind in ("robots","asset","render_asset","render_data"):
                        r=f(Claim(1,kind,SEED,1,"fixture"))
                        self.assertEqual((r.status,r.error),(200,"response_too_large"))
                        self.assertEqual(r.body,b"")
                with HttpTransport(SEED,resolver=Resolver(),transport=httpx.MockTransport(lambda _:streamed(data,headers))) as f:
                    self.assertEqual(f(Claim(1,"page",SEED,1,"fixture")).error,"response_too_large")
        too_big=b"x"*(LARGE+1)
        data=gzip.compress(too_big)
        with HttpTransport(SEED,resolver=Resolver(),transport=httpx.MockTransport(lambda _:streamed(data,{"content-encoding":"gzip"})),
                           max_page_bytes=LARGE) as f:
            r=f(Claim(1,"page",SEED,1,"fixture"))
            self.assertEqual((r.status,r.error,r.body),(200,"response_too_large",b""))

    def test_cached_asset_cannot_bypass_page_limit(self):
        calls=[]
        body=b"x"*4096 # small enough for the existing per-entry cache cap
        def handler(r):
            calls.append(r.url);return streamed(body,{"content-type":"text/html","cache-control":"public, max-age=30"})
        with HttpTransport(SEED,resolver=Resolver(),transport=httpx.MockTransport(handler),
             max_asset_bytes=8192,max_page_bytes=2048,reuse_responses=True) as f:
            asset=f(Claim(1,"asset",SEED,1,"fixture"))
            self.assertEqual(asset.body,body)
            self.assertEqual(len(f._cache),1)
            page=f(Claim(2,"page",SEED,1,"fixture"))
            self.assertEqual(page.error,"response_too_large")
            self.assertEqual(len(calls),2)

    def test_two_lane_static_observations(self):
        from concurrent_runner import run_concurrent
        import threading
        # Exercise two actual concurrent fetch lanes and shared writer with
        # extended-page observations. No live network or disk stress claim.
        barrier=threading.Barrier(2,timeout=10)
        lock=threading.Lock();active=0;peak=0
        @contextmanager
        def factory():
            def fetch(claim,**kwargs):
                nonlocal active,peak
                if claim.kind=="robots":return Response(404)
                with lock:active+=1;peak=max(peak,active)
                try:
                    barrier.wait()
                    return Response(200,BODY,HTML)
                finally:
                    with lock:active-=1
            yield fetch
        prof=Profile(SEED,mode="list",entry_urls=("/", "/other"),request_interval=0,
                     concurrency=2,max_document_bytes=LARGE,lease_seconds=90)
        with tempfile.TemporaryDirectory() as d:
            with Crawl(Path(d)/"crawl.sqlite",prof) as c:
                result=run_concurrent(c,factory,max_requests=20,deadline=time.monotonic()+30)
                report=c.report()
                self.assertEqual(c.db.execute("PRAGMA quick_check").fetchone()[0],"ok")
        self.assertEqual(peak,2)
        self.assertIsNone(result.stop_reason)
        self.assertEqual(result.network_attempts,3)
        self.assertTrue(report["complete"])
        self.assertEqual(report["html_pages"],2)

    def test_worker_and_recheck_preserve_limit(self):
        with tempfile.TemporaryDirectory() as d:
            ws=Workspace(Path(d)/"data")
            proj=ws.create_project("Large static fixture");site=ws.create_site(proj["id"],"Fixture",SEED,OPTIONS)
            calls=[]
            @contextmanager
            def fetch(run,site):
                # Use the production default_fetch's configured role limits,
                # with an injected public-DNS mock backend instead of HTTP.
                def handler(r):
                    path=r.url.path;calls.append(path)
                    if path=="/robots.txt":return httpx.Response(404,stream=BodyStream(b""))
                    if path=="/":return streamed(BODY,HTML)
                    return httpx.Response(404,stream=BodyStream(b""))
                with patch("workspace_app.worker.HttpTransport",side_effect=lambda *a,**kw:HttpTransport(*a,**kw,resolver=Resolver(),transport=httpx.MockTransport(handler))):
                    with default_fetch(run,site) as f:yield f
            def drain():
                for _ in range(20):
                    if not process_one(ws,fetch_factory=fetch):return
                self.fail("queue did not drain")
            small=ws.create_run(site["id"]);drain();small=ws.run_detail(small["id"])
            self.assertEqual(small["state"],"partial",small.get("error"))
            a=small["analyses"][0]
            self.assertEqual(a["state"],"ready")
            # A known 200 with unavailable body must not imply a missing title.
            row=next(x for x in results(ws,a["id"],rule_id="meta.title.missing",status="UNKNOWN")["items"] if x["url"]==SEED)
            self.assertEqual(row["status"],UNKNOWN)
            before=sha256(ws.snapshot(small))
            big=ws.create_run(site["id"],{**site["defaults"],"max_document_bytes":LARGE});drain();big=ws.run_detail(big["id"])
            self.assertEqual(big["state"],"finished",big.get("error"))
            snapshot=json.loads(ws.snapshot(big).read_text(encoding="utf-8"))
            self.assertEqual(snapshot["profile"]["max_document_bytes"],LARGE)
            self.assertEqual(snapshot["workspace_config"]["max_document_bytes"],LARGE)
            self.assertEqual(snapshot["html_pages"],1)
            a=big["analyses"][0];self.assertEqual(a["state"],"ready")
            broken=next(x for x in results(ws,a["id"],rule_id="link.target")["items"] if x["target"]==SEED+"missing")
            check=recheck(ws,a["id"],[broken["id"]],[],uuid4().hex)
            self.assertEqual(check["config"]["max_document_bytes"],LARGE)
            self.assertEqual(sha256(ws.snapshot(small)),before)

    def test_profile_comparison_and_resolution_guard(self):
        from test_findings import fixture
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=root/"a";b=root/"b";a.mkdir();b.mkdir()
            before=fixture(a,"bad");after=fixture(b,"good")
            old=collect(before,audit_report(before));new=collect(after,audit_report(after))
            after["profile"]["max_document_bytes"]=LARGE
            self.assertIn("max_document_bytes",_profile_comparison(before,after)["differing_keys"])
            outcome=compare_findings(before,after,old,new)
            self.assertFalse(any(x["status"]=="resolved" for x in outcome["items"]))
            legacy={**before,"profile":{k:v for k,v in before["profile"].items() if k!="max_document_bytes"}}
            self.assertNotIn("max_document_bytes",_profile_comparison(legacy,before)["differing_keys"])
