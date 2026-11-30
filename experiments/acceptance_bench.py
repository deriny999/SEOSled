"""Controlled 0.3 acceptance fixtures. No external HTTP requests.

Crawl mode exercises production scheduler, parser and SQLite writes.
Read-model mode bulk-loads synthetic page/result/edge rows (NOT a crawl)
to test production UI query paths at larger scales. Report phases separately.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic,sleep

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from experiments.analytics_bench import peak_rss
from workspace_app.site_explorer import task_page,neighborhood
from workspace_app.seo_health import page_metrics_from_index

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}


def catalog(n):
    # All leaves are discovered from group pages independent of leaf failures.
    groups=(n+99)//101
    leaves=n-1-groups
    assert groups>=1 and leaves>=0
    return groups,leaves


def expected_status(index):
    return 404 if index%23==0 else 301 if index%31==0 else 200


def fixture_response(claim,group_count,leaf_count):
    if claim.kind=="robots":return Response(404)
    suffix=claim.url[len(SEED):]
    if suffix=="":
        links="".join(f'<a href="/g/{i}">Group {i}</a>' for i in range(group_count))
        return Response(200,("<title>Home</title><h1>Home</h1>"+links).encode(),HTML)
    if suffix.startswith("g/"):
        i=int(suffix.split("/")[1])
        links="".join(f'<a href="/p/{j}">Item {j}</a>' for j in range(i*101,min((i+1)*101,leaf_count)))
        return Response(200,(f"<title>Group {i}</title><h1>Group {i}</h1>"+links).encode(),HTML)
    i=int(suffix.split("/")[1]);status=expected_status(i)
    if status==404:return Response(404)
    if status==301:return Response(301,headers={"location":"/g/0"})
    return Response(200,(f'<title>Item {i}</title><meta name="description" content="Item {i} details"><h1>Item {i}</h1><link rel="canonical" href="/p/{i}"><a href="/g/{i//101}">Group</a>').encode(),HTML)


def report_digest(report):
    digest=hashlib.sha256()
    for row in report["tasks"]:
        observation=dict(row["observation"]);observation.pop("fetch_evidence",None)
        digest.update(json.dumps([row["kind"],row["url"],row["state"],row["http_status"],row["reason"],observation],sort_keys=True,separators=(",",":")).encode()+b"\n")
    for row in report["links"]:
        digest.update(json.dumps(row,sort_keys=True,separators=(",",":")).encode()+b"\n")
    return digest.hexdigest()


def synthetic_crawl(root,n,lanes,disk,delay,deadline_seconds,*,snapshot=None):
    from crawler_cli import VERSION
    group_count,leaf_count=catalog(n)
    path=root/"crawl.sqlite" if disk else Path(":memory:")
    lock=Lock()
    seen=Counter();active=peak=0
    def respond(claim,**_):
        nonlocal active,peak
        with lock:
            seen[(claim.kind,claim.url)]+=1
            active+=1;peak=max(peak,active)
        try:
            if delay:sleep(delay)
            return fixture_response(claim,group_count,leaf_count)
        finally:
            with lock:active-=1
    @contextmanager
    def factory():yield respond
    profile=Profile(SEED,concurrency=lanes,request_interval=0,lease_seconds=90,
                    resources=False,probe_sitemap=False,max_discovered=n+20)
    t=monotonic()
    with Crawl(path,profile) as crawl:
        if lanes==1:
            out=run_crawl(crawl,respond,max_requests=n+20,deadline=monotonic()+deadline_seconds)
        else:
            from concurrent_runner import run_concurrent
            out=run_concurrent(crawl,factory,max_requests=n+20,deadline=monotonic()+deadline_seconds)
        crawl_s=monotonic()-t
        t=monotonic();report=crawl.report();report_s=monotonic()-t
        if disk:
            check=crawl.db.execute("PRAGMA quick_check").fetchone()[0]
            assert check=="ok"
        tasks=[r for r in report["tasks"] if r["kind"]=="page"]
        status=Counter(r["http_status"] for r in tasks)
        expected=Counter(expected_status(i) for i in range(leaf_count));expected[200]+=group_count+1
        assert report["complete"],(out.stop_reason,report["counts"])
        assert len(tasks)==n and status==expected,(len(tasks),status,expected)
        assert out.network_attempts==n+1 and all(v==1 for v in seen.values())
        assert report["html_pages"]==expected[200]
        digest=report_digest(report)
        db_bytes=crawl.db.execute("PRAGMA page_count").fetchone()[0]*crawl.db.execute("PRAGMA page_size").fetchone()[0]
        result={"version":VERSION,"phase":"actual_synthetic_crawl","pages":n,"lanes":lanes,
                "storage":"disk" if disk else "memory","delay_seconds":delay,"crawl_seconds":crawl_s,
                "report_seconds":report_s,"status":dict(status),"html_pages":report["html_pages"],
                "attempts":out.network_attempts,"edges":len(report["links"]),"peak_active":peak,
                "digest":digest,"db_logical_bytes":db_bytes,
                "peak_rss_bytes":peak_rss()}
    if snapshot is not None:
        from workspace_app.artifacts import atomic_json
        report.update(crawler_version=VERSION,rendering="static_html")
        atomic_json(snapshot,report)
    result["disk_bytes"]=sum(p.stat().st_size for p in root.glob("crawl.sqlite*")) if disk else 0
    return result


def read_model(root,n):
    """Build a synthetic durable read model in one transaction; not engine timing."""
    path=root/"projection.sqlite"
    db=sqlite3.connect(path);db.row_factory=sqlite3.Row
    t=monotonic()
    try:
        db.executescript("""
        CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,state TEXT,attempts INTEGER,
                         http_status INTEGER,reason TEXT,observation TEXT,UNIQUE(kind,url));
        CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,in_scope INTEGER,
                         PRIMARY KEY(source_id,position));
        CREATE INDEX explorer_internal_target ON edge(target,relation,source_id) WHERE in_scope=1;
        CREATE TABLE page_result(analysis_id TEXT,url TEXT,payload TEXT,PRIMARY KEY(analysis_id,url));
        """)
        def url(i):return SEED+"p/"+str(i)
        def state(i):return "partial" if i%11==0 else "complete"
        db.executemany("INSERT INTO task VALUES(?,?,?,?,?,?,?,?)",
            ((i,"page",url(i),"done",1,expected_status(i),"html" if expected_status(i)==200 else "http_response",
              json.dumps({"title":f"Item {i}","rendering":{"status":state(i)}}) if expected_status(i)==200 else "{}")
             for i in range(1,n+1)))
        db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",
            ((i,j,"link",url((i+j)%n+1),1) for i in range(1,n+1) for j in range(3)))
        db.executemany("INSERT INTO page_result VALUES(?,?,?)",
            (("fixture",url(i),json.dumps({"site":{"http_status":expected_status(i),"depth":i%8}})) for i in range(1,n+1)))
        db.commit();build_s=monotonic()-t
        db.execute("PRAGMA query_only=ON")
        timings={}
        for name,fn in (
            ("first_page",lambda:task_page(db,after_id=0,limit=100,kind="page",query="",state=None)),
            ("late_page",lambda:task_page(db,after_id=max(0,n-100),limit=100,kind="page",query="",state=None)),
            ("filtered_404",lambda:task_page(db,after_id=0,limit=100,kind="page",query="",state=None,http="404")),
            ("partial_dom",lambda:task_page(db,after_id=0,limit=100,kind="page",query="",state=None,rendering="partial")),
            ("neighborhood",lambda:neighborhood(db,n//2,limit=20)),
            ("health",lambda:page_metrics_from_index(path,"fixture")),
        ):
            samples=[];value=None
            for _ in range(3):
                start=monotonic();value=fn();samples.append(monotonic()-start)
            timings[name]=sorted(samples)[1]
            if name in {"first_page","late_page"}:assert len(value["tasks"])==100
            elif name=="filtered_404":assert value["tasks"] and all(x["http_status"]==404 for x in value["tasks"])
            elif name=="partial_dom":assert value["tasks"] and all(x["render_status"]=="partial" for x in value["tasks"])
            elif name=="neighborhood":assert value["available"] and len(value["incoming"])==len(value["outgoing"])==3
            elif name=="health":
                expected=Counter(f"{expected_status(i)//100}xx" for i in range(1,n+1))
                assert sum(value["http"].values())==n and all(value["http"][k]==v for k,v in expected.items())
                assert sum(value["depth"].values())==n
        return {"phase":"synthetic_read_model_not_crawl","pages":n,"edges":3*n,
                "build_seconds":build_s,"query_median_seconds":timings,
                "disk_bytes":path.stat().st_size,"peak_rss_bytes":peak_rss()}
    finally:db.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("crawl","read"))
    p.add_argument("--pages",type=int,required=True)
    p.add_argument("--lanes",type=int,choices=(1,2,4,8),default=1)
    p.add_argument("--disk",action="store_true")
    p.add_argument("--delay",type=float,default=0)
    p.add_argument("--deadline",type=float,default=180)
    p.add_argument("--scratch",type=Path,required=True)
    p.add_argument("--snapshot",type=Path,help="Optional frozen synthetic JSON fixture (new file only)")
    args=p.parse_args()
    if not 100<=args.pages<=100000 or not 0<=args.delay<=.1: p.error("fixture bounds")
    with TemporaryDirectory(dir=args.scratch,prefix="acceptance-") as tmp:
        result=(synthetic_crawl(Path(tmp),args.pages,args.lanes,args.disk,args.delay,args.deadline,snapshot=args.snapshot)
                if args.mode=="crawl" else read_model(Path(tmp),args.pages))
        print(json.dumps(result,indent=2),flush=True)


if __name__=="__main__":main()
