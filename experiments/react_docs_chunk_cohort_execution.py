"""Bounded offline execution and paired read-only seal of final React cohorts.

No capture mode, new live requests, dependency expansion or runtime change.
A complete 206-page source/DOM corpus and identical final cohort plans
are mandatory. Execute one explicit cohort/version. Recompute all preceding
pair receipts before admitting the next cohort. Preserve failures.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import json
from crawler_cli import VERSION
from experiments import react_docs_chunk_cohorts as cohorts
from experiments import react_docs_new_chunk_diagnostic as new
from experiments import react_docs_expanded_review as expanded
from experiments import react_docs_batch_chain as chain
from experiments import agenty_browser_review as browser
from experiments import react_docs_browser as react
from experiments import react_docs_scale as scale
from experiments import react_docs_two_chunk_diagnostic as diag
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

VERSIONS=expanded.VERSIONS
def digest(raw):return expanded.digest(raw)
def destination(root,index,version):
    require(version in VERSIONS,"diagnostic interpreter label")
    return root/"react-docs-final-chunk-cohorts-dev29"/f"cohort-{index:02d}-{version}"
def pair_path(root,index):
    return root/"react-docs-final-chunk-cohorts-dev29"/f"cohort-{index:02d}-pair.json"

def inputs(root,plan314,plan311,expected_sha):
    a,b=plan314.read_bytes(),plan311.read_bytes()
    require(a==b and digest(a)==expected_sha,"paired final cohort plan identity")
    master=json.loads(a)
    require(master["through"]==23 and master["observed"]==206 and
            master["assets"]==21 and master["max_cohort"]==20 and
            master["network_requests"]==master["browser_runs"]==0 and
            not master["accepted_diagnostic"],"complete planned source/DOM scope")
    actual,records,kinds,prior=cohorts.prepare_inputs(root,23)
    require(a==encoded(actual),"recomputed final cohort plan")
    return actual,records,kinds,prior

def cohort_plan(master,index,accepted_prior):
    require(type(index) is int and 1<=index<=len(master["cohorts"]),"explicit cohort index")
    require([x["cohort"] for x in accepted_prior]==list(range(1,index)),"prior cohort sequence")
    group=master["cohorts"][index-1]
    require(group["index"]==index and 0<len(group["pages"])<=20
            and len(group["pages"])==len(set(group["pages"]))
            and not set(group["pages"])&set(master["excluded_pages"]),
            "cohort population")
    require([w["url"] for w in group["witnesses"]]==group["pages"],"cohort witness order")
    return {"schema":"react-docs-chunk-cohort-review-v1","engine":VERSION,
            "through":23,"cohort":index,"master_plan_sha256":digest(encoded(master)),
            "source_union_sha256":master["source_union_sha256"],
            "extension_manifest_sha256":master["extension_manifest_sha256"],
            "accepted_prior":list(accepted_prior),"pages":group["pages"],
            "witnesses":group["witnesses"],"prior_errors":group["prior_errors"],
            "assets":21,"network_requests":0}

def verify_saved(folder,plan,records,kinds,prior):
    """Recompute historical-style diagnostic summary from actual saved data."""
    from experiments.vendure_dev29_text_review import field_state
    require((folder/"plan.json").read_bytes()==encoded(plan),"saved diagnostic plan")
    pages=plan["pages"]
    require(0<len(pages)<=20 and len(set(pages))==len(pages)
            and set(prior)==set(pages) and len(kinds)==21,"saved review scope")
    counts=Counter();states=Counter();errors=Counter();blocked=Counter();durable=Counter()
    receipts=[];diff=[];projections=[];witnesses=[]
    names=[f"group-{i//3+1:02d}" for i in range(0,len(pages),3)]
    require({x.name for x in folder.glob("group-*") if x.is_dir()}==set(names),"saved group population")
    for i,name in enumerate(names):
        group=tuple(pages[i*3:i*3+3]);part=folder/name
        snap,metrics=chain.first.reviewed_database(part,group)
        db=projection(part/"crawl.sqlite");tasks,edges,attempts=db
        require(chain.render_reservations(part,tasks)==metrics["dependency_attempts"],"saved reservation projection")
        projections.append(db)
        ref=expanded.read(part/"reference.json")
        require(set(ref)==set(group),"saved reference population")
        with patch.object(browser,"BASE",scale.source.BASE):
            rows,stats=browser.compare(records,group,ref,snap)
        positive=sum(any(v.strip() for v in r["fields"]["titles"]) and
                     any(v.strip() for v in r["fields"]["h1"]) and bool(r["fields"]["anchors"]) for r in ref.values())
        require(react.accepted_comparison(stats,len(group),positive),"saved diagnostic DOM mismatch")
        saved=expanded.read(part/"comparison.json")
        require(saved["rows"]==rows and saved["stats"]==stats and saved["network_requests"]==0,
                "saved diagnostic comparison identity")
        require(saved["ledger"]["calls"].get("page")==len(group)
                and saved["ledger"]["calls"].get("robots")==1,"saved diagnostic fixture ledger")
        obs={t["url"]:t["observation"] for t in tasks if t["kind"]=="page"}
        for u,row in ref.items():
            require(row["address_verified"] and row["fields"]["react_attached"]
                    and row["served"].get(u)==1 and set(row["served"])<={u,*kinds},"saved reference scope")
            unchanged=diag.compare_reference(prior[u],row)
            counts["prior_basic_unchanged"]+=unchanged
            if not unchanged:diff.append({"url":u,"field":"basic_reference_delta"})
            errors.update(e.split("\n")[0] for e in row["errors"]);blocked.update(e["type"] for e in row["blocked"])
            want=expanded.independent_values(row["fields"]);got=expanded.native_values(obs[u])
            for f in expanded.FIELDS:
                state=field_state(f,want[f],got[f]);counts["content_"+f+":"+state]+=1
                if state!="match":diff.append({"url":u,"field":f,"native":got[f],"reference":want[f]})
        counts.update(stats["counts"]);states.update(stats["render_states"])
        durable.update(tasks=len(tasks),edges=len(edges),attempts=len(attempts),reservations=metrics["dependency_attempts"])
        receipts.append(digest((part/"comparison.json").read_bytes()))
        witnesses.append({"group":name,"comparison_sha256":receipts[-1],
                          "reference_sha256":digest((part/"reference.json").read_bytes()),
                          "snapshot_sha256":digest((part/"snapshot.json").read_bytes()),
                          "durable_projection_sha256":digest(encoded(db))})
    n=len(pages)
    accepted=not diff and not errors and states=={"partial":n} and counts["prior_basic_unchanged"]==n
    result={"engine":VERSION,"through":plan["through"],"pages":n,
            "plan_sha256":digest((folder/"plan.json").read_bytes()),"prior_errors":plan["prior_errors"],
            "new_errors":dict(errors),"counts":dict(counts),"render_states":dict(states),
            "blocked":dict(blocked),"durable":dict(durable),"differences":diff,"group_receipts":receipts,
            "accepted_partial_scope":accepted,"full_dom_claim":False,"network_requests":0}
    raw=(folder/"summary.json").read_bytes()
    require(json.loads(raw)==result and accepted,"saved diagnostic summary identity")
    return result,digest(raw),witnesses,projections

def paired_projections(left,right):
    require(len(left)==len(right),"diagnostic group projection population")
    trace=Counter()
    for a,b in zip(left,right):
        require(a[1:]==b[1:] and chain.nontrace(a[0])==chain.nontrace(b[0]),"diagnostic cross-version projection")
        for t,u in zip(a[0],b[0]):
            if t["kind"]=="page":
                for k in ("rendering","fetch_evidence"):
                    trace[k]+=t["observation"].get(k)!=u["observation"].get(k)
    return dict(trace)

def pair_evidence(root,plan,records,kinds,prior):
    data={}
    for v in VERSIONS:
        data[v]=verify_saved(destination(root,plan["cohort"],v),plan,records,kinds,prior)
    a,b=(data[v] for v in VERSIONS)
    trace=paired_projections(a[3],b[3])
    require(a[0]["counts"]==b[0]["counts"] and a[0]["render_states"]==b[0]["render_states"],
            "diagnostic cross-version outcomes")
    return {"schema":"react-docs-chunk-cohort-pair-v1","engine":VERSION,
            "cohort":plan["cohort"],"master_plan_sha256":plan["master_plan_sha256"],
            "plan_sha256":digest(encoded(plan)),"pages":plan["pages"],
            "prior_errors":plan["prior_errors"],"new_errors":{},
            "counts":a[0]["counts"],"render_states":a[0]["render_states"],
            "summary_sha256":{v:data[v][1] for v in VERSIONS},
            "group_witnesses":{v:data[v][2] for v in VERSIONS},
            "durable":{v:data[v][0]["durable"] for v in VERSIONS},
            "trace_differences":trace,"accepted_partial_scope":True,
            "network_requests":0,"full_dom_claim":False}

def admission(root,master,index,records,kinds,prior):
    require(type(index) is int and 1<=index<=len(master["cohorts"]),"explicit cohort index")
    accepted=[]
    for i in range(1,index):
        p=cohort_plan(master,i,accepted)
        path=pair_path(root,i)
        require(path.is_file(),"previous diagnostic cohort lacks paired acceptance")
        pair=pair_evidence(root,p,records,kinds,{u:prior[u] for u in p["pages"]})
        require(path.read_bytes()==encoded(pair),"prior diagnostic pair identity")
        accepted.append({"cohort":i,"pair_sha256":digest(path.read_bytes())})
    return cohort_plan(master,index,accepted)

def run(root,master,index,records,kinds,prior,version):
    p=admission(root,master,index,records,kinds,prior)
    require(not pair_path(root,index).exists(),"diagnostic already paired")
    return new.run_prepared(p,records,kinds,{u:prior[u] for u in p["pages"]},
                            destination(root,index,version),version)

def seal(root,master,index,records,kinds,prior):
    p=admission(root,master,index,records,kinds,prior)
    pair=pair_evidence(root,p,records,kinds,{u:prior[u] for u in p["pages"]})
    expanded.write(pair_path(root,index),pair)
    print(json.dumps({k:v for k,v in pair.items() if k not in ("pages","group_witnesses")}|
                     {"pages":len(pair["pages"]),"pair_sha256":digest(pair_path(root,index).read_bytes())}),flush=True)
    return pair

def final_evidence(root,master,records,kinds,prior):
    """Verify the full cohort chain once, without re-running any browser."""
    accepted=[];seen=set();events=Counter();checks=Counter();durable={v:Counter() for v in VERSIONS}
    for i in range(1,len(master["cohorts"])+1):
        plan=cohort_plan(master,i,accepted)
        path=pair_path(root,i)
        require(path.is_file(),"missing final diagnostic pair")
        pair=pair_evidence(root,plan,records,kinds,{u:prior[u] for u in plan["pages"]})
        raw=path.read_bytes()
        require(raw==encoded(pair),"final diagnostic pair identity")
        require(not seen&set(pair["pages"]),"overlapping diagnostic pairs")
        seen.update(pair["pages"]);events.update(pair["prior_errors"]);checks.update(pair["counts"])
        for v in VERSIONS:durable[v].update(pair["durable"][v])
        accepted.append({"cohort":i,"pair_sha256":digest(raw)})
    excluded=set(master["excluded_pages"])
    require(seen==set(prior) and len(seen)==master["remaining"] and not seen&excluded
            and len(excluded)==master["previously_diagnosed"]
            and len(seen|excluded)==master["affected"],"final diagnostic population")
    original=Counter(master["prior_errors"])
    require(not events-original,"diagnostic error population")
    return {"schema":"react-docs-chunk-cohort-final-v1","engine":VERSION,
            "master_plan_sha256":digest(encoded(master)),"source_union_sha256":master["source_union_sha256"],
            "observed_source_pages":master["observed"],"affected_reference_pages":master["affected"],
            "previously_diagnosed":len(excluded),"newly_diagnosed":len(seen),
            "original_error_events":dict(original),"new_cohort_prior_error_events":dict(events),
            "new_cohort_remaining_errors":{},"new_cohort_counts":dict(checks),
            "new_cohort_durable":{v:dict(durable[v]) for v in VERSIONS},
            "pairs":accepted,"prior_summary_sha256":master["prior_summary_sha256"],
            "accepted_known_chunk_scope":True,"full_dom_claim":False,"network_requests":0,"browser_runs":0}


def finalize(root,master,records,kinds,prior):
    result=final_evidence(root,master,records,kinds,prior)
    out=root/"react-docs-final-chunk-cohorts-dev29"/"final-receipt.json"
    out.parent.mkdir(parents=True,exist_ok=True)
    expanded.write(out,result)
    print(json.dumps(result|{"receipt_sha256":digest(out.read_bytes())}),flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("run","seal","finalize"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--plan-py314",type=Path,required=True)
    p.add_argument("--plan-py311",type=Path,required=True)
    p.add_argument("--plan-sha256",required=True)
    p.add_argument("--cohort",type=int)
    p.add_argument("--version",choices=VERSIONS)
    a=p.parse_args()
    root=a.root.resolve()
    master,records,kinds,prior=inputs(root,a.plan_py314,a.plan_py311,a.plan_sha256)
    require((a.mode=="run")==bool(a.version),"explicit diagnostic interpreter")
    require((a.mode!="finalize")==bool(a.cohort),"explicit cohort scope")
    if a.mode=="run":run(root,master,a.cohort,records,kinds,prior,a.version)
    elif a.mode=="seal":seal(root,master,a.cohort,records,kinds,prior)
    else:finalize(root,master,records,kinds,prior)

