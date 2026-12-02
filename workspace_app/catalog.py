"""Versioned workspace catalog. Crawl facts remain in isolated run directories."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path
from time import time
from uuid import uuid4

from crawl_status import open_crawl_readonly, read_progress
from .config import ENGINE_VERSION, ANALYSIS_PROFILES, checked_seed, clean_name, json_text, make_config, uid, workspace_path
from .locks import BusyError, FileLock

APPLICATION_ID = 0x53454F57
SCHEMA_VERSION = 2
SEALED = {"finished", "partial", "stopped", "imported"}
LIVE = {"queued", "running", "pause_requested", "stop_requested", "stop_queued", "finalizing"}
WORKING = {"running", "pause_requested", "stop_requested", "finalizing"}
RESUMABLE = {"paused", "interrupted"}
JSON_FIELDS = {"config", "defaults", "progress", "coverage", "summary"}

SCHEMA = (
    """CREATE TABLE project(id TEXT PRIMARY KEY, name TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                            archived INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL)""",
    """CREATE TABLE site(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES project(id),
                       name TEXT NOT NULL, seed TEXT NOT NULL, defaults TEXT NOT NULL,
                       archived INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL)""",
    """CREATE TABLE run(id TEXT PRIMARY KEY, site_id TEXT NOT NULL REFERENCES site(id),
                      parent_id TEXT REFERENCES run(id), config TEXT NOT NULL, engine_version TEXT NOT NULL,
                      user_agent TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL, queued REAL NOT NULL,
                      started REAL, finished REAL, heartbeat REAL, reason TEXT, error TEXT, progress TEXT,
                      coverage TEXT, snapshot_sha256 TEXT, seal_state TEXT, imported INTEGER NOT NULL DEFAULT 0,
                      priority INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE session(id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES run(id),
                          started REAL NOT NULL, ended REAL, requests_start INTEGER NOT NULL,
                          requests_end INTEGER, reused_start INTEGER NOT NULL, reused_end INTEGER,
                          reason TEXT, engine_version TEXT NOT NULL, config TEXT NOT NULL)""",
    """CREATE TABLE analysis(id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES run(id),
                           profile TEXT NOT NULL, engine_version TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL,
                           state TEXT NOT NULL, created REAL NOT NULL, finished REAL, error TEXT, summary TEXT,
                           UNIQUE(run_id, profile, engine_version, snapshot_sha256))""",
    """CREATE TABLE comparison(id TEXT PRIMARY KEY, before_id TEXT NOT NULL REFERENCES run(id),
                             after_id TEXT NOT NULL REFERENCES run(id), engine_version TEXT NOT NULL,
                             before_sha256 TEXT NOT NULL, after_sha256 TEXT NOT NULL, state TEXT NOT NULL,
                             created REAL NOT NULL, finished REAL, error TEXT, summary TEXT,
                             UNIQUE(before_id,after_id,engine_version,before_sha256,after_sha256))""",
    """CREATE TABLE event(id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES run(id),
                        time REAL NOT NULL, action TEXT NOT NULL, detail TEXT)""",
    "CREATE INDEX site_project ON site(project_id)",
    "CREATE INDEX run_site ON run(site_id,created DESC,id)",
    "CREATE INDEX run_queue ON run(state,priority DESC,queued)",
    "CREATE INDEX session_run ON session(run_id,started)",
    "CREATE INDEX event_run ON event(run_id,id)",
    "CREATE INDEX analysis_run ON analysis(run_id,created DESC)",
    "CREATE UNIQUE INDEX one_running_crawl ON run((1)) WHERE state IN ('running','pause_requested','stop_requested','finalizing')",
)


WORKFLOW_SCHEMA = (
    """CREATE TABLE finding_workflow(site_id TEXT NOT NULL REFERENCES site(id),finding_id TEXT NOT NULL,
          rule_version INTEGER NOT NULL,state TEXT NOT NULL,note TEXT NOT NULL,updated REAL NOT NULL,
          PRIMARY KEY(site_id,finding_id))""",
    """CREATE TABLE finding_workflow_event(id INTEGER PRIMARY KEY,site_id TEXT NOT NULL REFERENCES site(id),
          finding_id TEXT NOT NULL,rule_version INTEGER NOT NULL,state TEXT NOT NULL,note TEXT NOT NULL,updated REAL NOT NULL)""",
    "CREATE INDEX workflow_history ON finding_workflow_event(site_id,finding_id,id)",
    """CREATE TABLE recheck_plan(run_id TEXT PRIMARY KEY REFERENCES run(id),
          analysis_id TEXT NOT NULL REFERENCES analysis(id),selection TEXT NOT NULL)""",
)


def row_dict(row):
    if row is None:
        return None
    result = dict(row)
    for key in result.keys() & JSON_FIELDS:
        if result[key] is not None:
            result[key] = json.loads(result[key])
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            digest.update(block)
    return digest.hexdigest()


class Workspace:
    def __init__(self, path: Path | str, *, create: bool = True):
        self.root = workspace_path(path)
        self.catalog = self.root / "workspace.sqlite"
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        elif not self.catalog.is_file():
            raise ValueError("workspace does not exist")
        if self.catalog.is_symlink():
            raise ValueError("workspace catalog cannot be a symlink")
        with self.write() as db:
            app_id = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if not app_id and not version and not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
                if not create:
                    raise ValueError("workspace catalog is empty")
                for statement in (*SCHEMA,*WORKFLOW_SCHEMA):
                    db.execute(statement)
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            elif app_id == APPLICATION_ID and version == 1:
                for statement in WORKFLOW_SCHEMA:
                    db.execute(statement)
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            elif app_id != APPLICATION_ID or version != SCHEMA_VERSION:
                raise ValueError("unsupported workspace catalog; no changes made")
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")

    def safe_path(self, *parts) -> Path:
        candidate = self.root.joinpath(*parts)
        resolved = candidate.resolve()
        if resolved == self.root or self.root not in resolved.parents:
            raise ValueError("path outside workspace")
        return resolved

    def worker_lock(self):
        return FileLock(self.safe_path(".worker.lock"))

    def server_lock(self):
        return FileLock(self.safe_path(".server.lock"))

    def connect(self, readonly=False):
        if readonly:
            db = sqlite3.connect(self.catalog.as_uri()+"?mode=ro", uri=True, timeout=15, isolation_level=None)
        else:
            db = sqlite3.connect(self.catalog, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if readonly:
            db.execute("PRAGMA query_only=ON")
        return db

    @contextmanager
    def read(self):
        db = self.connect(True)
        try:
            db.execute("BEGIN")
            yield db
        finally:
            db.close()

    @contextmanager
    def write(self):
        db = self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def require(db, table, identifier):
        # Table names come exclusively from internal constant call sites.
        if table not in {"project","site","run","analysis","comparison"}:
            raise ValueError("invalid catalog table")
        row = db.execute("SELECT * FROM "+table+" WHERE id=?", (uid(identifier),)).fetchone()
        if row is None:
            raise KeyError("not found")
        return row_dict(row)

    def get(self, table, identifier):
        with self.read() as db:
            return self.require(db, table, identifier)

    def run_dir(self, run):
        if isinstance(run, str):
            run = self.get("run", run)
        site = self.get("site", run["site_id"])
        return self.safe_path("projects", uid(site["project_id"]), "sites", uid(site["id"]), "runs", uid(run["id"]))

    def snapshot(self, run, *, verify=False) -> Path:
        if isinstance(run, str):
            run = self.get("run", run)
        if run["state"] not in SEALED or not run["snapshot_sha256"]:
            raise ValueError("run has no sealed snapshot")
        path = self.safe_path(self.run_dir(run).relative_to(self.root), "snapshot.json")
        if not path.is_file():
            raise ValueError("snapshot file is missing")
        if verify and sha256(path) != run["snapshot_sha256"]:
            raise ValueError("snapshot checksum mismatch")
        return path

    def analysis_dir(self, analysis):
        return self.safe_path(self.run_dir(analysis["run_id"]).relative_to(self.root), "analyses", uid(analysis["id"]))

    def comparison_path(self, comparison):
        return self.safe_path(self.run_dir(comparison["after_id"]).relative_to(self.root), "comparisons", uid(comparison["id"])+".json")

    def event(self, db, run_id, action, detail=None):
        db.execute("INSERT INTO event(run_id,time,action,detail) VALUES(?,?,?,?)",
                   (run_id,time(),action,detail))

    def create_project(self, name, notes=""):
        name = clean_name(name)
        if not isinstance(notes,str) or len(notes)>8000:
            raise ValueError("invalid notes")
        identifier = uuid4().hex
        with self.write() as db:
            db.execute("INSERT INTO project(id,name,notes,created) VALUES(?,?,?,?)",(identifier,name,notes,time()))
        return self.get("project",identifier)

    def archive_project(self, identifier, archived: bool):
        if type(archived) is not bool:
            raise ValueError("invalid archive flag")
        with self.write() as db:
            project = self.require(db,"project",identifier)
            if archived and db.execute(
                """SELECT 1 FROM run JOIN site ON run.site_id=site.id WHERE site.project_id=?
                   AND run.state IN ('queued','running','pause_requested','stop_requested','stop_queued','finalizing') LIMIT 1""",
                (project["id"],)
            ).fetchone():
                raise ValueError("pause or finish active jobs before archiving")
            db.execute("UPDATE project SET archived=? WHERE id=?",(int(archived),project["id"]))
        return self.get("project",identifier)

    def create_site(self, project_id, name, seed, options=None):
        seed = checked_seed(seed)
        defaults = make_config(seed,options)
        identifier=uuid4().hex
        with self.write() as db:
            project=self.require(db,"project",project_id)
            if project["archived"]:
                raise ValueError("project is archived")
            db.execute("INSERT INTO site(id,project_id,name,seed,defaults,created) VALUES(?,?,?,?,?,?)",
                       (identifier,project["id"],clean_name(name),seed,json_text(defaults),time()))
        return self.get("site",identifier)

    def save_defaults(self, identifier, options):
        with self.write() as db:
            site=self.require(db,"site",identifier)
            defaults=make_config(site["seed"],options)
            db.execute("UPDATE site SET defaults=? WHERE id=?",(json_text(defaults),site["id"]))
        return self.get("site",identifier)

    def projects(self):
        with self.read() as db:
            projects=[row_dict(r) for r in db.execute("SELECT * FROM project ORDER BY archived,name,id")]
            sites={}
            for row in db.execute(
                """SELECT site.*,
                          (SELECT COUNT(*) FROM run WHERE run.site_id=site.id) AS run_count,
                          (SELECT id FROM run WHERE run.site_id=site.id ORDER BY created DESC,id DESC LIMIT 1) AS last_run_id,
                          (SELECT state FROM run WHERE run.site_id=site.id ORDER BY created DESC,id DESC LIMIT 1) AS last_run_state
                   FROM site ORDER BY name,id"""
            ):
                site=row_dict(row)
                sites.setdefault(site["project_id"],[]).append(site)
            for project in projects:
                project["sites"]=sites.get(project["id"],[])
        return projects

    def create_run(self, site_id, options=None, *, parent_id=None, request_id=None,recheck_plan=None):
        identifier=uid(request_id) if request_id else uuid4().hex
        with self.write() as db:
            site=self.require(db,"site",site_id)
            project=self.require(db,"project",site["project_id"])
            if project["archived"] or site["archived"]:
                raise ValueError("project or site is archived")
            parent=None
            if parent_id:
                parent=self.require(db,"run",parent_id)
                if parent["site_id"]!=site["id"]:
                    raise ValueError("parent belongs to another site")
            config=make_config(site["seed"],options if options is not None else
                               (parent["config"] if parent and not parent["imported"] else site["defaults"]))
            existing=db.execute("SELECT * FROM run WHERE id=?",(identifier,)).fetchone()
            if existing:
                saved=row_dict(existing)
                if saved["site_id"]!=site["id"] or saved["config"]!=config or saved["parent_id"]!=(parent["id"] if parent else None):
                    raise ValueError("request identifier already used with different settings")
                existing_plan=db.execute("SELECT analysis_id,selection FROM recheck_plan WHERE run_id=?",(identifier,)).fetchone()
                expected_plan=(recheck_plan["analysis_id"],json_text(recheck_plan["selection"])) if recheck_plan else None
                if (tuple(existing_plan) if existing_plan else None)!=expected_plan:
                    raise ValueError("request identifier already used with a different recheck plan")
                return saved
            now=time()
            db.execute("""INSERT INTO run(id,site_id,parent_id,config,engine_version,user_agent,state,created,queued)
                          VALUES(?,?,?,?,?,?,'queued',?,?)""",
                       (identifier,site["id"],parent["id"] if parent else None,json_text(config),ENGINE_VERSION,
                        "SeoAuditCrawler/"+ENGINE_VERSION,now,now))
            if recheck_plan is not None:
                analysis=self.require(db,"analysis",recheck_plan["analysis_id"])
                if not parent or analysis["run_id"]!=parent["id"]:
                    raise ValueError("recheck plan belongs to another snapshot")
                db.execute("INSERT INTO recheck_plan VALUES(?,?,?)",(identifier,analysis["id"],json_text(recheck_plan["selection"])))
            self.event(db,identifier,"queued")
        return self.get("run",identifier)

    def runs(self, site_id, *, before: float | None=None, limit=200):
        if type(limit) is not int or not 1<=limit<=1000:
            raise ValueError("invalid history limit")
        with self.read() as db:
            self.require(db,"site",site_id)
            rows=db.execute(
                """SELECT * FROM run WHERE site_id=? AND (? IS NULL OR created<?)
                   ORDER BY created DESC,id DESC LIMIT ?""",
                (uid(site_id),before,before,limit+1)
            ).fetchall()
            return {"runs":[row_dict(r) for r in rows[:limit]],"has_more":len(rows)>limit}

    def run_detail(self, run_id):
        with self.read() as db:
            run=self.require(db,"run",run_id)
            run["sessions"]=[row_dict(r) for r in db.execute("SELECT * FROM session WHERE run_id=? ORDER BY started,id",(run["id"],))]
            run["events"]=[dict(r) for r in db.execute("SELECT * FROM event WHERE run_id=? ORDER BY id DESC LIMIT 100",(run["id"],))]
            run["analyses"]=[row_dict(r) for r in db.execute("SELECT * FROM analysis WHERE run_id=? ORDER BY created DESC",(run["id"],))]
            plan=db.execute("SELECT analysis_id,selection FROM recheck_plan WHERE run_id=?",(run["id"],)).fetchone()
            if plan:
                run["recheck_plan"]={"analysis_id":plan["analysis_id"],**json.loads(plan["selection"])}
        run["engine_blocked"]=not run["imported"] and run["state"] not in SEALED and run["engine_version"]!=ENGINE_VERSION
        # Read durable counters directly for recoverable states; never turn a
        # missing or corrupt file into an empty completed crawl.
        if run["state"] in RESUMABLE or run["state"] in WORKING:
            path=self.run_dir(run)/"crawl.sqlite"
            if path.is_file():
                try:
                    actual=read_progress(path)
                    previous=run.get("progress") or {}
                    actual.pop("profile",None)
                    run["progress"]={**previous,**actual,"known_queue_eta_seconds":
                        previous.get("known_queue_eta_seconds") if run["state"]=="running" else None}
                except (ValueError,sqlite3.Error):
                    run["storage_warning"]="crawl database unreadable"
        if run["state"] in SEALED:
            try:
                self.snapshot(run)
            except ValueError as exc:
                run["storage_warning"]=str(exc)
        run["active_seconds"]=sum(max(0,(s["ended"] if s["ended"] is not None else (run["heartbeat"] or s["started"]))-s["started"]) for s in run["sessions"])
        return run

    def control(self, run_id, action, options=None):
        options=options or {}
        with self.write() as db:
            run=self.require(db,"run",run_id)
            site=self.require(db,"site",run["site_id"])
            project=self.require(db,"project",site["project_id"])
            state=run["state"]
            if run["imported"]:
                raise ValueError("imported history cannot be resumed")
            if run["engine_version"]!=ENGINE_VERSION and action in {"resume","finish","prioritize"}:
                raise ValueError("crawl engine version differs; use the previous engine on a backup copy or start a new crawl")
            config=run["config"]
            if action=="pause" and state in {"queued","running"}:
                new="paused" if state=="queued" else "pause_requested"
            elif action=="finish" and state in {"queued","paused","interrupted","running","pause_requested"}:
                new="stop_requested" if state in WORKING else "stop_queued"
            elif action=="resume" and state in RESUMABLE:
                if project["archived"] or site["archived"]:
                    raise ValueError("project or site is archived")
                new="queued"
                if options:
                    allowed={"max_discovered","request_interval","max_requests","max_seconds","max_pages","max_assets"}
                    if set(options)-allowed:
                        raise ValueError("only operational settings may change on resume")
                    proposed=make_config(site["seed"],{**config,**options})
                    if proposed["max_discovered"]<config["max_discovered"] or any(
                        proposed[key] is not None and (config.get(key) is None or proposed[key]<config[key])
                        for key in ("max_pages","max_assets")
                    ):
                        raise ValueError("discovery budgets can only increase")
                    path=self.run_dir(run)/"crawl.sqlite"
                    if path.is_file() and read_progress(path)["counts"]["leased"]:
                        raise ValueError("resume unchanged until the interrupted lease is recovered")
                    self.event(db,run["id"],"settings_changed",json_text({
                        "previous":{key:config.get(key) for key in options},
                        "current":{key:proposed.get(key) for key in options}}))
                    config=proposed
            elif action=="prioritize" and state in {"queued","stop_queued"}:
                rank=db.execute("SELECT COALESCE(MAX(priority),0)+1 FROM run").fetchone()[0]
                db.execute("UPDATE run SET priority=? WHERE id=?",(rank,run["id"]))
                self.event(db,run["id"],action)
                return self.require(db,"run",run["id"])
            else:
                raise ValueError("action is not allowed in this state")
            if options and action!="resume":
                raise ValueError("unexpected options")
            db.execute("""UPDATE run SET state=?,config=?,queued=CASE WHEN ? IN ('queued','stop_queued') THEN ? ELSE queued END,
                          reason=?,error=NULL WHERE id=?""",(new,json_text(config),new,time(),action,run["id"]))
            self.event(db,run["id"],action)
        return self.get("run",run_id)

    def queue_analysis(self, run_id, profile):
        if profile not in ANALYSIS_PROFILES:
            raise ValueError("invalid analysis profile")
        with self.write() as db:
            run=self.require(db,"run",run_id)
            self.snapshot(run)
            old=db.execute("SELECT * FROM analysis WHERE run_id=? AND profile=? AND engine_version=? AND snapshot_sha256=?",
                           (run["id"],profile,ENGINE_VERSION,run["snapshot_sha256"])).fetchone()
            if old:
                old=row_dict(old)
                if old["state"]=="failed":
                    db.execute("UPDATE analysis SET state='queued',error=NULL,finished=NULL WHERE id=?",(old["id"],))
                return self.require(db,"analysis",old["id"])
            identifier=uuid4().hex
            db.execute("INSERT INTO analysis(id,run_id,profile,engine_version,snapshot_sha256,state,created) VALUES(?,?,?,?,?,'queued',?)",
                       (identifier,run["id"],profile,ENGINE_VERSION,run["snapshot_sha256"],time()))
            return self.require(db,"analysis",identifier)

    def queue_comparison(self, before_id, after_id):
        with self.write() as db:
            before=self.require(db,"run",before_id)
            after=self.require(db,"run",after_id)
            if before["site_id"]!=after["site_id"] or before["id"]==after["id"]:
                raise ValueError("choose two different snapshots from the same site")
            self.snapshot(before)
            self.snapshot(after)
            old=db.execute("SELECT * FROM comparison WHERE before_id=? AND after_id=? AND engine_version=? AND before_sha256=? AND after_sha256=?",
                           (before["id"],after["id"],ENGINE_VERSION,before["snapshot_sha256"],after["snapshot_sha256"])).fetchone()
            if old:
                old=row_dict(old)
                if old["state"]=="failed":
                    db.execute("UPDATE comparison SET state='queued',error=NULL,finished=NULL WHERE id=?",(old["id"],))
                return self.require(db,"comparison",old["id"])
            identifier=uuid4().hex
            db.execute("""INSERT INTO comparison(id,before_id,after_id,engine_version,before_sha256,after_sha256,state,created)
                          VALUES(?,?,?,?,?,?,'queued',?)""",
                       (identifier,before["id"],after["id"],ENGINE_VERSION,before["snapshot_sha256"],after["snapshot_sha256"],time()))
            return self.require(db,"comparison",identifier)

    def comparisons(self, site_id):
        with self.read() as db:
            self.require(db,"site",site_id)
            return [row_dict(r) for r in db.execute(
                "SELECT comparison.* FROM comparison JOIN run ON comparison.after_id=run.id WHERE run.site_id=? ORDER BY comparison.created DESC LIMIT 200",
                (uid(site_id),)
            )]

    def jobs(self):
        with self.read() as db:
            runs=[row_dict(r) for r in db.execute(
                """SELECT run.*,site.name AS site_name,site.seed,project.name AS project_name
                   FROM run JOIN site ON run.site_id=site.id JOIN project ON site.project_id=project.id
                   WHERE run.state NOT IN ('finished','partial','stopped','imported')
                   ORDER BY CASE WHEN run.state IN ('running','pause_requested','stop_requested','finalizing') THEN 0
                                 WHEN run.state IN ('queued','stop_queued') THEN 1 ELSE 2 END, priority DESC,queued"""
            )]
            analysis=[row_dict(r) for r in db.execute(
                "SELECT analysis.*,site.name AS site_name FROM analysis JOIN run ON analysis.run_id=run.id JOIN site ON run.site_id=site.id WHERE analysis.state IN ('queued','running','failed') ORDER BY analysis.created"
            )]
            comparisons=[row_dict(r) for r in db.execute(
                "SELECT comparison.*,site.name AS site_name FROM comparison JOIN run ON comparison.after_id=run.id JOIN site ON run.site_id=site.id WHERE comparison.state IN ('queued','running','failed') ORDER BY comparison.created"
            )]
        for run in runs:
            run["engine_blocked"]=not run["imported"] and run["engine_version"]!=ENGINE_VERSION
        for item in analysis+comparisons:
            item["engine_blocked"]=item["state"] in {"queued","running"} and item["engine_version"]!=ENGINE_VERSION
        return {"runs":runs,"analyses":analysis,"comparisons":comparisons}

    def has_work(self):
        with self.read() as db:
            return bool(db.execute(
                """SELECT 1 FROM run WHERE state IN ('running','pause_requested','stop_requested','finalizing')
                      OR (state IN ('queued','stop_queued') AND engine_version=?)
                   UNION ALL SELECT 1 FROM analysis WHERE state='running' OR (state='queued' AND engine_version=?)
                   UNION ALL SELECT 1 FROM comparison WHERE state='running' OR (state='queued' AND engine_version=?) LIMIT 1""",
                (ENGINE_VERSION,ENGINE_VERSION,ENGINE_VERSION)
            ).fetchone())

    def task_page(self,run_id,*,after_id=0,limit=100,kind="page",query="",state=None,http="all",rendering="all",sort="id",direction="asc",search_by="url"):
        from .site_explorer import task_page,validate_filters,validate_sort
        validate_filters(http,rendering)
        validate_sort(sort,direction,search_by)
        run=self.get("run",run_id)
        if not 1<=limit<=1000 or after_id<0 or len(query)>512 or kind not in {None,"page","asset","sitemap","robots"}:
            raise ValueError("invalid task filter")
        if state not in {None,"pending","leased","done","skipped","failed"}:
            raise ValueError("invalid task state")
        directory=self.run_dir(run)
        path=self.safe_path(directory.relative_to(self.root),"import_tasks.sqlite" if run["imported"] else "crawl.sqlite")
        if not path.is_file():
            if run["state"] in SEALED or (run["state"] in RESUMABLE and (run.get("progress") or {}).get("network_attempts",0)>0):
                raise ValueError("task database is missing")
            return {"tasks":[],"has_more":False,"next_after_id":after_id}
        with open_crawl_readonly(path) as db:
            return task_page(db,after_id=after_id,limit=limit,kind=kind,query=query,
                             state=state,http=http,rendering=rendering,sort=sort,direction=direction,search_by=search_by)

    def graph_studio(self,run_id,*,limit=1000,depth=1,relation="link",aggregation="sample"):
        from .graph_studio import graph_studio
        run=self.get("run",run_id)
        path=self.safe_path(self.run_dir(run).relative_to(self.root),
                            "import_tasks.sqlite" if run["imported"] else "crawl.sqlite")
        if not path.is_file():
            raise ValueError("task database is missing")
        with open_crawl_readonly(path) as db:
            return graph_studio(db,limit=limit,depth=depth,relation=relation,aggregation=aggregation)

    def task_graph(self,run_id,task_id,*,relation="link",limit=10):
        from .site_explorer import neighborhood
        run=self.get("run",run_id)
        path=self.safe_path(self.run_dir(run).relative_to(self.root),
                            "import_tasks.sqlite" if run["imported"] else "crawl.sqlite")
        if not path.is_file():
            raise KeyError("task database not found")
        with open_crawl_readonly(path) as db:
            return neighborhood(db,task_id,relation=relation,limit=limit)

    def task_detail(self,run_id,task_id):
        run=self.get("run",run_id)
        path=self.safe_path(self.run_dir(run).relative_to(self.root),"import_tasks.sqlite" if run["imported"] else "crawl.sqlite")
        if not path.is_file():
            raise ValueError("task database is missing")
        with open_crawl_readonly(path) as db:
            task=db.execute("SELECT id,kind,url,state,attempts,http_status,reason,observation FROM task WHERE id=?",(task_id,)).fetchone()
            if not task:
                raise KeyError("task not found")
            result=dict(task)
            result["observation"]=json.loads(result["observation"] or "{}")
        # This is a read-only projection. Do not rewrite legacy observations
        # or reinterpret incomplete DOM as a passed SEO check.
        from render_evidence import inspect_render_evidence
        result["render_evidence"]=inspect_render_evidence(result)
        return result
