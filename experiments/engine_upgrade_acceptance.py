"""Offline acceptance of a versioned engine/application installation upgrade.
Only synthetic fixtures; run each phase with the respective installed venv.
Historical defaults preserve the original 0.4 -> 0.5 acceptance contract."""
import argparse,json,sys
from pathlib import Path
from release_acceptance import check_install,log,drain,deny,factory,digest_files,verify_fresh,verify_launcher,SEED

def prepare(base,install,expected_version,expected_engine,expected_commit=None):
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.backup import create_backup
    from workspace_app.worker import process_one
    from workspace_app.findings_store import results,decision
    m=check_install(install)
    assert m["version"]==expected_version and m["engine_version"]==expected_engine
    if expected_commit is not None:assert m["commit"]==expected_commit
    base.mkdir(parents=True,exist_ok=True)
    root=base/"previous-workspace"
    assert not root.exists()
    ws=Workspace(root)
    project=ws.create_project("Synthetic cross-engine upgrade")
    site=ws.create_site(project["id"],"Fixture",SEED,{"probe_sitemap":False,"request_interval":.1,"analysis_profile":"deep","resources":False})
    runs=[]
    for _ in range(2):
        r=ws.create_run(site["id"]);drain(ws);r=ws.run_detail(r["id"])
        assert r["state"]=="finished" and r["analyses"][0]["state"]=="ready"
        runs.append(r)
    a=runs[-1]["analyses"][0]
    finding=results(ws,a["id"],rule_id="link.target")["items"][0]
    decision(ws,a["id"],finding["id"],"in_progress","Synthetic cross-engine workflow")
    comp=ws.queue_comparison(runs[0]["id"],runs[1]["id"]);drain(ws,deny)
    assert ws.get("comparison",comp["id"])["state"]=="ready"
    paused=ws.create_run(site["id"],{**site["defaults"],"max_requests":2})
    assert process_one(ws,fetch_factory=factory)
    paused=ws.run_detail(paused["id"]);assert paused["state"]=="paused"
    queued=ws.create_run(site["id"])
    qa=ws.queue_analysis(runs[0]["id"],"quick")
    qc=ws.queue_comparison(runs[1]["id"],runs[0]["id"])
    b=create_backup(ws);archive=root/"backups"/b["name"]
    plan={"old_engine":m["engine_version"],"old_install_commit":m["commit"],"site_id":site["id"],"finished":[r["id"] for r in runs],
          "analysis_id":a["id"],"finding_id":finding["id"],"comparison_id":comp["id"],
          "paused_id":paused["id"],"queued":[["run",queued["id"]],["analysis",qa["id"]],["comparison",qc["id"]]],
          "archive":str(archive),"archive_sha":sha256(archive),"original_hashes":digest_files(root)}
    (base/"engine-upgrade-plan.json").write_text(json.dumps(plan,indent=2),encoding="utf-8")
    log("previous_fixture_ready",engine=m["engine_version"],ready_runs=2,queued_jobs=3,paused_attempts=paused["progress"]["network_attempts"])

