"""Bounded, streamed, read-only graph of recorded page tasks and link occurrences."""
from __future__ import annotations

from collections import Counter
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
import sqlite3

NODE_LIMITS={250,1000,2000,10000,50000,100000}
EDGE_LIMIT=10000
FULL_EDGE_LIMIT=1_000_000
FULL_SECONDS=15
# At most one expensive SQL aggregation per local application process.
_FULL_SLOT=Lock()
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


def _full_edges(db,*,cutoff,relation,by_id,edge_limit,check_deadline):
    """Aggregate exactly the selected source prefix on one pinned read snapshot.

    Cap matched rows before the GROUP BY (which can use SQLite temp storage).
    Destination IDs are restricted to the same selected page prefix. Keep
    only bounded cluster counters in Python; never return a partial result.
    The caller owns the deadline/progress handler and the single full slot.
    """
    total=db.execute("""SELECT COUNT(*) FROM (
        SELECT 1 FROM edge e JOIN task s ON s.id=e.source_id
        WHERE s.kind='page' AND s.id<=? AND e.in_scope=1
          AND e.relation=? LIMIT ?)""",(cutoff,relation,edge_limit+1)).fetchone()[0]
    check_deadline()
    if total>edge_limit:
        raise ValueError("full aggregation edge budget exceeded; choose fewer URLs or prefix mode")
    pairs=Counter()
    outside=seen=0
    for row in db.execute("""SELECT e.source_id,d.id AS dest_id,COUNT(*) AS n
        FROM edge e JOIN task s ON s.id=e.source_id
        LEFT JOIN task d ON d.kind='page' AND d.url=e.target AND d.id<=?
        WHERE s.kind='page' AND s.id<=? AND e.in_scope=1 AND e.relation=?
        GROUP BY e.source_id,d.id""",(cutoff,cutoff,relation)):
        check_deadline()
        n=row["n"]
        source=by_id.get(row["source_id"])
        dest_id=row["dest_id"]
        dest=by_id.get(dest_id)
        if source is None or (dest_id is not None and dest is None) or n<1:
            raise ValueError("full aggregation sample identity mismatch")
        seen+=n
        if seen>total:
            raise ValueError("full aggregation occurrence mismatch")
        if dest_id is None:
            outside+=n
        else:
            pairs[(source,dest)]+=n
    check_deadline()
    if seen!=total or outside+sum(pairs.values())!=total:
        raise ValueError("full aggregation occurrence mismatch")
    return pairs,outside,total


def graph_studio(db,*,limit=1000,depth=1,relation="link",aggregation="sample"):
    if (type(limit) is not int or limit not in NODE_LIMITS or type(depth) is not int
            or depth not in (1,2) or relation not in RELATIONS
            or aggregation not in ("sample","full")):
        raise ValueError("invalid graph studio selection")
    full=aggregation=="full"
    if full and (not db.in_transaction or not db.execute("PRAGMA query_only").fetchone()[0]):
        raise ValueError("full aggregation requires a pinned read-only transaction")
    edge_limit=FULL_EDGE_LIMIT if full else max(EDGE_LIMIT,limit*5)
    seconds=FULL_SECONDS if full else (5 if limit<=2000 else 15)
    deadline=monotonic()+seconds
    def check_deadline():
        if monotonic()>deadline:
            raise ValueError("graph query exceeded local read budget; choose a smaller sample")
    if full and not _FULL_SLOT.acquire(blocking=False):
        raise ValueError("full aggregation already running; retry or choose prefix mode")
    try:
        db.set_progress_handler(lambda:int(monotonic()>deadline),2000)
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
            by_id[identifier]=key
            if not full:by_url[url]=key
        sampled_pages=len(pages)
        del pages,key_pool
        has_edges=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='edge'").fetchone())
        pairs=Counter()
        outside=0
        occurrences=0
        edges_truncated=False
        if sampled_pages and has_edges and full:
            pairs,outside,occurrences=_full_edges(db,cutoff=last_id,relation=relation,
                by_id=by_id,edge_limit=edge_limit,check_deadline=check_deadline)
        elif sampled_pages and has_edges:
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
        try:db.set_progress_handler(None,0)
        finally:
            if full:_FULL_SLOT.release()
    return {
        "coverage":"bounded_exact_recorded_page_sample" if full else "bounded_recorded_page_sample",
        "aggregation":aggregation,"total_saved_pages":total,
        "sampled_pages":sampled_pages,"page_limit":limit,"pages_truncated":total>sampled_pages,
        "page_byte_limit_reached":page_byte_limit,"address_budget_bytes":ADDRESS_BUDGET,
        "edge_index_available":has_edges,"sampled_occurrences":occurrences,
        "edge_limit":edge_limit,"edges_truncated":edges_truncated,
        "outside_sample_occurrences":outside,"relation":relation,"depth":depth,
        "clusters_truncated":len(counts)>CLUSTER_LIMIT,"cluster_limit":CLUSTER_LIMIT,
        "clusters":sorted(grouped.values(),key=lambda g:(-g["pages"],g["id"])),
        "links":[{"source":a,"target":b,"occurrences":n} for (a,b),n in sorted(pairs.items())],
    }
