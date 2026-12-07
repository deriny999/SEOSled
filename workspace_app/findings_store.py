"""Persistent per-analysis rule results; bounded queries and workflow metadata."""
from __future__ import annotations

from collections import defaultdict
import json
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

from findings import RULES, RULESET_VERSION, FAIL, STATES, SEVERITIES, iter_results
from .catalog import sha256
from .config import json_text, uid

DB_ID=0x53454F46
MAX_RECHECK_URLS=50000


def build_index(directory, report, audit, source_sha256):
    path=directory/"findings.sqlite"
    if path.is_file():
        with open_index(path) as db:
            meta=json.loads(db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()[0])
            if meta!={"ruleset_version":RULESET_VERSION,"source_sha256":source_sha256}:
                raise ValueError("findings index identity mismatch")
            return json.loads(db.execute("SELECT value FROM meta WHERE key='summary'").fetchone()[0])
    fd,tmp=tempfile.mkstemp(prefix=".findings-",suffix=".sqlite",dir=directory)
    os.close(fd);tmp=Path(tmp)
    try:
        db=sqlite3.connect(tmp)
        try:
            db.execute(f"PRAGMA application_id={DB_ID}")
            db.execute("PRAGMA user_version=1")
            db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            db.execute("""CREATE TABLE result(id TEXT PRIMARY KEY,rule_id TEXT NOT NULL,rule_version INTEGER NOT NULL,
                        url TEXT NOT NULL,target TEXT,discriminator TEXT,status TEXT NOT NULL,
                        severity TEXT NOT NULL,confidence TEXT NOT NULL,group_id TEXT NOT NULL,evidence TEXT NOT NULL)""")
            # Stream rule evaluations into SQLite. The raw snapshot/legacy audit
            # still use memory, but the full evaluation table need not.
            db.executemany("""INSERT INTO result VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET status=excluded.status,severity=excluded.severity,
                confidence=excluded.confidence,evidence=excluded.evidence,group_id=excluded.group_id
                WHERE CASE excluded.status WHEN 'FAIL' THEN 5 WHEN 'UNKNOWN' THEN 4 WHEN 'PASS' THEN 3 WHEN 'NOT_APPLICABLE' THEN 2 ELSE 1 END
                    > CASE result.status WHEN 'FAIL' THEN 5 WHEN 'UNKNOWN' THEN 4 WHEN 'PASS' THEN 3 WHEN 'NOT_APPLICABLE' THEN 2 ELSE 1 END""",(
                (r["id"],r["rule_id"],r["rule_version"],r["url"],r["target"],json_text(r["discriminator"]),
                 r["status"],r["severity"],r["confidence"],r["group_id"],json_text(r["evidence"])) for r in iter_results(report,audit)
            ))
            db.execute("CREATE INDEX result_status_rule ON result(status,rule_id,id)")
            db.execute("CREATE INDEX result_group ON result(group_id,status,id)")
            db.execute("CREATE INDEX result_url ON result(url,id)")
            # Cover bounded substring/ID selection without reading every JSON payload.
            db.execute("CREATE INDEX result_search_cover ON result(status,id,url,target,rule_id,severity,group_id)")
            counts=dict.fromkeys(STATES,0);by_rule={rid:dict.fromkeys(STATES,0) for rid in RULES}
            for rid,status,n in db.execute("SELECT rule_id,status,COUNT(*) FROM result GROUP BY rule_id,status"):
                counts[status]+=n;by_rule[rid][status]=n
            severity=dict.fromkeys(SEVERITIES,0)
            for level,n in db.execute("SELECT severity,COUNT(*) FROM result WHERE status='FAIL' GROUP BY severity"):
                severity[level]=n
            affected,group_count=db.execute("SELECT COUNT(DISTINCT url),COUNT(DISTINCT group_id) FROM result WHERE status='FAIL'").fetchone()
            summary={"ruleset_version":RULESET_VERSION,"counts":counts,"by_rule":by_rule,"severity":severity,
                     "affected_urls":affected,"groups":group_count}
            db.execute("INSERT INTO meta VALUES('identity',?)",(json_text({"ruleset_version":RULESET_VERSION,"source_sha256":source_sha256}),))
            db.execute("INSERT INTO meta VALUES('summary',?)",(json_text(summary),))
            db.commit()
            if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                raise ValueError("findings index integrity failure")
        finally:
            db.close()
        os.rename(tmp,path)
        return summary
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def open_index(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA application_id").fetchone()[0]!=DB_ID or db.execute("PRAGMA user_version").fetchone()[0]!=1:
            raise ValueError("unsupported findings index")
        yield db
    finally:
        db.close()


def _decode(row):
    result=dict(row)
    result["evidence"]=json.loads(result["evidence"])
    result["discriminator"]=json.loads(result["discriminator"])
    return result


def index_path(workspace, analysis_id):
    analysis=workspace.get("analysis",analysis_id)
    if analysis["state"]!="ready":
        raise ValueError("analysis not ready")
    path=workspace.analysis_dir(analysis)/"findings.sqlite"
    if not path.is_file():
        raise ValueError("recalculate this older analysis to obtain the rule registry")
    return analysis,path


WORKFLOW_STATES=("open","in_progress","accepted","excluded")
CATEGORIES=frozenset(rule.category for rule in RULES.values())


@contextmanager
def bounded_query(db):
    from time import monotonic
    deadline=monotonic()+5.0
    db.set_progress_handler(lambda:int(monotonic()>deadline),2000)
    try:
        yield
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc).lower():
            raise ValueError("finding query exceeded the local read budget; narrow the filters") from exc
        raise
    finally:
        db.set_progress_handler(None,0)


