"""Offline diagnostic of the newly accepted React routes with the two sealed chunks.

The original diagnostic covered only the 15 affected pages among the first 39.
This extension uses the same immutable 21-resource policy on new affected
pages, never collects additional assets or replays the original 15.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
import json
import sys
from unittest.mock import patch

from crawler_cli import VERSION
from experiments import react_docs_expanded_review as expanded
from experiments import react_docs_two_chunk_diagnostic as diag
from experiments import react_docs_batch_chain as chain
from experiments import react_docs_scale as scale
from experiments import react_docs_browser as react
from experiments import agenty_browser_review as browser
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

EXTENSION_SHA="4ea856104d43f10b4c4141d0eedf89781f5a4f518f5d76071daeb99784e6e10c"

def prepare(root,through):
    plan,records,kinds=expanded.browser_inputs(root,through)
    more,old_pages,full_kinds,_,_=diag.load(root,diag.destination(root),EXTENSION_SHA)
    require(len(old_pages)==39 and len(kinds)==19 and len(full_kinds)==21 and
            set(full_kinds)-set(kinds)==set(diag.EXTRAS),"exact sealed asset extension")
    require(all(more[u].body==records[u].body for u in kinds),"unchanged primary assets")
    records={**records,**{u:more[u] for u in diag.EXTRAS}}
    selected=[];prior={};events=Counter();witnesses=[]
    for g in plan["groups"]:
        part=root/g["folder"]
        for u,row in expanded.read(part/"reference.json").items():
            if u in old_pages or not row["errors"]:continue
            missing={e["url"] for e in row["blocked"] if e["type"]=="script" and e["url"] in diag.EXTRAS}
            require(missing and all(e.startswith(("Loading chunk 921 failed.","Loading chunk 834 failed.")) for e in row["errors"]),
                    "new unreviewed reference error")
            selected.append(u);prior[u]=row;events.update(e.split("\n")[0] for e in row["errors"])
            witnesses.append({"url":u,"reference_sha256":g["reference_sha256"],"missing_chunks":sorted(missing)})
    require(0<len(selected)<=20 and len(selected)==len(set(selected)),"bounded newly affected population")
    result={"schema":"react-docs-new-chunk-diagnostic-v1","engine":VERSION,"through":through,
        "source_union_sha256":plan["union_sha256"],"extension_manifest_sha256":EXTENSION_SHA,
        "pages":selected,"witnesses":witnesses,"prior_errors":dict(events),"assets":21,"network_requests":0}
    return result,records,full_kinds,prior

def run(root,through,out,version):
    return run_prepared(*prepare(root,through),out,version)

def run_prepared(plan,records,kinds,prior,out,version):
    """Execute an already reviewed offline cohort, preserving old receipt format."""
    from experiments.vendure_dev29_text_review import field_state
    require(version in expanded.VERSIONS and sys.version_info[:2]==((3,14) if version=="py314" else (3,11)),"actual interpreter")
    through=plan["through"]
    pages=plan["pages"]
    require(0<len(pages)<=20 and len(pages)==len(set(pages)) and set(prior)==set(pages)
            and len(kinds)==21 and set(diag.EXTRAS)<=set(kinds)
            and set(pages)|set(kinds)<=set(records),"prepared diagnostic population")
    require(plan["engine"]==VERSION and plan["assets"]==21 and plan["network_requests"]==0
            and plan["extension_manifest_sha256"]==EXTENSION_SHA,"prepared diagnostic identity")
    out.mkdir(parents=True,exist_ok=False);expanded.write(out/"plan.json",plan)
    counts=Counter();states=Counter();new_errors=Counter();blocked=Counter();durable=Counter();diff=[];receipts=[]
    pages=plan["pages"]
    for i in range(0,len(pages),3):
        group=tuple(pages[i:i+3]);folder=out/f"group-{i//3+1:02d}";folder.mkdir()
        with patch.multiple(browser,BASE=scale.source.BASE,ROBOTS=scale.source.ROBOTS,
                UA=scale.source.collector.AGENT,PROJECT=expanded.extended_project()):
            ref=browser.reference(records,group,kinds,folder)
            snapshot,ledger=browser.production(records,group,kinds,folder)
            rows,stats=browser.compare(records,group,ref,snapshot)
        positive=sum(any(v.strip() for v in r["fields"]["titles"]) and any(v.strip() for v in r["fields"]["h1"]) and bool(r["fields"]["anchors"]) for r in ref.values())
        require(react.accepted_comparison(stats,len(group),positive),"new dependency DOM mismatch")
        tasks,edges,attempts=projection(folder/"crawl.sqlite")
        durable.update(tasks=len(tasks),edges=len(edges),attempts=len(attempts),reservations=chain.render_reservations(folder,tasks))
        obs={t["url"]:t["observation"] for t in tasks if t["kind"]=="page"}
        for u,row in ref.items():
            require(set(row["served"])<={u,*kinds},"sealed dependency policy")
            counts["prior_basic_unchanged"]+=diag.compare_reference(prior[u],row)
            if not diag.compare_reference(prior[u],row):diff.append({"url":u,"field":"basic_reference_delta"})
            new_errors.update(e.split("\n")[0] for e in row["errors"]);blocked.update(e["type"] for e in row["blocked"])
            want=expanded.independent_values(row["fields"]);got=expanded.native_values(obs[u])
            for f in expanded.FIELDS:
                s=field_state(f,want[f],got[f]);counts["content_"+f+":"+s]+=1
                if s!="match":diff.append({"url":u,"field":f,"native":got[f],"reference":want[f]})
        counts.update(stats["counts"]);states.update(stats["render_states"])
        result={"rows":rows,"stats":stats,"ledger":ledger,"network_requests":0}
        expanded.write(folder/"comparison.json",result)
        receipts.append(expanded.digest((folder/"comparison.json").read_bytes()))
    n=len(pages)
    accepted=not diff and not new_errors and states=={"partial":n} and counts["prior_basic_unchanged"]==n
    result={"engine":VERSION,"through":through,"pages":n,"plan_sha256":expanded.digest((out/"plan.json").read_bytes()),
        "prior_errors":plan["prior_errors"],"new_errors":dict(new_errors),"counts":dict(counts),"render_states":dict(states),
        "blocked":dict(blocked),"durable":dict(durable),"differences":diff,"group_receipts":receipts,
        "accepted_partial_scope":accepted,"full_dom_claim":False,"network_requests":0}
    expanded.write(out/"summary.json",result);print(json.dumps(result),flush=True)
    require(accepted,"chunk diagnostic discrepancy requires arbitration")
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--through",type=int,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--version",choices=expanded.VERSIONS,required=True);a=p.parse_args();run(a.root,a.through,a.output,a.version)
