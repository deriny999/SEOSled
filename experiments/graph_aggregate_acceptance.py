"""Independent occurrence-stream arbitration of the production full graph mode.

Use existing read-only saved databases. No crawler, raw archive or network
requests. The source and destination memberships are independently derived
from page IDs and exact URL strings. All graph relations share the checks.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time
from collections import Counter
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from release_version import RELEASE_VERSION
from crawl_status import open_crawl_readonly,progress_from_db
from workspace_app.graph_studio import graph_studio,RELATIONS

def independent(db,limit,depth,relation):
    rows=list(db.execute("SELECT id,url,http_status FROM task WHERE kind='page' ORDER BY id LIMIT ?",(limit,)))
    by_id={r["id"]:"path:/"+"/".join([x for x in urlsplit(r["url"]).path.split("/") if x][:depth]) for r in rows}
    counts=Counter(by_id.values())
    top=set(sorted(counts,key=lambda k:(-counts[k],k))[:18])
    by_id={i:k if k in top else "remainder" for i,k in by_id.items()}
    urls={r["url"]:by_id[r["id"]] for r in rows}
    pairs=Counter();outside=n=0
    if rows:
        for e in db.execute("""SELECT e.source_id,e.target FROM edge e
                JOIN task t ON t.id=e.source_id WHERE t.kind='page'
                AND t.id<=? AND e.in_scope=1 AND e.relation=?
                ORDER BY e.source_id,e.position""",(rows[-1]["id"],relation)):
            n+=1
            if n>1_000_000:raise ValueError("reference scope exceeds intended experiment")
            target=urls.get(e["target"])
            if target is None:outside+=1
            else:pairs[(by_id[e["source_id"]],target)]+=1
    return {"pages":len(rows),"clusters":Counter(by_id.values()),"occurrences":n,
            "outside":outside,"pairs":pairs,"cluster_truncated":len(counts)>18}

def verify(native,ref,total):
    if (native["aggregation"]!="full" or native["edges_truncated"] or not native["edge_index_available"]
            or native["page_byte_limit_reached"] or native["sampled_pages"]!=ref["pages"]
            or native["total_saved_pages"]!=total or native["pages_truncated"]!=(total>ref["pages"])
            or native["sampled_occurrences"]!=ref["occurrences"]
            or native["outside_sample_occurrences"]!=ref["outside"]
            or native["clusters_truncated"]!=ref["cluster_truncated"]
            or Counter({c["id"]:c["pages"] for c in native["clusters"]})!=ref["clusters"]
            or Counter({(e["source"],e["target"]):e["occurrences"] for e in native["links"]})!=ref["pairs"]):
        raise ValueError("independent exact graph projection mismatch")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--expected-pages",type=int,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    cases=[]
    with open_crawl_readonly(a.database) as db:
        state=progress_from_db(db)
        total=db.execute("SELECT COUNT(*) FROM task WHERE kind='page'").fetchone()[0]
        if (total!=a.expected_pages or not state["queue_drained"] or state["counts"]["failed"]
                or state["counts"]["skipped"] or state["deferred_tasks"]):
            raise ValueError("expected completed saved database")
        if db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("database integrity")
        # Six full link cases + all other relation/depth combinations.
        for relation in sorted(RELATIONS):
            for depth in (1,2):
                for limit in ((250,1000,10000) if relation=="link" else (10000,)):
                    t=time.perf_counter();ref=independent(db,limit,depth,relation);ref_s=time.perf_counter()-t
                    times=[]
                    for _ in range(3 if relation=="link" and limit==10000 else 1):
                        t=time.perf_counter()
                        result=graph_studio(db,limit=limit,depth=depth,relation=relation,aggregation="full")
                        times.append(time.perf_counter()-t)
                        verify(result,ref,total)
                    prefix=graph_studio(db,limit=limit,depth=depth,relation=relation)
                    row={"relation":relation,"depth":depth,"limit":limit,"pages":ref["pages"],
                         "full_occurrences":ref["occurrences"],"outside_sample":ref["outside"],
                         "prefix_occurrences":prefix["sampled_occurrences"],"prefix_truncated":prefix["edges_truncated"],
                         "cluster_pairs":len(ref["pairs"]),"native_median_seconds":round(median(times),6),
                         "reference_seconds":round(ref_s,6)}
                    cases.append(row);print(json.dumps(row),flush=True)
    result={"scope":"production exact graph mode vs independent streamed occurrence reference on saved DB",
            "application":RELEASE_VERSION,"engine":VERSION,"pages":total,"cases":cases,"mismatches":0}
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
if __name__=="__main__":main()
