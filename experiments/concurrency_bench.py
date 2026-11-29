"""Synthetic latency experiment for bounded scheduling, not a live speed claim."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic,sleep
import hashlib
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from concurrent_runner import run_concurrent

SEED="https://fixture.test/"
HTML={"content-type":"text/html"}


def sample(pages,delay,interval,concurrency,path):
    active=peak=0
    gate=Lock()
    def response(claim,**kwargs):
        nonlocal active,peak
        with gate:
            active+=1;peak=max(peak,active)
        try:
            sleep(delay)
            if claim.kind=="robots":
                return Response(404)
            if claim.url==SEED:
                return Response(200,("<title>Home</title>"+"".join(f'<a href="/p/{i}">P{i}</a>' for i in range(pages))).encode(),HTML)
            i=int(claim.url.rsplit("/",1)[-1])
            return Response(200,f'<title>P{i}</title><h1>Product {i}</h1><a href="/p/{(i+1)%pages}">Next</a>'.encode(),HTML)
        finally:
            with gate:active-=1

    @contextmanager
    def factory():
        yield response

    start=monotonic()
    profile=Profile(SEED,lease_seconds=30,request_interval=interval,
                    concurrency=concurrency,max_discovered=pages+10)
    with Crawl(path,profile) as crawl:
        commits=write_commits=0
        changes=crawl.db.total_changes
        def trace(sql):
            nonlocal commits,write_commits,changes
            if sql.strip().upper()=="COMMIT":
                commits+=1
                current=crawl.db.total_changes
                write_commits+=int(current!=changes)
                changes=current
        crawl.db.set_trace_callback(trace)
        if concurrency==1:
            result=run_crawl(crawl,response,max_requests=pages+10,deadline=monotonic()+120)
        else:
            result=run_concurrent(crawl,factory,max_requests=pages+10,deadline=monotonic()+120)
        elapsed=monotonic()-start
        crawl.db.set_trace_callback(None)
        report=crawl.report()
    assert report["complete"] and report["html_pages"]==pages+1
    assert result.network_attempts==pages+2
    signature=[]
    for item in report["tasks"]:
        observation=dict(item["observation"]);observation.pop("fetch_evidence",None)
        signature.append([item["kind"],item["url"],item["state"],item["http_status"],item["reason"],observation])
    digest=hashlib.sha256(json.dumps([signature,report["links"]],sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return {"seconds":elapsed,"peak_active":peak,"tasks":len(report["tasks"]),
            "network_attempts":result.network_attempts,"digest":digest,
            "commits":commits,"write_commits":write_commits}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages",type=int,default=60)
    parser.add_argument("--delay",type=float,default=.06)
    parser.add_argument("--interval",type=float,default=.01)
    parser.add_argument("--repeats",type=int,default=3)
    parser.add_argument("--disk",action="store_true")
    parser.add_argument("--lanes",type=int,nargs="+",choices=(1,2,4,8),default=[1,2,4,8])
    parser.add_argument("--scratch",type=Path)
    args=parser.parse_args()
    if not 1<=args.pages<=1000 or not 0<=args.delay<=1 or not 0<=args.interval<=1 or not 1<=args.repeats<=5:
        parser.error("unsupported fixture bounds")
    result={"pages":args.pages,"response_delay":args.delay,"dispatch_interval":args.interval,
            "storage":"durable_disk" if args.disk else "memory","repetitions":args.repeats,"modes":[]}
    reference=None
    with TemporaryDirectory(dir=args.scratch) as folder:
        for lanes in dict.fromkeys(args.lanes):
            rows=[]
            for rep in range(args.repeats):
                path=Path(folder)/f"queue-{lanes}-{rep}.sqlite" if args.disk else Path(":memory:")
                row=sample(args.pages,args.delay,args.interval,lanes,path)
                if reference is None:reference=row["digest"]
                assert row["digest"]==reference,"observation mismatch"
                rows.append(row)
            result["modes"].append({"lanes":lanes,"median_seconds":median(r["seconds"] for r in rows),
                "samples_seconds":[r["seconds"] for r in rows],"peak_active":max(r["peak_active"] for r in rows),
                "parity":"exact_observations_and_edges","tasks":rows[0]["tasks"],"digest":reference,
                "median_commits":median(r["commits"] for r in rows),
                "median_write_commits":median(r["write_commits"] for r in rows)})
    print(json.dumps(result,indent=2))
    return 0


if __name__=="__main__":raise SystemExit(main())
