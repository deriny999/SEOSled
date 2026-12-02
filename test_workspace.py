"""Workspace integration tests. All crawl responses are synthetic."""
import importlib.util
import json
import sqlite3
import tempfile
import threading
import time
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from crawler import Crawl, Response
from demo import run as demo
from workspace_app.artifacts import import_snapshot, page_analysis
from workspace_app.backup import create_backup, restore_backup
from workspace_app.catalog import Workspace, sha256
from workspace_app.config import make_config, profile_for
from workspace_app.locks import BusyError
from workspace_app.worker import Scheduler, _claim_job, process_one

SEED="https://fixture.test/"
HTML={"content-type":"text/html"}
OPTIONS={"probe_sitemap":False,"request_interval":0.1,"analysis_profile":"quick"}


def factory(variant=0, callback=None):
    @contextmanager
    def make(run,site):
        def fetch(claim,**_kwargs):
            if callback:
                callback(run,claim)
            if claim.kind=="robots":
                return Response(404)
            if claim.url==site["seed"]:
                return Response(200,b'<title>Home</title><a href="/item">Item</a><a href="/missing">Missing</a>',HTML)
            if claim.url.endswith("/item"):
                return Response(200,f"<title>Item {variant}</title><h1>Item</h1>".encode(),HTML)
            if variant:
                return Response(200,b"<title>Recovered</title>",HTML)
            return Response(404)
        yield fetch
    return make


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.ws=Workspace(self.folder/"data")
        self.project=self.ws.create_project("Fixture project")
        self.site=self.ws.create_site(self.project["id"],"Main",SEED,OPTIONS)

    def enqueue(self,**options):
        return self.ws.create_run(self.site["id"],{**self.site["defaults"],**options})

    def drain(self,fetch_factory=None,max_jobs=30):
        for _ in range(max_jobs):
            if not process_one(self.ws,fetch_factory=fetch_factory or factory()):
                return
        self.fail("scheduler did not drain")

    def test_previous_engine_queue_is_preserved_not_executed(self):
        from workspace_app.config import ENGINE_VERSION
        old=self.enqueue(max_requests=2)
        self.assertTrue(process_one(self.ws,fetch_factory=factory()))
        old=self.ws.run_detail(old["id"])
        self.assertEqual(old["state"],"paused")
        pending=self.enqueue()
        with self.ws.write() as db:
            db.execute("UPDATE run SET engine_version='previous-fixture-engine' WHERE id IN (?,?)",(old["id"],pending["id"]))
        path=self.ws.run_dir(old)/"crawl.sqlite"
        frozen=sha256(path)
        self.assertFalse(self.ws.has_work())
        self.assertFalse(process_one(self.ws,fetch_factory=lambda *a:self.fail("old queue executed")))
        self.assertTrue(self.ws.run_detail(old["id"])["engine_blocked"])
        self.assertTrue(all(r["engine_blocked"] for r in self.ws.jobs()["runs"]))
        for action in ("resume","finish"):
            with self.assertRaisesRegex(ValueError,"engine version differs"):
                self.ws.control(old["id"],action)
        self.assertEqual(self.ws.get("run",pending["id"])["state"],"queued")
        self.assertEqual(sha256(path),frozen)
        replacement=self.ws.create_run(self.site["id"],{**old["config"],"max_requests":100},parent_id=old["id"])
        self.drain()
        self.assertEqual(self.ws.get("run",replacement["id"])["state"],"finished")
        self.assertEqual(self.ws.get("run",replacement["id"])["engine_version"],ENGINE_VERSION)
        self.assertEqual(self.ws.get("run",old["id"])["state"],"paused")
        self.assertEqual(sha256(path),frozen)
        # An older queued derived job must not block a new-engine job or
        # be overwritten by it.
        ready=self.ws.run_detail(replacement["id"])
        a=ready["analyses"][0]
        with self.ws.write() as db:
            db.execute("UPDATE analysis SET state='queued',engine_version='previous-fixture-engine' WHERE id=?",(a["id"],))
        self.assertFalse(self.ws.has_work())
        self.assertTrue(self.ws.jobs()["analyses"][0]["engine_blocked"])
        new=self.ws.queue_analysis(ready["id"],a["profile"])
        self.assertNotEqual(new["id"],a["id"])
        self.drain()
        self.assertEqual(self.ws.get("analysis",new["id"])["state"],"ready")
        self.assertEqual(self.ws.get("analysis",a["id"])["state"],"queued")
        self.assertFalse(self.ws.has_work())

    def test_five_projects_history_isolation_and_comparison(self):
        sites=[self.site]
        for number in range(1,5):
            p=self.ws.create_project("Fixture "+str(number))
            sites.append(self.ws.create_site(p["id"],"Main",f"https://fixture-{number}.test/",OPTIONS))
        second_site=self.ws.create_site(self.project["id"],"Second","https://secondary.test/",OPTIONS)
        self.assertEqual(len(self.ws.projects()),5)
        self.assertEqual(len(self.ws.projects()[0]["sites"])+sum(len(p["sites"]) for p in self.ws.projects()[1:]),6)
        initial=[self.ws.create_run(s["id"]) for s in sites]
        self.drain()
        self.assertTrue(all(self.ws.get("run",r["id"])["state"]=="finished" for r in initial))
        first=self.ws.get("run",initial[0]["id"])
        digest=first["snapshot_sha256"]
        repeat=self.ws.create_run(self.site["id"],parent_id=first["id"])
        self.drain(factory(1))
        self.assertEqual(sha256(self.ws.snapshot(first)),digest)
        second=self.ws.get("run",repeat["id"])
        self.assertNotEqual(second["snapshot_sha256"],digest)
        with self.assertRaisesRegex(ValueError,"same site"):
            self.ws.queue_comparison(initial[1]["id"],repeat["id"])
        comparison=self.ws.queue_comparison(first["id"],second["id"])
        self.drain()
        saved=self.ws.get("comparison",comparison["id"])
        self.assertEqual(saved["state"],"ready")
        self.assertGreaterEqual(saved["summary"]["changed"],2)
        self.assertEqual(self.ws.queue_comparison(first["id"],second["id"])["id"],saved["id"])
        reopened=Workspace(self.ws.root,create=False)
        self.assertEqual(len(reopened.runs(self.site["id"])["runs"]),2)
        self.assertEqual(len(reopened.projects()),5)
        detail=reopened.run_detail(second["id"])
        analysis=detail["analyses"][0]
        self.assertEqual(analysis["state"],"ready")
        self.assertEqual(analysis["summary"]["pages"],3)
        self.assertEqual(page_analysis(reopened,analysis["id"],SEED+"item")["seo"]["title"],"Item 1")
        deep=reopened.queue_analysis(second["id"],"deep")
        self.drain()
        self.assertEqual(reopened.get("analysis",deep["id"])["state"],"ready")
        self.assertEqual(sha256(reopened.snapshot(first)),digest)
        self.assertEqual(len(reopened.run_detail(second["id"])["analyses"]),2)

    def test_idempotency_frozen_defaults_and_queue_priority(self):
        from uuid import uuid4
        identifier=uuid4().hex
        first=self.ws.create_run(self.site["id"],request_id=identifier)
        self.assertEqual(self.ws.create_run(self.site["id"],request_id=identifier)["id"],first["id"])
        with self.assertRaisesRegex(ValueError,"different settings"):
            self.ws.create_run(self.site["id"],{**OPTIONS,"max_discovered":100},request_id=identifier)
        self.ws.save_defaults(self.site["id"],{**OPTIONS,"max_discovered":100})
        second=self.ws.create_run(self.site["id"])
        self.assertNotEqual(first["config"]["max_discovered"],second["config"]["max_discovered"])
        self.ws.control(second["id"],"prioritize")
        seen=[]
        self.drain(factory(callback=lambda r,c:seen.append(r["id"])))
        self.assertEqual(seen[0],second["id"])
        self.assertEqual(self.ws.get("run",first["id"])["config"],first["config"])

    def test_pause_resume_sessions_and_operator_finish(self):
        run=self.enqueue()
        def pause(r,c):
            if c.kind=="page" and c.url==SEED:
                self.ws.control(r["id"],"pause")
        process_one(self.ws,fetch_factory=factory(callback=pause))
        paused=self.ws.run_detail(run["id"])
        self.assertEqual(paused["state"],"paused")
        self.assertGreater(paused["progress"]["pending_tasks"],0)
        self.assertEqual(paused["progress"]["counts"]["leased"],0)
        self.assertFalse((self.ws.run_dir(run)/"snapshot.json").exists())
        self.ws.control(run["id"],"resume",{"max_discovered":26000,"request_interval":0.1})
        self.drain()
        finished=self.ws.run_detail(run["id"])
        self.assertEqual(finished["state"],"finished")
        self.assertEqual(len(finished["sessions"]),2)
        self.assertEqual(finished["sessions"][0]["requests_end"],finished["sessions"][1]["requests_start"])
        self.assertEqual(finished["config"]["max_discovered"],26000)
        with self.assertRaisesRegex(ValueError,"not allowed"):
            self.ws.control(run["id"],"resume")
        stopped=self.enqueue(max_requests=1)
        process_one(self.ws,fetch_factory=factory())
        self.assertEqual(self.ws.get("run",stopped["id"])["state"],"paused")
        self.ws.control(stopped["id"],"finish")
        self.drain()
        result=self.ws.run_detail(stopped["id"])
        self.assertEqual(result["state"],"stopped")
        self.assertFalse(result["coverage"]["complete"])
        self.assertIn("operator_finished",result["coverage"]["reasons"])

    def test_abandoned_lease_recovery_does_not_create_second_run(self):
        run=self.enqueue()
        self.assertEqual(_claim_job(self.ws)[1],run["id"])
        directory=self.ws.run_dir(run)
        directory.mkdir(parents=True)
        with Crawl(directory/"crawl.sqlite",profile_for(SEED,run["config"])) as crawl:
            claim,_=crawl.claim(time.time()-1000)
            self.assertIsNotNone(claim)
        self.assertFalse(process_one(self.ws,fetch_factory=factory()))
        self.assertEqual(self.ws.get("run",run["id"])["state"],"interrupted")
        self.ws.control(run["id"],"resume")
        self.drain()
        self.assertEqual(self.ws.get("run",run["id"])["state"],"finished")
        self.assertEqual(len(self.ws.runs(self.site["id"])["runs"]),1)

    def test_real_worker_crash_backup_restore_and_resume(self):
        import subprocess,sys
        from dataclasses import replace
        from crawl_status import read_progress
        from workspace_app import worker
        # A short lease is ONLY for this synthetic regression; the real
        # workspace configuration keeps its normal timeout-derived lease.
        run=self.enqueue(concurrency=4)
        child_script="""
import os,sys
from dataclasses import replace
from pathlib import Path
from crawler import Crawl
from test_workspace import factory
from workspace_app import worker
from workspace_app.catalog import Workspace
original_profile=worker.profile_for
worker.profile_for=lambda seed,config:replace(original_profile(seed,config),lease_seconds=5)
original_finish=Crawl._apply_finish
def crash(self,claim,response,now,prepared,containers):
    original_finish(self,claim,response,now,prepared,containers)
    if claim.kind=="page":
        assert self.db.in_transaction
        os._exit(73)
Crawl._apply_finish=crash
worker.process_one(Workspace(Path(sys.argv[1]),create=False),fetch_factory=factory())
raise AssertionError("crash injection did not execute")
"""
        proc=subprocess.run([sys.executable,"-B","-c",child_script,str(self.ws.root)],
                            cwd=Path(__file__).resolve().parent,capture_output=True,
                            timeout=30)
        self.assertEqual(proc.returncode,73,proc.stderr.decode("utf-8","replace"))
        path=self.ws.run_dir(run)/"crawl.sqlite"
        self.assertEqual(self.ws.get("run",run["id"])["state"],"running")
        broken=read_progress(path)
        self.assertEqual(broken["network_attempts"],1)
        self.assertEqual(broken["counts"]["leased"],1)
        self.assertEqual(broken["dispatch_summary"],{"finished":1,"reserved":1})
        self.assertFalse(process_one(self.ws,fetch_factory=factory()))
        self.assertEqual(self.ws.get("run",run["id"])["state"],"interrupted")
        backup=create_backup(self.ws)
        restored=Workspace(restore_backup(self.ws.root/"backups"/backup["name"],self.folder/"restored"),create=False)
        self.assertEqual(restored.get("run",run["id"])["state"],"interrupted")
        self.assertEqual(read_progress(restored.run_dir(run)/"crawl.sqlite"),broken)
        restored.control(run["id"],"resume")
        normal_profile=worker.profile_for
        with patch("workspace_app.worker.profile_for",side_effect=lambda seed,config:
                   replace(normal_profile(seed,config),lease_seconds=5)):
            self.assertTrue(process_one(restored,fetch_factory=factory()))
        self.assertTrue(process_one(restored,fetch_factory=factory()))
        saved=restored.run_detail(run["id"])
        self.assertEqual(saved["state"],"finished",saved.get("error"))
        self.assertEqual(saved["analyses"][0]["state"],"ready")
        self.assertEqual(saved["progress"]["network_attempts"],4)
        self.assertEqual(saved["progress"]["dispatch_summary"],{"finished":4,"abandoned":1})
        self.assertEqual(len(saved["sessions"]),2)
        self.assertEqual(saved["sessions"][0]["reason"],"worker_interrupted")
        self.assertEqual(saved["sessions"][0]["requests_end"],saved["sessions"][1]["requests_start"])
        self.assertEqual(sha256(restored.snapshot(saved)),saved["snapshot_sha256"])
        self.assertEqual(self.ws.get("run",run["id"])["state"],"interrupted")
        self.assertFalse((self.ws.run_dir(run)/"snapshot.json").exists())
        self.assertEqual(len(restored.runs(self.site["id"])["runs"]),1)

    def test_crash_between_snapshot_file_and_catalog_is_idempotently_recovered(self):
        run=self.enqueue()
        with patch("workspace_app.worker.seal_existing",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                process_one(self.ws,fetch_factory=factory())
        pending=self.ws.get("run",run["id"])
        self.assertEqual(pending["state"],"finalizing")
        path=self.ws.run_dir(run)/"snapshot.json"
        checksum=sha256(path)
        self.drain()
        saved=self.ws.run_detail(run["id"])
        self.assertEqual(saved["state"],"finished")
        self.assertEqual(saved["snapshot_sha256"],checksum)
        self.assertEqual(len(saved["analyses"]),1)
        self.assertEqual(saved["analyses"][0]["state"],"ready")

    def test_fresh_snapshot_reuses_report_and_rejects_changed_bytes(self):
        from workspace_app import artifacts
        run=self.enqueue()
        with patch("workspace_app.artifacts.load_bundle_source",side_effect=AssertionError("fresh snapshot reread")):
            self.assertTrue(process_one(self.ws,fetch_factory=factory()))
        saved=self.ws.get("run",run["id"])
        self.assertEqual(saved["state"],"finished",saved.get("error"))
        self.assertEqual(sha256(self.ws.snapshot(saved)),saved["snapshot_sha256"])
        self.drain()
        another=self.enqueue()
        original=artifacts.atomic_json
        def changed(path,data,**kwargs):
            digest=original(path,data,**kwargs)
            with path.open("ab") as stream:
                stream.write(b" ")
            return digest
        with patch("workspace_app.worker.atomic_json",side_effect=changed):
            self.assertTrue(process_one(self.ws,fetch_factory=factory()))
        rejected=self.ws.run_detail(another["id"])
        self.assertEqual(rejected["state"],"publication_error")
        self.assertIn("checksum mismatch",rejected["error"])
        self.assertFalse(rejected["analyses"])

    def test_analysis_shares_objects_and_recovers_after_bundle_publication(self):
        from workspace_app import artifacts
        run=self.enqueue()
        self.assertTrue(process_one(self.ws,fetch_factory=factory()))
        analysis=self.ws.run_detail(run["id"])["analyses"][0]
        saved={}
        original_write=artifacts.write_bundle
        original_index=artifacts._index_analysis
        def publish(report,audit,directory,**kwargs):
            saved["report"]=report;saved["audit"]=audit
            return original_write(report,audit,directory,**kwargs)
        def verify_index(workspace,analysis,directory,report,audit):
            self.assertIs(report,saved.pop("report"))
            self.assertIs(audit,saved.pop("audit"))
            return original_index(workspace,analysis,directory,report,audit)
        with patch("workspace_app.artifacts.load_bundle_source",wraps=artifacts.load_bundle_source) as load, \
             patch("workspace_app.artifacts.audit_report",wraps=artifacts.audit_report) as audit, \
             patch("workspace_app.artifacts.write_bundle",side_effect=publish), \
             patch("workspace_app.artifacts._index_analysis",side_effect=verify_index):
            self.assertTrue(process_one(self.ws))
            self.assertEqual(load.call_count,1)
            self.assertEqual(audit.call_count,1)
        first=self.ws.get("analysis",analysis["id"])
        self.assertEqual(first["state"],"ready",first.get("error"))
        frozen=sha256(self.ws.snapshot(run["id"]))
        later=self.ws.queue_analysis(run["id"],"deep")
        with patch("workspace_app.artifacts._index_analysis",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                process_one(self.ws)
        later=self.ws.get("analysis",later["id"])
        self.assertEqual(later["state"],"running")
        folder=self.ws.analysis_dir(later)
        checks={p.name:sha256(p) for p in folder.iterdir() if p.is_file()}
        self.assertIn("audit.json",checks)
        with patch("workspace_app.artifacts.audit_report",side_effect=AssertionError("audit recomputed")):
            self.assertFalse(process_one(self.ws))
        recovered=self.ws.get("analysis",later["id"])
        self.assertEqual(recovered["state"],"ready",recovered.get("error"))
        self.assertEqual({name:sha256(folder/name) for name in checks},checks)
        self.assertEqual(sha256(self.ws.snapshot(run["id"])),frozen)

    def test_analysis_rejects_changed_sealed_snapshot(self):
        run=self.enqueue()
        self.assertTrue(process_one(self.ws,fetch_factory=factory()))
        path=self.ws.snapshot(run["id"])
        with path.open("ab") as stream:
            stream.write(b" ")
        self.assertTrue(process_one(self.ws))
        analysis=self.ws.run_detail(run["id"])["analyses"][0]
        self.assertEqual(analysis["state"],"failed")
        self.assertIn("checksum mismatch",analysis["error"])
        self.assertFalse(self.ws.analysis_dir(analysis).exists())

    def test_analysis_failure_does_not_modify_snapshot_and_can_retry(self):
        run=self.enqueue()
        process_one(self.ws,fetch_factory=factory())
        digest=self.ws.get("run",run["id"])["snapshot_sha256"]
        with patch("workspace_app.worker.analyze",side_effect=RuntimeError("fixture failure")):
            process_one(self.ws,fetch_factory=factory())
        detail=self.ws.run_detail(run["id"])
        self.assertEqual(detail["state"],"finished")
        analysis=detail["analyses"][0]
        self.assertEqual(analysis["state"],"failed")
        self.assertEqual(self.ws.queue_analysis(run["id"],"quick")["id"],analysis["id"])
        self.drain()
        self.assertEqual(self.ws.get("analysis",analysis["id"])["state"],"ready")
        self.assertEqual(sha256(self.ws.snapshot(run["id"])),digest)

    def test_backup_restore_and_legacy_import(self):
        run=self.enqueue()
        self.drain()
        report=demo(self.folder/"legacy.sqlite")
        source=self.folder/"legacy.json"
        source.write_text(json.dumps(report),encoding="utf-8")
        imported=import_snapshot(self.ws,self.site["id"],source)
        self.assertEqual(imported["state"],"imported")
        self.assertTrue(self.ws.task_page(imported["id"])["tasks"])
        with self.assertRaisesRegex(ValueError,"imported"):
            self.ws.control(imported["id"],"resume")
        self.ws.queue_analysis(imported["id"],"quick")
        self.drain()
        with self.ws.worker_lock():
            with self.assertRaises(BusyError):
                create_backup(self.ws)
        backup=create_backup(self.ws)
        archive=self.ws.root/"backups"/backup["name"]
        destination=restore_backup(archive,self.folder/"restored")
        restored=Workspace(destination,create=False)
        self.assertEqual(len(restored.runs(self.site["id"])["runs"]),2)
        self.assertEqual(sha256(restored.snapshot(run["id"])),sha256(self.ws.snapshot(run["id"])))
        self.assertEqual(restored.run_detail(imported["id"])["analyses"][0]["state"],"ready")
        with self.assertRaisesRegex(ValueError,"new"):
            restore_backup(archive,destination)
        with zipfile.ZipFile(archive) as z:
            self.assertFalse(any(name.endswith(("-wal","-shm",".lock")) for name in z.namelist()))
        bad=self.folder/"bad.zip"
        with zipfile.ZipFile(bad,"w") as z:
            z.writestr("backup-manifest.json",json.dumps({"format":"seosled-workspace","schema_version":1,"files":[{"path":"../escape","size":1,"sha256":"x"}]}))
            z.writestr("../escape","x")
        with self.assertRaises(ValueError):
            restore_backup(bad,self.folder/"rejected")
        self.assertFalse((self.folder/"escape").exists())

    def test_imported_javascript_counts_completed_dependencies_and_unknown_logs(self):
        from workspace_app.artifacts import imported_progress
        report=demo(self.folder/"legacy-js.sqlite")
        report["profile"]["rendering"]="javascript"
        report["rendering"]="isolated_javascript"
        main=len(report["attempts"])
        report["render_requests"]=[
            {"finished":1.0,"http_status":200},
            {"finished":2.0,"http_status":None,"error":"timeout"},
            {"finished":3.0,"http_status":200,"reused_from":SEED+"script.js"},
            {"finished":None,"http_status":None}]
        source=self.folder/"legacy-js.json"
        source.write_text(json.dumps(report),encoding="utf-8")
        site=self.ws.create_site(self.project["id"],"Imported JS",report["profile"]["seed"])
        imported=import_snapshot(self.ws,site["id"],source)
        p=imported["progress"]
        self.assertEqual(p["network_attempts"],main+2)
        self.assertEqual(p["main_network_attempts"],main)
        self.assertEqual(p["render_network_attempts"],2)
        self.assertEqual(p["render_reused_observations"],1)
        self.assertEqual(p["render_unfinished_reservations"],1)
        self.assertEqual(p["network_attempts_scope"],"all_recorded")
        self.assertEqual(sum(p["by_kind"]["page"].values()),sum(t["kind"]=="page" for t in report["tasks"]))
        del report["render_requests"]
        p=imported_progress(report)
        self.assertEqual(p["network_attempts"],main)
        self.assertEqual(p["network_attempts_scope"],"main_only")
        self.assertIsNone(p["render_network_attempts"])
        report["render_requests"]=[{"finished":"bad"}]
        self.assertIsNone(imported_progress(report)["render_network_attempts"])
        del report["attempts"]
        self.assertEqual(imported_progress(report)["network_attempts_scope"],"unknown")
        self.assertIsNone(imported_progress(report)["network_attempts"])

    def test_archive_validation_and_read_only_filters(self):
        with self.assertRaises(ValueError):
            self.ws.create_site(self.project["id"],"Unsafe","http://127.0.0.1/")
        with self.assertRaises(ValueError):
            self.ws.create_run(self.site["id"],{**OPTIONS,"mode":"list","entry_urls":["https://outside.test/a"]})
        run=self.enqueue()
        with self.assertRaisesRegex(ValueError,"active"):
            self.ws.archive_project(self.project["id"],True)
        self.drain()
        self.ws.archive_project(self.project["id"],True)
        with self.assertRaisesRegex(ValueError,"archived"):
            self.ws.create_run(self.site["id"])
        self.assertEqual(self.ws.task_page(run["id"],query="/missing")["tasks"][0]["http_status"],404)
        self.assertEqual(self.ws.task_page(run["id"],kind="asset")["tasks"],[])
        self.ws.archive_project(self.project["id"],False)
        self.assertFalse(self.ws.get("project",self.project["id"])["archived"])

    def test_independent_page_and_asset_budgets_resume_without_loss(self):
        run=self.enqueue(resources=True,max_pages=2,max_assets=1,max_discovered=100)
        @contextmanager
        def with_assets(r,site):
            def fetch(c,**kw):
                if c.kind=="robots":return Response(404)
                if c.url==SEED:
                    return Response(200,b'<a href="/p1">P1</a><a href="/p2">P2</a><img src="/a.png"><img src="/b.png">',HTML)
                if c.kind=="asset":return Response(200,b"img",{"content-type":"image/png"})
                return Response(200,b"<title>Fixture</title>",HTML)
            yield fetch
        process_one(self.ws,fetch_factory=with_assets)
        first=self.ws.run_detail(run["id"])
        self.assertEqual(first["state"],"paused")
        self.assertEqual(first["progress"]["by_kind"]["page"]["done"],2)
        self.assertEqual(first["progress"]["by_kind"]["asset"]["done"],1)
        self.assertEqual(first["progress"]["deferred_by_kind"],{"page":1,"asset":1})
        self.ws.control(run["id"],"resume",{"max_pages":3})
        process_one(self.ws,fetch_factory=with_assets)
        middle=self.ws.run_detail(run["id"])
        self.assertEqual(middle["state"],"paused")
        self.assertEqual(middle["progress"]["deferred_by_kind"],{"asset":1})
        self.assertEqual(middle["progress"]["by_kind"]["page"]["done"],3)
        self.ws.control(run["id"],"resume",{"max_assets":None})
        self.drain(with_assets)
        final=self.ws.run_detail(run["id"])
        self.assertEqual(final["state"],"finished")
        self.assertEqual(final["progress"]["network_attempts"],6)
        self.assertEqual(len(final["sessions"]),3)
        self.assertEqual(final["progress"]["deferred_tasks"],0)

    def test_restore_holds_queued_network_work(self):
        run=self.enqueue()
        archive=create_backup(self.ws)
        restored=Workspace(restore_backup(self.ws.root/"backups"/archive["name"],self.folder/"restored-hold"),create=False)
        self.assertEqual(restored.get("run",run["id"])["state"],"paused")
        self.assertEqual(self.ws.get("run",run["id"])["state"],"queued")
        self.assertFalse(restored.has_work())

    def test_real_worker_abrupt_exit_is_recovered(self):
        import subprocess,sys
        run=self.enqueue()
        script = (
            "import os,sys,time\n"
            "from workspace_app.catalog import Workspace\n"
            "from workspace_app.worker import _claim_job\n"
            "from workspace_app.config import profile_for\n"
            "from crawler import Crawl\n"
            "w=Workspace(sys.argv[1],create=False)\n"
            "with w.worker_lock():\n"
            "  job=_claim_job(w); r=w.get('run',job[1]); s=w.get('site',r['site_id'])\n"
            "  p=w.run_dir(r); p.mkdir(parents=True)\n"
            "  c=Crawl(p/'crawl.sqlite',profile_for(s['seed'],r['config']))\n"
            "  claim,_=c.claim(time.time()-1000); assert claim is not None\n"
            "  os._exit(73)\n"
        )
        child=subprocess.run([sys.executable,"-B","-c",script,str(self.ws.root)],timeout=20)
        self.assertEqual(child.returncode,73)
        self.assertFalse(process_one(self.ws,fetch_factory=factory()))
        self.assertEqual(self.ws.get("run",run["id"])["state"],"interrupted")
        self.ws.control(run["id"],"resume")
        self.drain()
        self.assertEqual(self.ws.get("run",run["id"])["state"],"finished")

    def test_actual_scheduler_process_finishes_without_network(self):
        run=self.enqueue()
        self.ws.control(run["id"],"finish")
        scheduler=Scheduler(self.ws)
        scheduler.start()
        try:
            deadline=time.monotonic()+30
            while time.monotonic()<deadline:
                row=self.ws.run_detail(run["id"])
                if row["state"]=="stopped" and row["analyses"] and row["analyses"][0]["state"]=="ready":
                    break
                time.sleep(.2)
            else:
                self.fail(f"scheduler did not finish: {self.ws.run_detail(run['id'])}")
            self.assertEqual(row["progress"]["network_attempts"],0)
        finally:
            scheduler.close()


@unittest.skipUnless(importlib.util.find_spec("fastapi") is not None,"optional UI dependencies not installed")
class ApiTests(unittest.TestCase):
    def test_local_auth_origin_and_download_boundaries(self):
        from fastapi.testclient import TestClient
        from workspace_app.api import create_app
        with tempfile.TemporaryDirectory() as folder:
            ws=Workspace(Path(folder)/"data")
            token="fixture-local-token"
            base="http://127.0.0.1:8765"
            app=create_app(ws,token,8765,start_scheduler=False)
            auth={"Authorization":"Bearer "+token}
            post={**auth,"Origin":base}
            with TestClient(app,base_url=base) as client:
                self.assertEqual(client.get("/api/projects").status_code,401)
                self.assertEqual(client.get("/api/projects",headers={**auth,"Host":"attacker.test"}).status_code,403)
                self.assertEqual(client.get("/api/projects",headers={**auth,"Origin":"https://attacker.test"}).status_code,403)
                self.assertEqual(client.post("/api/projects",headers=auth,json={"name":"No Origin"}).status_code,403)
                self.assertEqual(client.post("/api/projects",headers={**auth,"Origin":"https://attacker.test"},json={"name":"No"}).status_code,403)
                result=client.post("/api/projects",headers=post,json={"name":"Fixture"})
                self.assertEqual(result.status_code,201,result.text)
                p=result.json()
                result=client.post("/api/sites",headers=post,json={"project_id":p["id"],"name":"Main","seed":SEED})
                self.assertEqual(result.status_code,201,result.text)
                site=result.json()
                from uuid import uuid4
                result=client.post("/api/runs",headers=post,json={"site_id":site["id"],"config":OPTIONS,"request_id":uuid4().hex})
                self.assertEqual(result.status_code,201,result.text)
                run=result.json()
                self.assertEqual(client.get("/api/runs/"+run["id"]+"/snapshot",headers=auth).status_code,400)
                process_one(ws,fetch_factory=factory())
                process_one(ws,fetch_factory=factory())
                detail=client.get("/api/runs/"+run["id"],headers=auth).json()
                self.assertEqual(detail["state"],"finished")
                analysis=detail["analyses"][0]
                health_path="/api/analyses/"+analysis["id"]+"/health"
                self.assertEqual(client.get(health_path).status_code,401)
                health=client.get(health_path,headers=auth)
                self.assertEqual(health.status_code,200,health.text)
                h=health.json()
                self.assertEqual(h["analysis_id"],analysis["id"])
                self.assertEqual(h["run_id"],run["id"])
                self.assertEqual(h["pages"],3)
                self.assertEqual(h["http"],{"1xx":0,"2xx":2,"3xx":0,"4xx":1,"5xx":0,"none":0})
                self.assertEqual(h["rule_counts"],analysis["summary"]["findings"]["counts"])
                self.assertEqual(h["coverage"]["rendering"],"static_html")
                self.assertEqual(h["depth"],{"0":1,"1":2,"2":0,"3":0,"4plus":0,"unknown":0})
                issue_path="/api/analyses/"+analysis["id"]+"/issues/overview"
                self.assertEqual(client.get(issue_path).status_code,401)
                overview=client.get(issue_path,headers=auth)
                self.assertEqual(overview.status_code,200,overview.text)
                self.assertEqual(overview.json()["total_fail"],analysis["summary"]["findings"]["counts"]["FAIL"])
                issue_rows=client.get("/api/analyses/"+analysis["id"]+"/findings?category=links&workflow_state=open",headers=auth)
                self.assertEqual(issue_rows.status_code,200,issue_rows.text)
                self.assertTrue(any(r["rule_id"]=="link.target" for r in issue_rows.json()["items"]))
                path="/api/runs/"+run["id"]+"/tasks"
                missing=client.get(path+"?http=404",headers=auth).json()["tasks"]
                self.assertEqual([r["url"] for r in missing],[SEED+"missing"])
                pages=client.get(path+"?http=2xx",headers=auth).json()["tasks"]
                home=next(r for r in pages if r["url"]==SEED)
                self.assertEqual(home["title"],"Home")
                studio_path="/api/runs/"+run["id"]+"/graph-studio"
                self.assertEqual(client.get(studio_path+"?aggregation=full").status_code,401)
                self.assertEqual(client.get(studio_path+"?aggregation=unknown",headers=auth).status_code,400)
                prefix=client.get(studio_path,headers=auth)
                full=client.get(studio_path+"?aggregation=full",headers=auth)
                self.assertEqual(prefix.status_code,200,prefix.text)
                self.assertEqual(full.status_code,200,full.text)
                self.assertEqual(prefix.json()["aggregation"],"sample")
                self.assertEqual(full.json()["aggregation"],"full")
                self.assertGreater(full.json()["sampled_occurrences"],0)
                self.assertEqual(full.json()["sampled_occurrences"],prefix.json()["sampled_occurrences"])
                self.assertEqual(full.json()["links"],prefix.json()["links"])
                from unittest.mock import patch
                with patch("workspace_app.graph_studio.FULL_EDGE_LIMIT",1):
                    denied=client.get(studio_path+"?aggregation=full",headers=auth)
                    self.assertEqual(denied.status_code,400,denied.text)
                    self.assertIn("edge budget exceeded",denied.json()["detail"])
                    self.assertEqual(client.get(studio_path,headers=auth).status_code,200)
                self.assertEqual(client.get(studio_path+"?aggregation=full",headers=auth).status_code,200)
                graph_path=path+"/"+str(home["id"])+"/graph"
                self.assertEqual(client.get(graph_path).status_code,401)
                graph=client.get(graph_path,headers=auth).json()
                self.assertTrue(graph["available"])
                self.assertEqual([r["url"] for r in graph["outgoing"]],[SEED+"item",SEED+"missing"])
                self.assertEqual(client.get(graph_path+"?limit=21",headers=auth).status_code,400)
                response=client.get("/api/analyses/"+analysis["id"]+"/download/dashboard.html",headers=auth)
                self.assertEqual(response.status_code,200,response.text)
                self.assertIn("attachment",response.headers["content-disposition"])
                self.assertIn("frame-ancestors 'none'",response.headers["content-security-policy"])
                self.assertEqual(client.get("/api/analyses/"+analysis["id"]+"/download/workspace.sqlite",headers=auth).status_code,404)
                self.assertEqual(len(client.get("/api/projects",headers=auth).json()),1)


if __name__=="__main__":
    unittest.main()
