"""Prepare and verify an offline previous-installation upgrade and clean release.

Run prepare using the previous installed venv; run accept using the new
installed venv. All workspace directories are synthetic and separate from
operator data. Never contact a live website.
"""
from __future__ import annotations
import argparse
from contextlib import closing,contextmanager
import json
import os
from pathlib import Path
import queue
import signal
import sqlite3
import subprocess
import sys
import threading
from time import monotonic,sleep
from urllib.parse import parse_qs,urlsplit

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}

def log(event,**data):
    print(json.dumps({"event":event,**data},ensure_ascii=True),flush=True)

@contextmanager
def factory(run,site):
    from crawler import Response
    def fetch(c,**kwargs):
        if c.kind=="robots":return Response(404)
        if c.url==SEED+"missing":return Response(404)
        if c.url==SEED+"app.js":
            return Response(200,b'document.title="Rendered";document.body.insertAdjacentHTML("beforeend","<a href=/dom>DOM</a>");',{"content-type":"application/javascript"})
        if c.url==SEED:
            script='<script src="/app.js"></script><script src="https://outside.test/tag.js"></script>' if run["config"]["rendering"]=="javascript" else ""
            return Response(200,('<title>Root</title><body><h1>Root</h1><a href="/item">Item</a><a href="/missing">Missing</a>'+script+'</body>').encode(),HTML)
        if c.url in (SEED+"item",SEED+"dom"):return Response(200,b"<title>Item</title><h1>Item</h1>",HTML)
        raise AssertionError("unexpected fixture request "+c.url)
    yield fetch

def deny(*args,**kwargs):
    raise AssertionError("network forbidden during offline analysis")

def drain(ws,fetch_factory=factory):
    from workspace_app.worker import process_one
    for _ in range(16):
        if not process_one(ws,fetch_factory=fetch_factory):return
    raise AssertionError("worker did not drain")

def digest_files(root):
    from workspace_app.catalog import sha256
    return {p.relative_to(root).as_posix():sha256(p) for p in sorted(root.rglob("*"))
            if p.is_file() and p.suffix in {".json",".csv",".sqlite",".xlsx",".pdf",".html",".zip"}}

def check_install(install):
    import crawler
    from install_release import verify
    app=install/"app"
    assert Path(crawler.__file__).resolve().parent==app
    assert Path(sys.executable).parent==install/"venv"/("Scripts" if os.name=="nt" else "bin")
    assert not (install/".installation-incomplete").exists()
    assert not (app/"ui"/"node_modules").exists()
    return verify(app)

def prepare(base,install):
    from crawler_cli import VERSION
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.backup import create_backup
    from workspace_app.worker import process_one
    from workspace_app.findings_store import results,decision
    manifest=check_install(install)
    assert VERSION==manifest["version"]=="0.3.0-rc.1"
    base.mkdir(parents=True,exist_ok=True)
    original=base/"previous-workspace"
    assert not original.exists()
    ws=Workspace(original)
    project=ws.create_project("Synthetic RC upgrade")
    site=ws.create_site(project["id"],"Fixture",SEED,{"probe_sitemap":False,"request_interval":.1,"analysis_profile":"deep","resources":False})
    runs=[]
    for _ in range(2):
        r=ws.create_run(site["id"])
        drain(ws)
        saved=ws.run_detail(r["id"])
        assert saved["state"]=="finished" and saved["analyses"][0]["state"]=="ready"
        runs.append(saved)
    analysis=runs[-1]["analyses"][0]
    finding=results(ws,analysis["id"],rule_id="link.target")["items"][0]
    decision(ws,analysis["id"],finding["id"],"in_progress","Synthetic RC upgrade workflow")
    comparison=ws.queue_comparison(runs[0]["id"],runs[1]["id"])
    drain(ws,deny)
    assert ws.get("comparison",comparison["id"])["state"]=="ready"
    paused=ws.create_run(site["id"],{**site["defaults"],"max_requests":2})
    assert process_one(ws,fetch_factory=factory)
    paused=ws.run_detail(paused["id"])
    assert paused["state"]=="paused",paused
    backup=create_backup(ws)
    archive=ws.root/"backups"/backup["name"]
    plan={"old_install_commit":manifest["commit"],"site_id":site["id"],"finished":[r["id"] for r in runs],
          "analysis_id":analysis["id"],"finding_id":finding["id"],"comparison_id":comparison["id"],
          "paused_id":paused["id"],"paused_attempts":paused["progress"]["network_attempts"],
          "archive":str(archive),"archive_sha":sha256(archive),"original_hashes":digest_files(original)}
    (base/"upgrade-plan.json").write_text(json.dumps(plan,indent=2),encoding="utf-8")
    log("previous_install_fixture_ready",engine=VERSION,finished=2,paused_attempts=plan["paused_attempts"],backup_files=backup["files"])

