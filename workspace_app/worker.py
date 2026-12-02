"""One durable job per worker process. No GUI tab owns execution."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
from contextlib import nullcontext
from time import monotonic, time
from uuid import uuid4

from crawl_runner import run_crawl
from crawl_status import read_progress
from crawler import Crawl, MAX_DOCUMENT_BYTES
from http_transport import HttpTransport

from .artifacts import atomic_json, seal_existing, analyze, compare, finish_analysis
from .catalog import Workspace, WORKING, SEALED
from .config import ENGINE_VERSION, SOURCE, json_text, profile_for


def actual_progress(workspace, run):
    path=workspace.run_dir(run)/"crawl.sqlite"
    if path.is_file():
        return read_progress(path)
    return {"network_attempts":0,"reused_observations":0,"counts":{},"known_tasks":0,
            "terminal_tasks":0,"pending_tasks":0,"queue_drained":False}


def _close_session(db, run_id, progress, reason, ended=None):
    db.execute("""UPDATE session SET ended=MAX(started,?),requests_end=?,reused_end=?,reason=?
                  WHERE run_id=? AND ended IS NULL""",
               (time() if ended is None else ended,progress.get("network_attempts"),
                progress.get("reused_observations"),reason,run_id))


def _error(exc):
    return (type(exc).__name__+": "+str(exc))[:2000]


def recover(workspace):
    """Called only while holding the exclusive worker lock."""
    with workspace.read() as db:
        runs=[r[0] for r in db.execute("SELECT id FROM run WHERE state IN ('running','pause_requested','stop_requested','finalizing')")]
        analyses=[r[0] for r in db.execute("SELECT id FROM analysis WHERE state='running'")]
        comparisons=[r[0] for r in db.execute("SELECT id FROM comparison WHERE state='running'")]
    for identifier in runs:
        run=workspace.get("run",identifier)
        progress={}
        if not run["imported"]:
            try:
                progress=actual_progress(workspace,run)
            except Exception:
                pass
        with workspace.write() as db:
            # Do not count the period when an abandoned worker was offline.
            _close_session(db,identifier,progress,"worker_interrupted",ended=run["heartbeat"] or run["started"] or run["created"])
        if run["state"]=="finalizing" and not run["imported"]:
            path=workspace.run_dir(run)/"snapshot.json"
            if path.is_file():
                try:
                    seal_existing(workspace,run,path)
                    continue
                except Exception as exc:
                    with workspace.write() as db:
                        db.execute("UPDATE run SET state='publication_error',error=? WHERE id=?",(_error(exc),identifier))
                        workspace.event(db,identifier,"publication_error")
                    continue
        with workspace.write() as db:
            db.execute("UPDATE run SET state=?,reason='worker_interrupted',error=NULL,progress=? WHERE id=?",
                       ("import_failed" if run["imported"] else "interrupted",json_text(progress),identifier))
            workspace.event(db,identifier,"recovered")
    for identifier in analyses:
        analysis=workspace.get("analysis",identifier)
        try:
            if not workspace.analysis_dir(analysis).is_dir():
                raise ValueError("analysis was interrupted before publication")
            # Rebuild only the derived index, without new network observations.
            finish_analysis(workspace,analysis)
        except Exception as exc:
            with workspace.write() as db:
                db.execute("UPDATE analysis SET state='failed',finished=?,error=? WHERE id=?",(time(),_error(exc),identifier))
    for identifier in comparisons:
        comparison=workspace.get("comparison",identifier)
        try:
            if not workspace.comparison_path(comparison).is_file():
                raise ValueError("comparison was interrupted before publication")
            compare(workspace,comparison)
        except Exception as exc:
            with workspace.write() as db:
                db.execute("UPDATE comparison SET state='failed',finished=?,error=? WHERE id=?",(time(),_error(exc),identifier))


def default_fetch(run, site):
    settings=run["config"]
    return HttpTransport(site["seed"],user_agent=run["user_agent"],
                         timeout_seconds=settings["timeout_seconds"],
                         connect_timeout_seconds=min(5,settings["timeout_seconds"]),
                         total_deadline_seconds=settings["timeout_seconds"],
                         max_response_bytes=MAX_DOCUMENT_BYTES,max_page_bytes=settings.get("max_document_bytes",MAX_DOCUMENT_BYTES),max_asset_bytes=settings["max_asset_bytes"],
                         reuse_connections=settings["reuse_connections"],reuse_responses=settings["reuse_responses"])


def process_run(workspace, run_id, *, fetch_factory=default_fetch, finish_only=False):
    run=workspace.get("run",run_id)
    site=workspace.get("site",run["site_id"])
    directory=workspace.run_dir(run)
    if run["imported"] or run["state"] in SEALED:
        raise ValueError("historical snapshots are immutable")
    if run["engine_version"]!=ENGINE_VERSION:
        raise ValueError("crawl engine version differs; continuation is blocked")
    if (directory/"snapshot.json").exists():
        raise ValueError("unpublished snapshot requires recovery")
    directory.mkdir(parents=True,exist_ok=True)
    config=run["config"]
    start=actual_progress(workspace,run)
    session=uuid4().hex
    with workspace.write() as db:
        db.execute("""INSERT INTO session(id,run_id,started,requests_start,reused_start,engine_version,config)
                      VALUES(?,?,?,?,?,?,?)""",
                   (session,run_id,time(),start["network_attempts"],start["reused_observations"],ENGINE_VERSION,json_text(config)))
        workspace.event(db,run_id,"session_started",ENGINE_VERSION)
    final_state=None
    stop_reason=None

    def progress(data):
        data={key:value for key,value in data.items() if key!="profile"}
        with workspace.write() as db:
            db.execute("UPDATE run SET progress=?,heartbeat=? WHERE id=?",
                       (json_text(data),time(),run_id))

    def stop():
        with workspace.read() as db:
            state=db.execute("SELECT state FROM run WHERE id=?",(run_id,)).fetchone()[0]
        if state=="pause_requested":
            return "paused"
        if state=="stop_requested":
            return "cancelled"
        return None

    with Crawl(directory/"crawl.sqlite",profile_for(site["seed"],config),
               allow_operational_changes=True) as crawl:
        if finish_only:
            stop_reason="operator_finished"
        else:
            # Rearm exhausted outage probes only after an explicit resume.
            if run.get("reason")=="resume":
                crawl.resume_after_outage()
            options={"max_requests":config["max_requests"],"deadline":monotonic()+config["max_seconds"],
                     "stop_requested":stop,"on_progress":progress}
            if crawl.profile.concurrency>1:
                from concurrent_runner import run_concurrent
                outcome=run_concurrent(crawl,lambda:fetch_factory(run,site),**options)
            else:
                with fetch_factory(run,site) as fetch:
                    outcome=run_crawl(crawl,fetch,coalesce_between_progress=True,**options)
            stop_reason=outcome.stop_reason
        data=actual_progress(workspace,run)
        # Resolve a request that raced with the end of the runner while
        # holding the catalog write transaction; no new tasks after this.
        with workspace.write() as db:
            latest=workspace.require(db,"run",run_id)
            requested=latest["state"]
            if requested=="stop_requested" or finish_only or stop_reason=="cancelled":
                final_state="stopped"
                stop_reason="operator_finished"
            elif requested=="pause_requested" or stop_reason in {"paused","interrupted"}:
                stop_reason=stop_reason or "paused"
            elif data.get("recovery_state")=="exhausted":
                stop_reason="outage_probe_budget"
            elif data.get("deferred_tasks",0)>0 and data.get("queue_drained"):
                stop_reason="discovery_budget"
            elif data.get("pending_tasks",0)>0 and stop_reason in {"request_budget","time_budget"}:
                pass
            else:
                final_state="pending_report"
            _close_session(db,run_id,data,stop_reason or "queue_drained")
            if final_state is None:
                db.execute("UPDATE run SET state='paused',reason=?,progress=?,heartbeat=? WHERE id=?",
                           (stop_reason,json_text(data),time(),run_id))
                workspace.event(db,run_id,"paused",stop_reason)
                return
            db.execute("UPDATE run SET state='finalizing',progress=?,heartbeat=? WHERE id=?",
                       (json_text(data),time(),run_id))
            workspace.event(db,run_id,"finalizing")
        report=crawl.report()

    if final_state=="pending_report":
        final_state="finished" if report["complete"] else "partial"
    if final_state=="stopped" and not report["complete"]:
        report["coverage"]["limited"]=True
        reasons=report["coverage"]["reasons"]
        if "operator_finished" not in reasons:
            reasons.append("operator_finished")
    report.update(crawler_version=ENGINE_VERSION,workspace_run_id=run_id,workspace_terminal_state=final_state,
                  workspace_finished_at=time(),workspace_stop_reason=stop_reason,
                  workspace_config=config,workspace_started_at=run["started"],
                  rendering="isolated_javascript" if config.get("rendering")=="javascript" else "static_html")
    with workspace.write() as db:
        db.execute("UPDATE run SET seal_state=? WHERE id=? AND state='finalizing'",(final_state,run_id))
    path=directory/"snapshot.json"
    checksum=atomic_json(path,report,checksum=True)
    seal_existing(workspace,workspace.get("run",run_id),path,report=report,published_sha256=checksum)


def _claim_job(workspace):
    with workspace.write() as db:
        # A finished crawl's first analysis becomes available promptly.
        for table in ("analysis","comparison"):
            row=db.execute("SELECT id FROM "+table+" WHERE state='queued' AND engine_version=? ORDER BY created,id LIMIT 1",(ENGINE_VERSION,)).fetchone()
            if row:
                db.execute("UPDATE "+table+" SET state='running' WHERE id=?",(row[0],))
                return table,row[0],False
        row=db.execute("""SELECT id,state FROM run WHERE state IN ('queued','stop_queued') AND engine_version=?
                          ORDER BY priority DESC,queued,id LIMIT 1""",(ENGINE_VERSION,)).fetchone()
        if row:
            db.execute("""UPDATE run SET state='running',started=COALESCE(started,?),heartbeat=?
                          WHERE id=?""",(time(),time(),row["id"]))
            return "run",row["id"],row["state"]=="stop_queued"
    return None


def process_one(workspace, *, fetch_factory=default_fetch):
    lock=workspace.worker_lock()
    if not lock.acquire():
        return False
    try:
        recover(workspace)
        job=_claim_job(workspace)
        if job is None:
            return False
        table,identifier,finish_only=job
        try:
            if table=="run":
                process_run(workspace,identifier,fetch_factory=fetch_factory,finish_only=finish_only)
            elif table=="analysis":
                analyze(workspace,workspace.get(table,identifier))
            else:
                compare(workspace,workspace.get(table,identifier))
        except Exception as exc:
            # An unexpected exception is recoverable before sealing, but never
            # allow resume to overwrite an existing partially published file.
            if table=="run":
                run=workspace.get("run",identifier)
                if run["state"] not in SEALED:
                    data={}
                    try:
                        data=actual_progress(workspace,run)
                    except Exception:
                        pass
                    state="publication_error" if (workspace.run_dir(run)/"snapshot.json").exists() else "interrupted"
                    with workspace.write() as db:
                        _close_session(db,identifier,data,"worker_error")
                        db.execute("UPDATE run SET state=?,reason='worker_error',error=?,progress=? WHERE id=?",
                                   (state,_error(exc),json_text(data),identifier))
                        workspace.event(db,identifier,"worker_error",type(exc).__name__)
            else:
                with workspace.write() as db:
                    db.execute("UPDATE "+table+" SET state='failed',finished=?,error=? WHERE id=?",
                               (time(),_error(exc),identifier))
        return True
    finally:
        lock.release()


class Scheduler:
    """Own the child handle, not its database state. Reconcile orphan workers by lock."""
    def __init__(self, workspace):
        self.workspace=workspace
        self._stop=threading.Event()
        self._thread=None
        self.child=None
        self.error=None
        self._failures=0
        self._retry_at=0.0

    def start(self):
        self._thread=threading.Thread(target=self._loop,name="seosled-scheduler",daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                if self.child is not None and self.child.poll() is not None:
                    code=self.child.returncode
                    self.child=None
                    if code:
                        self._failures+=1
                        self._retry_at=monotonic()+min(30,5*self._failures)
                        self.error=f"worker exited with code {code}"
                    else:
                        self._failures=0
                        self.error=None
                if self._failures>=3:
                    self._stop.wait(0.5)
                    continue
                if self.child is None and monotonic()>=self._retry_at and self.workspace.has_work():
                    lock=self.workspace.worker_lock()
                    if lock.acquire():
                        lock.release()
                        # Never pass credentials or client URLs on the command line.
                        kwargs={"cwd":SOURCE,"stdin":subprocess.DEVNULL,"stdout":subprocess.DEVNULL,
                                "stderr":subprocess.DEVNULL}
                        if os.name=="nt":
                            kwargs["creationflags"]=subprocess.CREATE_NEW_PROCESS_GROUP
                        else:
                            kwargs["start_new_session"]=True
                        self.child=subprocess.Popen([sys.executable,"-B","-m","workspace_app.worker",
                                                     "--workspace",str(self.workspace.root)],**kwargs)
                if self._failures==0:
                    self.error=None
            except Exception as exc:
                self.error=_error(exc)
            self._stop.wait(0.5)

    def close(self):
        self._stop.set()
        if self._thread:
            self._thread.join(3)
        # A normal shutdown requests a cooperative pause. A currently running
        # request or offline analysis may finish after the UI server closes.
        with self.workspace.write() as db:
            rows=db.execute("SELECT id FROM run WHERE state='running'").fetchall()
            for row in rows:
                db.execute("UPDATE run SET state='pause_requested',reason='server_shutdown' WHERE id=?",(row[0],))
                self.workspace.event(db,row[0],"server_shutdown")
        if self.child is not None:
            try:
                self.child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                # The bounded active request/analysis is allowed to commit.
                pass


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace",required=True)
    args=parser.parse_args()
    process_one(Workspace(args.workspace,create=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
