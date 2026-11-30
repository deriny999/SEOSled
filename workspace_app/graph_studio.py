"""Bounded, read-only clustering of recorded page tasks and link occurrences."""
from __future__ import annotations

from collections import Counter, defaultdict
from time import monotonic
from urllib.parse import urlsplit
import sqlite3

NODE_LIMITS={250,1000,2000}
EDGE_LIMIT=10000
CLUSTER_LIMIT=18
RELATIONS={"link","static_link","canonical","redirect"}


def cluster_key(url,depth):
    try:
        parts=[part for part in urlsplit(url).path.split("/") if part]
    except ValueError:
        return "other","Адрес не разобран"
    # Last path component is a URL name, not necessarily a directory.
    # Group by leading path segments, not an assertion about filesystem layout.
    prefix="/"+"/".join(parts[:depth])
    return "path:"+prefix,prefix


def graph_studio(db,*,limit=1000,depth=1,relation="link"):
    if type(limit) is not int or limit not in NODE_LIMITS or type(depth) is not int or depth not in (1,2) or relation not in RELATIONS:
        raise ValueError("invalid graph studio selection")
    deadline=monotonic()+5
    db.set_progress_handler(lambda:int(monotonic()>deadline),2000)
    try:
        total=db.execute("SELECT COUNT(*) FROM task WHERE kind='page'").fetchone()[0]
        pages=db.execute("SELECT id,url,http_status FROM task WHERE kind='page' ORDER BY id LIMIT ?",(limit,)).fetchall()
        has_edges=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edge'").fetchone())
        edges=[]
        if pages and has_edges:
            edges=db.execute("""SELECT e.source_id,e.target FROM edge e JOIN task t ON t.id=e.source_id
                WHERE t.kind='page' AND t.id<=? AND e.in_scope=1 AND e.relation=?
                ORDER BY e.source_id,e.position LIMIT ?""",(pages[-1]["id"],relation,EDGE_LIMIT+1)).fetchall()
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc).lower():
            raise ValueError("graph query exceeded local read budget; choose a smaller sample") from exc
        raise
    finally:
        db.set_progress_handler(None,0)
    keys={p["id"]:cluster_key(p["url"],depth) for p in pages}
    counts=Counter(k[0] for k in keys.values())
    top=set(sorted(counts,key=lambda k:(-counts[k],k))[:CLUSTER_LIMIT])
    grouped={}
    by_id={}
    by_url={}
    for p in pages:
        key,label=keys[p["id"]]
        if key not in top:key,label="remainder","Остальные сегменты"
        if key not in grouped:
            grouped[key]={"id":key,"label":label,"pages":0,"http":dict(),"examples":[]}
        g=grouped[key];g["pages"]+=1
        status=p["http_status"]
        bucket=str(status//100)+"xx" if type(status) is int and 100<=status<=599 else "none"
        g["http"][bucket]=g["http"].get(bucket,0)+1
        if len(g["examples"])<8:g["examples"].append(dict(p))
        by_id[p["id"]]=key;by_url[p["url"]]=key
    pairs=Counter()
    outside=0
    for e in edges[:EDGE_LIMIT]:
        dest=by_url.get(e["target"])
        if dest is None:
            outside+=1
        else:
            pairs[(by_id[e["source_id"]],dest)]+=1
    return {
        "coverage":"bounded_recorded_page_sample","total_saved_pages":total,
        "sampled_pages":len(pages),"page_limit":limit,"pages_truncated":total>len(pages),
        "edge_index_available":has_edges,"sampled_occurrences":min(len(edges),EDGE_LIMIT),
        "edge_limit":EDGE_LIMIT,"edges_truncated":len(edges)>EDGE_LIMIT,
        "outside_sample_occurrences":outside,"relation":relation,"depth":depth,
        "clusters_truncated":len(counts)>CLUSTER_LIMIT,"cluster_limit":CLUSTER_LIMIT,
        "clusters":sorted(grouped.values(),key=lambda g:(-g["pages"],g["id"])),
        "links":[{"source":a,"target":b,"occurrences":n} for (a,b),n in sorted(pairs.items())],
    }