def verify_upgrade(base):
    from crawler_cli import VERSION
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.backup import restore_backup
    from workspace_app.findings_store import results,issue_overview
    from workspace_app.seo_health import health
    from workspace_app.compare_studio import url_page
    plan=json.loads((base/"upgrade-plan.json").read_text(encoding="utf-8"))
    original=base/"previous-workspace"
    archive=Path(plan["archive"])
    assert sha256(archive)==plan["archive_sha"]
    assert digest_files(original)==plan["original_hashes"]
    ws=Workspace(restore_backup(archive,base/"restored-previous"),create=False)
    assert len(ws.projects())==1 and len(ws.runs(plan["site_id"])["runs"])==3
    for name,h in plan["original_hashes"].items():
        if not name.startswith("backups/") and not name.endswith(".sqlite"):
            assert sha256(ws.root/name)==h,name
    sealed={r:sha256(ws.snapshot(r,verify=True)) for r in plan["finished"]}
    old=ws.get("analysis",plan["analysis_id"])
    comp=ws.get("comparison",plan["comparison_id"])
    assert old["engine_version"]==VERSION and comp["engine_version"]==VERSION
    assert old["state"]==comp["state"]=="ready"
    assert ws.queue_analysis(plan["finished"][-1],old["profile"])["id"]==old["id"]
    assert ws.queue_comparison(*plan["finished"])["id"]==comp["id"]
    assert url_page(ws,comp["id"])["available"]
    assert issue_overview(ws,old["id"])["counts"]["in_progress"]==1
    rows=results(ws,old["id"],rule_id="link.target",workflow_state="in_progress")["items"]
    assert len(rows)==1 and rows[0]["id"]==plan["finding_id"]
    assert rows[0]["workflow"]["note"]=="Synthetic RC upgrade workflow"
    assert health(ws,old["id"])["pages"]==3
    tasks=ws.task_page(plan["finished"][-1],sort="title",direction="desc",query="item",search_by="title")
    assert len(tasks["tasks"])==1 and tasks["tasks"][0]["title"]=="Item"
    graph=ws.graph_studio(plan["finished"][-1],limit=250)
    assert graph["sampled_pages"]==3 and graph["edge_index_available"]
    paused=ws.run_detail(plan["paused_id"])
    assert paused["state"]=="paused" and paused["progress"]["network_attempts"]==plan["paused_attempts"]
    path=ws.run_dir(paused)/"crawl.sqlite"
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        before=db.execute("SELECT id,kind,url,state,attempts,http_status,reason,observation FROM task WHERE state='done' ORDER BY id").fetchall()
    ws.control(paused["id"],"resume",{"max_requests":100})
    drain(ws)
    resumed=ws.run_detail(paused["id"])
    assert resumed["state"]=="finished" and resumed["progress"]["network_attempts"]==4
    assert len(resumed["sessions"])==2
    assert all(s["engine_version"]==VERSION for s in resumed["sessions"])
    assert resumed["sessions"][0]["requests_end"]==resumed["sessions"][1]["requests_start"]
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall()==[]
        for row in before:
            assert db.execute("SELECT id,kind,url,state,attempts,http_status,reason,observation FROM task WHERE id=?",(row[0],)).fetchone()==row
    assert {r:sha256(ws.snapshot(r,verify=True)) for r in plan["finished"]}==sealed
    for name,h in plan["original_hashes"].items():
        if not name.startswith("backups/") and not name.endswith(".sqlite"):
            assert sha256(ws.root/name)==h,name
    assert digest_files(original)==plan["original_hashes"] and sha256(archive)==plan["archive_sha"]
    log("upgrade_pass",same_analysis=True,same_comparison=True,old_artifacts_unchanged=True,workflow_retained=True,
        original_workspace_unchanged=True,resumed_attempts=4,sessions=2,old_data_new_queries=True)

def verify_fresh(base):
    from workspace_app.catalog import Workspace
    from workspace_app.compare_studio import url_page
    from workspace_app.render_diagnostics import run_diagnostics
    ws=Workspace(base/"fresh-workspace")
    project=ws.create_project("Installed synthetic runtime")
    site=ws.create_site(project["id"],"Fixture",SEED,{"probe_sitemap":False,"request_interval":.1,"analysis_profile":"deep","resources":False,"concurrency":4})
    static=ws.create_run(site["id"]);drain(ws);static=ws.run_detail(static["id"])
    assert static["state"]=="finished"
    js=ws.create_run(site["id"],{**site["defaults"],"rendering":"javascript","concurrency":2,"render_wait":.1,"render_timeout":30})
    drain(ws);js=ws.run_detail(js["id"])
    assert js["state"]=="partial",js.get("error")
    assert js["coverage"]["rendering_counts"]=={"partial":1,"complete":2},js["coverage"]
    a=js["analyses"][0]
    assert a["state"]=="ready"
    assert len(a["summary"]["exports"])==6 and all(x["state"]=="ready" for x in a["summary"]["exports"].values())
    diag=run_diagnostics(ws,js["id"])
    assert diag["top_blocked"][0]["url"]=="https://outside.test/tag.js"
    comp=ws.queue_comparison(static["id"],js["id"]);drain(ws,deny)
    assert ws.get("comparison",comp["id"])["state"]=="ready" and url_page(ws,comp["id"])["available"]
    log("fresh_runtime_pass",static_tasks=static["progress"]["known_tasks"],js_tasks=js["progress"]["known_tasks"],rendering=js["coverage"]["rendering_counts"],exports_ready=6)

