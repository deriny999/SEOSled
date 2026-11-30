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
from findings import collect,compare_findings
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

    def test_replay_recovers_verified_intermediate_only_on_worker_failure(self):
        doc=response('<title>Source</title><script src="/app.js"></script>')
        candidate={"url":SEED+"app.js","type":"script"}
        first={"rendered_html":"<title>Intermediate</title><a href='/observed'>Observed</a>",
            "capture":{"reason":"captured","final_url":SEED},"blocked_resources":[candidate],
            "errors":[],"discovered_resources":[candidate],"events_truncated":False,"event_log_version":2}
        class Budget:
            requests=[];network_attempts=0;reused=0
            def __init__(self,*a,**kw):self.requests=[];self.network_attempts=0
            def remaining(self):return 30
            def get(self,kind,url):
                self.requests.append({"url":url});self.network_attempts+=1
                return Response(200,b"document.title='Final'",{"content-type":"application/javascript"}),""
        c=SimpleNamespace(profile=Profile(SEED,rendering="javascript",lease_seconds=90),
                          render_policy=lambda *a:SimpleNamespace(can_fetch=lambda url:True))
        claim=Claim(1,"page",SEED,1,"fixture")
        def run(outputs):
            outputs=iter(outputs)
            with patch("crawl_render.RenderBudget",Budget):
                return render_page(c,claim,doc,lambda *a:None,deadline_seconds=30,max_requests=10,
                    browser_call=lambda *a:next(outputs))[0]
        recovered=run([(first,""),(None,"browser_timeout")])
        self.assertEqual(recovered.render_info["status"],"partial")
        self.assertEqual(recovered.render_info["reason"],"replay_recovered_partial")
        self.assertEqual(recovered.render_info["replay_recovery"],
            {"captured_pass":1,"failed_pass":2,"reason":"browser_timeout"})
        self.assertIn(b"Intermediate",recovered.rendered_html)
        self.assertIn(b"/observed",recovered.rendered_html)
        obs=inspect_response(claim,recovered,False)
        task={"id":1,"kind":"page","url":SEED,"state":obs.state,"reason":obs.reason,"http_status":200,"observation":obs.data}
        self.assertFalse(has_complete_html(task))
        self.assertEqual(inspect_render_evidence(task)["replay_recovery"]["captured_pass"],1)
        rollup=DiagnosticRollup();rollup.add(task)
        self.assertEqual(rollup.result(1,True)["review_buckets"],{"replay_interrupted":1})
        self.assertEqual(rollup.result(1,True)["replay_recovery_reasons"],{"browser_timeout":1})
        # If later capture is explicitly at a different address, prior DOM
        # is not substituted and no further resource replay is attempted.
        moved={**first,"capture":{"reason":"document_url_changed","final_url":SEED+"elsewhere"}}
        bad=run([(first,""),(moved,"")])
        self.assertEqual(bad.render_info["status"],"fallback")
        self.assertEqual(bad.render_info["reason"],"document_url_changed")
        self.assertIsNone(bad.rendered_html)
        self.assertNotIn("replay_recovery",bad.render_info)
        no_capture=run([(None,"browser_timeout")])
        self.assertEqual(no_capture.render_info["status"],"fallback")

    def test_dependency_priority_under_budget_and_parent_checks(self):
        doc=response("<title>Source</title>")
        candidates=[{"url":SEED+"image.png","type":"image"},
                    {"url":"https://outside.test/app.js","type":"script"},
                    {"url":SEED+"style.css","type":"stylesheet"},
                    {"url":SEED+"app.js","type":"script"}]
        calls=[]
        class Budget:
            def remaining(self):return 20
            def get(self,kind,url):
                if calls:return None,"render_request_budget"
                calls.append(url)
                return Response(200,b"document.title='DOM'",{"content-type":"application/javascript"}),""
        payload={"document":_entry(SEED,doc),"full_crawl":True}
        outputs=iter([{"discovered_resources":candidates,"events_truncated":False},
                      {"discovered_resources":[],"events_truncated":False}])
        result,error,rows,denied,_,passes=_render_with_assets(payload,SimpleNamespace(can_fetch=lambda url:True),Budget(),
            browser_call=lambda *a:(next(outputs),""))
        self.assertFalse(error)
        self.assertEqual(calls,[SEED+"app.js"])
        self.assertEqual(passes,2)
        self.assertEqual(next(x for x in rows if x["url"]==SEED+"app.js")["status"],"fetched")
        self.assertEqual(next(x for x in denied if x["url"]=="https://outside.test/app.js")["reason"],"out_of_scope")

    def test_observed_partial_link_failures_and_resolution_guards(self):
        with TemporaryDirectory() as folder:
            profile=Profile(SEED,request_interval=0,rendering="javascript",lease_seconds=120,
                mode="list",entry_urls=(SEED,SEED+"gone",SEED+"ok"))
            with Crawl(Path(folder)/"crawl.sqlite",profile) as crawl:
                now=0
                while True:
                    claim,due=crawl.claim(now)
                    if claim is None:
                        if due is None:break
                        now=due;continue
                    if claim.kind=="robots":r=Response(404)
                    elif claim.url==SEED:
                        body=b'<title>Source</title><a href="/gone">Broken</a><a href="/ok">OK</a>'
                        r=Response(200,body,HTML,rendered_html=body,render_info={"status":"partial","basis":"rendered_html",
                            "capture":{"reason":"captured","final_url":SEED},
                            "blocked_resources":[{"type":"script","url":"https://outside.test/app.js"}],
                            "denied":[],"errors":[],"events_truncated":False})
                    elif claim.url==SEED+"gone":r=Response(404)
                    else:r=response("<title>OK</title>")
                    crawl.finish(claim,r,now)
                report=crawl.report()
            def rows(r):return collect(r,audit_report(r))
            def get(values,target,rule="link.target"):
                return next(x for x in values.values() if x["rule_id"]==rule and x["url"]==SEED and x["target"]==SEED+target)
            current=rows(report)
            broken=get(current,"gone")
            self.assertEqual(broken["status"],"FAIL")
            self.assertEqual(broken["evidence"]["source_basis"],"isolated_partial")
            self.assertEqual(get(current,"ok")["status"],"UNKNOWN")
            self.assertEqual(get(current,"ok","link.network")["status"],"UNKNOWN")
            from copy import deepcopy
            bad_capture=deepcopy(report)
            root=next(t for t in bad_capture["tasks"] if t["url"]==SEED)
            root["observation"]["rendering"]["capture"]["final_url"]=SEED+"other"
            self.assertNotIn(broken["id"],rows(bad_capture))
            before=deepcopy(report)
            root=next(t for t in before["tasks"] if t["url"]==SEED)
            root["observation"]["rendering"]={"status":"fallback","basis":"static_html"}
            old=rows(before);broken=get(old,"gone")
            self.assertEqual(broken["status"],"FAIL")
            self.assertEqual(broken["evidence"]["source_basis"],"source_only")
            after=deepcopy(report)
            root=next(t for t in after["tasks"] if t["url"]==SEED)
            root["observation"]["rendering"]["status"]="complete"
            for edge in after["links"]:
                if edge["source"]==SEED and edge["target"]==SEED+"gone" and edge["relation"]=="link":
                    edge["relation"]="static_link"
            delta=compare_findings(before,after,old,rows(after))
            finding=next(x for x in delta["items"] if x["id"]==broken["id"])
            self.assertEqual(finding["status"],"not_rechecked")
            self.assertEqual(finding["reason"],"source_link_still_observed")
            after["links"]=[e for e in after["links"] if not (e["source"]==SEED and e["target"]==SEED+"gone")]
            delta=compare_findings(before,after,old,rows(after))
            self.assertEqual(next(x for x in delta["items"] if x["id"]==broken["id"])["status"],"resolved")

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
            info={"status":status,"basis":"rendered_html","capture":{"reason":"captured","final_url":SEED+str(n)},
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
    def test_real_chromium_intermediate_dom_survives_later_worker_failure(self):
        from crawl_render import ReplayBrowser
        with TemporaryDirectory() as folder:
            responses={SEED+"robots.txt":Response(404),
                SEED:response('<html><head><title>Source</title></head><body><script>document.title="Intermediate";document.body.insertAdjacentHTML("beforeend","<a href=/dom>DOM</a>")</script><script src="/app.js"></script></body></html>'),
                SEED+"app.js":Response(200,b'document.title="Final"',{"content-type":"application/javascript"}),
                SEED+"dom":response("<title>Child</title>")}
            original=ReplayBrowser.__call__
            calls=[]
            def injected_failure(browser,payload,timeout):
                if payload["document"]["url"]==SEED:
                    calls.append(len(payload.get("assets",[])))
                    if payload.get("assets"):return None,"browser_timeout"
                return original(browser,payload,timeout)
            prof=Profile(SEED,request_interval=.01,lease_seconds=120,rendering="javascript",render_timeout=45,render_wait=.1)
            with patch.object(ReplayBrowser,"__call__",injected_failure):
                report,result,requested=run_fixture(Path(folder)/"crawl.sqlite",prof,responses)
            self.assertEqual(calls,[0,1])
            root=pages(report)[SEED]
            info=root["observation"]["rendering"]
            self.assertEqual(info["status"],"partial")
            self.assertEqual(info["replay_recovery"]["captured_pass"],1)
            self.assertEqual(info["replay_recovery"]["failed_pass"],2)
            self.assertEqual(root["observation"]["title"],"Intermediate")
            self.assertEqual(root["observation"]["rendering"]["initial"]["title"],"Source")
            self.assertIn(SEED+"dom",pages(report))
            self.assertIn(SEED+"app.js",requested)
            self.assertEqual(result.network_attempts,len(requested))
            self.assertFalse(report["complete"])

    def test_real_chromium_scripts_get_budget_before_images(self):
        with TemporaryDirectory() as folder:
            responses={SEED+"robots.txt":Response(404),
                SEED:response('<html><head><title>Source</title></head><body><img src="/first.png"><script src="/app.js"></script></body></html>'),
                SEED+"first.png":Response(200,b"fixture",{"content-type":"image/png"}),
                SEED+"app.js":Response(200,b'document.title="Rendered by script"',{"content-type":"application/javascript"})}
            prof=Profile(SEED,request_interval=.01,lease_seconds=120,rendering="javascript",render_timeout=45,render_wait=.1,render_max_requests=1)
            report,result,requested=run_fixture(Path(folder)/"crawl.sqlite",prof,responses)
            root=pages(report)[SEED]
            self.assertEqual(root["observation"]["title"],"Rendered by script")
            self.assertEqual(root["observation"]["rendering"]["status"],"partial")
            self.assertIn(SEED+"app.js",requested)
            self.assertNotIn(SEED+"first.png",requested)
            self.assertEqual(result.network_attempts,len(requested))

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
