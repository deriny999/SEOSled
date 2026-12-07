"""P3 current native graph and explorer acceptance on two frozen databases.

Historical durable synthetic 100k and real Samsung 2030 observations.
Read-only; no crawl, new derived index, operator data or tuning.
"""
from __future__ import annotations
import argparse,json,sys,sqlite3,time,hashlib,statistics
from pathlib import Path
from collections import Counter,defaultdict
from urllib.parse import urlsplit
from contextlib import contextmanager
ROOT=Path(__file__).resolve().parents[1]
CASES={"durable100k":("acceptance-1.0-scale-100k/durable/crawl.sqlite",100000,286350),
       "samsung2030":("specsqa-dev22-durable-full/crawl.sqlite",2030,791738)}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def identity(p):
    return {q.name:{"bytes":q.stat().st_size,"sha256":sha(q)} for q in (p,p.with_name(p.name+"-wal")) if q.is_file()}
def sig(v):return hashlib.sha256(json.dumps(v,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode()).hexdigest()
@contextmanager
def readonly(p):
    db=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,isolation_level=None)
    db.row_factory=sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
        yield db
    finally:db.close()
def graph_reference(db,limit,depth,relation,mode):
    # Independent reference: derive cluster membership, then stream original
    # edge positions; count prefix and exact occurrences without production code.
    pages=list(db.execute("SELECT id,url,http_status FROM task WHERE kind='page' ORDER BY id LIMIT ?",(limit,)))
    require(pages,"nonempty source population")
    def label(url):return "/"+"/".join([v for v in urlsplit(url).path.split("/") if v][:depth])
    keys={p["id"]:"path:"+label(p["url"]) for p in pages}
    # These corpora are strictly below the retained-address budget.
    require(sum(4*(len(p["url"])+len(keys[p["id"]])+len(label(p["url"]))) for p in pages)<=64*1024**2,"address sample budget")
    counts=Counter(keys.values())
    top=set(sorted(counts,key=lambda x:(-counts[x],x))[:18])
    keys={i:k if k in top else "remainder" for i,k in keys.items()}
    destinations={p["url"]:keys[p["id"]] for p in pages}
    groups=defaultdict(lambda:{"pages":0,"http":Counter(),"examples":[]})
    for p in pages:
        g=groups[keys[p["id"]]];g["pages"]+=1
        code=p["http_status"];g["http"][str(code//100)+"xx" if isinstance(code,int) and 100<=code<=599 else "none"]+=1
        if len(g["examples"])<8:g["examples"].append({"id":p["id"],"url":p["url"],"http_status":code})
    cap=1000000 if mode=="full" else max(10000,limit*5)
    pairs=Counter();outside=n=0;truncated=False
    end=time.monotonic()+60
    db.set_progress_handler(lambda:int(time.monotonic()>end),2000)
    try:
        for e in db.execute("""SELECT e.source_id,e.target FROM edge e
          WHERE e.source_id IN (SELECT id FROM task WHERE kind='page' AND id<=?)
            AND e.in_scope=1 AND e.relation=? ORDER BY e.source_id,e.position LIMIT ?""",(pages[-1]["id"],relation,cap+1)):
            if n==cap:truncated=True;break
            n+=1
            if e["target"] in destinations:pairs[(keys[e["source_id"]],destinations[e["target"]])]+=1
            else:outside+=1
            if n%4096==0:require(time.monotonic()<end,"reference time limit")
    finally:db.set_progress_handler(None,0)
    require(n==outside+sum(pairs.values()),"independent occurrence reconciliation")
    return {"sampled_pages":len(pages),"sampled_occurrences":n,"outside_sample_occurrences":outside,
        "edges_truncated":truncated,"clusters_truncated":len(counts)>18,
        "clusters":[{"id":k,"pages":v["pages"],"http":dict(v["http"]),"examples":v["examples"]} for k,v in sorted(groups.items(),key=lambda x:(-x[1]["pages"],x[0]))],
        "links":[{"source":a,"target":b,"occurrences":n} for (a,b),n in sorted(pairs.items())]}
def graph_projection(v):
    return {k:v[k] for k in ("sampled_pages","sampled_occurrences","outside_sample_occurrences","edges_truncated","clusters_truncated","links")}|{"clusters":[{k:g[k] for k in ("id","pages","http","examples")} for g in v["clusters"]]}
def times(fn,repeats=3):
    rows=[];result=None
    for _ in range(repeats):
        start=time.perf_counter();cpu=time.process_time()
        v=fn()
        rows.append({"wall_s":round(time.perf_counter()-start,6),"cpu_s":round(time.process_time()-cpu,6)})
        if result is None:result=v
        else:require(v==result,"repeat result differs")
    return result,{"median_s":statistics.median(r["wall_s"] for r in rows),"max_s":max(r["wall_s"] for r in rows),"samples":rows}
def graph_cases(db,name):
    from workspace_app.graph_studio import graph_studio
    configurations=([(250,1,"link"),(1000,2,"link"),(10000,1,"link"),(50000,2,"link"),(100000,1,"link"),(100000,2,"link"),
                     (100000,2,"redirect"),(100000,2,"canonical"),(100000,2,"static_link")]
                    if name=="durable100k" else [(250,1,"link"),(1000,2,"link"),(10000,1,"link"),(10000,2,"link"),
                     (10000,2,"canonical"),(10000,2,"redirect"),(10000,2,"static_link")])
    results=[]
    for limit,depth,relation in configurations:
        for mode in ("sample","full"):
            ref=graph_reference(db,limit,depth,relation,mode)
            require(not (mode=="full" and ref["edges_truncated"]),"unexpected full budget")
            v,m=times(lambda:graph_studio(db,limit=limit,depth=depth,relation=relation,aggregation=mode))
            require(graph_projection(v)==ref,"native independent graph mismatch")
            require(v["edge_index_available"] and not v["page_byte_limit_reached"],"graph evidence")
            require(v["pages_truncated"]==(v["total_saved_pages"]>ref["sampled_pages"]),"page truncation flag")
            row={"limit":limit,"depth":depth,"relation":relation,"mode":mode,
                 "pages":v["sampled_pages"],"occurrences":v["sampled_occurrences"],"outside":v["outside_sample_occurrences"],
                 "edge_truncated":v["edges_truncated"],"clusters":len(v["clusters"]),"pairs":len(v["links"]),
                 "payload_bytes":len(json.dumps(v,ensure_ascii=False).encode()),"projection_sha256":sig(ref),**m}
            results.append(row)
            print(json.dumps({"corpus":name,"operation":"graph",**{k:q for k,q in row.items() if k!="samples"}}),flush=True)
    # Existing production cap exercised against actual dense saved rows. No new
    # source observations and no persistent configuration change.
    from unittest.mock import patch
    with patch("workspace_app.graph_studio.FULL_EDGE_LIMIT",100):
        try:graph_studio(db,limit=10000,depth=2,aggregation="full")
        except ValueError as e:require("edge budget exceeded" in str(e),"unexpected cap error")
        else:raise ValueError("full edge cap not enforced")
    recovery=graph_studio(db,limit=250,depth=1,aggregation="full")
    require(recovery["aggregation"]=="full" and not recovery["edges_truncated"],"slot/handler recovery")
    return results
def explorer_cases(db,name):
    from workspace_app.site_explorer import task_page,neighborhood
    # Use independent stored rows for known selection and ordering.
    pages=list(db.execute("SELECT id,url,http_status FROM task WHERE kind='page' ORDER BY id"))
    sample=pages[len(pages)//2]["url"]
    suffix=sample.split("/")[-1]
    if not suffix:suffix=sample
    queries=[("first",{},pages),
      ("http404",{"http":"404"},[p for p in pages if p["http_status"]==404]),
      ("url_exact_substring",{"query":sample.upper()},[p for p in pages if sample.casefold() in p["url"].casefold()]),
      ("url_absent",{"query":"NoMatchingSEOSledFixtureZ947"},[]),
      ("url_sort_desc",{"sort":"url","direction":"desc"},sorted(pages,key=lambda p:p["url"],reverse=True)),
      ("http_sort_asc",{"sort":"http","direction":"asc"},sorted(pages,key=lambda p:(p["http_status"] if p["http_status"] is not None else -1,p["id"])))]
    result=[]
    for label,options,expected in queries:
        args={"after_id":0,"limit":200,"kind":"page","query":"","state":None}|options
        v,m=times(lambda:task_page(db,**args))
        require([r["id"] for r in v["tasks"]]==[r["id"] for r in expected[:200]],"explorer first page parity "+label)
        require(v["has_more"]==(len(expected)>200),"explorer page boundary")
        if v["has_more"]:
            nxt,m2=times(lambda:task_page(db,**(args|{"after_id":v["next_after_id"]})))
            require([r["id"] for r in nxt["tasks"]]==[r["id"] for r in expected[200:400]],"explorer next page parity "+label)
        else:m2=None
        row={"case":label,"matches":len(expected),"first_rows":len(v["tasks"]),"first":m,"next":m2,"sha256":sig(v)}
        result.append(row)
        print(json.dumps({"corpus":name,"operation":"explorer","case":label,"matches":len(expected),"median_s":m["median_s"],"max_s":m["max_s"],"next_median_s":m2["median_s"] if m2 else None}),flush=True)
    for label,task in (("first",pages[0]),("middle",pages[len(pages)//2]),("last",pages[-1])):
        v,m=times(lambda:neighborhood(db,task["id"],relation="link",limit=20))
        require(v["available"] and v["center"]["id"]==task["id"],"neighbor evidence unavailable")
        incoming=db.execute("""SELECT e.source_id,COUNT(*) AS n FROM edge e JOIN task s ON s.id=e.source_id
                              WHERE e.target=? AND e.relation='link' AND e.in_scope=1 AND s.kind='page'
                              GROUP BY e.source_id ORDER BY e.source_id""",(task["url"],)).fetchall()
        outgoing=db.execute("""SELECT e.target,COUNT(*) AS n FROM edge e WHERE source_id=? AND relation='link' AND in_scope=1
                              GROUP BY target ORDER BY MIN(position),target""",(task["id"],)).fetchall()
        require([(r["id"],r["occurrences"]) for r in v["incoming"]]==[(r[0],r[1]) for r in incoming[:20]],"incoming parity")
        require([(r["url"],r["occurrences"]) for r in v["outgoing"]]==[(r[0],r[1]) for r in outgoing[:20]],"outgoing parity")
        require(v["incoming_more"]==(len(incoming)>20) and v["outgoing_more"]==(len(outgoing)>20),"neighbor cap")
        result.append({"case":"neighbor_"+label,"incoming":len(incoming),"outgoing":len(outgoing),"first":m,"sha256":sig(v)})
        print(json.dumps({"corpus":name,"operation":"neighbor","case":label,"incoming":len(incoming),"outgoing":len(outgoing),"median_s":m["median_s"]}),flush=True)
    return result
def run(root,source,out,case):
    require(not out.exists(),"fresh receipt")
    sys.path.insert(0,str(source.resolve()))
    from release_version import RELEASE_VERSION
    from crawler_cli import VERSION
    from workspace_app import graph_studio
    require((RELEASE_VERSION,VERSION)==("0.6.0-dev.33","0.6.0-dev.29"),"current installed versions")
    require(Path(graph_studio.__file__).resolve().parent.parent==source.resolve(),"installed module identity")
    path,expected_pages,expected_edges=CASES[case];p=root/path
    before=identity(p)
    rows={};error=None
    try:
        with readonly(p) as db:
            require(db.execute("PRAGMA query_only").fetchone()[0]==1 and db.in_transaction,"pinned readonly")
            require(db.execute("SELECT count(*) FROM task WHERE kind='page'").fetchone()[0]==expected_pages,"frozen pages")
            require(db.execute("SELECT count(*) FROM edge").fetchone()[0]==expected_edges,"frozen edges")
            require(not db.execute("SELECT 1 FROM task WHERE state IN ('pending','leased') LIMIT 1").fetchone(),"not completed")
            rows["graph"]=graph_cases(db,case)
            rows["explorer"]=explorer_cases(db,case)
    except Exception as exc:error=type(exc).__name__+": "+str(exc)
    after=identity(p)
    require(before==after,"original database changed")
    from experiments.analytics_bench import peak_rss
    result={"schema":"p3-installed-graph-explorer-v1","app":RELEASE_VERSION,"engine":VERSION,
            "python":sys.version.split()[0],"sqlite":sqlite3.sqlite_version,"case":case,
            "pages":expected_pages,"edge_records":expected_edges,"source":before,"accepted":error is None,
            "error":error,"results":rows,"process_peak_rss":peak_rss(),"origin_requests":0}
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("results","source")}|{"receipt":sha(out)}),flush=True)
    require(error is None,error)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--case",choices=CASES,required=True);a=p.parse_args();run(a.root,a.source,a.output,a.case)

