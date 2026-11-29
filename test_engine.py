"""Package 2 engine regressions. No live external crawl."""
import gzip
import hashlib
import io
import json
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import httpx

from audit import audit_report
from crawler import Claim, Crawl, Profile, Response
from crawler_cli import load_entries
from crawl_runner import run_crawl
from crawl_status import read_progress, read_tasks
from demo import run as demo
from http_transport import HttpTransport
from report_bundle import build_bundle
from report_export import write_table
from test_http_transport import Resolver

SITE = "https://fixture.test"
HTML = {"content-type": "text/html"}


def drain(crawl, fetch, now=0.0):
    requests = []
    while True:
        claim, due = crawl.claim(now)
        if claim is None:
            if due is None:
                return requests
            now = due
            continue
        requests.append((claim.kind, claim.url))
        crawl.finish(claim, fetch(claim), now)


def claim(path="/shared", kind="page", host=SITE):
    return Claim(1, kind, host + path, 1, "fixture")


class QueueAndRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"run.sqlite"

    def test_page_priority_and_container_interning_preserve_occurrences(self):
        with Crawl(self.path, Profile(SITE+"/", request_interval=0, resources=True)) as crawl:
            def fetch(c):
                if c.kind == "robots": return Response(404)
                if c.url == SITE+"/":
                    return Response(200, b'<nav class="common"><a href="/p">A</a><a href="/p">B</a></nav><img src="/x.png">', HTML)
                return Response(404)
            order = drain(crawl, fetch)
            self.assertEqual([kind for kind, url in order], ["robots", "page", "page", "asset"])
            report = crawl.report()
            occurrences = [link for link in report["links"] if link["target"] == SITE+"/p"]
            self.assertEqual(len(occurrences), 2)
            self.assertEqual({x["context"]["anchor"] for x in occurrences}, {"A","B"})
            self.assertEqual(len({x["context"]["container"] for x in occurrences}), 1)
            self.assertEqual(crawl.db.execute("SELECT COUNT(DISTINCT container_id) FROM edge WHERE target = ?", (SITE+"/p",)).fetchone()[0], 1)
            self.assertEqual(crawl.db.execute("SELECT task_count FROM run").fetchone()[0], 4)

    def test_list_mode_preserves_links_without_spidering(self):
        profile = Profile(SITE+"/", entry_urls=("/chosen",), mode="list", request_interval=0)
        with Crawl(self.path, profile) as crawl:
            def fetch(c):
                if c.kind == "robots":
                    return Response(200, f"User-agent: *\nSitemap: {SITE}/sitemap.xml\n".encode())
                if c.url.endswith("/chosen"):
                    return Response(301, headers={"location":"/destination"})
                return Response(200, b'<title>A</title><a href="/other">Other</a>', HTML)
            requests = drain(crawl, fetch)
            self.assertEqual([url for _,url in requests],[SITE+"/robots.txt",SITE+"/chosen",SITE+"/destination"])
            report = crawl.report()
            self.assertTrue(report["complete"])
            self.assertEqual(report["coverage"]["scope_mode"], "list")
            self.assertEqual(report["sitemap_gaps"], [])
            result = audit_report(report)
            self.assertEqual(result["site"]["graph_status"], "partial")
            self.assertTrue(all(row["depth"] is None for row in result["site"]["pages"]))
            self.assertTrue(any(link["target"] == SITE+"/other" for link in report["links"]))

    def test_budget_increase_promotes_deferred_and_invalidates_old_worker(self):
        profile = Profile(SITE+"/", request_interval=0, max_discovered=7)
        with Crawl(self.path, profile) as old:
            def fetch(c):
                if c.kind == "robots": return Response(404)
                if c.url == SITE+"/": return Response(200, "".join(f'<a href="/p{i}">A</a>' for i in range(20)).encode(), HTML)
                return Response(404)
            drain(old, fetch)
            initial = old.report()
            self.assertFalse(initial["complete"])
            self.assertEqual(initial["coverage"]["deferred_tasks"], 15)
            with self.assertRaisesRegex(ValueError, "different profile"):
                Crawl(self.path, replace(profile,max_discovered=25))
            with Crawl(self.path, replace(profile,max_discovered=25), allow_operational_changes=True) as new:
                with self.assertRaisesRegex(ValueError, "reopen"):
                    old.claim(0)
                drain(new, fetch)
                report = new.report()
                self.assertTrue(report["complete"])
                self.assertEqual(report["coverage"]["deferred_tasks"],0)
                self.assertEqual(len(report["tasks"]),22)
                self.assertEqual(len(report["profile_changes"]),1)
                self.assertEqual(len(report["attempts"]),22)

    def test_budget_truncation_remains_disclosed_after_promotion(self):
        profile = Profile(SITE+"/",request_interval=0,max_discovered=7)
        with patch("crawler.MAX_DEFERRED_TASKS",2):
            with Crawl(self.path,profile) as crawl:
                def fetch(c):
                    if c.kind=="robots":return Response(404)
                    if c.url==SITE+"/":return Response(200,b"".join(f'<a href="/{i}">X</a>'.encode() for i in range(10)),HTML)
                    return Response(404)
                drain(crawl,fetch)
                self.assertTrue(crawl.report()["coverage"]["discovery_lost"])
        with Crawl(self.path,replace(profile,max_discovered=20),allow_operational_changes=True) as crawl:
            drain(crawl,lambda c:Response(404))
            self.assertFalse(crawl.report()["complete"])
            self.assertTrue(crawl.report()["coverage"]["discovery_lost"])

    def test_operational_changes_preserve_pause_and_semantic_profile(self):
        profile=Profile(SITE+"/",request_interval=1)
        with Crawl(self.path,profile) as crawl:
            c,_=crawl.claim(0)
            with self.assertRaisesRegex(ValueError,"leased"):
                Crawl(self.path,replace(profile,request_interval=2),allow_operational_changes=True)
            crawl.finish(c,Response(404),0)
            c,_=crawl.claim(1)
            crawl.finish(c,Response(503,headers={"retry-after":"50"}),1)
        with Crawl(self.path,replace(profile,request_interval=0),allow_operational_changes=True) as crawl:
            self.assertEqual(crawl.claim(20),(None,51.0))
        with self.assertRaisesRegex(ValueError,"different profile"):
            Crawl(self.path,replace(profile,request_interval=0,resources=True),allow_operational_changes=True)

    def test_progress_readonly_pagination_and_cooperative_stop(self):
        with Crawl(self.path,Profile(SITE+"/",request_interval=0,entry_urls=("/a","/b","/c"))) as crawl:
            events=[]
            state={"stop":False}
            def fetch(c,**_):
                state["stop"]=True
                return Response(404)
            result=run_crawl(crawl,fetch,max_requests=10,deadline=time.monotonic()+5,
                             wall_clock=lambda:0.0,stop_requested=lambda:"paused" if state["stop"] else None,
                             on_progress=events.append)
            self.assertEqual(result.stop_reason,"paused")
            self.assertEqual(result.network_attempts,1)
            self.assertEqual(crawl.report()["counts"]["leased"],0)
            self.assertEqual(events[-1]["pending_tasks"],4)
            status=read_progress(self.path)
            self.assertEqual(status["network_attempts"],1)
            self.assertEqual(status["known_tasks"],5)
            first=read_tasks(self.path,limit=2,kind="page")
            second=read_tasks(self.path,after_id=first["next_after_id"],limit=2,kind="page")
            self.assertTrue(first["has_more"])
            self.assertFalse(second["has_more"])
            self.assertEqual(len({t["id"] for t in first["tasks"]+second["tasks"]}),4)
        missing=self.path.with_name("missing.sqlite")
        with self.assertRaises(Exception):
            read_progress(missing)
        self.assertFalse(missing.exists())

    def test_import_txt_and_csv(self):
        p=self.path.with_suffix(".txt")
        p.write_text("# fixture\n/a\n\n/b\n",encoding="utf-8")
        self.assertEqual(load_entries(p),["/a","/b"])
        p=p.with_suffix(".csv")
        p.write_text("Address,Other\n/a,1\n/b,2\n",encoding="utf-8-sig")
        self.assertEqual(load_entries(p),["/a","/b"])