def verify_launcher(base,install):
    import httpx
    from crawler_cli import VERSION
    from release_version import RELEASE_VERSION
    from playwright.sync_api import sync_playwright,expect
    from render_check import _browser_executable
    target=base/"launcher-workspace";assert not target.exists()
    launcher=install/("Start-SEOSled.cmd" if os.name=="nt" else "start-seosled.sh")
    if os.name=="nt":
        command=[os.environ.get("COMSPEC","cmd.exe"),"/d","/c",str(launcher)]
        opts={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP}
    else:
        command=[str(launcher)];opts={"start_new_session":True}
    proc=subprocess.Popen(command+["--workspace",str(target),"--port","0","--no-browser"],cwd=base,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",**opts)
    lines=queue.Queue()
    def read():
        for line in proc.stdout:lines.put(line)
    threading.Thread(target=read,daemon=True).start()
    try:
        url=None;end=monotonic()+30
        while monotonic()<end:
            try:line=lines.get(timeout=.5)
            except queue.Empty:
                if proc.poll() is not None:raise RuntimeError("launcher exited")
                continue
            if "Open locally (private session URL):" in line:
                url=line.split("Open locally (private session URL):",1)[1].strip();break
        assert url,"launcher did not emit session URL"
        parsed=urlsplit(url);port=parsed.port;local=f"http://127.0.0.1:{port}"
        token=parse_qs(parsed.fragment)["session"][0]
        auth={"Authorization":"Bearer "+token}
        with httpx.Client(trust_env=False,timeout=5) as client:
            for _ in range(50):
                try:
                    if client.get(local+"/").status_code==200:break
                except httpx.TransportError:pass
                sleep(.2)
            else:raise AssertionError("loopback UI failed")
            assert client.get(local+"/api/projects").status_code==401
            assert client.get(local+"/api/projects",headers=auth).json()==[]
            info=client.get(local+"/api/info",headers=auth).json()
            assert info["version"]==RELEASE_VERSION and info["engine_version"]==VERSION and Path(info["workspace"])==target
            assert client.get(local+"/api/projects",headers={**auth,"Origin":"https://outside.test"}).status_code==403
            occupied=base/"must-not-create"
            second=subprocess.run([sys.executable,"-B","-m","workspace_app","--workspace",str(occupied),"--port",str(port),"--no-browser"],cwd=install/"app",capture_output=True,text=True,timeout=15)
            assert second.returncode==2 and "already in use" in second.stderr and not occupied.exists()
            duplicate=subprocess.run([sys.executable,"-B","-m","workspace_app","--workspace",str(target),"--port","0","--no-browser"],cwd=install/"app",capture_output=True,text=True,timeout=15)
            assert duplicate.returncode==2 and "workspace is already open" in duplicate.stderr
            assert client.get(local+"/api/projects",headers=auth).json()==[]
        errors=[]
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,
                                       chromium_sandbox=(sys.platform=="linux" and os.environ.get("SEOSLED_LINUX_CHROME")=="1"))
            ctx=browser.new_context(viewport={"width":1440,"height":900})
            ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(local+"/") else r.abort())
            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(url)
            expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
            expect(page.locator(".sidebar-foot")).to_contain_text(RELEASE_VERSION)
            expect(page.locator(".sidebar-foot")).to_contain_text(VERSION)
            page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
            expect(page.get_by_text("Рабочее пространство пустое.",exact=False)).to_be_visible()
            assert "session=" not in page.url
            page.screenshot(path=str(base/"installed-empty.png"))
            ctx.close();browser.close()
        assert not errors,errors
        log("launcher_pass",application=RELEASE_VERSION,engine=VERSION,auto_port=True,port_conflict_safe=True,
            workspace_duplicate_safe=True,api_auth=True,cross_origin_blocked=True,browser_errors=0,node_not_required=True)
    finally:
        if proc.poll() is None:
            if os.name=="nt":proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:proc.send_signal(signal.SIGINT)
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                if os.name=="nt":subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
                else:os.killpg(proc.pid,signal.SIGTERM)
                proc.wait(timeout=10)
        proc.stdout.close()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=["prepare","accept"])
    parser.add_argument("--install",type=Path,required=True)
    parser.add_argument("--base",type=Path,required=True)
    args=parser.parse_args()
    install=args.install.resolve();base=args.base.resolve()
    sys.path.insert(0,str(install/"app"))
    if args.phase=="prepare":
        prepare(base,install)
    else:
        from crawler_cli import VERSION
        from release_version import RELEASE_VERSION
        manifest=check_install(install)
        assert manifest["version"]==RELEASE_VERSION=="0.4.0-rc.1"
        assert manifest["engine_version"]==VERSION=="0.3.0-rc.1"
        verify_upgrade(base);verify_fresh(base);verify_launcher(base,install)
        log("ALL_LOCAL_RELEASE_CHECKS_PASS",commit=manifest["commit"])
if __name__=="__main__":
    main()
