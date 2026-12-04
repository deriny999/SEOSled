"""Verify two independent offline replay populations and report aggregates only."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.govuk_link_flag_delta import projection
from experiments.govuk_population_receipt import require, reconcile

FAMILIES=("base","errors","markup","rules","sitemap")


def compare_summaries(left,right,kind):
    a=json.loads(left)
    b=json.loads(right)
    # Previous-checkpoint comparison counters describe verification history,
    # not the actual current population. Keep all other evidence equal.
    if kind=="markup":
        for value in (a,b):
            value["counts"].pop("prior_batches_unchanged",None)
            value["counts"].pop("prior_pages_unchanged",None)
    require(a==b,"cross-version summary mismatch: "+kind)
    require(a.get("differences",0)==0,"unresolved independent discrepancy: "+kind)
    return a


def compare(root,manifest,checksum,through_batch,left,right,*,require_complete=False):
    pop=reconcile(root,manifest,checksum,through_batch,require_complete=require_complete)
    counts=Counter()
    receipts={}
    summaries={}
    # The base and error replays contain disjoint actual page tasks.
    # Compare the entire task/edge/attempt projection and reject duplicate
    # or missing page identities rather than merely trusting a total count.
    seen={}
    for kind in FAMILIES:
        a,b=left[kind],right[kind]
        raw_a=(a/"summary.json").read_bytes()
        raw_b=(b/"summary.json").read_bytes()
        summaries[kind]=compare_summaries(raw_a,raw_b,kind)
        counts["summary_projections"]+=1
        receipts[kind]={"left":sha256(raw_a).hexdigest(),"right":sha256(raw_b).hexdigest()}
        names={p.name for p in a.glob("*.sqlite")}
        require(names=={p.name for p in b.glob("*.sqlite")},"cross-version database population: "+kind)
        for name in sorted(names):
            x=projection(a/name)
            y=projection(b/name)
            require(x==y,"cross-version stored projection: "+kind)
            for row in x[0]:
                if row["kind"]=="page":
                    require(row["url"] not in seen,"duplicate replay page identity")
                    seen[row["url"]]=(row["http_status"],row["reason"])
            counts["edges"]+=len(x[1])
            counts["attempts"]+=len(x[2])
            counts["databases"]+=1
    base=summaries["base"]
    require(base["totals"]["accepted_batches"]==through_batch and
            base["totals"]["observed"]==pop["states"].get("observed",0) and
            base["totals"]["requests"]==pop["requests"] and
            base["totals"]["html"]==pop["html"],"base population mismatch")
    expected=pop["html"]+summaries["errors"]["saved_http_errors"]
    ledger={}
    with closing(sqlite3.connect((root/"capture.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        for url,status,headers in db.execute(
                "SELECT url,status,headers FROM captures WHERE batch_id<=? AND state='observed'",
                (through_batch,)):
            if status in (404,410):
                ledger[url]=(status,"http_response")
            elif status==200 and json.loads(headers).get("content-type",[""])[0].split(";",1)[0].strip().lower()=="text/html":
                ledger[url]=(status,"html")
    require(len(seen)==expected and seen==ledger,"replay page identity/status mismatch")
    require(summaries["rules"]["page_tasks"]==expected and
            summaries["sitemap"]["observed_page_tasks"]==expected,"rule population mismatch")
    require(summaries["markup"]["counts"]["html"]==pop["html"],"markup population mismatch")
    counts["page_tasks"]=len(seen)
    counts["captured_bytes"]=pop["bytes"]
    counts["metadata_families"]=sum(base["stored_families"].values())
    counts["content_checks"]=sum(v for k,v in base["content_fields"].items() if k.endswith(":match"))
    counts["rule_checks"]=sum(summaries["rules"]["rule_checks"].values())
    counts["graph_checks"]=sum(summaries["rules"]["graph_checks"].values())
    counts["sitemap_checks"]=summaries["sitemap"]["checks"]
    counts["same_origin_link_occurrences"]=base["totals"]["native_links"]
    return {"counts":dict(counts),"summary_sha256":receipts,"population":pop,
            "differences":0,"network_requests":0}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--through-batch",type=int,required=True)
    p.add_argument("--require-complete",action="store_true")
    for side in ("left","right"):
        for kind in FAMILIES:
            p.add_argument("--"+side+"-"+kind,type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    left={kind:getattr(a,"left_"+kind) for kind in FAMILIES}
    right={kind:getattr(a,"right_"+kind) for kind in FAMILIES}
    result=compare(a.root,a.candidates,a.sha256,a.through_batch,left,right,
                   require_complete=a.require_complete)
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k!="population"}),flush=True)


if __name__=="__main__":
    main()