class TransportReuseTests(unittest.TestCase):
    def test_pool_reuses_socket_but_not_cookies(self):
        seen=[]
        class Handler(BaseHTTPRequestHandler):
            protocol_version="HTTP/1.1"
            def log_message(self,*_): pass
            def do_GET(self):
                seen.append((self.client_address[1],self.headers.get("Cookie"),self.headers.get("Host")))
                self.send_response(200)
                self.send_header("Content-Length","2")
                self.send_header("Set-Cookie","fixture=value")
                self.end_headers()
                self.wfile.write(b"ok")
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        port=server.server_address[1]
        base=f"http://fixture.test:{port}"
        try:
            resolver=Resolver(("127.0.0.1",))
            with patch("http_transport._public_address",return_value=True):
                with HttpTransport(base,resolver=resolver) as transport:
                    first=transport(claim("/a",host=base))
                    second=transport(claim("/b",host=base))
            self.assertEqual([first.status,second.status],[200,200])
            self.assertEqual(len({x[0] for x in seen}),1)
            self.assertEqual([x[1] for x in seen],[None,None])
            self.assertEqual([x[2] for x in seen],[f"fixture.test:{port}"]*2)
            self.assertEqual(len(resolver.calls),2)
            self.assertIsNotNone(first.timings["tcp"])
            self.assertIsNone(second.timings["tcp"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)

    def test_wire_identity_reuse_and_raw_url_evidence(self):
        seen=[]
        def handler(request):
            seen.append(request.url.raw_path)
            return httpx.Response(200,headers={"content-type":"image/png"},stream=httpx.ByteStream(b"123"))
        with HttpTransport(SITE,resolver=Resolver(("8.8.8.8",)),
                           transport=httpx.MockTransport(handler),reuse_responses=True) as transport:
            a=transport(claim("/photo.png"))
            b=transport(claim("/photo.png",kind="asset"))
            c=transport(claim("/photo.png",host="https://fixture.test:443"))
            d=transport(claim("/photo.png?a=1&b=2"))
            e=transport(claim("/photo.png?b=2&a=1"))
            self.assertEqual(b.reused_from,SITE+"/photo.png")
            self.assertEqual(b.reused_kind,"page")
            self.assertEqual(b.observed_at,a.observed_at)
            self.assertEqual(c.reused_from,SITE+"/photo.png")
            self.assertEqual(len(seen),3)
            self.assertIsNone(d.reused_from)
            self.assertIsNone(e.reused_from)

    def test_no_reuse_of_unshareable_or_oversized_responses(self):
        for headers in ({"cache-control":"no-store"},{"cache-control":"max-age=0"},{"vary":"*"},{"set-cookie":"x=y"}):
            seen=[]
            def handler(request):
                seen.append(request.url.raw_path)
                return httpx.Response(200,headers=headers,stream=httpx.ByteStream(b"123"))
            with HttpTransport(SITE,resolver=Resolver(("8.8.8.8",)),
                               transport=httpx.MockTransport(handler),reuse_responses=True) as transport:
                transport(claim())
                self.assertIsNone(transport(claim(kind="asset")).reused_from)
            self.assertEqual(len(seen),2)
        def handler(request):
            return httpx.Response(200,stream=httpx.ByteStream(b"123456"))
        with HttpTransport(SITE,resolver=Resolver(("8.8.8.8",)),transport=httpx.MockTransport(handler),
                           max_response_bytes=3,max_asset_bytes=10,reuse_responses=True) as transport:
            self.assertEqual(transport(claim(kind="asset")).status,200)
            result=transport(claim())
            self.assertIsNone(result.reused_from)
            self.assertEqual(result.error,"response_too_large")

    def test_dns_revalidation_and_outage_clear_cached_evidence(self):
        seen=[]
        def handler(request):
            seen.append(request.url.raw_path)
            return httpx.Response(200,stream=httpx.ByteStream(b"ok"))
        with HttpTransport(SITE,resolver=Resolver(("8.8.8.8",),("127.0.0.1",),("8.8.8.8",)),
                           transport=httpx.MockTransport(handler),reuse_responses=True) as transport:
            transport(claim())
            self.assertEqual(transport(claim(kind="asset")).error,"unsafe_address")
            self.assertIsNone(transport(claim(kind="asset")).reused_from)
        self.assertEqual(len(seen),2)

    def test_runner_counts_reuse_without_new_network_observation(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"run.sqlite"
            with Crawl(path,Profile(SITE+"/",resources=True,request_interval=0)) as crawl:
                def handler(request):
                    if request.url.path=="/robots.txt":return httpx.Response(404,stream=httpx.ByteStream(b""))
                    if request.url.path=="/":
                        return httpx.Response(200,headers=HTML,stream=httpx.ByteStream(b'<a href="/x.png">X</a><img src="/x.png">'))
                    return httpx.Response(200,headers={"content-type":"image/png"},stream=httpx.ByteStream(b"123"))
                with HttpTransport(SITE,resolver=Resolver(("8.8.8.8",)),transport=httpx.MockTransport(handler),
                                   reuse_responses=True) as transport:
                    result=run_crawl(crawl,transport,max_requests=20,deadline=time.monotonic()+5,wall_clock=time.time)
                self.assertEqual((result.network_attempts,result.reused_observations,result.processed_tasks),(3,1,4))
                self.assertTrue(crawl.report()["complete"])
                rows=[row for row in crawl.report()["attempts"] if row["reused_from"] is not None]
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]["kind"],"asset")
                self.assertEqual(read_progress(path)["network_attempts"],3)


