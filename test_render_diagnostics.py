"""Diagnostic observations must remain distinct from complete SEO conclusions."""
from __future__ import annotations
import json
import sqlite3
import unittest
from types import SimpleNamespace

from crawler import Claim,Profile,Response
from crawl_render import render_page
from render_evidence import inspect_render_evidence
from workspace_app.render_diagnostics import summarize
from seo_evidence import has_complete_html

SEED="https://fixture.test/"
HTML={"content-type":"text/html"}


def info(status="partial",page_url=SEED,**kwargs):
    return {"status":status,"basis":"static_html" if status=="fallback" else "rendered_html",
            "reason":"blocked_or_incomplete" if status=="partial" else "isolated_replay",
            "initial":{"titles":["A"],"h1":[],"canonical":[]},
            "capture":{"reason":"captured","final_url":page_url},
            "blocked_resources":[],"denied":[],"errors":[],"events_truncated":False,**kwargs}


def task(identifier,data,**extra):
    return {"id":identifier,"kind":"page","url":SEED+str(identifier),"state":"done",
            "http_status":200,"reason":"html","observation":data,**extra}


class RenderDiagnosticTests(unittest.TestCase):
    def test_observed_fields_are_not_successful_checks(self):
        t=task(1,{"titles":["A"],"h1":["","B"],"descriptions":[],"canonical":[""],
                 "rendering":info(page_url=SEED+"1")})
        e=inspect_render_evidence(t)
        self.assertEqual(e["field_observations"]["titles"],
                         {"source":"present","dom":"present","relation":"same","basis":"isolated_partial"})
        self.assertEqual(e["field_observations"]["h1"]["dom"],"mixed")
        self.assertEqual(e["field_observations"]["descriptions"]["source"],"unavailable")
        self.assertEqual(e["field_observations"]["descriptions"]["dom"],"empty_collection")
        self.assertEqual(e["field_observations"]["canonical"]["dom"],"blank")
        self.assertFalse(has_complete_html(t))
        self.assertEqual(e["dependency_coverage"],"limited")

    def test_navigation_provenance_and_fallback_reason(self):
        t=task(1,{"titles":["Source"],"rendering":info("fallback",reason="rendered_document_size_limit",
            blocked_resources=[{"type":"document","url":SEED+"main","navigation_frame":"main"},
                               {"type":"document","url":SEED+"iframe","navigation_frame":"subframe"},
                               {"type":"document","url":SEED+"legacy"}])})
        e=inspect_render_evidence(t)
        self.assertEqual(e["dom_capture"]["reason"],"rendered_document_size_limit")
        self.assertEqual([x["frame"] for x in e["blocked_navigation"]],["main","subframe","unknown"])
        self.assertIsNone(e["dom"])
        self.assertEqual(e["field_observations"]["titles"]["basis"],"source_only")
        t["observation"]["rendering"]["status"]="partial"
        t["observation"]["rendering"]["basis"]="rendered_html"
        t["observation"]["rendering"]["capture"]["reason"]="document_url_changed"
        self.assertIsNone(inspect_render_evidence(t)["dom"])

    def test_rollup_counts_unique_pages_and_bounded_identity_sets(self):
        db=sqlite3.connect(":memory:");self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,state TEXT,http_status INTEGER,reason TEXT,observation TEXT)")
        block={"type":"script","url":"https://outside.test/tag.js"}
        old={"type":"document","url":SEED+"next"}
        rows=[task(1,{"titles":["A"],"h1":[],"rendering":info(page_url=SEED+"1",blocked_resources=[block,block])}),
              task(2,{"titles":["B"],"rendering":info(page_url=SEED+"2",blocked_resources=[block,{"type":"image","url":SEED+"image.png"}])}),
              task(3,{"titles":["A"],"rendering":info("complete",page_url=SEED+"3")}),
              task(4,{"titles":["A"],"rendering":info("fallback",blocked_resources=[old],
                   capture={"reason":"document_url_changed","final_url":SEED+"next"},events_truncated=True)}),
              task(5,{}),task(6,{},http_status=404,reason="http_response")]
        db.executemany("INSERT INTO task VALUES(?,?,?,?,?,?,?)",[
            tuple(x[k] for k in ("id","kind","url","state","http_status","reason"))+(json.dumps(x["observation"]),)
            for x in rows])
        db.commit();db.execute("PRAGMA query_only=ON")
        r=summarize(db)
        self.assertEqual(r["html_pages"],5)
        self.assertEqual(r["scanned_pages"],5);self.assertTrue(r["scan_complete"])
        self.assertEqual(r["status_counts"],{"partial":2,"complete":1,"fallback":1,"unrecorded":1})
        self.assertEqual(r["top_blocked"][0]["pages"],2)
        self.assertEqual(r["blocked_type_pages"]["script"],2)
        self.assertEqual(r["blocked_scope_pages"]["outside_origin"],2)
        self.assertEqual(r["log_counts"]["legacy_ambiguous"],1)
        self.assertEqual(r["capture_address_counts"],{"verified_same_url":3,"unavailable":1,"unknown":1})
        self.assertEqual(r["fallback_reasons"]["document_url_changed"],1)
        self.assertEqual(r["partial_fields"]["titles"]["relation"],{"same":1,"different":1})
        self.assertEqual(r["navigation_frame_pages"],{"unknown":1})
        capped=summarize(db,max_pages=2,identity_limit=1)
        self.assertFalse(capped["scan_complete"]);self.assertEqual(capped["scanned_pages"],2)
        self.assertTrue(capped["resource_identity_limit_reached"])
        self.assertEqual(capped["top_blocked"][0]["pages"],2)

    def test_parent_rejects_wrong_capture_and_missing_log_never_passes(self):
        c=SimpleNamespace(profile=Profile(SEED,rendering="javascript",lease_seconds=90),
                          origin=("https","fixture.test",443),render_policy=lambda *args:object())
        claim=Claim(1,"page",SEED,1,"fixture")
        response=Response(200,b"<title>Source</title>",HTML)
        result={"rendered_html":"<title>DOM</title>","capture":{"reason":"captured","final_url":SEED},
                "blocked_resources":[],"errors":[],"discovered_resources":[],"events_truncated":False,
                "event_log_version":2}
        def call(value):
            return render_page(c,claim,response,lambda *args,**kwargs: self.fail("unexpected fetch"),
                        deadline_seconds=5,max_requests=5,
                        renderer=lambda *args,**kwargs:(value,"",[],[],False,1))[0]
        good=call(result)
        self.assertEqual(good.render_info["status"],"complete")
        bad=call({**result,"capture":{"reason":"document_url_changed","final_url":SEED+"other"}})
        self.assertIsNone(bad.rendered_html)
        self.assertEqual(bad.render_info["reason"],"document_url_changed")
        blocked=call({**result,"capture":{"reason":"document_navigation_blocked","final_url":SEED},
            "blocked_resources":[{"type":"document","url":SEED+"next","navigation_frame":"main"}]})
        self.assertIsNone(blocked.rendered_html)
        self.assertEqual(blocked.render_info["reason"],"document_navigation_blocked")
        self.assertEqual(blocked.body,response.body)
        mismatch=call({**result,"capture":{"reason":"captured","final_url":SEED+"other"}})
        self.assertEqual(mismatch.render_info["reason"],"document_capture_unverified")
        incomplete=call({k:v for k,v in result.items() if k!="errors"})
        self.assertEqual(incomplete.render_info["status"],"partial")
        self.assertIsNone(incomplete.render_info["errors"])
        self.assertTrue(incomplete.render_info["diagnostics_incomplete"])


if __name__=="__main__":unittest.main()
