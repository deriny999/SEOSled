"""Arbitrate bounded Graph Studio projections against independent SQL joins.

Read a completed SpecsQA retrieval corpus database. All outputs are
aggregate counts; no raw URLs, page content, or actual site-network claim.
"""
from __future__ import annotations
import argparse,json,sys,time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawl_status import open_crawl_readonly,progress_from_db
from crawler_cli import VERSION
from workspace_app.graph_studio import graph_studio

LIMITS=(250,1000,2000,10000)

def reference(db,limit,depth):
    # Use independent SQL destination joins rather than native graph's
    # URL dictionary to establish membership in the selected task sample.
    rows=list(db.execute("SELECT id,url,http_status FROM task WHERE kind='page' ORDER BY id LIMIT ?",(limit,)))
    prefixes={r["id"]:"path:/"+"/".join([p for p in urlsplit(r["url"]).path.split("/") if p][:depth]) for r in rows}
    counts=Counter(prefixes.values())
    top=set(sorted(counts,key=lambda k:(-counts[k],k))[:18])
    groups={i:key if key in top else "remainder" for i,key in prefixes.items()}
    clusters=Counter(groups.values())
    cutoff=rows[-1]["id"];cap=max(10000,limit*5)
    # Exact denominator measured independently without the display cap.
    total=db.execute("""SELECT COUNT(*) FROM edge e JOIN task s ON s.id=e.source_id
        WHERE s.kind='page' AND s.id<=? AND e.relation='link' AND e.in_scope=1""",(cutoff,)).fetchone()[0]
    pairs=Counter();outside=0;seen=0
    for r in db.execute("""SELECT e.source_id,d.id AS dest_id FROM edge e
        JOIN task s ON s.id=e.source_id
        LEFT JOIN task d ON d.kind='page' AND d.url=e.target AND d.id<=?
        WHERE s.kind='page' AND s.id<=? AND e.relation='link' AND e.in_scope=1
        ORDER BY e.source_id,e.position LIMIT ?""",(cutoff,cutoff,cap)):
        seen+=1
        if r["dest_id"] is None:outside+=1
        else:pairs[(groups[r["source_id"]],groups[r["dest_id"]])]+=1
    return {"pages":len(rows),"clusters":clusters,"pairs":pairs,"outside":outside,
            "seen":seen,"total":total,"edges_truncated":total>cap,"clusters_truncated":len(counts)>18}

def verify(db,limit,depth,expected_pages):
    t=time.monotonic();native=graph_studio(db,limit=limit,depth=depth);native_s=time.monotonic()-t
    t=time.monotonic();ref=reference(db,limit,depth);ref_s=time.monotonic()-t
    if (native["total_saved_pages"]!=expected_pages or native["sampled_pages"]!=ref["pages"]
            or native["pages_truncated"]!=(expected_pages>ref["pages"])
            or native["page_byte_limit_reached"] or not native["edge_index_available"]
            or native["sampled_occurrences"]!=ref["seen"] or native["outside_sample_occurrences"]!=ref["outside"]
            or native["edges_truncated"]!=ref["edges_truncated"] or native["clusters_truncated"]!=ref["clusters_truncated"]
            or Counter({x["id"]:x["pages"] for x in native["clusters"]})!=ref["clusters"]
            or Counter({(x["source"],x["target"]):x["occurrences"] for x in native["links"]})!=ref["pairs"]):
        raise ValueError("graph projection mismatch")
    return {"limit":limit,"depth":depth,"pages":ref["pages"],"total_source_occurrences":ref["total"],
            "sampled_occurrences":ref["seen"],"outside_sample_occurrences":ref["outside"],
            "edges_truncated":ref["edges_truncated"],"clusters_truncated":ref["clusters_truncated"],
            "clusters":len(ref["clusters"]),"pairs":len(ref["pairs"]),
            "native_seconds":round(native_s,4),"reference_seconds":round(ref_s,4)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--large",action="store_true",help="verify the two largest supported node budgets")
    a=p.parse_args()
    limits=(50000,100000) if a.large else LIMITS
    with open_crawl_readonly(a.database) as db:
        progress=progress_from_db(db)
        if (not progress["queue_drained"] or progress["counts"]["done"]!=2031
                or progress["network_attempts"]!=2031 or progress["deferred_tasks"]
                or progress["counts"]["failed"] or progress["counts"]["skipped"]):
            raise ValueError("completed 2030-page retrieval database required")
        if db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("SQLite integrity")
        full=dict(db.execute("""SELECT COUNT(*) AS internal,
           SUM(CASE WHEN d.id IS NOT NULL THEN 1 ELSE 0 END) AS target_in_sample,
           COUNT(DISTINCT e.target) AS unique_internal_targets
           FROM edge e JOIN task s ON s.id=e.source_id
           LEFT JOIN task d ON d.kind='page' AND d.url=e.target
           WHERE s.kind='page' AND e.relation='link' AND e.in_scope=1""").fetchone())
        full["all_anchor_occurrences"]=db.execute("""SELECT COUNT(*) FROM edge e JOIN task s ON s.id=e.source_id
           WHERE s.kind='page' AND e.relation='link'""").fetchone()[0]
        cases=[]
        for depth in (1,2):
            for limit in limits:
                row=verify(db,limit,depth,2030);cases.append(row);print(json.dumps(row),flush=True)
    result={"scope":"actual saved-DOM corpus; independent bounded SQL graph comparison, synthetic HTTP replay",
            "engine":VERSION,"pages":2030,"full_graph_counts":full,"cases":cases,"mismatches":0}
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
if __name__=="__main__":main()