@contextmanager
def open_workflow_index(workspace,path):
    # Attach the catalog read-only to the read-only evidence index. Join only
    # matching site/identity/rule-version decisions, never load every note
    # in the site into the Python heap for a page of 50 findings.
    with open_index(path) as db:
        db.execute("ATTACH DATABASE ? AS workflow_catalog",
                   (workspace.catalog.resolve().as_uri()+"?mode=ro",))
        with bounded_query(db):
            yield db


_WORKFLOW_JOIN="""LEFT JOIN workflow_catalog.finding_workflow w
 ON w.site_id=? AND w.finding_id=r.id AND w.rule_version=r.rule_version"""
_WORKFLOW_STATE="COALESCE(w.state,'open')"


def _overview_saved_severity(db,analysis,run):
    """Use the already-built immutable index summary only when its identity
    and published catalog copy agree. Missing/legacy/inconsistent aggregate
    metadata falls back to the exact bounded row query, never to zero counts.
    """
    try:
        meta={k:json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM meta WHERE key IN ('identity','summary')")}
        identity=meta["identity"];summary=meta["summary"]
        published=analysis["summary"]["findings"]
        severity=summary["severity"];total=summary["counts"]["FAIL"]
        source=identity["source_sha256"]
        if (not isinstance(source,str) or not source
                or source!=analysis["snapshot_sha256"] or source!=run["snapshot_sha256"]
                or identity["ruleset_version"]!=summary["ruleset_version"]
                or summary!=published or set(severity)!=set(SEVERITIES)
                or type(total) is not int or total<0
                or any(type(n) is not int or n<0 for n in severity.values())
                or sum(severity.values())!=total):
            return None
        return severity
    except (KeyError,TypeError,AttributeError,ValueError):
        return None
    except sqlite3.OperationalError as exc:
        # A genuinely older index without metadata can use the old row path;
        # a query interruption or other database error must remain visible.
        if "no such table: meta" in str(exc).lower():
            return None
        raise


def _overview_rows(db,site_id):
    return db.execute(f"""SELECT r.severity,{_WORKFLOW_STATE},COUNT(*)
               FROM result r {_WORKFLOW_JOIN} WHERE r.status='FAIL'
               GROUP BY r.severity,{_WORKFLOW_STATE}""",(site_id,))


def issue_overview(workspace,analysis_id):
    analysis,path=index_path(workspace,analysis_id)
    run=workspace.get("run",analysis["run_id"])
    by_severity={key:dict.fromkeys(WORKFLOW_STATES,0) for key in SEVERITIES}
    with open_workflow_index(workspace,path) as db:
        # One read transaction pins the aggregate and sparse decisions.
        db.execute("BEGIN")
        severity=_overview_saved_severity(db,analysis,run)
        if severity is None:
            for level,state,n in _overview_rows(db,run["site_id"]):
                by_severity[level][state]+=n
        else:
            for level,n in severity.items():by_severity[level]["open"]=n
            # Start at this site's saved decisions, not all FAIL rows. Match
            # exact finding identity AND rule version, and ignore non-FAIL.
            for level,state,n in db.execute("""SELECT r.severity,w.state,COUNT(*)
                    FROM workflow_catalog.finding_workflow w
                    CROSS JOIN result r ON r.id=w.finding_id AND r.rule_version=w.rule_version
                    WHERE w.site_id=? AND r.status='FAIL' AND w.state!='open'
                    GROUP BY r.severity,w.state""",(run["site_id"],)):
                if (level not in by_severity or state not in WORKFLOW_STATES or state=="open"
                        or type(n) is not int or n<1 or n>by_severity[level]["open"]):
                    raise ValueError("finding workflow exceeds saved aggregate")
                by_severity[level]["open"]-=n
                by_severity[level][state]+=n
    counts={state:sum(v[state] for v in by_severity.values()) for state in WORKFLOW_STATES}
    return {"schema_version":1,"analysis_id":analysis["id"],"counts":counts,
            "by_severity":by_severity,"total_fail":sum(counts.values()),
            "actionable":counts["open"]+counts["in_progress"]}


def link_target_review(workspace,analysis_id,*,limit=500):
    """Read-only bounded list of targets without a final recorded HTTP code.
    It does not assert that a request was never attempted, or launch a crawl."""
    from crawler import origin
    if type(limit) is not int or not 1<=limit<=500:
        raise ValueError("link target review limit must be 1..500")
    analysis,path=index_path(workspace,analysis_id)
    run=workspace.get("run",analysis["run_id"])
    site=workspace.get("site",run["site_id"])
    scope=origin(site["seed"])
    with open_index(path) as db,bounded_query(db):
        rows=db.execute("""SELECT target,COUNT(*) AS pairs FROM result
            WHERE status='UNKNOWN' AND rule_id='link.target' AND target IS NOT NULL
            AND CASE WHEN json_valid(evidence) THEN json_type(evidence,'$.http_status') END='null'
            GROUP BY target ORDER BY pairs DESC,target LIMIT ?""",(limit+1,)).fetchall()
    targets=[];excluded=0
    for row in rows[:limit]:
        url=row["target"]
        if (not isinstance(url,str) or len(url)>8192 or any(ord(c)<32 or ord(c)==127 for c in url)
                or origin(url)!=scope):
            excluded+=1
            continue
        targets.append({"url":url,"pairs":row["pairs"]})
    return {"analysis_id":analysis["id"],"targets":targets,"limit":limit,
            "truncated":len(rows)>limit,"excluded":excluded,
            "basis":"unknown_link_target_without_final_http"}


_SEARCH_INDEX_COLUMNS=("status","id","url","target","rule_id","severity","group_id")
_GROUP_INDEX_COLUMNS=("group_id","status","id")


def _has_read_index(db,name,columns):
    # Names are internal constants, not request parameters. Old immutable
    # indices remain usable without any migration or write.
    if name not in {"result_search_cover","result_group"}:
        raise ValueError("unsupported finding index")
    found=next((r for r in db.execute("PRAGMA index_list(result)") if r["name"]==name),None)
    return (found is not None and not found["partial"]
            and tuple(r["name"] for r in db.execute("PRAGMA index_info("+name+")"))==columns)


def _legacy_result_rows(db,clauses,params,limit):
    return db.execute(f"""SELECT r.*,w.state AS workflow_state,w.note AS workflow_note,
                   w.updated AS workflow_updated FROM result r {_WORKFLOW_JOIN}
                   WHERE {' AND '.join(clauses)} ORDER BY r.id LIMIT ?""",(*params,limit+1)).fetchall()


def _decided_result_rows(db,clauses,params,limit):
    # A non-open state requires an explicit current decision. Start from the
    # site-local sparse workflow, not millions of immutable rule results.
    # Same site, finding ID and rule version as the legacy LEFT JOIN. Keep
    # every filter before LIMIT and the existing read deadline/transaction.
    return db.execute(f"""SELECT r.*,w.state AS workflow_state,w.note AS workflow_note,
                   w.updated AS workflow_updated
                   FROM workflow_catalog.finding_workflow w CROSS JOIN result r
                   ON r.id=w.finding_id AND r.rule_version=w.rule_version
                   WHERE w.site_id=? AND {' AND '.join(clauses)}
                   ORDER BY r.id LIMIT ?""",(*params,limit+1)).fetchall()


def _covered_result_rows(db,clauses,params,limit,workflow_state):
    # The optional workflow condition is inside ID selection, never applied
    # after LIMIT. Retrieve JSON/evidence and workflow details only for the
    # selected bounded IDs. One SQL statement shares one read snapshot.
    join=_WORKFLOW_JOIN if workflow_state is not None else ""
    selected_params=params if workflow_state is not None else params[1:]
    return db.execute(f"""WITH selected AS MATERIALIZED (
                   SELECT r.id FROM result r INDEXED BY result_search_cover {join}
                   WHERE {' AND '.join(clauses)} ORDER BY r.id LIMIT ?)
                   SELECT r.*,w.state AS workflow_state,w.note AS workflow_note,
                   w.updated AS workflow_updated FROM selected s CROSS JOIN result r
                   ON r.id=s.id {_WORKFLOW_JOIN} ORDER BY r.id""",
                   (*selected_params,limit+1,params[0])).fetchall()


def results(workspace,analysis_id,*,status="FAIL",rule_id=None,severity=None,query="",after_id="",limit=100,group_id=None,workflow_state=None,category=None):
    if (status not in {*STATES,"all"} or severity not in {None,*SEVERITIES}
            or rule_id not in {None,*RULES} or workflow_state not in {None,*WORKFLOW_STATES}
            or category not in {None,*CATEGORIES}):
        raise ValueError("invalid finding filter")
    if workflow_state is not None and status!="FAIL":
        raise ValueError("workflow filter requires observed findings (FAIL)")
    if len(query)>512 or not 1<=limit<=500 or len(after_id)>64 or (group_id is not None and len(group_id)!=64):
        raise ValueError("invalid finding pagination")
    analysis,path=index_path(workspace,analysis_id)
    run=workspace.get("run",analysis["run_id"])
    clauses=["r.id>?"];params=[run["site_id"],after_id]
    for key,value in (("status",None if status=="all" else status),("rule_id",rule_id),
                      ("severity",severity),("group_id",group_id)):
        if value is not None:
            clauses.append("r."+key+"=?");params.append(value)
    if category is not None:
        identifiers=[r.id for r in RULES.values() if r.category==category]
        clauses.append("r.rule_id IN ("+",".join("?" for _ in identifiers)+")")
        params.extend(identifiers)
    if query:
        clauses.append("(instr(lower(r.url),lower(?))>0 OR instr(lower(COALESCE(r.target,'')),lower(?))>0)")
        params.extend((query,query))
    if workflow_state is not None:
        clauses.append(_WORKFLOW_STATE+"=?");params.append(workflow_state)
    with open_workflow_index(workspace,path) as db:
        if workflow_state is not None and workflow_state!="open":
            rows=_decided_result_rows(db,clauses,params,limit)
        elif query and _has_read_index(db,"result_search_cover",_SEARCH_INDEX_COLUMNS):
            rows=_covered_result_rows(db,clauses,params,limit,workflow_state)
        else:
            rows=_legacy_result_rows(db,clauses,params,limit)
        items=[]
        for raw in rows[:limit]:
            row=_decode(raw)
            state=row.pop("workflow_state")
            note=row.pop("workflow_note")
            updated=row.pop("workflow_updated")
            row["workflow"]={"state":state,"note":note,"updated":updated} if state is not None else {"state":"open","note":""}
            items.append(row)
    return {"items":items,"has_more":len(rows)>limit,"next_after_id":items[-1]["id"] if items else after_id}


def groups(workspace,analysis_id,*,rule_id=None,after_id="",limit=100,category=None):
    if rule_id not in {None,*RULES} or category not in {None,*CATEGORIES} or len(after_id)>64 or not 1<=limit<=500:
        raise ValueError("invalid group filter")
    analysis,path=index_path(workspace,analysis_id)
    clauses=["status='FAIL'","group_id>?"];params=[after_id]
    if rule_id is not None:
        clauses.append("rule_id=?");params.append(rule_id)
    if category is not None:
        identifiers=[r.id for r in RULES.values() if r.category==category]
        clauses.append("rule_id IN ("+",".join("?" for _ in identifiers)+")")
        params.extend(identifiers)
    with open_index(path) as db,bounded_query(db):
        if rule_id is None and category is None and _has_read_index(db,"result_group",_GROUP_INDEX_COLUMNS):
            # For the unfiltered view the first limit+1 distinct group IDs
            # suffice for the first limit+1 group/rule rows. Aggregate every
            # matching FAIL within those groups, not a prefix of their rows.
            rows=db.execute("""WITH selected AS MATERIALIZED (
                         SELECT DISTINCT group_id FROM result INDEXED BY result_group
                         WHERE group_id>? AND status='FAIL' ORDER BY group_id LIMIT ?)
                         SELECT r.group_id,r.rule_id,MAX(r.target) AS target,COUNT(*) AS findings,
                         COUNT(DISTINCT r.url) AS urls,
                         MAX(CASE r.severity WHEN 'high' THEN 3 WHEN 'medium' THEN 2 WHEN 'low' THEN 1 ELSE 0 END) AS rank
                         FROM selected g CROSS JOIN result r INDEXED BY result_group
                         ON r.group_id=g.group_id AND r.status='FAIL'
                         GROUP BY r.group_id,r.rule_id ORDER BY r.group_id LIMIT ?""",
                         (after_id,limit+1,limit+1)).fetchall()
        else:
            rows=db.execute(f"""SELECT group_id,rule_id,MAX(target) AS target,COUNT(*) AS findings,
                         COUNT(DISTINCT url) AS urls,
                         MAX(CASE severity WHEN 'high' THEN 3 WHEN 'medium' THEN 2 WHEN 'low' THEN 1 ELSE 0 END) AS rank
                         FROM result WHERE {' AND '.join(clauses)}
                         GROUP BY group_id,rule_id ORDER BY group_id LIMIT ?""",
                         (*params,limit+1)).fetchall()
        items=[{**dict(r),"severity":("info","low","medium","high")[r["rank"]]} for r in rows[:limit]]
    return {"items":items,"has_more":len(rows)>limit,"next_after_id":items[-1]["group_id"] if items else after_id}


def decision(workspace,analysis_id,finding_id,state,note):
    from time import time
    if state not in {"open","accepted","in_progress","excluded"} or not isinstance(note,str) or len(note)>4000:
        raise ValueError("invalid workflow decision")
    if state in {"accepted","excluded"} and not note.strip():
        raise ValueError("a documented reason is required")
    analysis,path=index_path(workspace,analysis_id)
    run=workspace.get("run",analysis["run_id"])
    with open_index(path) as db:
        row=db.execute("SELECT rule_version,status FROM result WHERE id=?",(finding_id,)).fetchone()
        if not row or row["status"]!=FAIL:
            raise ValueError("select an observed finding")
    with workspace.write() as db:
        db.execute("""INSERT INTO finding_workflow(site_id,finding_id,rule_version,state,note,updated)
                      VALUES(?,?,?,?,?,?) ON CONFLICT(site_id,finding_id) DO UPDATE SET
                      rule_version=excluded.rule_version,state=excluded.state,note=excluded.note,updated=excluded.updated""",
                   (run["site_id"],finding_id,row["rule_version"],state,note.strip(),time()))
        db.execute("""INSERT INTO finding_workflow_event(site_id,finding_id,rule_version,state,note,updated)
                      VALUES(?,?,?,?,?,?)""",(run["site_id"],finding_id,row["rule_version"],state,note.strip(),time()))
    return {"state":state,"note":note.strip()}


def recheck(workspace,analysis_id,finding_ids,group_ids,request_id):
    from crawler import origin
    if not isinstance(finding_ids,list) or not isinstance(group_ids,list) or len(finding_ids)+len(group_ids)>500:
        raise ValueError("select up to 500 findings or groups")
    if not finding_ids and not group_ids:
        raise ValueError("select at least one finding")
    analysis,path=index_path(workspace,analysis_id)
    run=workspace.get("run",analysis["run_id"])
    site=workspace.get("site",run["site_id"])
    targets=set();rules=set()
    def add(url):
        if isinstance(url,str) and origin(url)==origin(site["seed"]):
            targets.add(url)
            if len(targets)>MAX_RECHECK_URLS:
                raise ValueError("recheck exceeds 50,000 URL; narrow selection")
    with open_index(path) as db:
        selected={}
        for value in finding_ids:
            row=db.execute("SELECT * FROM result WHERE id=? AND status='FAIL'",(value,)).fetchone()
            if not row:
                raise ValueError("finding not available")
            selected[row["id"]]=_decode(row)
        for group in group_ids:
            exists=False
            for row in db.execute("SELECT * FROM result WHERE group_id=? AND status='FAIL'",(group,)):
                exists=True;selected[row["id"]]=_decode(row)
                if len(selected)>MAX_RECHECK_URLS:
                    raise ValueError("group selection exceeds supported recheck size")
            if not exists:
                raise ValueError("group not available")
        seen_duplicate_groups=set()
        for row in selected.values():
            if row["rule_id"] in {"sitemap.invalid","sitemap.target","graph.orphan"}:
                raise ValueError("this rule requires a new spider crawl with sitemap/graph coverage")
            rules.add(row["rule_id"]);add(row["url"]);add(row["target"])
            # Recheck all members of the same observed duplicate group.
            if row["rule_id"] in {"dup.title","dup.description","dup.text"} and row["group_id"] not in seen_duplicate_groups:
                seen_duplicate_groups.add(row["group_id"])
                for member in db.execute("SELECT url FROM result WHERE group_id=? AND status='FAIL'",(row["group_id"],)):
                    add(member["url"])
            # A resource reference needs its source pages; a standalone asset
            # request cannot establish a resource role in list mode.
            if row["rule_id"]=="resource.http":
                for occ in row["evidence"].get("occurrences",[]):
                    if occ.get("source_kind")=="page":add(occ.get("source"))
            if row["rule_id"]=="sitemap.target":
                # The list-mode engine cannot establish sitemap membership.
                # The recheck will verify page facts but never declare sitemap fixed.
                pass
    if not targets:
        raise ValueError("no eligible same-origin URL to recheck")
    config={**site["defaults"],**{key:run["config"].get(key,default) for key,default in
            (("rendering","static"),("render_strategy","full"),("render_timeout",60.0),("render_wait",1.0),("render_max_requests",40),("render_data_urls",[]),("render_script_data_urls",[]),("render_svg_data_urls",[]),("concurrency",1),("max_document_bytes",2*1024*1024))},
            "mode":"list","entry_urls":sorted(targets),"sitemap_urls":[],
            "probe_sitemap":False,"canonical_targets":True,"max_pages":None,"max_assets":None,
            "resources":("resource.http" in rules) or run["config"].get("resources",False),
            "max_discovered":max(site["defaults"]["max_discovered"],len(targets)+100),
            "analysis_profile":analysis["profile"]}
    return workspace.create_run(site["id"],config,parent_id=run["id"],request_id=request_id,
                                recheck_plan={"analysis_id":analysis["id"],"selection":{
                                    "finding_ids":sorted(selected),"rules":sorted(rules),"entry_urls":sorted(targets)}})


DELTA_ID=0x53454F44
DELTA_STATES={"new","persists","resolved","not_rechecked","regression"}


def build_delta_index(path,delta,identity,*,result=None):
    if path.exists():
        with open_delta(path) as db:
            if json.loads(db.execute("SELECT identity FROM meta").fetchone()[0])!=identity:
                raise ValueError("comparison index identity mismatch")
        return
    fd,name=tempfile.mkstemp(prefix=".delta-",suffix=".sqlite",dir=path.parent)
    os.close(fd);tmp=Path(name)
    try:
        db=sqlite3.connect(tmp)
        try:
            db.execute(f"PRAGMA application_id={DELTA_ID}")
            db.execute("CREATE TABLE meta(identity TEXT NOT NULL)")
            db.execute("INSERT INTO meta VALUES(?)",(json_text(identity),))
            db.execute("CREATE TABLE delta(id TEXT PRIMARY KEY,status TEXT NOT NULL,payload TEXT NOT NULL)")
            db.executemany("INSERT INTO delta VALUES(?,?,?)",((r["id"],r["status"],json_text(r)) for r in delta["items"]))
            db.execute("CREATE INDEX delta_status ON delta(status,id)")
            if result is not None:
                from .compare_studio import add_url_index
                add_url_index(db,result)
            db.commit()
            if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                raise ValueError("comparison index integrity failure")
        finally:
            db.close()
        os.rename(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def open_delta(path):
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA application_id").fetchone()[0]!=DELTA_ID:
            raise ValueError("unsupported comparison index")
        yield db
    finally:
        db.close()


def delta_page(workspace,comparison_id,*,status="all",after_id="",limit=100,category=None,rule_id=None,severity=None,query=""):
    if (status not in {"all",*DELTA_STATES} or len(after_id)>64 or not 1<=limit<=500
            or category not in {None,*CATEGORIES} or rule_id not in {None,*RULES}
            or severity not in {None,*SEVERITIES} or len(query)>512):
        raise ValueError("invalid comparison filter")
    comparison=workspace.get("comparison",comparison_id)
    path=workspace.comparison_path(comparison).with_suffix(".sqlite")
    if comparison["state"]!="ready" or not path.is_file():
        raise ValueError("comparison rule index unavailable")
    # Existing delta files contain the full saved evidence. Do not migrate
    # historical indexes for new filters. SQL evaluates only stored payloads.
    rule="COALESCE(json_extract(payload,'$.after.rule_id'),json_extract(payload,'$.before.rule_id'))"
    level="COALESCE(json_extract(payload,'$.after.severity'),json_extract(payload,'$.before.severity'))"
    clauses=["id>?"];params=[after_id]
    if status!="all":
        clauses.append("status=?");params.append(status)
    if category is not None:
        ids=[r.id for r in RULES.values() if r.category==category]
        clauses.append(rule+" IN ("+",".join("?" for _ in ids)+")");params.extend(ids)
    if rule_id is not None:
        clauses.append(rule+"=?");params.append(rule_id)
    if severity is not None:
        clauses.append(level+"=?");params.append(severity)
    if query:
        clauses.append("""(instr(lower(COALESCE(json_extract(payload,'$.after.url'),json_extract(payload,'$.before.url'),'')),lower(?))>0
                         OR instr(lower(COALESCE(json_extract(payload,'$.after.target'),json_extract(payload,'$.before.target'),'')),lower(?))>0)""")
        params.extend((query,query))
    with open_delta(path) as db,bounded_query(db):
        rows=db.execute(f"SELECT id,payload FROM delta WHERE {' AND '.join(clauses)} ORDER BY id LIMIT ?",
                        (*params,limit+1)).fetchall()
        items=[json.loads(r["payload"]) for r in rows[:limit]]
    return {"items":items,"has_more":len(rows)>limit,"next_after_id":items[-1]["id"] if items else after_id}
