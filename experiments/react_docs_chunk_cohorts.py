"""Read-only plan for bounded continuation of the two sealed React chunks.

This prepares explicit cohorts; it does not execute a browser or make
network requests. Previously accepted diagnostic pages must not be repeated.
An unreviewed error or invalid evidence stops preparation.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json
from crawler_cli import VERSION
from experiments import react_docs_expanded_review as expanded
from experiments import react_docs_two_chunk_diagnostic as diag
from experiments import react_docs_new_chunk_diagnostic as new
from experiments.usgs_products26 import require,encoded

MAX_COHORT=20
ANCHORS={
    "react-docs-two-chunk-diagnostic-review-py314":"697f9840879a79bde2063bea5f869e0b89a51835c12e074d0b9abb6d582cba0a",
    "react-docs-two-chunk-diagnostic-review-py311":"3524c1789e57224c7ae23163e422c43b4237e18637154fb1d069622d9690cd8b",
    "react-docs-new-chunks57-py314":"074a52e20b59a06a1ebeb7435e55a5820e1fd5fc7b2bbeaf1a24bdc2bdaa077d",
    "react-docs-new-chunks57-py311":"072975bb3c36edb4cd81090522c1429606126330305a38f34d74eafcb172946e",
}
PREFIXES=("Loading chunk 921 failed.","Loading chunk 834 failed.")

def digest(raw):return sha256(raw).hexdigest()

def anchor_receipts(root,old_scope):
    """Bind both actual prior interpreter receipts and their page population."""
    exclusions=[]; plans=[]
    for name,h in ANCHORS.items():
        folder=root/name;raw=(folder/"summary.json").read_bytes()
        require(digest(raw)==h,"accepted diagnostic summary identity")
        summary=json.loads(raw)
        require(summary["accepted_partial_scope"] and summary["engine"]==VERSION,"accepted diagnostic identity")
        old="two-chunk" in name
        require(summary["pages"]==(15 if old else 4),"diagnostic population")
        require(not summary["new_reference_errors" if old else "new_errors"],"diagnostic errors")
        require(summary["network_replay" if old else "network_requests"]==0,"diagnostic offline scope")
        seen=set()
        for f in sorted(folder.glob(("browser-*" if old else "group-*")+"/reference.json")):
            for u,row in json.loads(f.read_bytes()).items():
                require(u not in seen and row["address_verified"] and row["fields"]["react_attached"]
                        and not row["errors"] and row["served"].get(u)==1,"diagnostic reference identity")
                seen.add(u)
        require(len(seen)==summary["pages"],"diagnostic reference population")
        if old:
            require(seen==set(old_scope),"original affected population")
        else:
            raw_plan=(folder/"plan.json").read_bytes()
            require(digest(raw_plan)==summary["plan_sha256"],"diagnostic plan identity")
            plan=json.loads(raw_plan)
            require(seen==set(plan["pages"]) and len(plan["pages"])==4,"diagnostic plan population")
            plans.append(raw_plan)
        exclusions.append(seen)
    require(exclusions[0]==exclusions[1] and exclusions[2]==exclusions[3] and
            not exclusions[0]&exclusions[2] and plans[0]==plans[1],"paired diagnostic population")
    return exclusions[0]|exclusions[2]

def partition(rows,excluded):
    """Preserve fixed page order; no overlapping or unreviewed cohorts."""
    seen=set();affected=[];events=Counter();remaining=[]
    for u,row,ref_sha in rows:
        require(u not in seen,"duplicate original reference");seen.add(u)
        if not row["errors"]:continue
        missing={e["url"] for e in row["blocked"] if e["type"]=="script" and e["url"] in diag.EXTRAS}
        require(missing and all(e.startswith(PREFIXES) for e in row["errors"]),
                "unreviewed reference error")
        counts=Counter(e.split("\n")[0] for e in row["errors"])
        for e in counts:
            chunk="921" if e.startswith(PREFIXES[0]) else "834"
            require(any("/"+chunk+"." in v for v in missing),"missing chunk witness")
        affected.append(u);events.update(counts)
        if u not in excluded:
            remaining.append({"url":u,"reference_sha256":ref_sha,"missing_chunks":sorted(missing),"errors":dict(counts)})
    require(excluded<=set(affected),"prior diagnostics outside current affected population")
    groups=[]
    for i in range(0,len(remaining),MAX_COHORT):
        group=remaining[i:i+MAX_COHORT];counts=Counter()
        for row in group:counts.update(row["errors"])
        groups.append({"index":len(groups)+1,"pages":[x["url"] for x in group],
                       "witnesses":group,"prior_errors":dict(counts)})
    require(sum(len(g["pages"]) for g in groups)==len(affected)-len(excluded),"cohort coverage")
    return {"observed":len(seen),"affected":len(affected),"prior_errors":dict(events),
            "previously_diagnosed":len(excluded),"excluded_pages":sorted(excluded),
            "remaining":len(remaining),"cohorts":groups}

def prepare_inputs(root,through):
    root=Path(root).resolve()
    plan,records,kinds=expanded.browser_inputs(root,through)
    more,old_pages,full_kinds,_,old_plan=diag.load(root,diag.destination(root),new.EXTENSION_SHA)
    require(len(old_pages)==39 and len(kinds)==19 and len(full_kinds)==21 and
            set(full_kinds)-set(kinds)==set(diag.EXTRAS),"sealed extension")
    require(all(more[u].body==records[u].body for u in kinds),"primary asset identity")
    excluded=anchor_receipts(root,old_plan["affected_pages"])
    rows=[]
    for group in plan["groups"]:
        path=root/group["folder"]/"reference.json"
        raw=path.read_bytes()
        require(digest(raw)==group["reference_sha256"],"original reference identity")
        values=json.loads(raw)
        require(set(values)==set(group["pages"]),"original group population")
        for u in group["pages"]:
            row=values[u]
            require(row["address_verified"] and row["fields"]["react_attached"]
                    and row["served"].get(u)==1 and set(row["served"])<={u,*kinds},
                    "original reference scope")
            rows.append((u,row,group["reference_sha256"]))
    summary=partition(rows,excluded)
    require(summary["observed"]==plan["pages"],"original reference coverage")
    result={"schema":"react-docs-sealed-chunk-cohorts-v1","engine":VERSION,"through":through,
            "source_union_sha256":plan["union_sha256"],"original_plan_sha256":digest(encoded(plan)),
            "extension_manifest_sha256":new.EXTENSION_SHA,"prior_summary_sha256":ANCHORS,
            "assets":21,"max_cohort":MAX_COHORT,**summary,
            "network_requests":0,"browser_runs":0,"accepted_diagnostic":False}
    prior={u:row for u,row,_ in rows if u not in excluded and row["errors"]}
    require(set(prior)=={u for g in result["cohorts"] for u in g["pages"]},"remaining reference population")
    return result,{**records,**{u:more[u] for u in diag.EXTRAS}},full_kinds,prior

def prepare(root,through):
    return prepare_inputs(root,through)[0]

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--through",type=int,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    result=prepare(a.root,a.through)
    with a.output.open("xb") as f:f.write(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k not in ("cohorts","excluded_pages")}|{
        "cohort_sizes":[len(g["pages"]) for g in result["cohorts"]],
        "plan_sha256":digest(a.output.read_bytes())}),flush=True)

