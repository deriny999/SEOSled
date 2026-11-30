"""Durable queue acceptance with real child-process pause and abrupt exit.

All responses are synthetic. The crash is injected AFTER a response has been
applied to an open transaction but BEFORE commit. Never target a user DB.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic,time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile
from concurrent_runner import run_concurrent
from crawl_status import open_crawl_readonly,progress_from_db
from experiments.acceptance_bench import catalog,fixture_response,expected_status,report_digest,synthetic_crawl
from experiments.analytics_bench import peak_rss

CRASH_EXIT=73
SEED="https://fixture.test/"


def profile(n,lanes):
    return Profile(SEED,concurrency=lanes,request_interval=0,lease_seconds=8,
                   resources=False,probe_sitemap=False,max_discovered=n+20)


def child(root,n,lanes,mode,threshold,snapshot=None):
    path=root/"crawl.sqlite"
    if not (root/"fixture-only.marker").is_file():
        raise ValueError("refusing non-fixture directory")
    p=profile(n,lanes)
    groups,leaves=catalog(n)
    paused=False
    last=0
    applied=0
    @contextmanager
    def factory():
        def fetch(claim,**_):
            # Independent fixture responses; do not persist or send network data.
            return fixture_response(claim,groups,leaves)
        yield fetch

    def progress(data):
        nonlocal paused,last
        terminal=data["terminal_tasks"]
        if terminal-last>=1000:
            print(json.dumps({"event":"progress","mode":mode,"terminal":terminal,
                              "known":data["known_tasks"],"attempts":data["network_attempts"]}),flush=True)
            last=terminal
        if mode=="pause" and terminal>=threshold:
            paused=True

    t=monotonic()
    with Crawl(path,p) as crawl:
        if mode=="crash":
            apply=crawl._apply_finish
            def interrupted(claim,response,now,prepared,containers):
                nonlocal applied
                apply(claim,response,now,prepared,containers)
                applied+=1
                if applied>=threshold:
                    assert crawl.db.in_transaction
                    print(json.dumps({"event":"crash_before_commit","task_id":claim.task_id,
                                      "attempt":claim.attempt,"url":claim.url}),flush=True)
                    # Real abrupt process exit, no Python cleanup or rollback.
                    os._exit(CRASH_EXIT)
            crawl._apply_finish=interrupted
        result=run_concurrent(crawl,factory,max_requests=n+20,
                    deadline=monotonic()+(1200 if n<=10000 else 7200),stop_requested=lambda:"paused" if paused else None,
                    on_progress=progress)
        progress_state=progress_from_db(crawl.db)
        output={"event":"child_result","mode":mode,"seconds":monotonic()-t,
                "reason":result.stop_reason,"processed":result.processed_tasks,
                "attempts":result.network_attempts,"peak_rss_bytes":peak_rss(),
                "counts":progress_state["counts"],"dispatch":progress_state["dispatch_summary"]}
        if mode=="resume":
            report=crawl.report()
            pages=[r for r in report["tasks"] if r["kind"]=="page"]
            status=Counter(r["http_status"] for r in pages)
            expected=Counter(expected_status(i) for i in range(leaves))
            expected[200]+=groups+1
            assert report["complete"] and len(pages)==n and status==expected
            output.update(digest=report_digest(report),status=dict(status),edges=len(report["links"]),
                          html_pages=report["html_pages"],peak_rss_bytes=peak_rss())
            if snapshot is not None:
                from crawler_cli import VERSION
                from workspace_app.artifacts import atomic_json
                report.update(crawler_version=VERSION,rendering="static_html")
                t_snapshot=monotonic()
                atomic_json(snapshot,report)
                output["snapshot_seconds"]=monotonic()-t_snapshot
                output["snapshot_bytes"]=snapshot.stat().st_size
        print(json.dumps(output),flush=True)
    return 0


def checkpoint(path):
    """Read a committed database version and retain per-terminal evidence hashes."""
    with open_crawl_readonly(path) as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall()==[]
        progress=progress_from_db(db)
        ids={row[0] for row in db.execute("SELECT id FROM task WHERE state IN ('done','skipped','failed')")}
        evidence={i:hashlib.sha256() for i in ids}
        for sql in (
            "SELECT id,kind,url,state,attempts,http_status,reason,observation FROM task ORDER BY id",
            "SELECT * FROM attempt ORDER BY task_id,number",
            "SELECT * FROM edge ORDER BY source_id,position",
        ):
            for row in db.execute(sql):
                if row[0] in evidence:
                    evidence[row[0]].update(json.dumps(list(row),ensure_ascii=True,separators=(",",":")).encode()+b"\n")
        leases={row["id"]:{"token":row["token"],"attempt":row["attempts"]+1,"until":row["lease_until"]}
                for row in db.execute("SELECT id,token,attempts,lease_until FROM task WHERE state='leased'")}
        attempts=db.execute("SELECT COUNT(*),COUNT(DISTINCT task_id) FROM attempt").fetchone()
        assert attempts[0]==attempts[1]  # fixture has no ordinary retries
        assert db.execute("""SELECT COUNT(*) FROM dispatch d
                 LEFT JOIN attempt a ON a.task_id=d.task_id AND a.number=d.attempt
                 WHERE d.state='finished' AND a.task_id IS NULL""").fetchone()[0]==0
        return {"progress":progress,"evidence":{i:h.hexdigest() for i,h in evidence.items()},
                "leases":leases,"attempts":attempts[0],
                "journal_mode":db.execute("PRAGMA journal_mode").fetchone()[0]}


def assert_retained(before,after):
    assert all(after["evidence"].get(k)==v for k,v in before["evidence"].items()),"committed evidence changed"


def backup(source,destination):
    # Online backup API, including committed WAL contents, never file-copy WAL.
    src=sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)
    dst=sqlite3.connect(destination)
    try:
        src.backup(dst)
        assert dst.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    finally:
        dst.close();src.close()


def run_child(root,n,lanes,mode,threshold,snapshot=None):
    cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--child",mode,
         "--root",str(root),"--pages",str(n),"--lanes",str(lanes),"--threshold",str(threshold)]
    if snapshot is not None:cmd.extend(["--snapshot",str(snapshot)])
    marker=None
    start=monotonic()
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          text=True,encoding="utf-8",errors="replace",bufsize=1) as proc:
        for line in proc.stdout:
            print(line.rstrip(),flush=True)
            try:event=json.loads(line)
            except ValueError:continue
            if event.get("event") in {"child_result","crash_before_commit"}:marker=event
        code=proc.wait()
    expected=CRASH_EXIT if mode=="crash" else 0
    assert code==expected and marker is not None,(mode,code,marker)
    return {**marker,"process_seconds":monotonic()-start}


def acceptance(root,n,lanes,snapshot=None):
    (root/"fixture-only.marker").write_text("synthetic durable acceptance\n",encoding="utf-8")
    path=root/"crawl.sqlite"
    start=monotonic()
    reference=synthetic_crawl(root,n,1,False,0,600)
    print(json.dumps({"event":"reference","pages":n,"digest":reference["digest"]}),flush=True)
    pause=run_child(root,n,lanes,"pause",max(100,n//4))
    assert pause["reason"]=="paused"
    paused=checkpoint(path)
    p=paused["progress"]
    assert p["counts"]["leased"]==0 and p["pending_tasks"]>0
    assert p["network_attempts"]==pause["attempts"]
    assert paused["journal_mode"]=="wal"
    assert p["dispatch_summary"]=={"finished":paused["attempts"]}
    print(json.dumps({"event":"paused_verified","attempts":paused["attempts"],
                      "pending":p["pending_tasks"],"known":p["known_tasks"]}),flush=True)
    backup_path=root/"paused-backup.sqlite"
    backup(path,backup_path)
    copied=checkpoint(backup_path)
    assert_retained(paused,copied)
    assert copied["progress"]==paused["progress"]
    # Reopen the backup as an ordinary crawl; the profile and lease lock must work.
    with Crawl(backup_path,profile(n,lanes)) as restored:
        assert progress_from_db(restored.db)==copied["progress"]
    print(json.dumps({"event":"backup_verified","bytes":backup_path.stat().st_size}),flush=True)
    crash=run_child(root,n,lanes,"crash",max(50,n//5))
    broken=checkpoint(path)
    assert_retained(paused,broken)
    assert broken["attempts"]>paused["attempts"]
    assert broken["leases"] and crash["task_id"] in broken["leases"]
    assert broken["leases"][crash["task_id"]]["attempt"]==crash["attempt"]
    assert crash["task_id"] not in broken["evidence"]
    assert broken["progress"]["dispatch_summary"]["reserved"]==len(broken["leases"])
    print(json.dumps({"event":"crash_verified","committed_attempts":broken["attempts"],
                      "abandoned_leases":len(broken["leases"]),"rolled_back_task":crash["task_id"]}),flush=True)
    resumed=run_child(root,n,lanes,"resume",0,snapshot=snapshot)
    final=checkpoint(path)
    assert_retained(paused,final);assert_retained(broken,final)
    assert final["progress"]["queue_drained"] and final["attempts"]==n+1
    assert final["progress"]["dispatch_summary"]=={"finished":n+1,"abandoned":len(broken["leases"])}
    assert resumed["digest"]==reference["digest"]
    with open_crawl_readonly(path) as db:
        for task_id,old in broken["leases"].items():
            row=db.execute("SELECT state FROM dispatch WHERE token=?",(old["token"],)).fetchone()
            assert row[0]=="abandoned"
            new=db.execute("SELECT token FROM dispatch WHERE task_id=? AND attempt=? AND state='finished'",
                           (task_id,old["attempt"])).fetchone()
            assert new and new[0]!=old["token"]
    return {"phase":"durable_synthetic_pause_crash_resume","pages":n,"lanes":lanes,
            "seconds_including_reference_and_validation":monotonic()-start,
            "pause":pause,"crash":crash,"resume":resumed,
            "paused_attempts":paused["attempts"],"crash_committed_attempts":broken["attempts"],
            "abandoned_reservations":len(broken["leases"]),"final_attempts":final["attempts"],
            "final_dispatch":final["progress"]["dispatch_summary"],"final_db_bytes":path.stat().st_size,
            "backup_bytes":backup_path.stat().st_size,"digest_parity":True,"committed_evidence_retained":True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pages",type=int,default=10000)
    p.add_argument("--lanes",type=int,choices=(2,4,8),default=4)
    p.add_argument("--scratch",type=Path)
    p.add_argument("--child",choices=("pause","crash","resume"))
    p.add_argument("--root",type=Path)
    p.add_argument("--threshold",type=int,default=0)
    p.add_argument("--output",type=Path,help="New directory retaining fixture DB, backup and results")
    p.add_argument("--snapshot",type=Path,help="New output file with final synthetic snapshot")
    args=p.parse_args()
    if not 500<=args.pages<=100000:p.error("fixture bounds 500..100000")
    if args.child:
        return child(args.root,args.pages,args.lanes,args.child,args.threshold,args.snapshot)
    if args.snapshot is not None:
        args.snapshot=args.snapshot.resolve()
        if args.snapshot.exists():p.error("snapshot destination already exists")
    if args.output is not None:
        root=args.output.resolve()
        root.mkdir(parents=True,exist_ok=False)
        result=acceptance(root,args.pages,args.lanes,args.snapshot)
        (root/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
        print(json.dumps(result,indent=2),flush=True)
    else:
        if args.scratch is None:p.error("scratch directory required")
        with tempfile.TemporaryDirectory(dir=args.scratch,prefix="durable-acceptance-") as folder:
            print(json.dumps(acceptance(Path(folder),args.pages,args.lanes,args.snapshot),indent=2),flush=True)
    return 0

if __name__=="__main__":raise SystemExit(main())
