"""P4 clean installed-platform preflight, on a separate synthetic workspace."""
from __future__ import annotations
import argparse,json,os,platform,sys
from pathlib import Path
from release_acceptance import check_install,verify_fresh,verify_launcher,log,digest_files

def run(install,base,expected_commit):
    install=install.resolve();base=base.resolve()
    assert not base.exists()
    base.mkdir(parents=True)
    sys.path.insert(0,str(install/"app"))
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.backup import create_backup,restore_backup
    from workspace_app.findings_store import issue_overview
    from workspace_app.compare_studio import url_page
    from release_version import RELEASE_VERSION
    from crawler_cli import VERSION
    m=check_install(install)
    assert m["version"]==RELEASE_VERSION and m["engine_version"]==VERSION
    assert m["commit"]==expected_commit
    log("platform_start",os=platform.system(),machine=platform.machine(),
        python=sys.version.split()[0],app=RELEASE_VERSION,engine=VERSION,commit=m["commit"])
    try:
        verify_fresh(base)
    except Exception:
        # The current fixture is synthetic; report only bounded diagnostics.
        failed=base/"fresh-workspace"
        if (failed/"workspace.sqlite").is_file():
            from collections import Counter
            from contextlib import closing
            import sqlite3
            reasons=Counter()
            for path in failed.glob("projects/*/sites/*/runs/*/crawl.sqlite"):
                with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                    db.execute("PRAGMA query_only=ON")
                    for raw, in db.execute("SELECT observation FROM task WHERE kind='page' AND observation IS NOT NULL"):
                        try:obs=json.loads(raw)
                        except (ValueError,TypeError):continue
                        render=obs.get("rendering") or {}
                        reasons[(str(render.get("status","unrecorded")),str(render.get("reason","unrecorded")))]+=1
            log("synthetic_render_failure_evidence",counts=[{"status":k[0],"reason":k[1],"count":v} for k,v in sorted(reasons.items())])
        raise
    ws=Workspace(base/"fresh-workspace",create=False)
    with ws.read() as db:
        runs=[dict(r) for r in db.execute("SELECT id,snapshot_sha256 FROM run ORDER BY id")]
        analyses=[dict(r) for r in db.execute("SELECT id,state FROM analysis ORDER BY id")]
        comps=[dict(r) for r in db.execute("SELECT id,state FROM comparison ORDER BY id")]
    assert len(runs)==2 and len(analyses)==2 and len(comps)==1
    assert all(r["snapshot_sha256"]==sha256(ws.snapshot(r["id"],verify=True)) for r in runs)
    assert all(a["state"]=="ready" for a in analyses) and comps[0]["state"]=="ready"
    evidence={r["id"]:issue_overview(ws,r["id"]) for r in analyses}
    comparison=url_page(ws,comps[0]["id"])
    assert comparison["available"]
    backup=create_backup(ws);archive=ws.root/"backups"/backup["name"]
    old_hashes=digest_files(ws.root);archive_sha=sha256(archive)
    restored=Workspace(restore_backup(archive,base/"restored"),create=False)
    for r in runs:assert sha256(restored.snapshot(r["id"],verify=True))==r["snapshot_sha256"]
    for a in analyses:assert issue_overview(restored,a["id"])==evidence[a["id"]]
    assert url_page(restored,comps[0]["id"])==comparison
    assert digest_files(ws.root)==old_hashes and sha256(archive)==archive_sha
    log("platform_backup_restore_pass",runs=2,analyses=2,comparisons=1,original_unchanged=True)
    verify_launcher(base,install)
    log("ALL_PLATFORM_PREFLIGHT_CHECKS_PASS",os=platform.system(),machine=platform.machine(),
        python=sys.version.split()[0],app=RELEASE_VERSION,engine=VERSION,commit=m["commit"])

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install",type=Path,required=True);p.add_argument("--base",type=Path,required=True)
    p.add_argument("--expected-commit",required=True);a=p.parse_args();run(a.install,a.base,a.expected_commit)

