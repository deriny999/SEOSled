"""Consistent offline backup and non-destructive restore of a local workspace."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from time import time
from uuid import uuid4

from .catalog import Workspace, APPLICATION_ID, SCHEMA_VERSION, SEALED, sha256
from .config import ENGINE_VERSION, workspace_path, uid

_UUID = r"[0-9a-f]{32}"
_PREFIX = rf"projects/{_UUID}/sites/{_UUID}/runs/{_UUID}/"
_ARTIFACT = r"(?:manifest\.json|audit\.json|dashboard\.html|pages\.csv|links\.csv|sitemap\.csv|link-issues\.csv|resources\.csv|findings\.sqlite|findings\.csv|developer\.csv|analysis\.xlsx|share\.xlsx|client\.pdf|share\.json)"
_ALLOWED = re.compile(rf"(?:workspace\.sqlite|{_PREFIX}(?:crawl\.sqlite|analysis\.sqlite|import_tasks\.sqlite|snapshot\.json|analyses/{_UUID}/{_ARTIFACT}|comparisons/{_UUID}\.(?:json|sqlite)))\Z")
_MAX_TOTAL = 64*1024**3
_MAX_MANIFEST = 16*1024**2


def _sqlite_copy(source, target):
    a = sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True,timeout=15)
    b = sqlite3.connect(target)
    try:
        a.backup(b)
        if b.execute("PRAGMA quick_check").fetchone()[0]!="ok":
            raise ValueError("SQLite backup failed integrity check")
    finally:
        b.close()
        a.close()


def _members(workspace):
    yield workspace.catalog
    projects=workspace.root/"projects"
    if not projects.exists():
        return
    for path in sorted(projects.rglob("*")):
        if not path.is_file():
            continue
        if path.is_symlink() or workspace.root not in path.resolve().parents:
            raise ValueError("unsafe path in workspace")
        name=path.relative_to(workspace.root).as_posix()
        if _ALLOWED.fullmatch(name):
            yield path


def create_backup(workspace):
    identifier=uuid4().hex
    destination=workspace.safe_path("backups",identifier+".zip")
    destination.parent.mkdir(parents=True,exist_ok=True)
    # Lock the worker first. Hold a catalog write transaction to prevent new
    # mutations while copying SQLite through independent read connections.
    with workspace.worker_lock(), workspace.write() as db:
        if db.execute("""SELECT 1 FROM run WHERE state IN ('running','pause_requested','stop_requested','finalizing')
                         UNION ALL SELECT 1 FROM analysis WHERE state='running'
                         UNION ALL SELECT 1 FROM comparison WHERE state='running' LIMIT 1""").fetchone():
            raise ValueError("recover or pause active work before backup")
        _validate_restored(workspace.root)
        with tempfile.TemporaryDirectory(prefix=".backup-",dir=workspace.root) as folder:
            root=Path(folder)
            copied=root/"copy"
            copied.mkdir()
            manifest={"format":"seosled-workspace","schema_version":SCHEMA_VERSION,"engine_version":ENGINE_VERSION,
                      "created":time(),"files":[]}
            total=0
            temporary=root/"backup.zip"
            with zipfile.ZipFile(temporary,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as archive:
                for source in _members(workspace):
                    name=source.relative_to(workspace.root).as_posix()
                    payload=source
                    if source.suffix==".sqlite":
                        payload=copied/name
                        payload.parent.mkdir(parents=True,exist_ok=True)
                        _sqlite_copy(source,payload)
                    size=payload.stat().st_size
                    total+=size
                    if total>_MAX_TOTAL:
                        raise ValueError("backup exceeds supported archive size")
                    manifest["files"].append({"path":name,"size":size,"sha256":sha256(payload)})
                    archive.write(payload,name)
                archive.writestr("backup-manifest.json",json.dumps(manifest,ensure_ascii=False,indent=2))
            if destination.exists():
                raise ValueError("backup destination already exists")
            os.rename(temporary,destination)
    return {"id":identifier,"name":destination.name,"bytes":destination.stat().st_size,"created":manifest["created"],
            "files":len(manifest["files"])}


def list_backups(workspace):
    directory=workspace.safe_path("backups")
    if not directory.exists():
        return []
    result=[]
    for path in directory.glob("*.zip"):
        if path.is_symlink() or not re.fullmatch(_UUID+r"\.zip",path.name):
            continue
        stat=path.stat()
        result.append({"id":path.stem,"name":path.name,"bytes":stat.st_size,"created":stat.st_mtime})
    return sorted(result,key=lambda item:item["created"],reverse=True)


def _validate_restored(root):
    path=root/"workspace.sqlite"
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        db.row_factory=sqlite3.Row
        if db.execute("PRAGMA application_id").fetchone()[0]!=APPLICATION_ID or db.execute("PRAGMA user_version").fetchone()[0] not in {1,SCHEMA_VERSION}:
            raise ValueError("unsupported workspace catalog")
        if db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("workspace integrity check failed")
        for row in db.execute("SELECT run.*,site.project_id FROM run JOIN site ON run.site_id=site.id"):
            folder=root/"projects"/uid(row["project_id"])/"sites"/uid(row["site_id"])/"runs"/uid(row["id"])
            if row["state"] in SEALED:
                source=folder/"snapshot.json"
                if not source.is_file() or sha256(source)!=row["snapshot_sha256"]:
                    raise ValueError("sealed snapshot missing or changed")
                index=folder/("import_tasks.sqlite" if row["imported"] else "crawl.sqlite")
                if not index.is_file():
                    raise ValueError("sealed task database missing")
            if row["started"] is not None and not row["imported"] and not (folder/"crawl.sqlite").is_file():
                progress=json.loads(row["progress"] or "{}")
                if row["state"] not in {"paused","interrupted","queued","stop_queued"} or progress.get("network_attempts",0):
                    raise ValueError("started crawl database missing")
        for row in db.execute("""SELECT analysis.*,run.site_id,site.project_id FROM analysis
                                 JOIN run ON analysis.run_id=run.id JOIN site ON site.id=run.site_id
                                 WHERE analysis.state='ready'"""):
            folder=root/"projects"/uid(row["project_id"])/"sites"/uid(row["site_id"])/"runs"/uid(row["run_id"])/"analyses"/uid(row["id"])
            if not (folder/"manifest.json").is_file() or not (folder/"audit.json").is_file() or not (folder/"dashboard.html").is_file():
                raise ValueError("ready analysis files missing")
            if not (folder.parent.parent/"analysis.sqlite").is_file():
                raise ValueError("ready analysis index missing")
            meta=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
            if meta.get("source_sha256")!=row["snapshot_sha256"]:
                raise ValueError("ready analysis source mismatch")
            summary=json.loads(row["summary"] or "{}")
            if summary.get("findings") and not (folder/"findings.sqlite").is_file():
                raise ValueError("ready findings index missing")
            for name,entry in (summary.get("exports") or {}).items():
                if entry.get("state")=="ready" and (not _ARTIFACT or not re.fullmatch(_ARTIFACT,name) or not (folder/name).is_file()):
                    raise ValueError("ready professional export missing")
        for row in db.execute("""SELECT comparison.*,run.site_id,site.project_id FROM comparison
                                 JOIN run ON comparison.after_id=run.id JOIN site ON site.id=run.site_id
                                 WHERE comparison.state='ready'"""):
            folder=root/"projects"/uid(row["project_id"])/"sites"/uid(row["site_id"])/"runs"/uid(row["after_id"])/"comparisons"
            if not (folder/(uid(row["id"])+".json")).is_file():
                raise ValueError("ready comparison missing")
            if (json.loads(row["summary"] or "{}").get("findings") is not None
                    and not (folder/(uid(row["id"])+".sqlite")).is_file()):
                raise ValueError("ready comparison index missing")
    finally:
        db.close()
    for path in root.rglob("*.sqlite"):
        db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
        try:
            if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                raise ValueError("restored SQLite failed integrity check")
        finally:
            db.close()


def restore_backup(source, destination):
    source=Path(source)
    destination=workspace_path(destination)
    if destination.exists():
        raise ValueError("restore requires a new, non-existing workspace directory")
    destination.parent.mkdir(parents=True,exist_ok=True)
    temporary=Path(tempfile.mkdtemp(prefix=".seosled-restore-",dir=destination.parent))
    try:
        with zipfile.ZipFile(source,"r") as archive:
            infos=archive.infolist()
            names=[entry.filename for entry in infos]
            if len(names)!=len(set(names)) or "backup-manifest.json" not in names:
                raise ValueError("invalid backup member list")
            if archive.getinfo("backup-manifest.json").file_size>_MAX_MANIFEST:
                raise ValueError("backup manifest too large")
            manifest=json.loads(archive.read("backup-manifest.json"))
            if manifest.get("format")!="seosled-workspace" or manifest.get("schema_version") not in {1,SCHEMA_VERSION}:
                raise ValueError("unsupported backup format")
            entries=manifest.get("files")
            if not isinstance(entries,list) or sum(i.file_size for i in infos)>_MAX_TOTAL:
                raise ValueError("backup size or manifest is invalid")
            entries_by_name={item["path"]:item for item in entries}
            if len(entries_by_name)!=len(entries) or set(entries_by_name)|{"backup-manifest.json"}!=set(names):
                raise ValueError("manifest and archive differ")
            if "workspace.sqlite" not in entries_by_name:
                raise ValueError("workspace catalog missing")
            for name,item in entries_by_name.items():
                if not _ALLOWED.fullmatch(name):
                    raise ValueError("unsafe backup path")
                info=archive.getinfo(name)
                if info.is_dir() or info.file_size!=item["size"]:
                    raise ValueError("backup member size mismatch")
                target=temporary.joinpath(*name.split("/"))
                target.parent.mkdir(parents=True,exist_ok=True)
                digest=hashlib.sha256()
                length=0
                with archive.open(info) as src,target.open("xb") as dst:
                    while chunk:=src.read(1024*1024):
                        length+=len(chunk)
                        if length>item["size"]:
                            raise ValueError("backup member size exceeded")
                        digest.update(chunk)
                        dst.write(chunk)
                if length!=item["size"] or digest.hexdigest()!=item["sha256"]:
                    raise ValueError("backup checksum mismatch")
        _validate_restored(temporary)
        # A restored workspace may be opened on another computer. Keep queued
        # network work on hold until its operator explicitly resumes it.
        db=sqlite3.connect(temporary/"workspace.sqlite")
        try:
            rows=db.execute("SELECT id FROM run WHERE state IN ('queued','stop_queued')").fetchall()
            db.executemany("UPDATE run SET state='paused',reason='restored_workspace' WHERE id=?",rows)
            db.executemany("INSERT INTO event(run_id,time,action,detail) VALUES(?,?,'restored_workspace','queued work held')",
                           [(row[0],time()) for row in rows])
            db.commit()
        finally:
            db.close()
        if destination.exists():
            raise ValueError("restore destination already exists")
        os.rename(temporary,destination)
        return destination
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