def accept(base,install,expected_version,expected_engine,expected_commit=None):
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.backup import restore_backup
    from workspace_app.worker import process_one
    from workspace_app.findings_store import results,issue_overview
    from workspace_app.seo_health import health
    from workspace_app.compare_studio import url_page
    from workspace_app.config import ENGINE_VERSION
    m=check_install(install)
    assert m["version"]==expected_version and m["engine_version"]==ENGINE_VERSION==expected_engine
    if expected_commit is not None:assert m["commit"]==expected_commit
    plan=json.loads((base/"engine-upgrade-plan.json").read_text(encoding="utf-8"))
    assert plan["old_engine"]!=ENGINE_VERSION,"expected a cross-engine upgrade"
    archive=Path(plan["archive"]);original=base/"previous-workspace"
    assert sha256(archive)==plan["archive_sha"]
    ws=Workspace(restore_backup(archive,base/"restored-previous"),create=False)
    old_run=ws.run_detail(plan["paused_id"])
    old_a=ws.get("analysis",plan["analysis_id"]);old_comp=ws.get("comparison",plan["comparison_id"])
    # A per-run page_result index is shared by versions. Assert preservation
    # of its old logical rows rather than byte identity of an appended DB.
    from contextlib import closing
    import sqlite3
    def projection(path):
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            return db.execute("SELECT analysis_id,url,payload FROM page_result ORDER BY analysis_id,url").fetchall()
    old_files={k:v for k,v in digest_files(ws.root).items() if k.startswith("projects/") and not k.endswith("/analysis.sqlite")}
    old_rows={p:projection(p) for p in ws.root.glob("projects/*/sites/*/runs/*/analysis.sqlite")}
    assert old_a["state"]==old_comp["state"]=="ready"
    assert old_a["engine_version"]==old_comp["engine_version"]==plan["old_engine"]
    assert old_run["state"]=="paused" and old_run["engine_blocked"]
    assert all(ws.get(t,i)["state"]==("paused" if t=="run" else "queued") for t,i in plan["queued"])
    assert all(x["engine_blocked"] for x in ws.jobs()["runs"]+ws.jobs()["analyses"]+ws.jobs()["comparisons"])
    assert not ws.has_work()
    assert not process_one(ws,fetch_factory=deny)
    for action in ("resume","finish"):
        try:ws.control(old_run["id"],action)
        except ValueError as exc:assert "engine version differs" in str(exc)
        else:raise AssertionError("old crawl was accepted")
    assert url_page(ws,old_comp["id"])["available"]
    assert health(ws,old_a["id"])["pages"]==3
    assert issue_overview(ws,old_a["id"])["counts"]["in_progress"]==1
    new=ws.queue_analysis(plan["finished"][-1],old_a["profile"])
    assert new["id"]!=old_a["id"]
    for rid in plan["finished"]:ws.queue_analysis(rid,"deep")
    drain(ws,deny)
    new=ws.get("analysis",new["id"])
    assert new["engine_version"]==ENGINE_VERSION and new["state"]=="ready"
    assert ws.queue_analysis(plan["finished"][-1],old_a["profile"])["id"]==new["id"]
    assert issue_overview(ws,new["id"])["counts"]["in_progress"]==1
    match=results(ws,new["id"],rule_id="link.target",workflow_state="in_progress")["items"][0]
    assert match["id"]==plan["finding_id"] and match["workflow"]["note"]=="Synthetic cross-engine workflow"
    comp=ws.queue_comparison(*plan["finished"]);drain(ws,deny)
    assert comp["id"]!=old_comp["id"] and ws.get("comparison",comp["id"])["state"]=="ready"
    assert url_page(ws,comp["id"])["available"]
    assert len(new["summary"]["exports"])==6 and all(v["state"]=="ready" for v in new["summary"]["exports"].values())
    new_run=ws.create_run(plan["site_id"],{**old_run["config"],"max_requests":2},parent_id=old_run["id"])
    assert process_one(ws,fetch_factory=factory)
    assert ws.run_detail(new_run["id"])["state"]=="paused"
    ws.control(new_run["id"],"resume",{"max_requests":100})
    drain(ws)
    finished=ws.run_detail(new_run["id"])
    assert finished["state"]=="finished" and finished["progress"]["network_attempts"]==4
    assert len(finished["sessions"])==2 and all(s["engine_version"]==ENGINE_VERSION for s in finished["sessions"])
    assert finished["sessions"][0]["requests_end"]==finished["sessions"][1]["requests_start"]
    assert ws.get("run",old_run["id"])["state"]=="paused"
    assert all(ws.get(t,i)["state"]==("paused" if t=="run" else "queued") for t,i in plan["queued"]) and not ws.has_work()
    assert all(sha256(ws.root/name)==digest for name,digest in old_files.items())
    for p,rows in old_rows.items():
        new_rows=set(projection(p))
        assert set(rows)<=new_rows,"old page projection changed"
    assert digest_files(original)==plan["original_hashes"] and sha256(archive)==plan["archive_sha"]
    log("cross_engine_upgrade_pass",old_artifacts_unchanged=True,old_queue_unchanged=True,blocked_old_crawl=True,new_analysis=True,new_comparison=True,workflow_retained=True,new_engine_resume=True,exports_ready=6)
    verify_fresh(base)
    # Check adaptive semantics using installed source; no live site.
    adaptive=Workspace(base/"adaptive-workspace")
    p=adaptive.create_project("Adaptive fixture")
    site=adaptive.create_site(p["id"],"Fixture",SEED,{"probe_sitemap":False,"request_interval":.1,"analysis_profile":"deep","resources":False,"rendering":"javascript","render_strategy":"adaptive","render_wait":.1,"render_timeout":30})
    r=adaptive.create_run(site["id"]);drain(adaptive);r=adaptive.run_detail(r["id"])
    assert r["state"]=="partial" and r["coverage"]["rendering_counts"].get("source_only",0)>0
    log("adaptive_installed_pass",rendering=r["coverage"]["rendering_counts"])
    verify_launcher(base,install)
    log("ALL_VERSIONED_UPGRADE_CHECKS_PASS",commit=m["commit"],old_commit=plan.get("old_install_commit"),version=m["version"],engine=m["engine_version"],python=sys.version.split()[0])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=["prepare","accept"]);p.add_argument("--install",type=Path,required=True);p.add_argument("--base",type=Path,required=True)
    p.add_argument("--expected-version",help="Expected application identity")
    p.add_argument("--expected-engine",help="Expected engine identity")
    p.add_argument("--expected-commit",help="Exact packaged source commit")
    a=p.parse_args();install=a.install.resolve();base=a.base.resolve()
    if (a.expected_version is None)!=(a.expected_engine is None):
        p.error("supply both expected application and engine versions")
    defaults=("0.4.0-rc.1","0.3.0-rc.1") if a.phase=="prepare" else ("0.5.0-rc.1","0.5.0-rc.1")
    expected=(a.expected_version,a.expected_engine) if a.expected_version is not None else defaults
    sys.path.insert(0,str(install/"app"))
    (prepare if a.phase=="prepare" else accept)(base,install,*expected,a.expected_commit)
if __name__=="__main__":main()
