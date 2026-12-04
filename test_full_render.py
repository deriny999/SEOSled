"""Whole-crawl rendering regression tests; no live external requests."""
from __future__ import annotations

import importlib.util
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from audit import audit_report
from crawler import Crawl, Profile, Response
from crawl_runner import run_crawl
from crawl_status import read_progress
from crawl_render import ReplayBrowser, browser_available
from findings import collect
from seo_evidence import has_complete_html

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}
JS={"content-type":"application/javascript"}
JSON={"content-type":"application/json"}


def profile(**options):
    return Profile(SEED,request_interval=0.01,lease_seconds=120,
                   rendering="javascript",render_timeout=45,render_wait=0.1,**options)


def run_fixture(path,prof,responses,*,limit=100):
    requested=[]
    def fetch(claim,**_):
        requested.append(claim.url)
        return responses.get(claim.url,Response(404))
    with Crawl(path,prof) as crawl:
        result=run_crawl(crawl,fetch,max_requests=limit,deadline=time.monotonic()+120)
        report=crawl.report()
    return report,result,requested


def pages(report):
    return {x["url"]:x for x in report["tasks"] if x["kind"]=="page"}


class RenderCacheTests(unittest.TestCase):
    def test_explicit_public_cache_reuse_and_json_never_reused(self):
        import httpx
        from http_transport import HttpTransport
        from test_http_transport import Resolver
        from crawler import Claim
        seen=[]
        def handler(request):
            seen.append(request.url.path)
            return httpx.Response(200,headers={"cache-control":"public, max-age=300","content-type":"application/javascript"},
                                  stream=httpx.ByteStream(b"const x=1"))
        with HttpTransport(SEED,resolver=Resolver(("8.8.8.8",)),transport=httpx.MockTransport(handler),reuse_responses=True) as fetch:
            first=fetch(Claim(1,"render_asset",SEED+"app.js",1,"fixture"))
            second=fetch(Claim(2,"render_asset",SEED+"app.js",1,"fixture"))
            self.assertIsNone(first.reused_from)
            self.assertEqual(second.reused_from,SEED+"app.js")
            fetch(Claim(3,"render_data",SEED+"app.js",1,"fixture"))
            fetch(Claim(4,"render_data",SEED+"app.js",1,"fixture"))
        self.assertEqual(len(seen),3)


class FallbackTests(unittest.TestCase):
    def test_browser_failure_preserves_static_facts_and_discovery(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"crawl.sqlite"
            responses={SEED+"robots.txt":Response(404),
                       SEED:Response(200,b'<title>Static</title><a href="/next">Next</a>',HTML),
                       SEED+"next":Response(200,b"<title>Next</title>",HTML)}
            with patch("crawl_render.browser_available",return_value=False):
                report,result,requested=run_fixture(path,profile(),responses)
            root=pages(report)[SEED]
            self.assertEqual(root["http_status"],200)
            self.assertEqual(root["observation"]["title"],"Static")
            self.assertEqual(root["observation"]["rendering"]["status"],"fallback")
            self.assertFalse(has_complete_html(root))
            self.assertIn(SEED+"next",requested)
            self.assertFalse(report["complete"])
            self.assertIn("javascript_rendering_incomplete",report["coverage"]["reasons"])
            self.assertEqual(result.network_attempts,3)
            rows=collect(report,audit_report(report))
            title=next(r for r in rows.values() if r["rule_id"]=="meta.title.missing" and r["url"]==SEED)
            self.assertEqual(title["status"],"UNKNOWN")
            render_rule=next(r for r in rows.values() if r["rule_id"]=="render.incomplete" and r["url"]==SEED)
            self.assertEqual(render_rule["status"],"FAIL")

    def test_profile_cannot_change_rendering_during_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"crawl.sqlite"
            with Crawl(path,profile()):pass
            with self.assertRaisesRegex(ValueError,"different profile"):
                Crawl(path,Profile(SEED,request_interval=0.01,lease_seconds=120),allow_operational_changes=True)


@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),
                     "optional real Chromium")
