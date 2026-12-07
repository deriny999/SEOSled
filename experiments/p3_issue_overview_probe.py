"""Measured alternative for issue overview on the immutable historical index.

No production patch. Compare precomputed index summary and sparse
workflow overlay to a sequential independent severity count and
explicit matched/nonmatching workflow controls. Read-only index.
"""
from __future__ import annotations
import argparse,json,sys,sqlite3,time,hashlib,statistics
from pathlib import Path
from collections import Counter
from contextlib import closing
from experiments.p3_graph_explorer_review import require,identity,sha,times
from experiments.p3_analytics_read_review import AID,RID,COUNTS,SNAPSHOT_SHA

STATES=("open","in_progress","accepted","excluded")
SEVERITIES=("high","medium","low","info")
def sparse_overview(db,analysis,run):
    # Same attached read-only transaction for summary and workflow overlay.
    require(db.in_transaction and db.execute("PRAGMA query_only").fetchone()[0]==1,"pinned readonly")
    meta={k:json.loads(v) for k,v in db.execute("SELECT key,value FROM meta WHERE key IN ('identity','summary')")}
    summary=meta["summary"];ident=meta["identity"]
    require(ident["source_sha256"]==analysis["snapshot_sha256"]==run["snapshot_sha256"],"source identity")
    require(ident["ruleset_version"]==summary["ruleset_version"],"ruleset identity")
    require(summary==analysis["summary"]["findings"],"published summary identity")
    require(set(summary["severity"])==set(SEVERITIES) and all(type(v) is int and v>=0 for v in summary["severity"].values()),"severity values")
    require(type(summary["counts"]["FAIL"]) is int and sum(summary["severity"].values())==summary["counts"]["FAIL"],"FAIL population")
    by={level:dict.fromkeys(STATES,0) for level in SEVERITIES}
    for level,n in summary["severity"].items():by[level]["open"]=n
    for level,state,n in db.execute("""SELECT r.severity,w.state,COUNT(*) FROM workflow_catalog.finding_workflow w
        CROSS JOIN result r ON r.id=w.finding_id AND r.rule_version=w.rule_version
        WHERE w.site_id=? AND r.status='FAIL' AND w.state!='open'
        GROUP BY r.severity,w.state""",(run["site_id"],)):
        require(level in by and state in STATES and state!="open" and type(n) is int and n>0,"workflow projection")
        by[level]["open"]-=n;by[level][state]+=n
        require(by[level]["open"]>=0,"workflow exceeds saved severity")
    counts={s:sum(v[s] for v in by.values()) for s in STATES}
    return {"schema_version":1,"analysis_id":analysis["id"],"counts":counts,"by_severity":by,
        "total_fail":sum(counts.values()),"actionable":counts["open"]+counts["in_progress"]}
def connection(index,catalog):
    db=sqlite3.connect(index.resolve().as_uri()+"?mode=ro",uri=True,isolation_level=None)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.execute("ATTACH DATABASE ? AS workflow_catalog",(catalog.resolve().as_uri()+"?mode=ro",))
    db.execute("BEGIN")
    return db
def bounded(db,fn,seconds=5):
    start=time.perf_counter()
    db.set_progress_handler(lambda:int(time.perf_counter()-start>seconds),2000)
    try:
        return fn()
    finally:db.set_progress_handler(None,0)
