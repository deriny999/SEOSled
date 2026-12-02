"""Bounded continuation of a previously staged SpecsQA durable List run.

Invoke only after the previous owner has exited. No new crawl, no queue
deletion, no resetting attempts. Each invocation saves a receipt and
compares all completed saved fields. Synthetic local fixtures only.
"""
from __future__ import annotations
import argparse,json,sys,time
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl,Profile
from crawler_cli import VERSION
from crawl_runner import run_crawl
from crawl_status import progress_from_db,open_crawl_readonly
from http_transport import HttpTransport
from experiments.specsqa_scale_review import (N,BASE,LIMIT,ARCHIVE_SHA,MANIFEST_SHA,FULL_RECEIPTS_SHA,
    FixtureResolver,BodyStream,selected_captures,load_receipts,stored_comparison,sha)
from experiments.specsqa_dom_review import verify_archive,load_manifest
from experiments.wcxb_review import FIELD_NAMES
from workspace_app.graph_studio import graph_studio

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--full-receipts",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--requests",type=int,default=256,help="0 verifies the existing checkpoint without new requests")
    p.add_argument("--seconds",type=int,default=240)
    p.add_argument("--owner-exited",action="store_true")
    a=p.parse_args()
    if not a.owner_exited:p.error("confirm the previous crawl owner has exited")
    if not 0<=a.requests<=N+1 or not 1<=a.seconds<=1200:p.error("invalid invocation budget")
    if a.receipt.exists():p.error("new receipt path required")
    verify_archive(a.archive)
    selected=selected_captures(load_manifest(a.manifest))
    receipts=load_receipts(a.full_receipts)
    if len(selected)!=N:raise ValueError("retrieval population")
    bodydir=a.output/"bodies"
    expected={r["sha256"]+".html":r["size"] for r in selected.values()}
    actual={f.name:f.stat().st_size for f in bodydir.iterdir() if f.is_file() and not f.is_symlink()}
    if actual!=expected:raise ValueError("staged inventory mismatch")
    database=a.output/"crawl.sqlite"
    if not database.is_file() or database.is_symlink():raise ValueError("existing database required")
    mapping={httpx.URL(u).raw_path:u for u in selected}
    if len(mapping)!=N or b"/robots.txt" in mapping:raise ValueError("wire collision")
    profile=Profile(next(iter(selected)),entry_urls=tuple(selected),mode="list",request_interval=0,
                    max_attempts=1,max_discovered=N+20,max_document_bytes=LIMIT,
                    resources=False,probe_sitemap=False,canonical_targets=False)
    started=time.monotonic();calls=Counter()
    def handler(request):
        if (request.method!="GET" or request.url.host!="8.8.8.8" or request.headers.get("host")!="www.samsung.com"
                or request.extensions.get("sni_hostname")!="www.samsung.com"):
            raise AssertionError("unexpected fixture authority")
        if request.url.raw_path==b"/robots.txt":raise ValueError("unexpected repeat robots request")
        u=mapping[request.url.raw_path]
        calls[u]+=1
        if calls[u]!=1:raise ValueError("duplicate continuation request")
        r=selected[u];body=(bodydir/(r["sha256"]+".html")).read_bytes()
        if len(body)!=r["size"] or sha(body)!=r["sha256"]:raise ValueError("staged bytes changed")
        return httpx.Response(200,headers={"content-type":"text/html; charset=utf-8"},stream=BodyStream(body))
    with HttpTransport(BASE,resolver=FixtureResolver(),transport=httpx.MockTransport(handler),
                       max_response_bytes=LIMIT,reuse_responses=False) as fetch:
        with Crawl(database,profile) as c:
            before=progress_from_db(c.db)
            if before["counts"]["leased"] or before["counts"]["failed"] or before["counts"]["skipped"]:
                raise ValueError("expected clean checkpoint without active/failed tasks")
            pending={u for u, in c.db.execute("SELECT url FROM task WHERE kind='page' AND state='pending'")}
            if not pending<=set(selected):raise ValueError("unexpected queued task")
            if before["queue_drained"] or a.requests==0:
                result=None
            else:
                result=run_crawl(c,fetch,max_requests=min(a.requests,len(pending)),deadline=time.monotonic()+a.seconds)
            after=progress_from_db(c.db)
            integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
            fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
    if not set(calls)<=pending or sum(calls.values())!=after["network_attempts"]-before["network_attempts"]:
        raise ValueError("continuation request reconciliation")
    if integrity!="ok" or fk or after["counts"]["leased"] or after["counts"]["failed"] or after["deferred_tasks"] or after["discovery_limited"]:
        raise ValueError("invalid continuation checkpoint")
    complete=after["queue_drained"]
    with open_crawl_readonly(database) as db:
        counts,edges=stored_comparison(db,selected,receipts,require_all=complete)
        pages=counts.get("titles",0)
        if pages+1!=after["counts"]["done"]:raise ValueError("page count mismatch")
        # Every completed task must have exactly one attempt; remaining tasks none.
        attempt_rows=db.execute("""SELECT t.kind,t.state,COUNT(a.number)
            FROM task t LEFT JOIN attempt a ON a.task_id=t.id
            GROUP BY t.id ORDER BY t.id""")
        if any(n!=int(state=="done") for _,state,n in attempt_rows):
            raise ValueError("historical attempt count mismatch")
        graphs={}
        if complete:
            if pages!=N or after["network_attempts"]!=N+1:raise ValueError("full attempt total")
            for limit in (250,1000,2000,10000):
                t=time.monotonic()
                g=graph_studio(db,limit=limit,depth=2)
                if (sum(x["pages"] for x in g["clusters"])!=g["sampled_pages"]
                        or sum(x["occurrences"] for x in g["links"])+g["outside_sample_occurrences"]!=g["sampled_occurrences"]
                        or g["total_saved_pages"]!=N):
                    raise ValueError("graph projection reconciliation")
                graphs[str(limit)]={k:g[k] for k in ("sampled_pages","sampled_occurrences","edges_truncated","pages_truncated","outside_sample_occurrences")}
                graphs[str(limit)]["seconds"]=round(time.monotonic()-t,3)
    summary={"scope":"bounded continuation of same SpecsQA List DB, synthetic HTTP and robots",
             "engine":VERSION,"archive_sha256":ARCHIVE_SHA,"manifest_sha256":MANIFEST_SHA,
             "full_receipts_sha256":FULL_RECEIPTS_SHA,"retrieval_urls":N,"before":before["counts"],"after":after["counts"],
             "attempts":after["network_attempts"],"invocation_attempts":sum(calls.values()),
             "stop":result.stop_reason if result else None,"complete":complete,"pages_verified":pages,
             "field_checks":counts,"anchor_counts":edges,"graphs":graphs,"quick_check":integrity,"fk_errors":fk,
             "db_bytes":database.stat().st_size,"seconds":round(time.monotonic()-started,3)}
    with a.receipt.open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps(summary),flush=True)

if __name__=="__main__":main()
