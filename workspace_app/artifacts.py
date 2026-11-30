"""Snapshot publication and offline analysis indexes."""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from pathlib import Path
from time import time
from uuid import uuid4

from compare import _report_parts, compare_reports
from crawler import APPLICATION_ID as CRAWL_ID
from report_bundle import load_bundle_source, write_bundle
from audit import audit_report
from .catalog import SEALED, sha256
from .config import ENGINE_VERSION, make_config, json_text, uid


def atomic_json(path: Path, data: dict, *, checksum=False) -> str | None:
    if path.exists():
        raise ValueError("immutable artifact already exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=path.parent, prefix=".pending-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        # The workspace worker lock serializes publication. Hash the exact
        # serialized bytes before rename if the writer will reuse its in-memory
        # report for sealing. Recovery still decodes the published file.
        digest=sha256(temporary) if checksum else None
        if path.exists():
            raise ValueError("immutable artifact already exists")
        os.rename(temporary, path)
        return digest
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def coverage_summary(report):
    counts = report.get("counts", {})
    return {
        "complete": report.get("complete") is True,
        "ready_for_analysis": report.get("ready_for_analysis") is True,
        "scope_mode": report.get("coverage", {}).get("scope_mode", "spider"),
        "reasons": report.get("coverage", {}).get("reasons", []),
        "limited": report.get("coverage", {}).get("limited", False),
        "counts": counts,
        "html_pages": report.get("html_pages"),
        "sitemap_gaps": len(report.get("sitemap_gaps") or []),
        "rendering_counts":report.get("rendering_counts",{}),
        "rendering":report.get("rendering","static_html"),
    }


def seal_existing(workspace, run, path, *, report=None, published_sha256=None):
    """Seal freshly published bytes or recover a publication after a crash.

    A fresh in-memory report is accepted only with the checksum produced
    by the atomic writer. Never decode a second copy while retaining it.
    """
    if report is None:
        if published_sha256 is not None:
            raise ValueError("snapshot publication checksum without report")
        report,checksum=load_bundle_source(path)
    else:
        if not published_sha256:
            raise ValueError("snapshot publication checksum missing")
        checksum=sha256(path)
        if checksum!=published_sha256:
            raise ValueError("snapshot publication checksum mismatch")
    _report_parts(report, "snapshot")
    if report.get("workspace_run_id") != run["id"]:
        raise ValueError("snapshot identity mismatch")
    site = workspace.get("site",run["site_id"])
    if report.get("profile",{}).get("seed") != site["seed"]:
        raise ValueError("snapshot seed mismatch")
    if run["seal_state"] not in {"finished","partial","stopped"}:
        raise ValueError("snapshot publication intent missing")
    expected = report.get("workspace_terminal_state")
    if expected != run["seal_state"] or (expected=="finished" and report.get("complete") is not True):
        raise ValueError("snapshot publication state mismatch")
    summary=coverage_summary(report)
    with workspace.write() as db:
        latest=workspace.require(db,"run",run["id"])
        if latest["state"] in SEALED:
            if latest["snapshot_sha256"] != checksum:
                raise ValueError("sealed snapshot checksum mismatch")
            return
        if latest["state"]!="finalizing":
            raise ValueError("run is not being finalized")
        db.execute("""UPDATE run SET state=?,finished=?,coverage=?,snapshot_sha256=?,reason=?,error=NULL
                      WHERE id=?""",
                   (expected,report.get("workspace_finished_at",time()),json_text(summary),checksum,
                    report.get("workspace_stop_reason"),run["id"]))
        workspace.event(db,run["id"],"sealed",expected)
        # Create the requested analysis atomically with catalog publication.
        db.execute("""INSERT OR IGNORE INTO analysis(id,run_id,profile,engine_version,snapshot_sha256,state,created)
                      VALUES(?,?,?,?,?,'queued',?)""",
                   (uuid4().hex,run["id"],run["config"]["analysis_profile"],ENGINE_VERSION,checksum,time()))


def analysis_summary(audit):
    site = audit.get("site") or {}
    pages = site.get("pages") or []
    categories = {}
    for page in pages:
        status = (page.get("indexability") or {}).get("status","unknown")
        categories[status] = categories.get(status,0)+1
    seo = audit.get("seo") or {}
    issues = {}
    for page in seo.get("pages",[]):
        for issue in set(page.get("issues",[])):
            issues[issue] = issues.get(issue,0)+1
    links = audit.get("links") or {}
    return {
        "coverage": audit.get("coverage"),
        "modules": audit.get("modules"),
        "pages": len(pages),
        "indexability": categories,
        "link_groups": {key:len(value) for key,value in links.items() if isinstance(value,list)},
        "seo_issues": issues,
    }


def _analysis_index(workspace, analysis, audit):
    """Derived per-run SQLite index. No network data is overwritten."""
    directory = workspace.run_dir(analysis["run_id"])
    db = sqlite3.connect(directory/"analysis.sqlite",isolation_level=None)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS page_result(
                          analysis_id TEXT NOT NULL,url TEXT NOT NULL,payload TEXT NOT NULL,
                          PRIMARY KEY(analysis_id,url))""")
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM page_result WHERE analysis_id=?",(analysis["id"],))
        pages = {item["url"]:item for item in (audit.get("seo") or {}).get("pages",[]) if isinstance(item,dict) and "url" in item}
        db.executemany("INSERT INTO page_result VALUES(?,?,?)", (
            (analysis["id"],item["url"],json_text({"site":item,"seo":pages.get(item["url"])}))
            for item in (audit.get("site") or {}).get("pages",[])
        ))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _validate_analysis_manifest(analysis,directory):
    if analysis["engine_version"]!=ENGINE_VERSION:
        raise ValueError("analysis was interrupted by a version change; queue a new analysis")
    manifest=json.loads((directory/"manifest.json").read_text(encoding="utf-8"))
    if (manifest["source_sha256"]!=analysis["snapshot_sha256"] or manifest["analysis_profile"]!=analysis["profile"]
            or manifest["engine_version"]!=analysis["engine_version"]):
        raise ValueError("analysis manifest mismatch")


def _index_analysis(workspace,analysis,directory,report,audit):
    # These are derived indexes, never writes to the immutable snapshot.
    from .findings_store import build_index
    _analysis_index(workspace,analysis,audit)
    summary=analysis_summary(audit)
    summary["findings"]=build_index(directory,report,audit,analysis["snapshot_sha256"])
    return summary


def _publish_analysis(workspace,analysis,run,directory,summary):
    # Called only after the large source/audit objects are released.
    from .findings_store import open_index
    from professional_exports import export_all
    with open_index(directory/"findings.sqlite") as index:
        summary["exports"]=export_all(directory,summary["findings"],run.get("coverage") or {},index)
    with workspace.write() as db:
        db.execute("UPDATE analysis SET state='ready',finished=?,summary=?,error=NULL WHERE id=? AND state='running'",
                   (time(),json_text(summary),analysis["id"]))


def _analysis_source(workspace,analysis):
    run=workspace.get("run",analysis["run_id"])
    if run["snapshot_sha256"]!=analysis["snapshot_sha256"]:
        raise ValueError("analysis source mismatch")
    source=workspace.snapshot(run)
    return run,source


def finish_analysis(workspace, analysis):
    """Recovery path: reconstruct only derived outputs from published files."""
    directory=workspace.analysis_dir(analysis)
    _validate_analysis_manifest(analysis,directory)
    run,source=_analysis_source(workspace,analysis)
    report,digest=load_bundle_source(source,expected_sha256=analysis["snapshot_sha256"])
    with (directory/"audit.json").open(encoding="utf-8") as stream:
        audit=json.load(stream)
    summary=_index_analysis(workspace,analysis,directory,report,audit)
    del report,audit
    _publish_analysis(workspace,analysis,run,directory,summary)


def analyze(workspace, analysis):
    if analysis["engine_version"]!=ENGINE_VERSION:
        raise ValueError("analysis version differs; queue a new analysis")
    run,source=_analysis_source(workspace,analysis)
    directory=workspace.analysis_dir(analysis)
    if directory.exists():
        finish_analysis(workspace,analysis)
        return
    report,digest=load_bundle_source(source,expected_sha256=analysis["snapshot_sha256"])
    audit=audit_report(report,profile=analysis["profile"])
    write_bundle(report,audit,directory,digest=digest,profile=analysis["profile"],
                 engine_version=analysis["engine_version"])
    _validate_analysis_manifest(analysis,directory)
    # Keep shared references from the freshly calculated audit rather than
    # decoding two independent object graphs from the just-written JSON.
    summary=_index_analysis(workspace,analysis,directory,report,audit)
    del report,audit
    _publish_analysis(workspace,analysis,run,directory,summary)


def page_analysis(workspace, analysis_id, url):
    analysis=workspace.get("analysis",analysis_id)
    if analysis["state"]!="ready":
        raise ValueError("analysis not ready")
    path=workspace.run_dir(analysis["run_id"])/"analysis.sqlite"
    if not path.is_file():
        raise ValueError("analysis index missing")
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("PRAGMA query_only=ON")
        row=db.execute("SELECT payload FROM page_result WHERE analysis_id=? AND url=?",(analysis["id"],url)).fetchone()
        return json.loads(row[0]) if row else None
    finally:
        db.close()


def _registry_index(workspace,run,report,temporary):
    from audit import audit_report
    from .findings_store import build_index
    # Reuse a current deep index; otherwise spool evaluations to disk. No
    # full PASS/UNKNOWN result dictionaries for both snapshots in memory.
    for analysis in workspace.run_detail(run["id"])["analyses"]:
        if (analysis["state"]=="ready" and analysis["profile"]=="deep" and analysis["engine_version"]==ENGINE_VERSION
                and analysis["snapshot_sha256"]==run["snapshot_sha256"]):
            path=workspace.analysis_dir(analysis)/"findings.sqlite"
            if path.is_file():
                return path
    temporary.mkdir(parents=True)
    build_index(temporary,report,audit_report(report,profile="deep"),run["snapshot_sha256"])
    return temporary/"findings.sqlite"


def _comparison_rows(left,right):
    from .findings_store import open_index,_decode
    # Only FAIL identities and their counterpart evidence can contribute to
    # the delta. Both databases are opened read-only and query-only.
    with open_index(left) as db:
        db.execute("ATTACH DATABASE ? AS later",(right.resolve().as_uri()+"?mode=ro",))
        try:
            ids="SELECT id FROM main.result WHERE status='FAIL' UNION SELECT id FROM later.result WHERE status='FAIL'"
            before={row["id"]:_decode(row) for row in db.execute("SELECT * FROM main.result WHERE id IN ("+ids+")")}
            after={row["id"]:_decode(row) for row in db.execute("SELECT * FROM later.result WHERE id IN ("+ids+")")}
        finally:
            db.execute("DETACH DATABASE later")
    return before,after


def _historical_regressions(workspace,before,delta):
    from .findings_store import open_index
    from findings import PASS
    if before["imported"]:
        return
    candidates={x["id"]:x for x in delta["items"] if x["status"]=="new" and x["reason"]=="previously_passed"
                and x["after"]["rule_id"] not in {"dup.title","dup.description","dup.text","dup.similar","graph.orphan"}}
    if not candidates:
        return
    with workspace.read() as db:
        analyses=[dict(row) for row in db.execute("""SELECT analysis.* FROM analysis JOIN run ON run.id=analysis.run_id
                   WHERE run.site_id=? AND run.created<? AND run.imported=0 AND run.finished<=?
                   AND analysis.state='ready' AND analysis.engine_version=? ORDER BY run.created DESC""",
                   (before["site_id"],before["created"],before["started"] or before["created"],ENGINE_VERSION))]
    for analysis in analyses:
        if not candidates:
            break
        path=workspace.analysis_dir(analysis)/"findings.sqlite"
        if not path.is_file():
            continue
        with open_index(path) as db:
            for row in db.execute("SELECT id,rule_version FROM result WHERE status='FAIL'"):
                item=candidates.get(row["id"])
                if item is not None and item["after"]["rule_version"]==row["rule_version"]:
                    item["status"]="regression"
                    item["reason"]="older_observed_fail_then_pass_then_fail"
                    delta["counts"]["new"]-=1
                    delta["counts"]["regression"]+=1
                    del candidates[row["id"]]


def comparison_summary(result):
    from .compare_studio import comparison_metrics
    pages=result["pages"]
    return {
        "profile": result["profile"],
        "coverage": result["coverage"],
        "graph_status":result.get("graph",{}).get("status"),
        "limitations":result.get("limitations",[]),
        "shared_observed":pages.get("shared_observed_count"),
        "changed":len(pages.get("changes",[])),
        "first_observed":len(pages.get("first_observed",[])),
        "not_observed_after":len(pages.get("not_observed_after",[])),
        "only_before":len(pages.get("only_before",[])),
        "only_after":len(pages.get("only_after",[])),
        "unavailable_fields_pages":len(pages.get("unavailable",[])),
        "findings":(result.get("findings") or {}).get("counts"),
        "studio":comparison_metrics(result),
    }


def compare(workspace, comparison):
    if comparison["engine_version"]!=ENGINE_VERSION:
        raise ValueError("comparison version differs; create a new comparison")
    before=workspace.snapshot(comparison["before_id"],verify=True)
    after=workspace.snapshot(comparison["after_id"],verify=True)
    path=workspace.comparison_path(comparison)
    if path.exists():
        result=json.loads(path.read_text(encoding="utf-8"))
        if result.get("workspace_comparison_id")!=comparison["id"]:
            raise ValueError("comparison identity mismatch")
    else:
        from findings import compare_findings
        before_report=json.loads(before.read_text(encoding="utf-8"))
        after_report=json.loads(after.read_text(encoding="utf-8"))
        result=compare_reports(before_report,after_report)
        left=workspace.get("run",comparison["before_id"]);right=workspace.get("run",comparison["after_id"])
        with tempfile.TemporaryDirectory(prefix=".comparison-",dir=workspace.root) as folder:
            folder=Path(folder)
            left_index=_registry_index(workspace,left,before_report,folder/"before")
            right_index=_registry_index(workspace,right,after_report,folder/"after")
            old_rows,new_rows=_comparison_rows(left_index,right_index)
        same_scope=(result["profile"]["status"]=="matched"
                    and (result.get("graph") or {}).get("status")=="complete_within_crawl"
                    and before_report.get("complete") is True and after_report.get("complete") is True
                    and before_report.get("profile",{}).get("mode","spider")=="spider"
                    and after_report.get("profile",{}).get("mode","spider")=="spider")
        delta=compare_findings(before_report,after_report,old_rows,new_rows,comparable_global=same_scope)
        if left["created"]<right["created"] and not right["imported"]:
            _historical_regressions(workspace,left,delta)
        result["findings"]=delta
        result["workspace_comparison_id"]=comparison["id"]
        result["workspace_before_sha256"]=comparison["before_sha256"]
        result["workspace_after_sha256"]=comparison["after_sha256"]
        atomic_json(path,result)
    if result.get("workspace_before_sha256")!=comparison["before_sha256"] or result.get("workspace_after_sha256")!=comparison["after_sha256"]:
        raise ValueError("comparison source mismatch")
    if isinstance(result.get("findings"),dict):
        from .findings_store import build_delta_index
        build_delta_index(path.with_suffix(".sqlite"),result["findings"],
                          {"before":comparison["before_sha256"],"after":comparison["after_sha256"],
                           "engine_version":comparison["engine_version"]},result=result)
    with workspace.write() as db:
        db.execute("UPDATE comparison SET state='ready',finished=?,summary=?,error=NULL WHERE id=? AND state='running'",
                   (time(),json_text(comparison_summary(result)),comparison["id"]))


def imported_progress(report):
    """Summarize recorded attempts without treating reservations as HTTP facts.

    Historic formats may omit dependency logs. In that case expose only
    the known main-attempt count, explicitly scoped; never invent JS totals.
    """
    from math import isfinite
    states=("pending","leased","done","skipped","failed")
    counts=dict.fromkeys(states,0)
    by_kind={}
    for task in report["tasks"]:
        state=task.get("state","unknown")
        if not isinstance(state,str):
            state="unknown"
        kind=task["kind"]
        bucket=by_kind.setdefault(kind,dict.fromkeys(states,0))
        counts[state]=counts.get(state,0)+1
        bucket[state]=bucket.get(state,0)+1
    attempts=report.get("attempts")
    main_known=isinstance(attempts,list) and all(isinstance(a,dict) for a in attempts)
    main_reused=sum(a.get("reused_from") is not None for a in attempts) if main_known else None
    main_network=len(attempts)-main_reused if main_known else None
    render=report.get("render_requests")
    # A recorded response may have no HTTP status (transport failure), but
    # it must have a completion timestamp. An unfinished reservation is
    # separate evidence, not a completed network attempt.
    render_known=isinstance(render,list) and all(isinstance(a,dict) and "finished" in a and
        (a["finished"] is None or type(a["finished"]) in (int,float) and isfinite(a["finished"]))
        for a in render)
    if render_known:
        completed=[a for a in render if a["finished"] is not None]
        render_reused=sum(a.get("reused_from") is not None for a in completed)
        render_network=len(completed)-render_reused
        unfinished=len(render)-len(completed)
    else:
        mode=(report["profile"] if isinstance(report.get("profile"),dict) else {}).get("rendering")
        explicit_static=(report.get("rendering")=="static_html" or mode=="static") and \
                        report.get("rendering")!="isolated_javascript" and mode!="javascript"
        render_network=render_reused=unfinished=0 if explicit_static and render is None else None
    complete_log=main_known and render_network is not None
    result={"known_tasks":len(report["tasks"]),"terminal_tasks":sum(counts.get(k,0) for k in ("done","skipped","failed")),
            "pending_tasks":counts["pending"]+counts["leased"],"counts":counts,"by_kind":by_kind,
            "main_network_attempts":main_network,"network_attempts":main_network+render_network if complete_log else main_network,
            "network_attempts_scope":"all_recorded" if complete_log else "main_only" if main_known else "unknown",
            "reused_observations":main_reused+render_reused if complete_log else main_reused,
            "render_network_attempts":render_network,"render_reused_observations":render_reused,
            "render_unfinished_reservations":unfinished,"known_queue_eta_seconds":None,
            "queue_drained":sum(counts[k] for k in ("done","skipped","failed"))==len(report["tasks"])}
    dispatch=report.get("dispatch_summary")
    if isinstance(dispatch,dict) and all(k in {"reserved","finished","abandoned"} and type(v) is int and v>=0
                                       for k,v in dispatch.items()):
        result["dispatch_summary"]=dispatch.copy()
    return result


def import_snapshot(workspace, site_id, source: Path):
    """Import historical JSON as sealed, not resumable; never execute its URLs."""
    if source.stat().st_size>256*1024*1024:
        raise ValueError("legacy JSON import exceeds 256 MiB")
    site=workspace.get("site",site_id)
    report=json.loads(source.read_text(encoding="utf-8-sig"))
    _report_parts(report,"legacy snapshot")
    if report.get("profile",{}).get("seed") != site["seed"]:
        raise ValueError("legacy snapshot seed differs from selected site")
    for task in report["tasks"]:
        if not isinstance(task,dict) or not isinstance(task.get("url"),str) or task.get("kind") not in {"page","asset","robots","sitemap"}:
            raise ValueError("invalid legacy task")
    identifier=uuid4().hex
    directory=workspace.safe_path("projects",site["project_id"],"sites",site["id"],"runs",identifier)
    with workspace.worker_lock():
        with workspace.write() as db:
            project=workspace.require(db,"project",site["project_id"])
            if project["archived"] or site["archived"]:
                raise ValueError("project or site is archived")
            directory.mkdir(parents=True,exist_ok=False)
            now=time()
            db.execute("""INSERT INTO run(id,site_id,config,engine_version,user_agent,state,created,queued,imported,reason)
                          VALUES(?,?,?,?,?,'finalizing',?,?,1,'legacy_import')""",
                       (identifier,site["id"],json_text(site["defaults"]),str(report.get("crawler_version","unknown")),
                        str(report.get("profile",{}).get("product_token","unknown")),now,now))
            workspace.event(db,identifier,"legacy_import_started")
        # Store the exact parsed historical observations, adding only provenance
        # in the workspace catalog. Original run settings remain in snapshot.
        try:
            atomic_json(directory/"snapshot.json",report)
            index=sqlite3.connect(directory/"import_tasks.sqlite")
            try:
                index.execute(f"PRAGMA application_id={CRAWL_ID}")
                index.execute("""CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,state TEXT,attempts INTEGER,
                                                 http_status INTEGER,reason TEXT,observation TEXT)""")
                index.executemany("INSERT INTO task(kind,url,state,attempts,http_status,reason,observation) VALUES(?,?,?,?,?,?,?)",(
                    (task["kind"],task["url"],task.get("state"),task.get("attempts"),task.get("http_status"),task.get("reason"),
                     json_text(task.get("observation") or {})) for task in report["tasks"]
                ))
                index.commit()
            finally:
                index.close()
            checksum=sha256(directory/"snapshot.json")
            progress=imported_progress(report)
            with workspace.write() as db:
                db.execute("""UPDATE run SET state='imported',finished=?,snapshot_sha256=?,coverage=?,progress=? WHERE id=?""",
                           (now,checksum,json_text(coverage_summary(report)),json_text(progress),identifier))
                workspace.event(db,identifier,"legacy_imported")
        except BaseException:
            with workspace.write() as db:
                db.execute("UPDATE run SET state='import_failed',error='legacy import incomplete' WHERE id=?",(identifier,))
            raise
    return workspace.get("run",identifier)