def run(root,source,out):
    require(not out.exists(),"fresh result")
    sys.path.insert(0,str(source.resolve()))
    from workspace_app.catalog import Workspace
    parent=root/"acceptance-1.0-scale-100k"
    class RO(Workspace):
        def __init__(self,p):self.root=p.resolve();self.catalog=self.root/"workspace.sqlite"
        def connect(self,readonly=False):
            require(readonly,"no catalog write");return super().connect(True)
    ws=RO(parent/"analysis"/"workspace");a=ws.get("analysis",AID);r=ws.get("run",RID)
    index=ws.analysis_dir(a)/"findings.sqlite"
    before={"index":identity(index),"catalog":identity(ws.catalog)}
    result={"schema":"p3-sparse-issue-overview-prototype-v1","historical_pages":100000,"original":before}
    error=None
    try:
        with closing(connection(index,ws.catalog)) as db:
            require(a["summary"]["findings"]["counts"]==COUNTS and a["snapshot_sha256"]==SNAPSHOT_SHA,"historical identity")
            require(db.execute("SELECT count(*) FROM workflow_catalog.finding_workflow WHERE site_id=?",(r["site_id"],)).fetchone()[0]==0,"empty original workflow")
            t=time.perf_counter()
            # Independent sequential table scan, not the production plan.
            # Research-only bounded oracle; no extension of production limit.
            independent=bounded(db,lambda:{k:n for k,n in db.execute("SELECT severity,COUNT(*) FROM result NOT INDEXED WHERE status='FAIL' GROUP BY severity")},30)
            independent={k:independent.get(k,0) for k in SEVERITIES}
            result["independent_seconds"]=time.perf_counter()-t
            require(independent==a["summary"]["findings"]["severity"] and sum(independent.values())==COUNTS["FAIL"],"independent severity parity")
            result["severity"]=independent
            print(json.dumps({"independent_severity":independent,"seconds":result["independent_seconds"]}),flush=True)
            def baseline():
                return db.execute("""SELECT r.severity,COALESCE(w.state,'open'),COUNT(*)
                   FROM result r LEFT JOIN workflow_catalog.finding_workflow w ON w.site_id=? AND w.finding_id=r.id AND w.rule_version=r.rule_version
                   WHERE r.status='FAIL' GROUP BY r.severity,COALESCE(w.state,'open')""",(r["site_id"],)).fetchall()
            start=time.perf_counter()
            try:
                original=[tuple(v) for v in bounded(db,baseline)]
                result["baseline"]={"state":"completed","seconds":time.perf_counter()-start,"counts":original}
                require({k:n for k,s,n in original if s=="open"}=={k:n for k,n in independent.items() if n},"baseline parity")
            except sqlite3.OperationalError as e:
                require("interrupted" in str(e).lower(),"unexpected baseline failure")
                result["baseline"]={"state":"bounded_rejection","seconds":time.perf_counter()-start}
            actual,tm=times(lambda:bounded(db,lambda:sparse_overview(db,a,r)),5)
            require(actual["total_fail"]==COUNTS["FAIL"] and actual["counts"]=={"open":COUNTS["FAIL"],"in_progress":0,"accepted":0,"excluded":0},"empty overlay parity")
            result["empty_overlay"]={"timing":tm,"result":actual}
            print(json.dumps({"baseline":result["baseline"],"empty_overlay_median_s":tm["median_s"]}),flush=True)
            # Pick real original findings. A separate scratch catalog
            # contains only synthetic decisions, not an edited user workspace.
            selected=[tuple(v) for v in db.execute("SELECT id,rule_version,severity FROM result WHERE status='FAIL' ORDER BY id LIMIT 6")]
            nonfail=tuple(db.execute("SELECT id,rule_version,severity FROM result WHERE status='PASS' LIMIT 1").fetchone())
        scratch=out.with_suffix(".workflow.sqlite")
        require(not scratch.exists(),"fresh synthetic decision catalog")
        with closing(sqlite3.connect(scratch)) as db:
            db.execute("""CREATE TABLE finding_workflow(site_id TEXT NOT NULL,finding_id TEXT NOT NULL,rule_version INTEGER NOT NULL,
                state TEXT NOT NULL,note TEXT NOT NULL,updated REAL NOT NULL,PRIMARY KEY(site_id,finding_id))""")
            rows=[(r["site_id"],selected[i][0],selected[i][1],state,"synthetic",1.) for i,state in enumerate(("in_progress","accepted","excluded","open"))]
            rows.append((r["site_id"],selected[4][0],selected[4][1]+1,"accepted","stale rule",1.))
            rows.append(("different_site",selected[5][0],selected[5][1],"excluded","wrong site",1.))
            rows.append((r["site_id"],nonfail[0],nonfail[1],"excluded","not fail",1.))
            rows.append((r["site_id"],"f"*64,1,"accepted","absent",1.))
            db.executemany("INSERT INTO finding_workflow VALUES(?,?,?,?,?,?)",rows);db.commit()
        with closing(connection(index,scratch)) as db:
            v,tm=times(lambda:bounded(db,lambda:sparse_overview(db,a,r)),5)
            expected={k:dict.fromkeys(STATES,0) for k in SEVERITIES}
            for k,n in independent.items():expected[k]["open"]=n
            for q,state in zip(selected[:3],("in_progress","accepted","excluded")):
                expected[q[2]]["open"]-=1;expected[q[2]][state]+=1
            require(v["by_severity"]==expected and v["total_fail"]==COUNTS["FAIL"],"sparse overlay exact expected")
            result["synthetic_overlay"]={"timing":tm,"result":v,"decisions":8,"effective_non_open":3}
            bad=json.loads(json.dumps(a));bad["summary"]["findings"]["severity"]["high"]+=1
            try:bounded(db,lambda:sparse_overview(db,bad,r))
            except ValueError:result["inconsistent_summary_rejected"]=True
            else:raise ValueError("inconsistent summary accepted")
            print(json.dumps({"synthetic_overlay_median_s":tm["median_s"],"counts":v["counts"]}),flush=True)
    except Exception as e:error=type(e).__name__+": "+str(e)
    require(before=={"index":identity(index),"catalog":identity(ws.catalog)},"source changed")
    result.update(error=error,accepted=error is None,origin_requests=0)
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps({"accepted":result["accepted"],"error":error,"receipt":sha(out)}),flush=True)
    require(error is None,error)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.source,a.output)

