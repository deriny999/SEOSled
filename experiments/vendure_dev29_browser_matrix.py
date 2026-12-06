"""Dev.29 full paired offline browser regression on the sealed 200-route Vendure lab.

Recompute the historical reference receipts and reuse exactly the same
independent Chromium observations. Run the current production renderer on
all ten original route groups, with two bounded independent process lanes.
No new origin requests or historical database mutation.
"""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from crawler_cli import VERSION
from experiments import vendure_browser_review as v
from experiments.vendure_hreflang_review import SAMPLE_SHA
from experiments.echarts_dev29_durable_review import reconcile_batch
from experiments.usgs_products26 import encoded,require

ASSET_SHA="2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be"
BASELINE_SHA="3367122262f4f4d362d6368bc66dfd47a9fd05a40561bcbd907461676f290c2c"
FIELDS=("titles","h1","descriptions","meta_robots","canonicals","links")
METRICS=("reference_verified","native_verified","reference_react_witnesses",
         "reference_blocked_pages","reference_error_pages")
COMPARED=("sample","field_counts","render_status","source_canonical_placement","dom_canonical_placement",*METRICS)

def digest(path):return sha256(path.read_bytes()).hexdigest()
def read(path):return json.loads(path.read_bytes())
def write(path,value):
    with path.open("xb") as f:f.write(encoded(value))

def baseline(root,index):
    require(VERSION=="0.6.0-dev.29" and type(index) is int and 0<=index<10,"reviewed engine/batch")
    parent=root/"acceptance-1.0-vendure"
    top=parent/"browser-scale-dev13-review-final"/"summary.json"
    require(digest(top)==BASELINE_SHA,"historical matrix receipt")
    summary=read(top)
    require(summary["engine"]=="0.6.0-dev.13" and summary["completed_pages"]==200
            and summary["all_batches_present"] and not summary["missing_batches"],"historical matrix coverage")
    old=parent/f"browser-scale-dev13-batch-{index:02d}"
    receipt=summary["batches"][index]
    require(receipt["batch"]==index and digest(old/"rows.json")==receipt["rows_sha256"]
            and digest(old/"summary.json")==receipt["summary_sha256"],"historical batch receipt")
    docs=v.documents(parent/"browser-sample-200-dev13","scale",SAMPLE_SHA,index)
    assets,kinds=v.load_assets(parent/"capture-build-assets-dev13",ASSET_SHA)
    reference=read(old/"reference.json")
    require(set(reference)==set(docs) and len(docs)==20,"reference population")
    require(all(r["address_verified"] is True and r["fields"]["react_attached"] is True
                and not r["errors"] and r["blocked"] and type(r["served"]) is int and r["served"]>0
                for r in reference.values()),"historical positive reference")
    prior=read(old/"summary.json")
    rows,stats=v.compare(docs,reference,read(old/"snapshot.json"))
    require(json.loads(json.dumps(rows))==read(old/"rows.json") and all(stats[k]==prior[k] for k in stats),"historical recomputed comparison")
    require(stats["field_counts"]=={f+":match":20 for f in FIELDS}
            and stats["render_status"]=={"partial":20},"historical scope acceptance")
    identity={"batch":index,"pages":list(docs),"reference_sha256":digest(old/"reference.json"),
              "snapshot_sha256":digest(old/"snapshot.json"),
              "rows_sha256":receipt["rows_sha256"],"summary_sha256":receipt["summary_sha256"]}
    return docs,assets,reference,prior,identity

def prepare(root):
    batches=[];seen=set()
    for i in range(10):
        _,_,_,_,b=baseline(root,i)
        require(not seen.intersection(b["pages"]),"disjoint browser scope")
        seen.update(b["pages"]);batches.append(b)
    require(len(seen)==200,"complete sample")
    return {"schema":"vendure-dev29-browser-matrix-v1","engine":VERSION,
            "baseline_sha256":BASELINE_SHA,"source_sha256":SAMPLE_SHA,"asset_sha256":ASSET_SHA,
            "batches":batches,"pages":200,"network_replay":0}

def batch(root,out,index):
    plan=read(out/"plan.json")
    docs,assets,reference,old,identity=baseline(root,index)
    require(plan["schema"]=="vendure-dev29-browser-matrix-v1" and
            plan["engine"]==VERSION and plan["source_sha256"]==SAMPLE_SHA and
            plan["asset_sha256"]==ASSET_SHA and plan["baseline_sha256"]==BASELINE_SHA and
            plan["batches"][index]==identity,"batch plan identity")
    folder=out/f"batch-{index:02d}";folder.mkdir(exist_ok=False)
    report,timing=v.production(docs,assets,folder)
    rows,stats=v.compare(docs,reference,report)
    write(folder/"rows.json",rows)
    durable=reconcile_batch(folder,list(docs))
    accepted=(stats["field_counts"]=={f+":match":20 for f in FIELDS} and
              all(stats[k]==old[k] for k in COMPARED))
    result={"engine":VERSION,"batch":index,"reference":identity,
            **stats,"durable":durable,"production":timing,
            "rows_sha256":digest(folder/"rows.json"),"snapshot_sha256":digest(folder/"snapshot.json"),
            "network_requests":0,"accepted_partial_scope":accepted}
    write(folder/"summary.json",result)
    print(json.dumps(result),flush=True)
    require(accepted,"new browser comparison discrepancy")

