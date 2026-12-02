"""P3 feasibility: exact bounded aggregation of the dense saved SpecsQA graph.

Experiment only. Do not change production Graph Studio, SQLite durability,
networking or the recorded database. Compare streamed occurrence aggregation
against an independent SQL destination join and grouped counts. Fail closed
at the row/time limits rather than returning an unmarked prefix sample.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time,tracemalloc
from collections import Counter
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawl_status import open_crawl_readonly,progress_from_db
from crawler_cli import VERSION
from workspace_app.graph_studio import cluster_key,CLUSTER_LIMIT,ADDRESS_BUDGET,graph_studio

EDGE_CAP=1000000
SECONDS=15

def selected(db,limit,depth):
    rows=[];cost=0
    for r in db.execute("SELECT id,url FROM task WHERE kind='page' ORDER BY id LIMIT ?",(limit,)):
        key,label=cluster_key(r["url"],depth)
        cost+=4*(len(r["url"])+len(key)+len(label))
        if cost>ADDRESS_BUDGET:raise ValueError("address budget")
        rows.append((r["id"],r["url"],key))
    if not rows:raise ValueError("empty sample")
    counts=Counter(x[2] for x in rows)
    top=set(sorted(counts,key=lambda k:(-counts[k],k))[:CLUSTER_LIMIT])
    return [(i,u,k if k in top else "remainder") for i,u,k in rows]

def stream_exact(db,rows,*,edge_cap=EDGE_CAP,seconds=SECONDS):
    if not 1<=edge_cap<=EDGE_CAP or not 0<seconds<=SECONDS:raise ValueError("invalid bounded experiment")
    deadline=time.monotonic()+seconds
    by_id={i:k for i,u,k in rows};by_url={u:k for i,u,k in rows}
    pairs=Counter();outside=0;n=0
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),2000)
    try:
        for r in db.execute("""SELECT e.source_id,e.target FROM edge e
                JOIN task t ON t.id=e.source_id
                WHERE t.kind='page' AND t.id<=? AND e.relation='link' AND e.in_scope=1
                ORDER BY e.source_id,e.position LIMIT ?""",(rows[-1][0],edge_cap+1)):
            if n==edge_cap:raise ValueError("full aggregation edge budget exceeded")
            if n%1024==0 and time.monotonic()>deadline:raise ValueError("full aggregation time budget exceeded")
            n+=1
            dest=by_url.get(r["target"])
            if dest is None:outside+=1
            else:pairs[(by_id[r["source_id"]],dest)]+=1
        if time.monotonic()>deadline:raise ValueError("full aggregation time budget exceeded")
    finally:db.set_progress_handler(None,0)
    if n!=sum(pairs.values())+outside:raise ValueError("occurrence reconciliation")
    return n,outside,pairs

def sql_exact(db,limit,depth,*,seconds=SECONDS):
    # Independent cluster derivation and destination membership via SQL,
    # no production URL dictionary. Aggregate duplicate occurrences in SQL.
    rows=list(db.execute("SELECT id,url FROM task WHERE kind='page' ORDER BY id LIMIT ?",(limit,)))
    prefixes={r["id"]:"path:/"+"/".join([p for p in urlsplit(r["url"]).path.split("/") if p][:depth]) for r in rows}
    counts=Counter(prefixes.values())
    top=set(sorted(counts,key=lambda k:(-counts[k],k))[:CLUSTER_LIMIT])
    groups={i:k if k in top else "remainder" for i,k in prefixes.items()}
    cutoff=rows[-1]["id"]
    deadline=time.monotonic()+seconds
    pairs=Counter();outside=n=0;groups_seen=0
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),2000)
    try:
        for r in db.execute("""SELECT e.source_id,d.id AS dest_id,COUNT(*) AS n
                FROM edge e JOIN task s ON s.id=e.source_id
                LEFT JOIN task d ON d.kind='page' AND d.url=e.target AND d.id<=?
                WHERE s.kind='page' AND s.id<=? AND e.relation='link' AND e.in_scope=1
                GROUP BY e.source_id,d.id""",(cutoff,cutoff)):
            groups_seen+=1;n+=r["n"]
            if n>EDGE_CAP or time.monotonic()>deadline:raise ValueError("SQL aggregation bound")
            if r["dest_id"] is None:outside+=r["n"]
            else:pairs[(groups[r["source_id"]],groups[r["dest_id"]])]+=r["n"]
    finally:db.set_progress_handler(None,0)
    return (n,outside,pairs),groups_seen

def encode(result):
    n,outside,pairs=result
    return {"occurrences":n,"outside_sample":outside,"inside_sample":n-outside,
            "pairs":[[a,b,v] for (a,b),v in sorted(pairs.items())]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    cases=[]
    with open_crawl_readonly(a.database) as db:
        status=progress_from_db(db)
        if not status["queue_drained"] or status["counts"]["done"]!=2031 or status["network_attempts"]!=2031:
            raise ValueError("completed pinned SpecsQA replay required")
        for limit in (250,1000,10000):
            rows=selected(db,limit,2);measurements=[]
            baseline=graph_studio(db,limit=limit,depth=2)
            result=None;groups_seen=None
            for mode in ("stream","sql","sql","stream"):
                t=time.perf_counter();cpu=time.process_time()
                if mode=="stream":v=stream_exact(db,rows)
                else:v,groups_seen=sql_exact(db,limit,2)
                elapsed=time.perf_counter()-t;cpu_elapsed=time.process_time()-cpu
                if result is None:result=v
                elif v!=result:raise ValueError("independent exact aggregation mismatch")
                measurements.append({"mode":mode,"wall_seconds":round(elapsed,6),"cpu_seconds":round(cpu_elapsed,6)})
            # Python allocation measurement in a distinct run; not a speed trial.
            tracemalloc.start()
            try:
                measured=stream_exact(db,rows)
                _,peak=tracemalloc.get_traced_memory()
            finally:tracemalloc.stop()
            if measured!=result:raise ValueError("instrumented aggregation mismatch")
            n,outside,pairs=result
            if limit==10000 and (len(rows),n,outside,n-outside)!=(2030,642097,539775,102322):
                raise ValueError("full known graph denominator mismatch")
            case={"limit":limit,"pages":len(rows),"full":encode(result),"sql_groups":groups_seen,
                  "native_prefix":baseline["sampled_occurrences"],"native_truncated":baseline["edges_truncated"],
                  "stream_median_seconds":round(median(x["wall_seconds"] for x in measurements if x["mode"]=="stream"),6),
                  "sql_median_seconds":round(median(x["wall_seconds"] for x in measurements if x["mode"]=="sql"),6),
                  "stream_python_peak_bytes":peak,"measurements":measurements}
            cases.append(case)
            print(json.dumps({k:v for k,v in case.items() if k!="full"}|{"full_occurrences":n,"outside_sample":outside,"cluster_pairs":len(pairs)}),flush=True)
        try:stream_exact(db,selected(db,250,2),edge_cap=100)
        except ValueError as exc:
            if "edge budget exceeded" not in str(exc):raise
        else:raise ValueError("row cap was not enforced")
    summary={"scope":"offline exact graph aggregation feasibility, experiment only; no runtime/UI changes",
             "engine":VERSION,"edge_cap":EDGE_CAP,"time_budget_seconds":SECONDS,"row_cap_test":True,
             "cases":cases}
    with a.output.open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps({"completed":len(cases),"row_cap_test":True}),flush=True)
if __name__=="__main__":main()
