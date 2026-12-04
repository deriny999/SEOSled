"""Offline durable acceptance of actual terminal HTTP error responses.
Never fabricate or follow uncaptured redirect destinations. No live network.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile
from crawl_runner import run_crawl
from crawler_cli import VERSION
from experiments.govuk_p2_batch import candidates,digest,response,SEED,ROBOTS,TOKEN,MAX_BODY
from experiments.govuk_markup_replay import readonly


def run(root,manifest,checksum,out,through_batch):
    scope={r["url"]:r["group"] for r in candidates(manifest,checksum)}
    if through_batch<1:
        raise ValueError("positive batch bound required")
    out.mkdir(parents=True,exist_ok=False)
    statuses=Counter()
    saved_count=0
    fixture_calls=0
    with closing(readonly(root/"capture.sqlite")) as db:
        if dict(db.execute("SELECT k,v FROM meta")).get("candidates_sha256")!=checksum:
            raise ValueError("ledger identity")
        batches=db.execute("SELECT * FROM batches WHERE id<=? ORDER BY id",(through_batch,)).fetchall()
        if [b["id"] for b in batches]!=list(range(1,through_batch+1)) or any(b["state"]!="done" for b in batches):
            raise ValueError("batch scope")
        for batch in batches:
            captures={}
            for r in db.execute("SELECT * FROM captures WHERE batch_id=? AND status IN (404,410)",(batch["id"],)):
                b=r["body"]
                if scope.get(r["url"])!=r["grp"] or r["state"]!="observed" or b is None or len(b)>MAX_BODY or digest(b)!=r["hash"]:
                    raise ValueError("invalid captured error")
                captures[r["url"]]=response(r["status"],json.loads(r["headers"]),b)
            if not captures:
                continue
            rb=batch["robots_body"]
            if rb is None or digest(rb)!=batch["robots_hash"]:
                raise ValueError("robots checksum")
            robots=response(200,json.loads(batch["robots_headers"]),rb)
            calls=[]
            def offline(claim,**kwargs):
                if claim.url not in (ROBOTS,*captures):
                    raise ValueError("unexpected fixture request")
                calls.append(claim.url)
                return robots if claim.url==ROBOTS else captures[claim.url]
            vt=[1000.]
            def clock():
                return vt[0]
            def wait(seconds):
                vt[0]+=seconds
            profile=Profile(SEED,product_token=TOKEN,mode="list",entry_urls=tuple(captures),
                request_interval=0,max_attempts=1,resources=False,canonical_targets=False,probe_sitemap=False)
            with Crawl(out/f"errors-{batch['id']}.sqlite",profile) as crawl:
                run_crawl(crawl,offline,max_requests=len(captures)+1,deadline=clock()+3600,
                          wall_clock=clock,monotonic_clock=clock,wait=wait)
                snap=crawl.report()
                if crawl.db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or crawl.db.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("durable error replay integrity")
            saved={t["url"]:t for t in snap["tasks"] if t["kind"]=="page"}
            if set(saved)!=set(captures) or Counter(calls)!=Counter((ROBOTS,*captures)):
                raise ValueError("durable error replay population")
            for u,t in saved.items():
                if t["http_status"]!=captures[u].status or t["state"]!="done" or t["reason"]!="http_response":
                    raise ValueError("terminal HTTP status misclassified")
                if any(x["source"]==u and x["relation"]=="link" for x in snap["links"]):
                    raise ValueError("error response exposed as HTML page links")
                statuses[str(t["http_status"])]+=1
            saved_count+=len(saved)
            fixture_calls+=len(calls)
    result={"engine":VERSION,"through_batch":through_batch,"saved_http_errors":saved_count,
            "statuses":dict(statuses),"fixture_attempts":fixture_calls,"live_requests":0,
            "integrity":"ok","scope":"observed terminal 404/410 only; redirects not followed"}
    (out/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--through-batch",type=int,required=True)
    a=p.parse_args()
    run(a.root,a.candidates,a.sha256,a.output,a.through_batch)
