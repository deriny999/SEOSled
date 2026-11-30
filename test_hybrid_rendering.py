"""Adaptive rendering and conservative diagnostic classifications."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import unittest
from unittest.mock import patch

from crawler import Claim,Crawl,Profile,Response,inspect_response
from crawl_render import render_page,browser_available
from render_strategy import render_decision,resource_priority,resource_hint
from render_check import _declared_media_urls,_render_with_assets,_entry
from render_evidence import inspect_render_evidence
from seo_evidence import has_complete_html
from findings import collect
from audit import audit_report
from compare import _profile_comparison
from workspace_app.config import make_config
from workspace_app.render_diagnostics import DiagnosticRollup
from test_full_render import run_fixture,pages
from robots_rfc9309 import RobotsPolicy

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}
def response(body):return Response(200,body.encode(),HTML)

class StrategyTests(unittest.TestCase):
    def test_conservative_triage_and_default(self):
        plain=response("<!doctype html><html><head><title>Source</title></head><body><h1>Heading</h1></body></html>")
        self.assertEqual(render_decision(plain)["action"],"render")
        self.assertEqual(render_decision(plain,"adaptive")["action"],"source_only")
        for body in ("<script>1</script>","<script type=application/ld+json>{}</script>","<noscript>x</noscript>","<template>x</template>",
            "<div onclick='x()'>x</div>","<a href='java&#x09;script:x()'>x</a>","<meta http-equiv=refresh content='1;url=/'>",
            "<iframe srcdoc='x'></iframe>","<svg></svg>","<x-application></x-application>","<link rel=modulepreload href=/app.js>"):
            with self.subTest(body=body):
                self.assertEqual(render_decision(response(body),"adaptive")["action"],"render")
        self.assertEqual(render_decision(Response(200,b"<p>Test</p>",{**HTML,"refresh":"0;url=/x"}),"adaptive")["reason"],"refresh_directive")
        self.assertEqual(render_decision(Response(200,b"<p>x</p>",{"content-type":"application/xhtml+xml"}),"adaptive")["action"],"render")
        self.assertEqual(render_decision(response("x"*2100000),"adaptive")["reason"],"byte_budget")

    def test_skipped_dom_is_not_complete_or_fallback(self):
        c=SimpleNamespace(profile=Profile(SEED,rendering="javascript",render_strategy="adaptive",lease_seconds=90))
        claim=Claim(1,"page",SEED,1,"fixture")
        rendered,requests,reused=render_page(c,claim,response("<title>Source</title><h1>H</h1>"),
            lambda *a,**k:self.fail("unexpected fetch"),deadline_seconds=30,max_requests=10,
            renderer=lambda *a,**k:self.fail("browser must not run"))
        self.assertIsNone(rendered.rendered_html)
        self.assertEqual((requests,reused),(0,0))
        self.assertEqual(rendered.render_info["status"],"source_only")
        obs=inspect_response(claim,rendered,False)
        task={"id":1,"kind":"page","url":SEED,"state":obs.state,"reason":obs.reason,"http_status":200,"observation":obs.data}
        evidence=inspect_render_evidence(task)
        self.assertFalse(has_complete_html(task))
        self.assertIsNone(evidence["dom"])
        self.assertEqual(evidence["dom_capture"]["state"],"not_run")
        self.assertEqual(evidence["source"]["fields"]["title"],"Source")
        self.assertEqual(evidence["dependency_coverage"],"not_run")

    def test_positive_http_canonical_evidence_survives_partial_dom(self):
        with TemporaryDirectory() as folder:
            profile=Profile(SEED,request_interval=0,rendering="javascript",lease_seconds=120,
                mode="list",entry_urls=(SEED,SEED+"a",SEED+"b"))
            with Crawl(Path(folder)/"crawl.sqlite",profile) as crawl:
                now=0
                while True:
                    claim,due=crawl.claim(now)
                    if claim is None:
                        if due is None:break
                        now=due;continue
                    if claim.kind=="robots":r=Response(404)
                    elif claim.url==SEED:
                        r=Response(200,b"<title>Source</title>",{**HTML,"link":'</a>; rel="canonical", </b>; rel="canonical"'},
                            rendered_html=b"<title>DOM</title>",render_info={"status":"partial","basis":"rendered_html",
                                "capture":{"reason":"captured","final_url":SEED},"blocked_resources":[{"type":"script","url":"https://outside.test/app.js"}],
                                "denied":[],"errors":[],"events_truncated":False})
                    elif claim.url==SEED+"a":r=Response(404)
                    else:r=Response(200,b"<title>Target</title>",HTML)
                    crawl.finish(claim,r,now)
                report=crawl.report()
            def row(rule,url=SEED,target=None):
                rows=collect(report,audit_report(report))
                return next(x for x in rows.values() if x["rule_id"]==rule and x["url"]==url and x["target"]==target)
            conflict=row("canonical.conflict")
            self.assertEqual(conflict["status"],"FAIL")
            self.assertEqual(conflict["evidence"]["basis"],"http_link")
            self.assertEqual(row("canonical.target",target=SEED+"a")["status"],"FAIL")
            self.assertEqual(row("canonical.target",target=SEED+"b")["status"],"UNKNOWN")
            self.assertEqual(row("meta.title.missing")["status"],"UNKNOWN")
            self.assertEqual(row("canonical.missing")["status"],"UNKNOWN")
            root=next(x for x in report["tasks"] if x["url"]==SEED)
            root["observation"]["canonical_header_warnings"]=["unparsed"]
            self.assertEqual(row("canonical.conflict")["status"],"UNKNOWN")

    def test_profile_frozen_and_legacy_default(self):
        with self.assertRaises(ValueError):make_config(SEED,{"render_strategy":"adaptive"})
        config=make_config(SEED,{"rendering":"javascript","render_strategy":"adaptive"})
        self.assertEqual(config["render_strategy"],"adaptive")
        with TemporaryDirectory() as folder:
            path=Path(folder)/"crawl.sqlite"
            with Crawl(path,Profile(SEED,rendering="javascript",lease_seconds=90)):pass
            with self.assertRaisesRegex(ValueError,"different profile"):
                Crawl(path,Profile(SEED,rendering="javascript",render_strategy="adaptive",lease_seconds=90),allow_operational_changes=True)
        profile={"seed":SEED,"rendering":"javascript"}
        self.assertNotIn("render_strategy",_profile_comparison({"profile":profile},{"profile":{**profile,"render_strategy":"full"}})["differing_keys"])
        self.assertIn("render_strategy",_profile_comparison({"profile":profile},{"profile":{**profile,"render_strategy":"adaptive"}})["differing_keys"])

    def test_resource_review_classifies_not_authorizes(self):
        self.assertEqual(resource_priority({"type":"other","url":SEED+"favicon.ico?r=1"}),"icon_candidate")
        self.assertEqual(resource_priority({"type":"script","url":SEED+"favicon.ico"}),"execution_or_data")
        gtm={"type":"script","url":"https://www.googletagmanager.com/gtm.js?id=X"}
        self.assertEqual(resource_hint(gtm),"tag_manager_candidate")
        self.assertEqual(resource_priority(gtm),"execution_or_data")
        self.assertIsNone(resource_hint({"type":"script","url":"https://www.googletagmanager.com.example.test/gtm.js"}))
        self.assertEqual(resource_priority({"type":{},"url":"invalid"}),"unknown")
        self.assertEqual(resource_priority({"type":"document","navigation_frame":"main"}),"navigation")
        rollup=DiagnosticRollup()
        def add(n,blocks,status="partial",**extra):
            info={"status":status,"basis":"rendered_html","capture":{"reason":"captured","final_url":SEED},
                "blocked_resources":blocks,"denied":[],"errors":[],"events_truncated":False,**extra}
            rollup.add({"id":n,"url":SEED+str(n),"kind":"page","state":"done","reason":"html","http_status":200,
                "observation":{"rendering":info}})
        icon={"type":"other","url":SEED+"favicon.ico"}
        add(1,[icon,gtm,gtm]);add(2,[icon]);add(3,[icon],events_truncated=True)
        add(4,[],status="fallback")
        for i in range(5,65):add(i,[gtm])
        r=rollup.result(64,True)
        self.assertEqual(r["review_buckets"],{"execution_or_data":61,"icon_only_candidate":1,"insufficient_evidence":1,"capture_failed":1})
        self.assertEqual(r["review_priority_pages"]["icon_candidate"],3)
        self.assertEqual(r["review_priority_pages"]["execution_or_data"],61)
        self.assertEqual(len(r["recheck_samples"]["execution_or_data"]),50)
        self.assertEqual(r["status_counts"]["partial"],63)

    def test_ico_other_exact_declared_scope_mime_and_robots(self):
        doc=response('<link rel=icon href="/favicon.ico?r=1"><link rel=icon href="https://outside.test/favicon.ico"><link rel=stylesheet href="/not.ico"><img src="/undeclared.ico">')
        _,icons,_=_declared_media_urls(SEED,doc)
        self.assertEqual(icons,{SEED+"favicon.ico?r=1"})
        declared=next(iter(icons))
        entries=[{"url":declared,"type":"other"},{"url":SEED+"undeclared.ico","type":"other"},{"url":"https://outside.test/favicon.ico","type":"other"}]
        def exercise(mime,allow=True):
            calls=[]
            class Budget:
                def remaining(self):return 30
                def get(self,kind,url):
                    calls.append((kind,url));return Response(200,b"ico",{"content-type":mime}),""
            policy=SimpleNamespace(can_fetch=lambda url:allow)
            payload={"document":_entry(SEED,doc),"full_crawl":True,"icon_urls":list(icons)}
            def browser(p,t):
                remaining=[x for x in entries if (x["url"],x["type"]) not in {(a["url"],a["type"]) for a in p["assets"]}]
                return {"discovered_resources":remaining,"events_truncated":False},""
            result,error,discoveries,denied,_,passes=_render_with_assets(payload,policy,Budget(),browser_call=browser)
            self.assertFalse(error)
            return calls,discoveries,denied,passes
        calls,rows,denied,passes=exercise("image/x-icon")
        self.assertEqual(calls,[("render_asset",declared)])
        self.assertEqual(rows[0]["status"],"fetched")
        self.assertEqual({x["url"] for x in denied},{SEED+"undeclared.ico","https://outside.test/favicon.ico"})
        calls,rows,denied,_=exercise("text/html")
        self.assertEqual(rows[0]["reason"],"asset_content_type")
        calls,rows,denied,_=exercise("image/x-icon",False)
        self.assertEqual(calls,[])
        self.assertEqual(rows[0]["reason"],"robots")

@unittest.skipUnless(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1" and browser_available(),"optional Chromium")
class AdaptiveBrowserTests(unittest.TestCase):
    def test_mixed_queue_preserves_discovery_and_unknowns(self):
        with TemporaryDirectory() as folder:
            responses={SEED+"robots.txt":Response(404),
                       SEED:response('<title>Root</title><a href="/dynamic">Dynamic</a><a href="/plain">Plain</a>'),
                       SEED+"plain":response("<title>Plain</title><h1>Plain</h1>"),
                       SEED+"dynamic":response('<title>Source</title><body><script>document.title="Rendered";document.body.insertAdjacentHTML("beforeend","<a href=/dom>DOM</a>")</script></body>'),
                       SEED+"dom":response("<title>DOM child</title>")}
            def prof(strategy):return Profile(SEED,request_interval=.01,lease_seconds=120,rendering="javascript",
                render_timeout=45,render_wait=.1,render_strategy=strategy)
            full,_,full_calls=run_fixture(Path(folder)/"full.sqlite",prof("full"),responses)
            adaptive,_,adaptive_calls=run_fixture(Path(folder)/"adaptive.sqlite",prof("adaptive"),responses)
            self.assertEqual(set(pages(adaptive)),set(pages(full)))
            self.assertEqual(adaptive_calls,full_calls)
            self.assertEqual(full["rendering_counts"],{"complete":4})
            self.assertEqual(adaptive["rendering_counts"],{"source_only":3,"complete":1})
            self.assertIn("adaptive_dom_not_run",adaptive["coverage"]["reasons"])
            self.assertNotIn("javascript_rendering_incomplete",adaptive["coverage"]["reasons"])
            self.assertFalse(adaptive["complete"])
            self.assertEqual(pages(adaptive)[SEED+"dynamic"]["observation"]["title"],"Rendered")
            rows=collect(adaptive,audit_report(adaptive))
            render={r["url"]:r["status"] for r in rows.values() if r["rule_id"]=="render.incomplete"}
            self.assertEqual(Counter(render.values()),{"NOT_RUN":3,"PASS":1})
            self.assertEqual(next(r["status"] for r in rows.values() if r["rule_id"]=="meta.title.missing" and r["url"]==SEED),"UNKNOWN")

if __name__=="__main__":unittest.main()
