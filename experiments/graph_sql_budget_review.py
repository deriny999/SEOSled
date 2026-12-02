"""P3 exact SQL graph aggregation with preflight row and deadline budgets.

Research adapter only. A single pinned read transaction makes the bounded
COUNT and later GROUP BY operate on the same edge population. Never publish
an incomplete aggregate as exact. Production Graph Studio remains unchanged.
"""
from __future__ import annotations
import argparse,json,sqlite3,sys,time
from collections import Counter
from pathlib import Path
from statistics import median
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from crawl_status import open_crawl_readonly,progress_from_db
from experiments.graph_full_aggregation_review import selected,sql_exact,encode,EDGE_CAP,SECONDS
from workspace_app.graph_studio import graph_studio

def aggregate_bounded(db,rows,*,edge_cap=EDGE_CAP,seconds=SECONDS):
    if not db.in_transaction or not db.execute("PRAGMA query_only").fetchone()[0]:
        raise ValueError("pinned read-only transaction required")
    if not rows or not 1<=edge_cap<=EDGE_CAP or not 0<seconds<=SECONDS:
        raise ValueError("invalid bounded aggregate input")
    cutoff=rows[-1][0]
    groups={i:k for i,u,k in rows}
    if len(groups)!=len(rows):raise ValueError("duplicate source identity")
    start=time.monotonic();deadline=start+seconds
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),2000)
    try:
        # Count at most cap+1 matching occurrences BEFORE the grouping
        # operation; use the same snapshot and the same source predicate.
        n=db.execute("""SELECT COUNT(*) FROM (
            SELECT 1 FROM edge e JOIN task s ON s.id=e.source_id
            WHERE s.kind='page' AND s.id<=? AND e.relation='link'
              AND e.in_scope=1 LIMIT ?)""",(cutoff,edge_cap+1)).fetchone()[0]
        if n>edge_cap:raise ValueError("full aggregation edge budget exceeded")
        if time.monotonic()>deadline:raise ValueError("full aggregation time budget exceeded")
        preflight=time.monotonic()-start
        counts=Counter();outside=total=group_rows=0
        for row in db.execute("""SELECT e.source_id,d.id AS dest_id,COUNT(*) AS n
            FROM edge e JOIN task s ON s.id=e.source_id
            LEFT JOIN task d ON d.kind='page' AND d.url=e.target AND d.id<=?
            WHERE s.kind='page' AND s.id<=? AND e.relation='link' AND e.in_scope=1
            GROUP BY e.source_id,d.id""",(cutoff,cutoff)):
            group_rows+=1
            total+=row["n"]
            if total>n or time.monotonic()>deadline:
                raise ValueError("aggregation exceeded validated bound")
            if row["source_id"] not in groups:raise ValueError("source sample mismatch")
            if row["dest_id"] is None:outside+=row["n"]
            else:counts[(groups[row["source_id"]],groups[row["dest_id"]])]+=row["n"]
        if time.monotonic()>deadline:raise ValueError("full aggregation time budget exceeded")
        if total!=n or outside+sum(counts.values())!=n:
            raise ValueError("full aggregation reconciliation")
        return (n,outside,counts),{"preflight_seconds":round(preflight,6),
                                   "sql_group_rows":group_rows}
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc).lower():
            raise ValueError("full aggregation time budget exceeded") from exc
        raise
    finally:db.set_progress_handler(None,0)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    cases=[]
    with open_crawl_readonly(a.database) as db:
        status=progress_from_db(db)
        if not status["queue_drained"] or status["counts"]["done"]!=2031:
            raise ValueError("completed SpecsQA DB required")
        for limit in (250,1000,10000):
            rows=selected(db,limit,2);ref,_=sql_exact(db,limit,2)
            measures=[]
            for _ in range(3):
                started=time.perf_counter()
                result,details=aggregate_bounded(db,rows)
                wall=time.perf_counter()-started
                if result!=ref:raise ValueError("bounded exact aggregate differs")
                measures.append({"seconds":round(wall,6),**details})
            baseline=graph_studio(db,limit=limit,depth=2)
            case={"limit":limit,"pages":len(rows),"full":encode(ref),
                  "baseline_prefix":baseline["sampled_occurrences"],
                  "median_seconds":round(median(r["seconds"] for r in measures),6),"measures":measures}
            cases.append(case)
            print(json.dumps({k:v for k,v in case.items() if k!="full"}|{"full_occurrences":ref[0]}),flush=True)
        for limit in (100,500000):
            try:aggregate_bounded(db,selected(db,10000,2),edge_cap=limit)
            except ValueError as exc:
                if "edge budget exceeded" not in str(exc):raise
            else:raise ValueError("edge cap not enforced")
    summary={"engine":VERSION,"scope":"bounded SQL aggregate research; same read snapshot, no production/UI change",
             "edge_cap":EDGE_CAP,"seconds_cap":SECONDS,"rejected_caps":[100,500000],"cases":cases}
    with a.output.open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps({"completed":len(cases),"rejected_caps":[100,500000]}),flush=True)
if __name__=="__main__":main()