def worker(root,out,index):
    log=out/f"batch-{index:02d}.log"
    with log.open("xb") as f:
        proc=subprocess.run([sys.executable,"-B","-m","experiments.vendure_dev29_browser_matrix","batch",
            "--root",str(root),"--output",str(out),"--batch",str(index)],
            stdout=f,stderr=subprocess.STDOUT,timeout=960,check=False)
    require(proc.returncode==0,f"batch {index} failed; inspect preserved receipt")
    return index,read(out/f"batch-{index:02d}"/"summary.json")

def run(root,out,workers):
    require(workers in (1,2),"bounded independent workers")
    out.mkdir(parents=True,exist_ok=False)
    plan=prepare(root);write(out/"plan.json",plan)
    print(json.dumps({"stage":"prepared","pages":200,"workers":workers,"plan_sha256":digest(out/"plan.json")}),flush=True)
    done=[];pending={};next_index=0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        def submit():
            nonlocal next_index
            if next_index<10:
                i=next_index;next_index+=1
                pending[pool.submit(worker,root,out,i)]=i
        for _ in range(workers):submit()
        while pending:
            completed,_=wait(pending,return_when=FIRST_COMPLETED)
            for f in sorted(completed,key=lambda f:pending[f]):
                pending.pop(f)
                i,s=f.result();done.append(i)
                print(json.dumps({"stage":"accepted_batch","batch":i,"completed_pages":20*len(done),
                    "field_counts":s["field_counts"],"render_status":s["render_status"],
                    "durable":s["durable"]}),flush=True)
            for _ in completed:submit()
    require(sorted(done)==list(range(10)),"complete batch population")
    summarize(root,out)

def summarize(root,out):
    plan=read(out/"plan.json")
    require(prepare(root)==plan,"complete immutable plan")
    totals=Counter();states=Counter();durable=Counter();fields=Counter();placement=Counter()
    receipts=[];seen=set()
    for i in range(10):
        folder=out/f"batch-{i:02d}"
        s=read(folder/"summary.json");docs,assets,ref,old,identity=baseline(root,i)
        require(s["engine"]==VERSION and s["batch"]==i and s["reference"]==identity
                and s["accepted_partial_scope"] is True and s["network_requests"]==0,"accepted batch identity")
        require(digest(folder/"rows.json")==s["rows_sha256"] and
                digest(folder/"snapshot.json")==s["snapshot_sha256"],"current output receipt")
        rows,stats=v.compare(docs,ref,read(folder/"snapshot.json"))
        require(json.loads(json.dumps(rows))==read(folder/"rows.json") and all(stats[k]==s[k] for k in stats)
                and all(stats[k]==old[k] for k in COMPARED),"recomputed matched batch")
        require(reconcile_batch(folder,list(docs))==s["durable"],"durable reconciliation")
        require(not seen.intersection(docs),"disjoint accepted population")
        seen.update(docs);fields.update(s["field_counts"]);states.update(s["render_status"])
        durable.update(s["durable"]);placement.update(s["dom_canonical_placement"])
        totals.update({k:s[k] for k in METRICS})
        receipts.append({"batch":i,"summary_sha256":digest(folder/"summary.json")})
    require(len(seen)==200 and fields=={f+":match":200 for f in FIELDS}
            and states=={"partial":200},"complete compared matrix")
    result={"engine":VERSION,"pages":200,"plan_sha256":digest(out/"plan.json"),
        "field_counts":dict(fields),"render_states":dict(states),"metrics":dict(totals),
        "canonical_placement":dict(placement),"durable":dict(durable),"receipts":receipts,
        "accepted_partial_scope":True,"full_dom_accepted":False,"network_requests":0}
    write(out/"summary.json",result);print(json.dumps(result),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("prepare","run","batch","summarize"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--batch",type=int)
    p.add_argument("--workers",type=int,choices=(1,2),default=2)
    a=p.parse_args()
    if a.mode=="prepare":print(json.dumps(prepare(a.root)),flush=True)
    elif a.mode=="run":require(a.output is not None,"fresh output");run(a.root,a.output,a.workers)
    elif a.mode=="batch":require(a.output is not None and a.batch is not None,"batch inputs");batch(a.root,a.output,a.batch)
    else:require(a.output is not None,"review directory");summarize(a.root,a.output)