class ReportBundleTests(unittest.TestCase):
    def test_profiles_and_bundle_use_single_analysis(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder)
            report=demo(folder/"crawl.sqlite")
            quick=audit_report(report,profile="quick")
            self.assertIsNone(quick["content"])
            self.assertEqual(quick["site"]["rank_status"],"not_run")
            self.assertEqual(quick["modules"]["resources"],"not_run")
            standard=audit_report(report,profile="standard")
            self.assertIsNone(standard["content"]["similarity_candidates"])
            self.assertEqual(standard["content"]["similarity_coverage"]["status"],"not_run")
            source=folder/"crawl.json"
            source.write_text(json.dumps(report),encoding="utf-8")
            destination=folder/"bundle"
            with patch("report_bundle.audit_report",wraps=audit_report) as calc:
                manifest=build_bundle(source,destination,profile="deep")
            self.assertEqual(calc.call_count,1)
            self.assertEqual(manifest["source_sha256"],hashlib.sha256(source.read_bytes()).hexdigest())
            for table in ("pages","link-issues","resources","links","sitemap"):
                out=io.StringIO()
                write_table(out,report,table)
                self.assertEqual((destination/(table+".csv")).read_text(encoding="utf-8-sig").replace("\n","\r\n"),out.getvalue())
            with self.assertRaisesRegex(ValueError,"must not exist"):
                build_bundle(source,destination)
            quick_bundle=folder/"quick"
            manifest=build_bundle(source,quick_bundle,profile="quick")
            self.assertEqual(manifest["tables"]["resources"]["status"],"not_run")
            self.assertFalse((quick_bundle/"resources.csv").exists())


if __name__=="__main__":
    unittest.main()
