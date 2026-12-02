"""Loopback-only authenticated API for the local workspace."""
from __future__ import annotations

import hmac
import os
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .artifacts import import_snapshot, page_analysis
from .backup import create_backup, list_backups, restore_backup
from .catalog import Workspace
from .config import APP_VERSION, ENGINE_VERSION, SOURCE, uid
from .locks import BusyError
from .worker import Scheduler

REPORT_FILES={"audit.json","manifest.json","dashboard.html","pages.csv","links.csv","sitemap.csv","link-issues.csv","resources.csv",
              "findings.csv","developer.csv","analysis.xlsx","share.xlsx","client.pdf","share.json"}
MAX_JSON=8*1024*1024
MAX_IMPORT=256*1024*1024


class Body(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)


class ProjectInput(Body):
    name: str=Field(min_length=1,max_length=200)
    notes: str=Field(default="",max_length=8000)


class ArchiveInput(Body):
    archived: bool


class SiteInput(Body):
    project_id: str
    name: str=Field(min_length=1,max_length=200)
    seed: str=Field(min_length=1,max_length=8192)


class SettingsInput(Body):
    config: dict


class RunInput(Body):
    site_id: str
    config: dict | None=None
    parent_id: str | None=None
    request_id: str


class ControlInput(Body):
    action: str
    options: dict | None=None


class AnalysisInput(Body):
    profile: str


class FindingDecision(Body):
    state: str
    note: str=Field(default="",max_length=4000)


class RecheckInput(Body):
    finding_ids: list[str]=Field(default_factory=list,max_length=500)
    group_ids: list[str]=Field(default_factory=list,max_length=500)
    request_id: str


class CompareInput(Body):
    before_id: str
    after_id: str


