"""Read-only full ECharts matrix reconciliation for accepted Dev.29.

Validate the historical and current audit receipts, exact archived route
population, durable task/link/request rows and per-route comparison deltas.
Never recapture or infer full live site acceptance.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from experiments.govuk_link_flag_delta import projection
from experiments.react_docs_batch_chain import render_reservations
from experiments.usgs_products26 import encoded,require

OLD_AUDIT_SHA="1c9906e39cd4eabd9ceafdfa11424f1ede1626d99d1a469c2069b8aa034febdc"
REFERENCE_SHA="a2017c25d58b5943f9a20c0ba197c926db7fa1b521aaa9b65d7ed7a57b97b106"

def digest(path):return sha256(path.read_bytes()).hexdigest()

def link_key(kind,url,relation,raw,target,inside,context):
    return (kind,url,relation,raw,target,bool(inside),json.dumps(context,sort_keys=True,ensure_ascii=True))

def stored_link(row):
    kind,url,position,relation,raw,target,inside,context,container=row
    obj=json.loads(context) if context is not None else None
    if container is not None:obj={**(obj or {}),"container":container}
    return link_key(kind,url,relation,raw,target,inside,obj)

def snapshot_link(row):
    return link_key(row["source_kind"],row["source"],row["relation"],row["raw"],row["target"],row["in_scope"],row["context"])

def reconcile_batch(folder,expected):
    report=json.loads((folder/"snapshot.json").read_bytes())
    tasks,edges,attempts=projection(folder/"crawl.sqlite")
    require(tasks==sorted(report["tasks"],key=lambda t:(t["kind"],t["url"])),"durable task projection")
    require(Counter(map(stored_link,edges))==Counter(map(snapshot_link,report["links"])),"durable link projection")
    saved=Counter((r["kind"],r["url"],r["number"],r["http_status"],r["reason"],r["error"],r["failure_stage"])
                  for r in report["attempts"])
    require(Counter(attempts)==saved,"durable attempt projection")
    pages={t["url"] for t in tasks if t["kind"]=="page"}
    require(pages==set(expected) and len(tasks)==len(expected)+1 and
            len(attempts)==len(tasks) and all(t["state"]=="done" for t in tasks),"durable terminal population")
    for t in tasks:
        if t["kind"]!="page":continue
        o=t["observation"]["rendering"];cap=o["capture"]
        require(o["status"] in ("complete","partial") and cap["reason"]=="captured" and cap["final_url"]==t["url"],
                "verified DOM")
        require(len(o["requests"])<=40 and o["replay_passes"]<=6 and len(o["discoveries"])<=100,"render caps")
        rows=o["discoveries"]
        require(all(r["status"] in ("fetched","blocked") for r in rows) and
                Counter((r["url"],r["type"],r["reason"]) for r in rows if r["status"]=="blocked")==
                Counter((r["url"],r["type"],r["reason"]) for r in o["denied"]),"terminal dependency evidence")
    return {"tasks":len(tasks),"edges":len(edges),"attempts":len(attempts),
            "render_reservations":render_reservations(folder,tasks)}

def run(base,out):
    from experiments import echarts_matrix_delta as delta
    old_audit=base/"matrix-dev9-audit-final.json"
    new_audit=base/"matrix-dev29-audit-final.json"
    old_matrix=base/"matrix-dev9";new_matrix=base/"matrix-dev29-full"
    require(digest(old_audit)==OLD_AUDIT_SHA and digest(base/"matrix-reference"/"reference.json")==REFERENCE_SHA,"historical reference identity")
    manifest=json.loads((new_matrix/"manifest.json").read_bytes())
    require(manifest==json.loads((old_matrix/"manifest.json").read_bytes())==
            json.loads((base/"matrix-reference"/"manifest.json").read_bytes()),"identical manifest")
    old,left,lf=delta.load(old_matrix,old_audit);new,right,rf=delta.load(new_matrix,new_audit)
    require(old["reference_sha256"]==new["reference_sha256"]==REFERENCE_SHA and
            set(left)==set(right)==set(manifest["routes"]) and len(right)==297,"complete identical population")
    states=Counter();frames=Counter();fields=Counter();new_differences=[];regressed=[];recovered=[]
    for u in sorted(right):
        a,b=left[u],right[u]
        states[a["status"]+"->"+b["status"]]+=1
        frames[str(a["frame_match"])+"->"+str(b["frame_match"])]+=1
        for key,value in lf[u]["parent"].items():
            if value!=rf[u]["parent"][key]:fields[key]+=1
        if set(b["differences"])-set(a["differences"]):new_differences.append(u)
        if a["status"]=="complete" and b["status"]!="complete":regressed.append(u)
        if a["frame_match"] is False and b["frame_match"] is True:recovered.append(u)
    new_frames=[u for u in sorted(right) if left[u]["frame_match"] is True and right[u]["frame_match"] is not True]
    totals=Counter()
    for index,start in enumerate(range(0,len(manifest["routes"]),75),1):
        metrics=reconcile_batch(new_matrix/f"batch-{index}",manifest["routes"][start:start+75])
        totals.update(metrics)
    expected=new["combined"]
    require(expected["verified"]==expected["compared"]==297 and expected["field_observations"]==2970,"complete observed fields")
    result={"engine":"0.6.0-dev.29","pages":297,"reference_sha256":REFERENCE_SHA,
            "new_result_sha256":new["final_result_sha256"],"audit_sha256":digest(new_audit),
            "combined":expected,"status_transitions":dict(states),"frame_transitions":dict(frames),
            "parent_value_changes":dict(fields),"new_field_difference_pages":new_differences,
            "new_frame_difference_pages":new_frames,"complete_to_partial":regressed,
            "recovered_frame_pages":recovered,"durable":dict(totals),"network_requests":0,
            "accepted_no_new_selected_regression":not(new_differences or fields or new_frames or regressed)}
    with out.open("xb") as f:f.write(encoded(result))
    print(json.dumps(result),flush=True)
    require(result["accepted_no_new_selected_regression"],"new matrix regression requires review")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--base",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();run(a.base,a.output)
