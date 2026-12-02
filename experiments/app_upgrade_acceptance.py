"""Verify an application-only upgrade without invalidating the crawl engine."""
from __future__ import annotations
import argparse,json,sqlite3,sys
from contextlib import closing
from pathlib import Path
from engine_upgrade_acceptance import prepare
from release_acceptance import check_install,log,drain,factory,digest_files,verify_fresh,verify_launcher

def accept(base,install,app,engine,commit):
    from crawler_cli import VERSION
    from release_version import RELEASE_VERSION
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.backup import restore_backup
    from workspace_app.findings_store import results,issue_overview
    from workspace_app.seo_health import health
    from workspace_app.compare_studio import url_page
    m=check_install(install)
    assert (m["version"],m["engine_version"],m["commit"])==(app,engine,commit)
    assert (RELEASE_VERSION,VERSION)==(app,engine)
    plan=json.loads((base/"engine-upgrade-plan.json").read_text(encoding="utf-8"))
    assert plan["old_engine"]==engine and plan["old_install_commit"]!=commit
    original=base/"previous-workspace";archive=Path(plan["archive"])
    assert digest_files(original)==plan["original_hashes"] and sha256(archive)==plan["archive_sha"]
    ws=Workspace(restore_backup(archive,base/"restored-previous"),create=False)
    sealed={rid:sha256(ws.snapshot(rid,verify=True)) for rid in plan["finished"]}
    old_a=ws.get("analysis",plan["analysis_id"]);old_c=ws.get("comparison",plan["comparison_id"])
    assert old_a["state"]==old_c["state"]=="ready"
    assert old_a["engine_version"]==old_c["engine_version"]==engine
    assert ws.queue_analysis(plan["finished"][-1],old_a["profile"])["id"]==old_a["id"]
    assert ws.queue_comparison(*plan["finished"])["id"]==old_c["id"]
    assert url_page(ws,old_c["id"])["available"] and health(ws,old_a["id"])["pages"]==3
    assert issue_overview(ws,old_a["id"])["counts"]["in_progress"]==1
    row=results(ws,old_a["id"],rule_id="link.target",workflow_state="in_progress")["items"][0]
    assert row["id"]==plan["finding_id"] and row["workflow"]["note"]=="Synthetic cross-engine workflow"
    assert all(not r["engine_blocked"] for r in ws.jobs()["runs"]+ws.jobs()["analyses"]+ws.jobs()["comparisons"])
    paused=ws.run_detail(plan["paused_id"])
    assert paused["state"]=="paused" and paused["progress"]["network_attempts"]==2
    path=ws.run_dir(paused)/"crawl.sqlite"
    def observations():
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            return db.execute("SELECT id,kind,url,state,attempts,http_status,reason,observation FROM task WHERE state='done' ORDER BY id").fetchall()
    before=observations()
    ws.control(paused["id"],"resume",{"max_requests":100})
    for table,ident in plan["queued"]:
        if table=="run":
            assert ws.get(table,ident)["state"]=="paused" # backup restores queued crawls paused by design
            ws.control(ident,"resume")
    drain(ws)
    resumed=ws.run_detail(paused["id"])
    assert resumed["state"]=="finished" and resumed["progress"]["network_attempts"]==4 and len(resumed["sessions"])==2
    assert resumed["sessions"][0]["requests_end"]==resumed["sessions"][1]["requests_start"]
    assert set(before)<=set(observations())
    assert all(ws.get(t,i)["state"]==("finished" if t=="run" else "ready") for t,i in plan["queued"])
    assert {r:sha256(ws.snapshot(r,verify=True)) for r in plan["finished"]}==sealed
    assert digest_files(original)==plan["original_hashes"] and sha256(archive)==plan["archive_sha"]
    log("same_engine_upgrade_pass",same_analysis=True,same_comparison=True,old_snapshots_unchanged=True,
        workflow_retained=True,old_queue_resumed=True,queued_jobs_finished=3,original_workspace_unchanged=True)
    verify_fresh(base)
    verify_launcher(base,install)
    log("ALL_APP_UPGRADE_CHECKS_PASS",application=app,engine=engine,commit=commit)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=("prepare","accept"));p.add_argument("--install",type=Path,required=True)
    p.add_argument("--base",type=Path,required=True);p.add_argument("--expected-version",required=True)
    p.add_argument("--expected-engine",required=True);p.add_argument("--expected-commit",required=True)
    a=p.parse_args();install=a.install.resolve();sys.path.insert(0,str(install/"app"))
    (prepare if a.phase=="prepare" else accept)(a.base.resolve(),install,a.expected_version,a.expected_engine,a.expected_commit)
if __name__=="__main__":main()