def create_app(workspace: Workspace, token: str, port: int, *, start_scheduler=True, dist: Path | None=None, owner_lock=None):
    origin=f"http://127.0.0.1:{port}"
    host=f"127.0.0.1:{port}"
    dist=dist or SOURCE/"ui"/"dist"
    scheduler=Scheduler(workspace)

    @asynccontextmanager
    async def lifespan(_app):
        lock=owner_lock if owner_lock is not None else workspace.server_lock()
        own=owner_lock is None
        if own and not lock.acquire():
            raise RuntimeError("another SEOSled UI owns this workspace")
        if not own and lock.file is None:
            raise RuntimeError("workspace owner lock must be acquired before startup")
        try:
            if start_scheduler:
                scheduler.start()
            yield
        finally:
            try:
                if start_scheduler:
                    scheduler.close()
            finally:
                if own:
                    lock.release()

    app=FastAPI(title="SEOSled",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.headers.get("host")!=host:
            response=JSONResponse({"detail":"invalid local Host"},status_code=403)
        elif request.headers.get("origin") not in {None,origin}:
            response=JSONResponse({"detail":"invalid Origin"},status_code=403)
        elif request.url.path.startswith("/api/"):
            # Browser requests never need cross-origin access; no CORS middleware.
            auth=request.headers.get("authorization","")
            if not hmac.compare_digest(auth.encode("utf-8"),("Bearer "+token).encode("utf-8")):
                response=JSONResponse({"detail":"local session required"},status_code=401)
            elif request.method not in {"GET","HEAD"} and request.headers.get("origin")!=origin:
                response=JSONResponse({"detail":"same-origin request required"},status_code=403)
            else:
                length=request.headers.get("content-length")
                limit=MAX_IMPORT if request.url.path.endswith("/import") else MAX_JSON
                try:
                    valid_length=length is None or 0<=int(length)<=limit
                except ValueError:
                    valid_length=False
                if not valid_length:
                    response=JSONResponse({"detail":"request too large"},status_code=413)
                else:
                    response=await call_next(request)
        else:
            response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]=(
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=()"
        return response

    @app.exception_handler(ValueError)
    async def bad_value(_request,exc):
        return JSONResponse({"detail":str(exc)},status_code=400)

    @app.exception_handler(KeyError)
    async def missing(_request,_exc):
        return JSONResponse({"detail":"not found"},status_code=404)

    @app.exception_handler(BusyError)
    async def busy(_request,exc):
        return JSONResponse({"detail":str(exc)},status_code=409)

    @app.get("/api/rules")
    def rules():
        from findings import registry
        return registry()

    @app.get("/api/analyses/{identifier}/findings")
    def findings(identifier:str,status:str="FAIL",rule_id:str|None=None,severity:str|None=None,
                 query:str="",after_id:str="",limit:int=100,group_id:str|None=None,workflow_state:str|None=None,category:str|None=None):
        from .findings_store import results
        return results(workspace,identifier,status=status,rule_id=rule_id,severity=severity,query=query,
                       after_id=after_id,limit=limit,group_id=group_id,workflow_state=workflow_state,category=category)

    @app.get("/api/analyses/{identifier}/link-target-review")
    def link_target_review(identifier:str,limit:int=500):
        from .findings_store import link_target_review
        return link_target_review(workspace,identifier,limit=limit)

    @app.get("/api/analyses/{identifier}/health")
    def seo_health(identifier:str):
        from .seo_health import health
        return health(workspace,identifier)

    @app.get("/api/analyses/{identifier}/issues/overview")
    def issue_overview(identifier:str):
        from .findings_store import issue_overview
        return issue_overview(workspace,identifier)

    @app.get("/api/analyses/{identifier}/groups")
    def groups(identifier:str,rule_id:str|None=None,after_id:str="",limit:int=100,category:str|None=None):
        from .findings_store import groups
        return groups(workspace,identifier,rule_id=rule_id,after_id=after_id,limit=limit,category=category)

    @app.post("/api/analyses/{identifier}/findings/{finding_id}/decision")
    def decide(identifier:str,finding_id:str,body:FindingDecision):
        from .findings_store import decision
        return decision(workspace,identifier,finding_id,body.state,body.note)

    @app.post("/api/analyses/{identifier}/recheck",status_code=201)
    def recheck(identifier:str,body:RecheckInput):
        from .findings_store import recheck
        return recheck(workspace,identifier,body.finding_ids,body.group_ids,body.request_id)

    @app.get("/api/info")
    def info():
        from crawl_render import browser_available
        return {"version":APP_VERSION,"engine_version":ENGINE_VERSION,"workspace":str(workspace.root),
                "disk_free":shutil.disk_usage(workspace.root).free,
                "scheduler_error":scheduler.error,"rendering":"static_or_isolated_javascript",
                "browser_rendering_available":browser_available(),"worker_concurrency":1}

    @app.get("/api/projects")
    def projects():
        return workspace.projects()

    @app.post("/api/projects",status_code=201)
    def project(body:ProjectInput):
        return workspace.create_project(body.name,body.notes)

    @app.post("/api/projects/{identifier}/archive")
    def archive(identifier:str,body:ArchiveInput):
        return workspace.archive_project(identifier,body.archived)

    @app.post("/api/sites",status_code=201)
    def site(body:SiteInput):
        return workspace.create_site(body.project_id,body.name,body.seed)

    @app.post("/api/sites/{identifier}/settings")
    def settings(identifier:str,body:SettingsInput):
        return workspace.save_defaults(identifier,body.config)

    @app.get("/api/sites/{identifier}/runs")
    def runs(identifier:str,before:float|None=None,limit:int=200):
        return workspace.runs(identifier,before=before,limit=limit)

    @app.post("/api/runs",status_code=201)
    def start(body:RunInput):
        return workspace.create_run(body.site_id,body.config,parent_id=body.parent_id,request_id=body.request_id)

    @app.get("/api/jobs")
    def jobs():
        return workspace.jobs()

    @app.get("/api/runs/{identifier}")
    def run(identifier:str):
        return workspace.run_detail(identifier)

    @app.post("/api/runs/{identifier}/control")
    def control(identifier:str,body:ControlInput):
        return workspace.control(identifier,body.action,body.options)

    @app.get("/api/runs/{identifier}/render-diagnostics")
    def render_diagnostics(identifier:str):
        from .render_diagnostics import run_diagnostics
        return run_diagnostics(workspace,identifier)

    @app.get("/api/runs/{identifier}/tasks")
    def tasks(identifier:str,after_id:int=0,limit:int=100,kind:str="page",query:str="",state:str|None=None,
              http:str="all",rendering:str="all",sort:str="id",direction:str="asc",search_by:str="url"):
        return workspace.task_page(identifier,after_id=after_id,limit=limit,
                                   kind=None if kind=="all" else kind,query=query,state=state,
                                   http=http,rendering=rendering,sort=sort,direction=direction,search_by=search_by)

    @app.get("/api/runs/{identifier}/graph-studio")
    def site_graph_studio(identifier:str,limit:int=1000,depth:int=1,relation:str="link",aggregation:str="sample"):
        return workspace.graph_studio(identifier,limit=limit,depth=depth,relation=relation,aggregation=aggregation)

    @app.get("/api/runs/{identifier}/tasks/{task_id}/graph")
    def task_graph(identifier:str,task_id:int,relation:str="link",limit:int=10):
        return workspace.task_graph(identifier,task_id,relation=relation,limit=limit)

    @app.get("/api/runs/{identifier}/tasks/{task_id}")
    def task(identifier:str,task_id:int,analysis_id:str|None=None):
        result=workspace.task_detail(identifier,task_id)
        if analysis_id:
            analysis=workspace.get("analysis",analysis_id)
            if analysis["run_id"]!=uid(identifier):
                raise ValueError("analysis belongs to another snapshot")
            result["analysis"]=page_analysis(workspace,analysis_id,result["url"])
        return result

    @app.post("/api/runs/{identifier}/analysis",status_code=202)
    def analysis(identifier:str,body:AnalysisInput):
        return workspace.queue_analysis(identifier,body.profile)

    def attachment(path:Path, name:str):
        path=path.resolve()
        if workspace.root not in path.parents or not path.is_file():
            raise KeyError("artifact not found")
        return FileResponse(path,filename=name,media_type="application/octet-stream")

    @app.get("/api/runs/{identifier}/snapshot")
    def snapshot(identifier:str):
        return attachment(workspace.snapshot(identifier),f"snapshot-{uid(identifier)}.json")

    @app.get("/api/analyses/{identifier}/download/{name}")
    def download(identifier:str,name:str):
        result=workspace.get("analysis",identifier)
        if result["state"]!="ready" or name not in REPORT_FILES:
            raise KeyError("report not found")
        return attachment(workspace.analysis_dir(result)/name,name)

    @app.get("/api/sites/{identifier}/comparisons")
    def comparisons(identifier:str):
        return workspace.comparisons(identifier)

    @app.post("/api/comparisons",status_code=202)
    def comparison(body:CompareInput):
        return workspace.queue_comparison(body.before_id,body.after_id)

    @app.get("/api/comparisons/{identifier}/findings")
    def comparison_findings(identifier:str,status:str="all",after_id:str="",limit:int=100,
                            category:str|None=None,rule_id:str|None=None,severity:str|None=None,query:str=""):
        from .findings_store import delta_page
        return delta_page(workspace,identifier,status=status,after_id=after_id,limit=limit,
                          category=category,rule_id=rule_id,severity=severity,query=query)

    @app.get("/api/comparisons/{identifier}/urls")
    def comparison_urls(identifier:str,view:str="changed",query:str="",after_url:str="",limit:int=100):
        from .compare_studio import url_page
        return url_page(workspace,identifier,view=view,query=query,after_url=after_url,limit=limit)

    @app.get("/api/comparisons/{identifier}/download")
    def comparison_download(identifier:str):
        result=workspace.get("comparison",identifier)
        if result["state"]!="ready":
            raise ValueError("comparison not ready")
        return attachment(workspace.comparison_path(result),"comparison.json")

    @app.post("/api/sites/{identifier}/import",status_code=201)
    async def legacy_import(identifier:str,request:Request):
        # An authenticated local operator selects a file; never accept a
        # client-provided filesystem path or use imported URLs for requests.
        if request.headers.get("content-type","").split(";",1)[0]!="application/json":
            raise ValueError("upload saved JSON with application/json")
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(dir=workspace.root,prefix=".import-",suffix=".json",delete=False) as stream:
                temporary=Path(stream.name)
                size=0
                async for chunk in request.stream():
                    size+=len(chunk)
                    if size>MAX_IMPORT:
                        raise HTTPException(status_code=413,detail="import exceeds 256 MiB")
                    stream.write(chunk)
            return await run_in_threadpool(import_snapshot,workspace,identifier,temporary)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    @app.get("/api/backups")
    def backups():
        return list_backups(workspace)

    @app.post("/api/backups",status_code=201)
    def backup():
        return create_backup(workspace)

    @app.post("/api/backups/{identifier}/restore")
    def restore_local(identifier:str):
        from uuid import uuid4
        source=workspace.safe_path("backups",uid(identifier)+".zip")
        if not source.is_file():
            raise KeyError("backup not found")
        destination=workspace.root.parent/(workspace.root.name+"-restored-"+uuid4().hex[:12])
        return {"workspace":str(restore_backup(source,destination))}

    @app.get("/api/backups/{identifier}/download")
    def backup_download(identifier:str):
        name=uid(identifier)+".zip"
        return attachment(workspace.safe_path("backups",name),name)

    @app.get("/")
    def index():
        if not (dist/"index.html").is_file():
            return JSONResponse({"detail":"UI not built; run npm ci and npm run build in ui/"},status_code=503)
        return FileResponse(dist/"index.html",media_type="text/html")

    if (dist/"assets").is_dir():
        app.mount("/assets",StaticFiles(directory=dist/"assets"),name="assets")
    return app
