"""Unsafe reference evidence and ambiguous canonical placement."""
import csv,io,json,tempfile,time,unittest
from contextlib import contextmanager
from pathlib import Path
from crawler import Claim,Crawl,Profile,Response,inspect_response,origin
from crawl_runner import run_crawl
from html_source import decode_attribute
from seo_evidence import canonical_placement_uncertain
from url_resolution import normalize_retrieval_url,resolve_reference,visible_controls
from audit import audit_report
from findings import collect,UNKNOWN,FAIL,PASS
from site_audit import _indexability
from professional_exports import safe_cell,_csv_cell
from report_export import _cell
from test_findings import by_key
from workspace_app.catalog import Workspace,sha256
from workspace_app.worker import process_one
from workspace_app.findings_store import results
from test_workspace import OPTIONS

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}

def inspect(text):
    return inspect_response(Claim(1,"page",SEED,1,"fixture"),Response(200,text.encode("utf-8"),HTML),resources=True)

class ReferenceEvidenceTests(unittest.TestCase):
    def test_numeric_control_references_preserved_and_never_rewritten(self):
        for code in (1,8,9,10,11,12,13,31,127):
            with self.subTest(code=code):
                self.assertEqual(decode_attribute(f"&#{code};"),chr(code))
                self.assertEqual(decode_attribute(f"&#x{code:x};"),chr(code))
                raw="/a"+chr(code)+"b"
                self.assertEqual(resolve_reference(SEED,raw),raw)
                self.assertIsNone(origin(SEED+raw))
                self.assertEqual(normalize_retrieval_url(SEED+raw),SEED+raw)
        self.assertEqual(decode_attribute("&#0;"),"\ufffd")
        self.assertEqual(decode_attribute("&#x80;"),"\u20ac")
        self.assertEqual(decode_attribute("&amp;#8;"),"&#8;")
        self.assertEqual(resolve_reference(SEED," /safe " ),SEED+"safe")
        self.assertEqual(resolve_reference(SEED,"/a%08b"),SEED+"a%08b")

    def test_unsafe_references_remain_evidence_not_fetch_targets(self):
        o=inspect('<head><link rel="canonical" href="/bad&#8;canonical"><link rel="alternate" hreflang="en" href="/bad&#10;alt"></head><body><a href="/a&#8;b">Bad</a><a href="https://fixture.test/a&#9;b">Bad2</a><img src="&#8;/asset.png"><a href="/ab">Valid</a></body>')
        self.assertEqual(o.reason,"html")
        links=[r for r in o.references if r.relation=="link"]
        self.assertEqual([r.raw for r in links],["/a\x08b","https://fixture.test/a\tb","/ab"])
        self.assertEqual([r.context.get("unsafe_reference") for r in links],["control_character","control_character",None])
        self.assertTrue(all(origin(r.target) is None for r in links[:2]))
        self.assertFalse(any(r.relation=="resource" for r in o.references))
        evidence=o.data["canonical_evidence"][0]
        self.assertIn("canonical_unsafe_reference",evidence["issues"])
        self.assertIsNone(origin(evidence["target"]))
        self.assertIsNone(o.data["markup"]["hreflang"][0]["target"])

    def test_head_noscript_conflict_is_unknown_not_false_missing_or_invalid(self):
        body='<html><head><noscript><img src="/pixel.png"></noscript><link rel="canonical" href="/other"></head><body><h1>Title</h1><a href="/valid">Valid</a></body></html>'
        o=inspect(body)
        self.assertTrue(canonical_placement_uncertain(o.data))
        self.assertEqual(o.data["canonical"],[])
        self.assertEqual(o.data["canonical_evidence"][0]["placement"],"head_uncertain")
        self.assertEqual([r.relation for r in o.references if r.relation.startswith("canonical")],["canonical_uncertain"])
        self.assertFalse(canonical_placement_uncertain(inspect('<head><noscript> \n<link rel="stylesheet" href="/style.css"></noscript><link rel="canonical" href="/other"></head>').data))
        self.assertTrue(canonical_placement_uncertain(inspect('<head><noscript>Non-space text</noscript><link rel="canonical" href="/other"></head>').data))
        self.assertTrue(canonical_placement_uncertain(inspect('<head><noscript><link rel="canonical" href="/other"></noscript></head>').data))
        self.assertFalse(canonical_placement_uncertain(inspect('<head><link rel="canonical" href="/good"></head><body><noscript><img src="/p"></noscript></body>').data))
        calls=[]
        def fetch(c,**kw):
            calls.append(c.url)
            if c.kind=="robots":return Response(404)
            return Response(200,(body if c.url==SEED else "<title>Valid</title>").encode(),HTML)
        with tempfile.TemporaryDirectory() as d:
            with Crawl(Path(d)/"crawl.sqlite",Profile(SEED,request_interval=0,canonical_targets=True)) as c:
                run_crawl(c,fetch,max_requests=20,deadline=time.monotonic()+15)
                report=c.report()
        self.assertNotIn(SEED+"other",calls)
        task=next(t for t in report["tasks"] if t["url"]==SEED)
        self.assertEqual(_indexability(SEED,task)["status"],"unknown")
        rows=collect(report,audit_report(report))
        for rule in ("canonical.missing","canonical.invalid","canonical.conflict","canonical.cycle"):
            self.assertEqual(by_key(rows,rule,SEED)["status"],UNKNOWN,rule)

    def test_raw_controls_survive_sqlite_json_and_safe_exports(self):
        for writer in (safe_cell,_csv_cell,_cell):
            self.assertEqual(writer("a\x08b"),r"a\u0008b")
            self.assertTrue(writer("=1+1").startswith("'"))
        with tempfile.TemporaryDirectory() as d:
            ws=Workspace(Path(d)/"data")
            project=ws.create_project("Control reference fixture")
            site=ws.create_site(project["id"],"Fixture",SEED,{**OPTIONS,"analysis_profile":"deep","canonical_targets":True})
            calls=[]
            @contextmanager
            def factory(run,site):
                def fetch(c,**kw):
                    calls.append(c.url)
                    if c.kind=="robots":return Response(404)
                    body=b'<head><title>Title</title><link rel="canonical" href="/bad&#8;target"></head><body><h1>Title</h1><a href="/a&#8;b">Bad</a><a href="/ok">OK</a></body>' if c.url==SEED else b"<title>OK</title>"
                    return Response(200,body,HTML)
                yield fetch
            run=ws.create_run(site["id"])
            for _ in range(12):
                if not process_one(ws,fetch_factory=factory):break
            r=ws.run_detail(run["id"])
            self.assertEqual(r["state"],"finished",r.get("error"))
            self.assertEqual(set(calls),{SEED+"robots.txt",SEED,SEED+"ok"})
            report=json.loads(ws.snapshot(r).read_text(encoding="utf-8"))
            unsafe=[x for x in report["links"] if "\x08" in x["raw"]]
            self.assertEqual(len(unsafe),2);self.assertFalse(any(x["in_scope"] for x in unsafe))
            a=r["analyses"][0];self.assertEqual(a["state"],"ready",a.get("error"))
            self.assertEqual(len(a["summary"]["exports"]),6)
            self.assertTrue(all(x["state"]=="ready" for x in a["summary"]["exports"].values()))
            self.assertTrue(results(ws,a["id"],rule_id="canonical.invalid",status="FAIL")["items"])
