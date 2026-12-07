"""Read-only current installed analytics retrieval on the accepted 100k index."""
from __future__ import annotations
import argparse,json,sys,sqlite3,time,statistics
from pathlib import Path
from collections import Counter
from experiments.p3_graph_explorer_review import require,identity,sha,sig,readonly,times

AID="f0da1444e5af4842a864816e6b301bdd"
RID="e13448f0242d47d1b311c23374e3551f"
COUNTS={"PASS":2334100,"FAIL":196945,"UNKNOWN":37781,"NOT_APPLICABLE":714468,"NOT_RUN":100000}
EXPORTS=("findings.csv","developer.csv","analysis.xlsx","share.xlsx","client.pdf","share.json")
SNAPSHOT_SHA="59a9c899a593113007a23bb45c38f88465eeea0f57ad6d74a67b65ccb1d22bd4"
def run(root,source,out):
    require(not out.exists(),"fresh receipt")
    sys.path.insert(0,str(source.resolve()))
    from release_version import RELEASE_VERSION
    from crawler_cli import VERSION
    from workspace_app.catalog import Workspace
    from workspace_app.findings_store import results,groups,issue_overview,link_target_review
    from workspace_app.seo_health import health
    from workspace_app.artifacts import page_analysis
    from experiments.analytics_bench import peak_rss
    require((RELEASE_VERSION,VERSION)==("0.6.0-dev.33","0.6.0-dev.29"),"installed current identity")
    require(Path(sys.modules["workspace_app.findings_store"].__file__).resolve().parent.parent==source.resolve(),"installed module")
    class ReadOnlyWorkspace(Workspace):
        def __init__(self,path):
            self.root=path.resolve()
            self.catalog=self.root/"workspace.sqlite"
            require(self.catalog.is_file(),"historical catalog")
        def connect(self,readonly=False):
            require(readonly,"workspace writes prohibited")
            return super().connect(True)
    parent=root/"acceptance-1.0-scale-100k"
    historical=json.loads((parent/"analysis"/"result.json").read_bytes())
    ws=ReadOnlyWorkspace(parent/"analysis"/"workspace")
    a=ws.get("analysis",AID);r=ws.get("run",RID)
    require(a["state"]=="ready" and a["run_id"]==RID and a["summary"]["pages"]==100000,"historical analysis identity")
    require(a["summary"]["findings"]["counts"]==COUNTS and a["snapshot_sha256"]==r["snapshot_sha256"]==SNAPSHOT_SHA,"historical evidence identity")
    folder=ws.analysis_dir(a);findings=folder/"findings.sqlite";pageindex=ws.run_dir(r)/"analysis.sqlite"
    snapshot=ws.snapshot(r)
    paths=[ws.catalog,findings,pageindex,snapshot,*[folder/n for n in EXPORTS]]
    before={p.name:identity(p) for p in paths}
    require(before[snapshot.name][snapshot.name]["sha256"]==SNAPSHOT_SHA,"sealed snapshot")
    rows=[];error=None
    def measure(label,fn,verify,allow_budget=False):
        try:
            v,m=times(fn)
        except ValueError as e:
            if allow_budget and "local read budget" in str(e):
                row={"case":label,"state":"bounded_rejection","reason":str(e)}
                rows.append(row);print(json.dumps(row),flush=True);return
            raise
        verify(v)
        row={"case":label,"state":"accepted","result_sha256":sig(v),"response_bytes":len(json.dumps(v,ensure_ascii=False).encode()),**m}
        if "items" in v:row.update(items=len(v["items"]),has_more=v["has_more"])
        rows.append(row);print(json.dumps({k:x for k,x in row.items() if k!="samples"}),flush=True)
        return v
    try:
        with readonly(findings) as db,readonly(pageindex) as pages:
            counts={k:n for k,n in db.execute("SELECT status,COUNT(*) FROM result GROUP BY status")}
            require(counts==COUNTS,"all historical rule counts")
            require(pages.execute("SELECT count(*) FROM page_result WHERE analysis_id=?",(AID,)).fetchone()[0]==100000,"page index denominator")
            with ws.read() as catalog:
                require(catalog.execute("SELECT count(*) FROM finding_workflow WHERE site_id=?",(r["site_id"],)).fetchone()[0]==0,"unchanged synthetic workflow")
            def check_health(v):
                require(v["pages"]==100000 and v["rule_counts"]==counts,"health counts")
                require(v["coverage"]["scope"] in ("list","spider","unknown"),"coverage marker")
                require(v["http"] is not None and sum(v["http"].values())==100000,"health HTTP partition")
            measure("health",lambda:health(ws,AID),check_health)
            def check_overview(v):
                require(v["total_fail"]==COUNTS["FAIL"] and v["counts"]["open"]==COUNTS["FAIL"] and v["actionable"]==COUNTS["FAIL"],"overview denominator")
            measure("issues_overview",lambda:issue_overview(ws,AID),check_overview)
            example=db.execute("SELECT url FROM result WHERE status='FAIL' ORDER BY id LIMIT 1").fetchone()[0]
            options=[("findings_first",{"status":"FAIL"},"status='FAIL'",()),
                     ("findings_link_target",{"status":"FAIL","rule_id":"link.target"},"status='FAIL' AND rule_id='link.target'",()),
                     ("findings_unknown",{"status":"UNKNOWN"},"status='UNKNOWN'",()),
                     ("findings_url",{"status":"FAIL","query":example.upper()},"status='FAIL' AND (instr(lower(url),lower(?))>0 OR instr(lower(COALESCE(target,'')),lower(?))>0)",(example,example)),
                     ("findings_absent",{"status":"FAIL","query":"NoMatchingFixtureZ947"},"status='FAIL' AND (instr(lower(url),lower(?))>0 OR instr(lower(COALESCE(target,'')),lower(?))>0)",("NoMatchingFixtureZ947","NoMatchingFixtureZ947"))]
            for name,opts,clause,params in options:
                expected=[v[0] for v in db.execute("SELECT id FROM result WHERE "+clause+" ORDER BY id LIMIT 101",params)]
                def check(v,expected=expected):
                    require([n["id"] for n in v["items"]]==expected[:100],"finding cursor parity")
                    require(v["has_more"]==(len(expected)>100),"finding cursor boundary")
                v=measure(name,lambda:results(ws,AID,limit=100,**opts),check)
                if v and v["has_more"]:
                    after=v["next_after_id"]
                    expect=[q[0] for q in db.execute("SELECT id FROM result WHERE ("+clause+") AND id>? ORDER BY id LIMIT 101",(*params,after))]
                    measure(name+"_next",lambda:results(ws,AID,limit=100,after_id=after,**opts),lambda v:check(v,expect))
            # The historical 3.38M index is much larger than FAIL alone.
            # Explicitly retain a bounded rejection instead of extending the budget.
            missing="NoMatchingFixtureZ947"
            measure("all_rules_absent",lambda:results(ws,AID,status="all",query=missing,limit=100),
                    lambda v:require(not v["items"] and not v["has_more"],"false absent match"),allow_budget=True)
            ref=[tuple(v) for v in db.execute("""SELECT group_id,rule_id,COUNT(*),COUNT(DISTINCT url)
                 FROM result WHERE status='FAIL' AND group_id>'' GROUP BY group_id,rule_id ORDER BY group_id LIMIT 101""")]
            def check_groups(v):
                require([(q["group_id"],q["rule_id"],q["findings"],q["urls"]) for q in v["items"]]==ref[:100],"group parity")
                require(v["has_more"]==(len(ref)>100),"group boundary")
            # historical groups response uses groups instead of items? verify exact API response below.
            measure("groups_first",lambda:groups(ws,AID,limit=100),check_groups,allow_budget=True)
            all_urls=[v[0] for v in pages.execute("SELECT url FROM page_result WHERE analysis_id=? ORDER BY url LIMIT 2",(AID,))]
            for url in all_urls:
                expected=json.loads(pages.execute("SELECT payload FROM page_result WHERE analysis_id=? AND url=?",(AID,url)).fetchone()[0])
                measure("page_detail",lambda:page_analysis(ws,AID,url),lambda v:require(v==expected,"page detail parity"))
            measure("page_absent",lambda:{"result":page_analysis(ws,AID,"https://fixture.test/no-such-page-z947")},lambda v:require(v["result"] is None,"page absent"))
        for name in EXPORTS:
            require(a["summary"]["exports"][name]["state"]=="ready","historical export status")
            p=folder/name;require(p.stat().st_size==historical["files"][name],"historical export size")
            if name in historical["digests"]:require(sha(p)==historical["digests"][name],"historical export checksum")
    except Exception as exc:error=type(exc).__name__+": "+str(exc)
    after={p.name:identity(p) for p in paths}
    require(before==after,"source data changed")
    result={"schema":"p3-installed-historical-index-v1","app":RELEASE_VERSION,"engine":VERSION,
            "historical_engine":a["engine_version"],"python":sys.version.split()[0],"pages":100000,
            "rule_counts":COUNTS,"source":before,"results":rows,"error":error,"accepted":error is None,
            "original_unchanged":True,"peak_rss":peak_rss(),"origin_requests":0}
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("source","results")}|{"receipt":sha(out),"cases":len(rows)}),flush=True)
    require(error is None,error)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.source,a.output)

