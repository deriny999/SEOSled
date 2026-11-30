"""Rule semantics, workflow, historical comparison and safe export regressions."""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from audit import audit_report
from crawler import Crawl,Profile,Response
from findings import RULES,PASS,FAIL,UNKNOWN,NA,NOT_RUN,collect,compare_findings
from professional_exports import public_summary,safe_cell
from workspace_app.backup import create_backup,restore_backup
from workspace_app.catalog import Workspace,sha256
from workspace_app.findings_store import results,groups,decision,recheck,delta_page,index_path,open_index,issue_overview,link_target_review
from workspace_app.worker import process_one
from test_workspace import factory,SEED,HTML,OPTIONS


def fixture(directory, variant="bad", *, list_mode=False, quick=False):
    profile=Profile(SEED,request_interval=0,mode="list" if list_mode else "spider",
                    entry_urls=("/item",) if list_mode else ())
    with Crawl(directory/"crawl.sqlite",profile) as crawl:
        now=0
        while True:
            claim,due=crawl.claim(now)
            if claim is None:
                if due is None:break
                now=due;continue
            if claim.kind=="robots":response=Response(404)
            elif claim.url==SEED:
                response=Response(200,b'<title>Root</title><a href="/item">Item</a><a href="/gone">Gone</a>',HTML)
            elif claim.url.endswith("/gone"):
                response=Response(404 if variant=="bad" else 200,b"<title>OK</title>",HTML)
            elif variant=="bad":
                response=Response(200,b'<meta name="googlebot" content="noindex"><link rel="canonical" href="/item"><h1>Item</h1>',HTML)
            elif variant=="unavailable":
                response=Response(200,headers=HTML,error="response_too_large",retryable=False)
            else:
                response=Response(200,b'<title>Item</title><link rel="canonical" href="/item"><h1>Item</h1>',HTML)
            crawl.finish(claim,response,now)
        return crawl.report()


