"""Regression checks for endpoint timeouts, queue fairness and recovery."""
from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import httpcore
import httpx

from crawler import Claim, Crawl, Profile, Response
from crawl_status import read_progress
from http_transport import HttpTransport
from test_http_transport import Resolver

SITE="https://fixture.test"
XML={"content-type":"application/xml"}
HTML={"content-type":"text/html"}

class TimeoutIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"crawl.sqlite"

    def test_slow_sitemaps_do_not_block_pages_or_open_circuit(self):
        maps=tuple(f"/map{i}.xml" for i in range(5))
        profile=Profile(SITE+"/",sitemap_urls=maps,request_interval=0,max_attempts=2)
        requests=[]
        now=0
        with Crawl(self.path,profile) as crawl:
            for _ in range(100):
                claim,due=crawl.claim(now)
                if claim is None:
                    if due is None:break
                    now=due;continue
                requests.append(claim)
                if claim.kind=="robots":
                    response=Response(404)
                elif claim.kind=="sitemap":
                    response=Response(None,error="request_timeout",failure_stage="response_wait")
                elif claim.url==SITE+"/":
                    response=Response(200,b'<title>OK</title><a href="/next">Next</a>',HTML)
                else:
                    response=Response(200,b"<title>Next</title>",HTML)
                crawl.finish(claim,response,now)
                self.assertEqual(crawl.report()["recovery"]["state"],"normal")
            else:self.fail("unbounded retry")
            report=crawl.report()
        kinds=[x.kind for x in requests]
        self.assertEqual(kinds[:4],["robots","sitemap","sitemap","page"])
        self.assertEqual(report["html_pages"],2)
        self.assertEqual(report["counts"]["failed"],5)
        self.assertFalse(report["complete"])
        self.assertEqual(len([r for r in requests if r.kind=="sitemap"]),10)
        failures=[r for r in report["attempts"] if r["kind"]=="sitemap"]
        self.assertTrue(all(r["failure_stage"]=="response_wait" for r in failures))
        progress=read_progress(self.path)
        self.assertEqual(progress["last_transport_error"]["failure_stage"],"response_wait")

    def test_legacy_false_outage_clears_on_endpoint_timeout_after_resume(self):
        profile=Profile(SITE+"/",sitemap_urls=("/a.xml","/b.xml","/c.xml"),request_interval=0)
        with Crawl(self.path,profile) as crawl:
            claim,_=crawl.claim(0);crawl.finish(claim,Response(404),0)
            for _ in range(3):
                claim,_=crawl.claim(0)
                crawl.finish(claim,Response(None,error="request_timeout"),0)
            report=crawl.report()
            self.assertEqual(report["recovery"]["state"],"paused")
            before=len(report["attempts"])
        with Crawl(self.path,profile) as crawl:
            self.assertEqual(crawl.claim(1),(None,30.0))
            claim,_=crawl.claim(30)
            crawl.finish(claim,Response(None,error="request_timeout",failure_stage="response_wait"),30)
            self.assertEqual(crawl.report()["recovery"]["state"],"normal")
            self.assertEqual(len(crawl.report()["attempts"]),before+1)

    def test_connect_failure_still_triggers_recovery_and_robots_fail_closed(self):
        for kind in ("connect","response_wait"):
            path=self.path.with_name(kind+".sqlite")
            with Crawl(path,Profile(SITE+"/",request_interval=0)) as crawl:
                for now in (0,1,3):
                    claim,_=crawl.claim(now)
                    self.assertEqual(claim.kind,"robots")
                    crawl.finish(claim,Response(None,error="request_timeout",failure_stage=kind),now)
                self.assertEqual(crawl.report()["recovery"]["state"],"paused")
                self.assertEqual(crawl.claim(4),(None,33.0))

    def test_configured_read_wait_is_separate_from_connect_timeout(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                try:
                    time.sleep(.12 if self.path=="/ok" else .5)
                    self.send_response(200);self.send_header("Content-Length","2");self.end_headers();self.wfile.write(b"ok")
                except OSError:pass
            def log_message(self,*args):pass
        original=httpcore.SyncBackend.connect_tcp
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def local(backend,host,port,**kwargs):
                return original(backend,"127.0.0.1",server.server_port,**kwargs)
            seed=f"http://public.example:{server.server_port}/"
            try:
                with patch.object(httpcore.SyncBackend,"connect_tcp",local):
                    with HttpTransport(seed,resolver=Resolver(),timeout_seconds=.32,
                                       connect_timeout_seconds=.04,total_deadline_seconds=.36) as fetch:
                        ok=fetch(Claim(1,"page",seed+"ok",1,"fixture"))
                        slow=fetch(Claim(2,"page",seed+"slow",1,"fixture"))
                    self.assertEqual(ok.status,200)
                    self.assertIsNone(slow.status)
                    self.assertIn(slow.error,("request_timeout","deadline_exceeded"))
                    self.assertEqual(slow.failure_stage,"response_wait")
            finally:server.shutdown();thread.join(5)

    def test_connection_and_read_timeout_classes_are_distinct(self):
        for cls,stage in [(httpx.ConnectTimeout,"connect"),(httpx.ReadTimeout,"response_wait"),
                          (httpx.PoolTimeout,"local_pool")]:
            def handler(request):raise cls("fixture")
            fetch=HttpTransport(SITE,resolver=Resolver(),transport=httpx.MockTransport(handler))
            res=fetch(Claim(1,"page",SITE+"/",1,"fixture"))
            self.assertEqual(res.failure_stage,stage)
            self.assertIsNone(res.status)
            self.assertTrue(res.retryable)

if __name__=="__main__":unittest.main()
