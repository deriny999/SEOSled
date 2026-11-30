"""Bounded, streamed, read-only graph of recorded page tasks and link occurrences."""
from __future__ import annotations

from collections import Counter
from time import monotonic
from urllib.parse import urlsplit
import sqlite3

NODE_LIMITS={250,1000,2000,10000,50000,100000}
EDGE_LIMIT=10000
CLUSTER_LIMIT=18
RELATIONS={"link","static_link","canonical","redirect"}
# Conservative estimate of retained address/path string payload. Other Python
# objects are separately bounded by the page cap, not counted as string bytes.
ADDRESS_BUDGET=64*1024*1024


def cluster_key(url,depth):
    try:
        parts=[part for part in urlsplit(url).path.split("/") if part]
    except ValueError:
        return "other","Адрес не разобран"
    prefix="/"+"/".join(parts[:depth])
    return "path:"+prefix,prefix


def graph_studio(db,*,limit=1000,depth=1,relation="link"):
    if type(limit) is not int or limit not in NODE_LIMITS or type(depth) is not int or depth not in (1,2) or relation not in RELATIONS:
        raise ValueError("invalid graph studio selection")
    edge_limit=max(EDGE_LIMIT,limit*5)
    seconds=5 if limit<=2000 else 15
    deadline=monotonic()+seconds
    def check_deadline():
        if monotonic()>deadline:
            raise ValueError("graph query exceeded local read budget; choose a smaller sample")
    db.set_progress_handler(lambda:int(monotonic()>deadline),2000)
    try:
        total=db.execute("SELECT COUNT(*) FROM task WHERE kind='page'").fetchone()[0]
        # Stream rather than materialize the edge population. Keep only a
        # bounded page lookup, counters and at most eight examples per cluster.
        pages=[]
        counts=Counter()
        key_pool={}
        address_bytes=0
        page_byte_limit=False
        for n,p in enumerate(db.execute("SELECT id,url,http_status FROM task WHERE kind='page' ORDER BY id LIMIT ?",(limit,))):
            if n%512==0:check_deadline()
            url=p["url"]
            key,label=cluster_key(url,depth)
            cost=4*(len(url)+len(key)+len(label))
            if address_bytes+cost>ADDRESS_BUDGET:
                page_byte_limit=True
                break
            address_bytes+=cost
            key,label=key_pool.setdefault(key,(key,label))
            pages.append((p["id"],url,p["http_status"],key,label))
            counts[key]+=1
        top=set(sorted(counts,key=lambda k:(-counts[k],k))[:CLUSTER_LIMIT])
        grouped={}
        by_id={}
        by_url={}
        last_id=pages[-1][0] if pages else 0
        for n,(identifier,url,status,key,label) in enumerate(pages):
            if n%512==0:check_deadline()
            if key not in top:key,label="remainder","Остальные сегменты"
            if key not in grouped:
                grouped[key]={"id":key,"label":label,"pages":0,"http":{},"examples":[]}
            g=grouped[key];g["pages"]+=1
            bucket=str(status//100)+"xx" if type(status) is int and 100<=status<=599 else "none"
            g["http"][bucket]=g["http"].get(bucket,0)+1
            if len(g["examples"])<8:g["examples"].append({"id":identifier,"url":url,"http_status":status})
            by_id[identifier]=key;by_url[url]=key
        sampled_pages=len(pages)
        del pages,key_pool
        has_edges=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edge'").fetchone())
        pairs=Counter()
        outside=0
        occurrences=0
        edges_truncated=False
        if sampled_pages and has_edges:
            edges=db.execute("""SELECT e.source_id,e.target FROM edge e JOIN task t ON t.id=e.source_id
                WHERE t.kind='page' AND t.id<=? AND e.in_scope=1 AND e.relation=?
                ORDER BY e.source_id,e.position LIMIT ?""",(last_id,relation,edge_limit+1))
            for e in edges:
                if occurrences%512==0:check_deadline()
                if occurrences>=edge_limit:
                    edges_truncated=True
                    break
                occurrences+=1
                dest=by_url.get(e["target"])
                if dest is None:outside+=1
                else:pairs[(by_id[e["source_id"]],dest)]+=1
        check_deadline()
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc).lower():
            raise ValueError("graph query exceeded local read budget; choose a smaller sample") from exc
        raise
    finally:
        db.set_progress_handler(None,0)
    return {
        "coverage":"bounded_recorded_page_sample","total_saved_pages":total,
        "sampled_pages":sampled_pages,"page_limit":limit,"pages_truncated":total>sampled_pages,
        "page_byte_limit_reached":page_byte_limit,"address_budget_bytes":ADDRESS_BUDGET,
        "edge_index_available":has_edges,"sampled_occurrences":occurrences,
        "edge_limit":edge_limit,"edges_truncated":edges_truncated,
        "outside_sample_occurrences":outside,"relation":relation,"depth":depth,
        "clusters_truncated":len(counts)>CLUSTER_LIMIT,"cluster_limit":CLUSTER_LIMIT,
        "clusters":sorted(grouped.values(),key=lambda g:(-g["pages"],g["id"])),
        "links":[{"source":a,"target":b,"occurrences":n} for (a,b),n in sorted(pairs.items())],
    }