class FullRenderTests(unittest.TestCase):
    def test_entire_queue_discovers_dom_links_and_exact_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"crawl.sqlite"
            responses={
                SEED+"robots.txt":Response(200,b"User-agent: *\nDisallow: /private\n"),
                SEED:Response(200,b'<html><head><title>Source</title><script src="/app.js"></script></head><body><a href="/static">Static</a><main id="out"></main></body></html>',HTML),
                SEED+"app.js":Response(200,b'document.addEventListener("DOMContentLoaded",async()=>{let r=await fetch("/data.json");let j=await r.json();document.title=j.title;document.querySelector("#out").innerHTML="<a href=\\\"/dom\\\">DOM</a>";});',JS),
                SEED+"data.json":Response(200,b'{"title":"Rendered"}',JSON),
                SEED+"static":Response(200,b"<title>Static child</title>",HTML),
                SEED+"dom":Response(200,b"<title>DOM child</title>",HTML),
            }
            report,result,requested=run_fixture(path,profile(render_data_urls=(SEED+"data.json",)),responses)
            root=pages(report)[SEED]
            self.assertEqual(root["observation"]["rendering"]["status"],"complete",root["observation"]["rendering"])
            self.assertEqual(root["observation"]["title"],"Rendered")
            self.assertEqual(root["observation"]["rendering"]["initial"]["title"],"Source")
            self.assertEqual(root["observation"]["rendering"]["dom_only_links_count"],1)
            self.assertEqual(set(pages(report)),{SEED,SEED+"static",SEED+"dom"})
            self.assertEqual(report["rendering_counts"],{"complete":3})
            self.assertTrue(report["complete"],report["coverage"])
            self.assertEqual(result.network_attempts,len(requested))
            self.assertEqual(read_progress(path)["network_attempts"],len(requested))
            self.assertEqual(len(report["render_requests"]),2)
            self.assertEqual({x["url"] for x in report["render_requests"]},{SEED+"app.js",SEED+"data.json"})

    def test_blocked_network_and_robots_do_not_become_outbound_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"crawl.sqlite"
            responses={
                SEED+"robots.txt":Response(200,b"User-agent: *\nDisallow: /private.js\n"),
                SEED:Response(200,b'<title>Source</title><script src="/private.js"></script><script src="https://outside.test/x.js"></script><script>fetch("/not-approved.json").catch(()=>{});fetch("/approved.json",{method:"POST",body:"x"}).catch(()=>{});document.title="DOM";</script>',HTML)
            }
            report,result,requested=run_fixture(path,profile(render_data_urls=(SEED+"approved.json",)),responses)
            self.assertEqual(requested,[SEED+"robots.txt",SEED])
            root=pages(report)[SEED]
            info=root["observation"]["rendering"]
            self.assertEqual(info["status"],"partial",info)
            self.assertEqual(root["http_status"],200)
            self.assertEqual(root["observation"]["title"],"DOM")
            self.assertFalse(report["complete"])
            self.assertFalse(has_complete_html(root))
            self.assertEqual(read_progress(path)["render_network_attempts"],0)

    def test_dependency_requests_share_session_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"crawl.sqlite"
            responses={SEED+"robots.txt":Response(404),
                       SEED:Response(200,b'<title>Source</title><script src="/app.js"></script>',HTML),
                       SEED+"app.js":Response(200,b'document.title="DOM"',JS)}
            report,result,requested=run_fixture(path,profile(),responses,limit=2)
            self.assertEqual(requested,[SEED+"robots.txt",SEED])
            self.assertEqual(result.network_attempts,2)
            self.assertFalse(report["complete"])
            self.assertEqual(pages(report)[SEED]["observation"]["rendering"]["status"],"partial")

    def test_workspace_seals_rendered_snapshot_and_analysis(self):
        from contextlib import contextmanager
        from workspace_app.catalog import Workspace
        from workspace_app.worker import process_one
        from workspace_app.findings_store import results
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(Path(folder)/"data")
            project=ws.create_project("Fixture")
            site=ws.create_site(project["id"],"Fixture",SEED,{"rendering":"javascript","render_wait":0.1,
                "probe_sitemap":False,"request_interval":0.1,"analysis_profile":"quick"})
            run=ws.create_run(site["id"])
            @contextmanager
            def factory(r,s):
                def fetch(claim,**kwargs):
                    if claim.kind=="robots":return Response(404)
                    if claim.url==SEED:
                        return Response(200,b'<title>Source</title><body><script>document.title="Rendered";document.body.insertAdjacentHTML("beforeend","<a href=/dom>Next</a>")</script></body>',HTML)
                    return Response(200,b"<title>DOM child</title>",HTML)
                yield fetch
            self.assertTrue(process_one(ws,fetch_factory=factory))
            self.assertTrue(process_one(ws,fetch_factory=factory))
            detail=ws.run_detail(run["id"])
            self.assertEqual(detail["state"],"finished",detail.get("error"))
            self.assertEqual(detail["coverage"]["rendering_counts"],{"complete":2})
            a=detail["analyses"][0]
            self.assertEqual(a["state"],"ready",a.get("error"))
            self.assertEqual(len(results(ws,a["id"],rule_id="render.incomplete",status="PASS")["items"]),2)

    def test_browser_reports_changed_url_without_misattributing_dom(self):
        from render_check import _entry
        browser=ReplayBrowser()
        payload={"document":_entry(SEED,Response(200,b'<title>Source</title><script>history.replaceState(null,"","/other");document.title="Changed";</script>',HTML)),
                 "scripts":[],"assets":[],"mode":"browser","full_crawl":True,"data_urls":[],
                 "wait_seconds":0,"browser_executable":None,"user_agent":"Fixture"}
        try:
            result,error=browser(payload,15)
            self.assertFalse(error,error)
            self.assertIsNone(result["rendered_html"])
            self.assertEqual(result["capture"]["reason"],"document_url_changed")
            self.assertEqual(result["capture"]["final_url"],SEED+"other")
            self.assertFalse(result["events_truncated"])
        finally:
            browser.close()

    def test_blocked_main_navigation_keeps_source_and_records_target(self):
        from render_check import _entry
        browser=ReplayBrowser()
        executable=os.environ.get("SEO_CRAWLER_TEST_BROWSER_EXECUTABLE")
        if executable is not None:
            self.assertTrue(Path(executable).is_absolute() and Path(executable).is_file(),
                            "explicit CI browser must exist")
        payload={"document":_entry(SEED,Response(200,b'<title>Source</title><script>setTimeout(()=>location.href="/next",25)</script>',HTML)),
                 "scripts":[],"assets":[],"mode":"browser","full_crawl":True,"data_urls":[],
                 "wait_seconds":.3,"browser_executable":executable,"user_agent":"Fixture"}
        try:
            from experiments.browser_timeout_trace import traced_browser_launch
            with traced_browser_launch(os.environ.get("SEO_CRAWLER_BROWSER_TRACE")=="1") as trace:
                result,error=browser(payload,15)
                self.assertFalse(error,error+"\n"+trace() if error else error)
            self.assertIsNone(result["rendered_html"])
            capture=result["capture"]
            self.assertEqual(capture["reason"],"document_navigation_blocked" if capture["final_url"]==SEED else "document_url_changed")
            self.assertEqual(result["event_log_version"],2)
            self.assertFalse(result["events_truncated"])
            self.assertTrue(any(x.get("navigation_frame")=="main" and x.get("url")==SEED+"next"
                                for x in result["blocked_resources"]),result["blocked_resources"])
        finally:
            browser.close()

    def test_persistent_browser_restarts_after_timeout(self):
        # Direct offline payload tests the process boundary independently.
        from render_check import _entry
        browser=ReplayBrowser()
        def payload(body):
            return {"document":_entry(SEED,Response(200,body,HTML)),"scripts":[],
                    "assets":[],"mode":"browser","full_crawl":True,"data_urls":[],
                    "wait_seconds":0,"browser_executable":None,"user_agent":"Fixture"}
        try:
            result,error=browser(payload(b"<title>A</title>"),15)
            self.assertFalse(error,error)
            pid=browser.process.pid
            result,error=browser(payload(b"<title>B</title>"),15)
            self.assertFalse(error,error)
            self.assertEqual(browser.process.pid,pid)
            self.assertIn("<title>B</title>",result["rendered_html"])
            result,error=browser(payload(b"<script>while(true){}</script>"),1.5)
            self.assertIsNone(result)
            self.assertEqual(error,"browser_timeout")
            self.assertIsNone(browser.process)
            result,error=browser(payload(b"<title>Recovered</title>"),15)
            self.assertFalse(error,error)
            self.assertIn("Recovered",result["rendered_html"])
        finally:
            browser.close()


if __name__=="__main__":
    unittest.main()