def by_key(rows,rule,url,target=None,discriminator=None):
    return next(r for r in rows.values() if (r["rule_id"],r["url"],r["target"],r["discriminator"])==(rule,url,target,discriminator))


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
    def report(self,name,*args,**kwargs):
        folder=self.folder/name;folder.mkdir()
        return fixture(folder,*args,**kwargs)

    def test_states_evidence_and_scoped_directives(self):
        report=self.report("one")
        analysis=audit_report(report,profile="quick")
        rows=collect(report,analysis)
        self.assertGreaterEqual(len(RULES),30)
        self.assertEqual(by_key(rows,"meta.title.missing",SEED+"item")["status"],FAIL)
        self.assertEqual(by_key(rows,"meta.title.empty",SEED+"item")["status"],NA)
        self.assertEqual(by_key(rows,"meta.title.missing",SEED+"gone")["status"],NA)
        self.assertEqual(by_key(rows,"index.noindex",SEED+"item",discriminator="googlebot")["status"],FAIL)
        self.assertEqual(by_key(rows,"index.noindex",SEED+"item",discriminator="*")["status"],PASS)
        self.assertEqual(by_key(rows,"link.target",SEED,SEED+"gone")["status"],FAIL)
        self.assertEqual(by_key(rows,"link.target",SEED,SEED+"gone")["evidence"]["http_status"],404)
        self.assertEqual(by_key(rows,"markup.jsonld",SEED+"item")["status"],NOT_RUN)
        self.assertEqual(by_key(rows,"dup.similar",SEED+"item")["status"],NOT_RUN)
        self.assertEqual(by_key(rows,"canonical.target",SEED+"item",SEED+"item")["status"],FAIL)

    def test_resolution_requires_observation_and_not_just_absence(self):
        before=self.report("before")
        after=self.report("after","good")
        partial=self.report("partial","good",list_mode=True)
        failed=self.report("failed","unavailable",list_mode=True)
        rows=lambda r:collect(r,audit_report(r))
        old=rows(before)
        title=by_key(old,"meta.title.missing",SEED+"item")["id"]
        link=by_key(old,"link.target",SEED,SEED+"gone")["id"]
        for r,expected_title,expected_link in [(after,"resolved","resolved"),(partial,"resolved","not_rechecked"),(failed,"not_rechecked","not_rechecked")]:
            delta=compare_findings(before,r,old,rows(r),comparable_global=r is after)
            by_id={x["id"]:x for x in delta["items"]}
            self.assertEqual(by_id[title]["status"],expected_title)
            self.assertEqual(by_id[link]["status"],expected_link)
        # An unobserved target must not be considered repaired just because
        # the source still contains the link.
        alt=dict(after,profile={**after["profile"],"product_token":"OtherCrawler"})
        delta=compare_findings(before,alt,old,rows(alt))
        self.assertEqual(next(x for x in delta["items"] if x["id"]==title)["status"],"not_rechecked")
        # A different JavaScript strategy cannot resolve a former finding.
        before_js=dict(before,profile={**before["profile"],"rendering":"javascript","render_strategy":"full"})
        after_js=dict(after,profile={**after["profile"],"rendering":"javascript","render_strategy":"adaptive"})
        delta=compare_findings(before_js,after_js,old,rows(after_js))
        self.assertEqual(next(x for x in delta["items"] if x["id"]==title)["status"],"not_rechecked")

    def test_removed_link_confirmed_and_no_false_pass_for_legacy_fields(self):
        before=self.report("before")
        after=self.report("after","good")
        after["links"]=[x for x in after["links"] if x["source"]!=SEED or x["target"]!=SEED+"gone"]
        after["tasks"]=[x for x in after["tasks"] if x["url"]!=SEED+"gone"]
        old=collect(before,audit_report(before));new=collect(after,audit_report(after))
        identifier=by_key(old,"link.target",SEED,SEED+"gone")["id"]
        delta=compare_findings(before,after,old,new)
        self.assertEqual(next(x for x in delta["items"] if x["id"]==identifier)["reason"],"relation_removed_from_observed_html")
        for task in after["tasks"]:
            if task["url"]==SEED+"item":
                task["observation"].pop("titles",None)
        rows=collect(after,audit_report(after))
        self.assertEqual(by_key(rows,"meta.title.missing",SEED+"item")["status"],UNKNOWN)

    def test_global_duplicate_not_resolved_by_list_mode(self):
        before=self.report("before","good")
        for task in before["tasks"]:
            if task["url"] in {SEED,SEED+"item"}:
                task["observation"]["titles"]=["Same"]
                task["observation"]["title"]="Same"
        after=self.report("after","good",list_mode=True)
        old=collect(before,audit_report(before));new=collect(after,audit_report(after))
        old_row=by_key(old,"dup.title",SEED+"item")
        self.assertEqual(old_row["status"],FAIL)
        self.assertEqual(by_key(new,"dup.title",SEED+"item")["status"],UNKNOWN)
        delta=compare_findings(before,after,old,new)
        self.assertEqual(next(x for x in delta["items"] if x["id"]==old_row["id"])["status"],"not_rechecked")


class AnalyticsWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.ws=Workspace(self.folder/"data")
        self.project=self.ws.create_project("PRIVATE-PROJECT-SECRET")
        self.site=self.ws.create_site(self.project["id"],"PRIVATE-SITE-SECRET",SEED,OPTIONS)
    def drain(self,fetch_factory=None):
        for _ in range(20):
            if not process_one(self.ws,fetch_factory=fetch_factory or factory()):
                return
        self.fail("job did not drain")
    def run_site(self,variant=0):
        row=self.ws.create_run(self.site["id"])
        self.drain(factory(variant))
        row=self.ws.run_detail(row["id"])
        self.assertEqual(row["state"],"finished")
        a=row["analyses"][0];self.assertEqual(a["state"],"ready",a.get("error"))
        return row,a

    def test_unknown_link_targets_review_is_bounded_and_read_only(self):
        run=self.ws.create_run(self.site["id"],{**self.site["defaults"],"mode":"list",
            "entry_urls":[SEED],"probe_sitemap":False,"canonical_targets":False})
        self.drain(factory())
        run=self.ws.run_detail(run["id"])
        a=run["analyses"][0]
        index=self.ws.analysis_dir(a)/"findings.sqlite"
        frozen=sha256(index)
        result=link_target_review(self.ws,a["id"])
        self.assertEqual(result["targets"],[{"url":SEED+"item","pairs":1},{"url":SEED+"missing","pairs":1}])
        self.assertFalse(result["truncated"])
        limited=link_target_review(self.ws,a["id"],limit=1)
        self.assertTrue(limited["truncated"])
        self.assertEqual(len(limited["targets"]),1)
        with self.assertRaises(ValueError):link_target_review(self.ws,a["id"],limit=501)
        self.assertEqual(sha256(index),frozen)
        self.assertEqual(len(self.ws.runs(self.site["id"])["runs"]),1)

    def test_workflow_recheck_and_regression_history(self):
        old,a=self.run_site(0)
        checksum=sha256(self.ws.snapshot(old))
        matches=results(self.ws,a["id"],rule_id="link.target")["items"]
        broken=next(r for r in matches if r["target"]==SEED+"missing")
        self.assertEqual(broken["evidence"]["http_status"],404)
        self.assertEqual(groups(self.ws,a["id"],rule_id="link.target")["items"][0]["findings"],1)
        with self.assertRaises(ValueError):
            decision(self.ws,a["id"],broken["id"],"excluded","")
        decision(self.ws,a["id"],broken["id"],"excluded","PRIVATE-NOTE-SECRET")
        again=results(self.ws,a["id"],rule_id="link.target")["items"][0]
        self.assertEqual(again["status"],FAIL)
        self.assertEqual(again["workflow"]["state"],"excluded")
        request=uuid4().hex
        check=recheck(self.ws,a["id"],[broken["id"]],[],request)
        self.assertEqual(check["config"]["mode"],"list")
        self.assertEqual(set(check["config"]["entry_urls"]),{SEED,SEED+"missing"})
        self.assertEqual(recheck(self.ws,a["id"],[broken["id"]],[],request)["id"],check["id"])
        self.drain(factory(1))
        detail=self.ws.run_detail(check["id"])
        self.assertEqual(detail["recheck_plan"]["finding_ids"],[broken["id"]])
        c=self.ws.queue_comparison(old["id"],check["id"]);self.drain()
        self.assertEqual(self.ws.get("comparison",c["id"])["state"],"ready")
        self.assertTrue(any(r["id"]==broken["id"] for r in delta_page(self.ws,c["id"],status="resolved")["items"]))
        # A third observation after the PASS produces a regression. The first
        # run remains immutable and workflow decisions still do not hide facts.
        third,a3=self.run_site(0)
        c=self.ws.queue_comparison(check["id"],third["id"]);self.drain()
        self.assertTrue(any(r["id"]==broken["id"] for r in delta_page(self.ws,c["id"],status="regression")["items"]))
        self.assertEqual(sha256(self.ws.snapshot(old)),checksum)
        self.assertEqual(results(self.ws,a3["id"],rule_id="link.target")["items"][0]["workflow"]["state"],"excluded")

    def test_issue_overview_workflow_filter_and_version_isolation(self):
        run,a=self.run_site()
        index=self.ws.analysis_dir(a)/"findings.sqlite"
        index_hash=sha256(index)
        snapshot_hash=sha256(self.ws.snapshot(run))
        first=issue_overview(self.ws,a["id"])
        total=a["summary"]["findings"]["counts"]["FAIL"]
        self.assertGreater(total,0)
        self.assertEqual(first["total_fail"],total)
        self.assertEqual(first["counts"],{"open":total,"in_progress":0,"accepted":0,"excluded":0})
        broken=next(r for r in results(self.ws,a["id"],rule_id="link.target")["items"]
                    if r["target"]==SEED+"missing")
        self.assertEqual(broken["status"],FAIL)
        decision(self.ws,a["id"],broken["id"],"in_progress","fixture work")
        current=issue_overview(self.ws,a["id"])
        self.assertEqual(current["counts"]["in_progress"],1)
        self.assertEqual(current["actionable"],total)
        decision(self.ws,a["id"],broken["id"],"excluded","fixture exception")
        current=issue_overview(self.ws,a["id"])
        self.assertEqual(current["counts"]["excluded"],1)
        self.assertEqual(current["actionable"],total-1)
        self.assertEqual(current["total_fail"],total)
        rows=results(self.ws,a["id"],category="links",workflow_state="excluded")["items"]
        self.assertEqual([r["id"] for r in rows],[broken["id"]])
        self.assertEqual(rows[0]["status"],FAIL)
        self.assertEqual(rows[0]["workflow"]["note"],"fixture exception")
        self.assertFalse(results(self.ws,a["id"],rule_id="link.target",workflow_state="open")["items"])
        self.assertTrue(all(r["rule_id"].startswith("link.") for r in groups(self.ws,a["id"],category="links")["items"]))
        with self.assertRaises(ValueError):
            results(self.ws,a["id"],status="UNKNOWN",workflow_state="open")
        with self.assertRaises(ValueError):
            results(self.ws,a["id"],category="bad")
        with self.assertRaises(ValueError):
            groups(self.ws,a["id"],category="bad")
        other=self.ws.create_site(self.project["id"],"Other fixture",SEED,OPTIONS)
        with self.ws.write() as db:
            db.execute("UPDATE finding_workflow SET rule_version=rule_version+1 WHERE site_id=? AND finding_id=?",
                       (self.site["id"],broken["id"]))
            db.execute("INSERT INTO finding_workflow VALUES(?,?,?,?,?,?)",
                       (other["id"],broken["id"],broken["rule_version"],"accepted","other site",0))
        self.assertEqual(issue_overview(self.ws,a["id"])["counts"]["open"],total)
        self.assertEqual(results(self.ws,a["id"],rule_id="link.target")["items"][0]["workflow"]["state"],"open")
        self.assertEqual(sha256(index),index_hash)
        self.assertEqual(sha256(self.ws.snapshot(run)),snapshot_hash)

    def test_exports_redaction_backup_and_catalog_migration(self):
        row,a=self.run_site(0)
        directory=self.ws.analysis_dir(a)
        manifest=a["summary"]["exports"]
        self.assertEqual(manifest["findings.csv"]["state"],"ready")
        self.assertEqual(manifest["developer.csv"]["state"],"ready")
        text=(directory/"share.json").read_text(encoding="utf-8")
        self.assertNotIn("fixture.test",text)
        self.assertNotIn("PRIVATE-",text)
        self.assertNotIn(row["id"],text)
        self.assertNotIn(a["id"],text)
        self.assertIn(SEED,(directory/"findings.csv").read_text(encoding="utf-8-sig"))
        if importlib.util.find_spec("openpyxl"):
            import openpyxl
            self.assertEqual(manifest["analysis.xlsx"]["state"],"ready",manifest["analysis.xlsx"])
            wb=openpyxl.load_workbook(directory/"analysis.xlsx",read_only=True)
            try:self.assertEqual(wb.sheetnames,["Сводка","Покрытие правил","Задачи разработчику","Находки"])
            finally:wb.close()
            wb=openpyxl.load_workbook(directory/"share.xlsx",read_only=True)
            try:
                all_text="\n".join(str(v) for sheet in wb for r in sheet.iter_rows(values_only=True) for v in r)
                self.assertNotIn("fixture.test",all_text);self.assertNotIn("PRIVATE-",all_text)
                self.assertEqual(len(wb.sheetnames),2)
            finally:wb.close()
        if importlib.util.find_spec("reportlab"):
            self.assertEqual(manifest["client.pdf"]["state"],"ready",manifest["client.pdf"])
            self.assertTrue((directory/"client.pdf").read_bytes().startswith(b"%PDF"))
        result=create_backup(self.ws)
        restored=Workspace(restore_backup(self.ws.root/"backups"/result["name"],self.folder/"restored"),create=False)
        self.assertEqual(results(restored,a["id"],rule_id="link.target")["items"][0]["status"],FAIL)
        self.assertEqual(restored.get("analysis",a["id"])["summary"]["findings"],a["summary"]["findings"])
        # Simulate old catalog schema in isolated fixture, then migrate forward.
        older=Workspace(self.folder/"old")
        p=older.create_project("Old")
        with older.write() as db:
            for table in ("finding_workflow_event","finding_workflow","recheck_plan"):
                db.execute("DROP TABLE "+table)
            db.execute("PRAGMA user_version=1")
        migrated=Workspace(older.root,create=False)
        self.assertEqual(migrated.get("project",p["id"])["name"],"Old")
        with migrated.read() as db:self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],2)

    def test_spreadsheet_safety_and_public_allowlist(self):
        for text in ("=HYPERLINK(\"https://fixture.test\")","+cmd","-a","@a","\t=1"):
            self.assertTrue(safe_cell(text).startswith("'"))
        summary={"ruleset_version":1,"affected_urls":2,"groups":1,"counts":{"FAIL":2},
                 "severity":{"high":2},"by_rule":{"http.page":{"FAIL":2},"private-url":{"FAIL":999}},
                 "private":"SECRET"}
        out=json.dumps(public_summary(summary,{"complete":True,"scope_mode":"SECRET","html_pages":5,"reasons":["SECRET"]}))
        self.assertNotIn("SECRET",out)
        self.assertNotIn("private-url",out)


if __name__=="__main__":
    unittest.main()
