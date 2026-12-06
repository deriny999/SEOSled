"""Complete current-engine regression and new content evidence for sealed Agenty.

Eleven fixed observed groups, 199 actual saved HTML responses. The unresolved
200th candidate is never synthesized or retried. All browser work is offline.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from crawler import Claim,inspect_response
from crawler_cli import VERSION
from experiments import agenty_scale_review as scale
from experiments import agenty_scale_continuation as continuation
from experiments import agenty_scale_halt_review as halt
from experiments import agenty_scale_continuation_receipt as final
from experiments import agenty_scale_observed_receipt as observed
from experiments import agenty_scale_receipt as completed
from experiments import vendure_dev29_text_review as text_review
from experiments.echarts_dev29_durable_review import reconcile_batch
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

PRIOR_SHA="8d818c4e2b57894be8ea767d4dce60f4a4fdcb2ea054003082c923407cb3d134"
PRIOR_ENGINE="0.6.0-dev.28"
GROUPS=tuple([f"original-{i:02d}" for i in range(1,5)]+["halt-05"]+
             [f"continuation-{i:02d}" for i in range(1,7)])
FIELDS=scale.FIELDS
CONTENT_FIELDS=text_review.CONTENT_FIELDS

def digest(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))

def locations(root):
    original=root/"agenty-scale200-dev28";pilot=root/"agenty-js-pilot-dev28"
    reviews=root/"agenty-scale200-reviews-dev28"
    extra=root/"agenty-scale200-continuation113";extra_reviews=root/"agenty-scale200-continuation-reviews"
    return original,pilot,reviews,extra,extra_reviews

def prior(root):
    receipt=root/"agenty-scale200-final199-specsqa-reference-venv.json"
    require(digest(receipt)==PRIOR_SHA,"historical receipt hash")
    expected=read(receipt)
    original,pilot,reviews,extra,extra_reviews=locations(root)
    with ExitStack() as stack:
        for module in (final,observed,completed):
            stack.enter_context(patch.object(module,"VERSION",PRIOR_ENGINE))
        actual=final.verify(original,pilot,reviews,reviews/"halt-05-observed",extra,extra_reviews)
    require(actual==expected and actual["accepted_observed_subset"] and actual["reviewed_pages"]==199
            and actual["original_unresolved_attempts"]==1 and actual["full_200_responses"] is False,
            "historical comparison identity")
    return actual

def baseline(root,index):
    require(VERSION=="0.6.0-dev.29" and type(index) is int and 0<=index<len(GROUPS),"fixed batch")
    original,pilot,reviews,extra,extra_reviews=locations(root)
    if index<4:
        records,pages,assets,manifest,lineage=scale.load_batch(original,pilot,index+1)
        old=reviews/f"batch-{index+1:02d}"
    elif index==4:
        records,pages,assets,manifest,lineage=halt.load_halt(original,pilot)
        old=reviews/"halt-05-observed"
    else:
        records,pages,assets,manifest,lineage=continuation.load_remaining(original,pilot,extra,index-4)
        old=extra_reviews/f"batch-{index-4:02d}"
    summ=read(old/"summary.json")
    ref=read(old/"reference.json");snap=read(old/"snapshot.json")
    require(summ["engine"]==PRIOR_ENGINE and all(summ[k]==v for k,v in lineage.items()),"historical batch lineage")
    rows,stats=scale.summarize(records,pages,assets,manifest,ref,snap,summ["native"],old)
    require(rows==read(old/"rows.json") and all(summ[k]==stats[k] for k in stats),"historical recomputation")
    identity={"group":GROUPS[index],"pages":list(pages),"lineage":lineage,
        "summary_sha256":digest(old/"summary.json"),"rows_sha256":digest(old/"rows.json"),
        "reference_sha256":digest(old/"reference.json"),"snapshot_sha256":digest(old/"snapshot.json")}
    return records,pages,assets,manifest,ref,summ,identity

def prepare(root):
    historical=prior(root);seen=set();groups=[]
    for i in range(len(GROUPS)):
        *_,identity=baseline(root,i)
        require(not seen.intersection(identity["pages"]),"disjoint observed groups")
        seen.update(identity["pages"]);groups.append(identity)
    require(len(seen)==199 and [len(x["pages"]) for x in groups]==[20]*4+[6,13]+[20]*5,"observed population")
    require(groups[4]["lineage"]["unresolved_url"] not in seen,"unresolved attempt excluded")
    return {"schema":"agenty-dev29-matrix-v1","engine":VERSION,"historical_sha256":PRIOR_SHA,
        "observed":199,"planned":200,"unresolved":1,"groups":groups,"network_requests":0}

def extended_script():
    # Direct Chromium DOM witnesses; never inject executable product content.
    return """() => ({
        ...("""+text_review.projection_script()+""")(),
        product_preview:(() => {
          const found=[];
          for(const n of document.querySelectorAll('pre')){
            if(n.closest('template'))continue;
            try{const v=JSON.parse(n.textContent);if(v && typeof v==='object' && 'id' in v && 'variants' in v && 'category' in v)found.push(v);}catch{}
          }
          return found;
        })()
    })"""

def preview_source(body):
    from lxml import html
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    values=[]
    for n in doc.xpath("//pre[not(ancestor::template)]"):
        try:v=json.loads(n.text_content())
        except ValueError:continue
        if isinstance(v,dict) and {"id","variants","category"}<=set(v):values.append(v)
    require(len(values)==1,"unique source preview")
    return values[0]

def differences(left,right,path=()):
    """Keep differences at exact JSON key paths; normalize list positions only for aggregates."""
    if type(left) is not type(right):return [path]
    if isinstance(left,dict):
        rows=[]
        for key in sorted(set(left)|set(right)):
            if key not in left or key not in right:rows.append((*path,key))
            else:rows.extend(differences(left[key],right[key],(*path,key)))
        return rows
    if isinstance(left,list):
        if len(left)!=len(right):return [(*path,"length")]
        return [p for i,(a,b) in enumerate(zip(left,right)) for p in differences(a,b,(*path,i))]
    return [] if left==right else [path]

def product_hash(v):
    return sha256(json.dumps(v,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()

def extended(records,pages,manifest,ref,report):
    actual={t["url"]:t["observation"] for t in report["tasks"] if t["kind"]=="page"}
    counts=Counter();totals=Counter();changed=Counter();rows=[];issues=[]
    require(set(actual)==set(ref)==set(pages),"extended population")
    for u in pages:
        native=text_review.native_values(actual[u]);rf=ref[u]["fields"]
        independent=text_review.reference_values(rf)
        require(independent["source"]!="none" and independent["words"]>0 and independent["sha256"],"positive reference text")
        source=inspect_response(Claim(1,"page",u,1,"source"),records[u])
        require(source.reason=="html","source observation")
        src=text_review.native_values(source.data)
        old=preview_source(records[u].body);previews=rf["product_preview"]
        require(len(previews)==1 and isinstance(previews[0],dict),"unique reference preview")
        new=previews[0]
        require(product_hash(old)==manifest["witnesses"][u]["preview_sha256"] and
                product_hash(new)==ref[u]["product"]["preview_sha256"],"independent preview hash")
        paths=differences(old,new)
        changed.update(".".join("[]" if isinstance(k,int) else k for k in p) for p in paths)
        totals["preview_changed_pages"]+=bool(paths)
        totals["preview_field_changes"]+=len(paths)
        totals["variant_identity_and_values_equal_pages"]+=old["variants"]==new["variants"]
        totals["source_words"]+=src["words"];totals["native_words"]+=native["words"];totals["reference_words"]+=independent["words"]
        totals["positive_reference_pages"]+=1
        totals["positive_native_pages"]+=native["words"]>0
        totals["source_to_rendered_text_changed_pages"]+=src["sha256"]!=independent["sha256"]
        for field in CONTENT_FIELDS:
            state=text_review.field_state(field,native[field],independent[field]);counts[field+":"+state]+=1
            if state!="match":issues.append({"url":u,"field":field,"native":native[field],"reference":independent[field]})
        rows.append({"url":u,"source":src,"native":native,"reference":independent,
                     "preview_changes":[list(p) for p in paths]})
    return {"counts":dict(counts),"totals":dict(totals),"preview_changed_paths":dict(changed),
            "differences":issues,"rows":rows}

def batch(root,out,index):
    plan=read(out/"plan.json")
    records,pages,assets,manifest,oldref,old,identity=baseline(root,index)
    require(plan["historical_sha256"]==PRIOR_SHA and plan["groups"][index]==identity,"immutable group")
    folder=out/GROUPS[index];folder.mkdir(exist_ok=False)
    with patch.object(scale,"PROJECT",extended_script()):
        ref=scale.reference(records,pages,assets,manifest,folder)
    report,native=scale.production(records,pages,assets,folder)
    rows,stats=scale.summarize(records,pages,assets,manifest,ref,report,native,folder)
    dur=reconcile_batch(folder,pages)
    ext=extended(records,pages,manifest,ref,report)
    n=len(pages)
    accepted=(all(stats["counts"].get(k+":match")==n for k in FIELDS) and
        stats["counts"]["native_verified"]==stats["counts"]["reference_verified"]==stats["counts"]["reference_react"]==n and
        stats["render_states"]=={"partial":n} and stats["products"].get("structural_match")==n and
        stats["rule_states"]==old["rule_states"] and not ext["differences"])
    write(folder/"rows.json",rows);write(folder/"content.json",ext)
    result={"engine":VERSION,"group":GROUPS[index],"pages":n,"identity":identity,
        **stats,"durable_projection":dur,"native":native,"extended":{k:v for k,v in ext.items() if k!="rows"},
        "reference_sha256":digest(folder/"reference.json"),"snapshot_sha256":digest(folder/"snapshot.json"),
        "content_sha256":digest(folder/"content.json"),"rows_sha256":digest(folder/"rows.json"),
        "accepted_partial_scope":accepted,"network_requests":0}
    write(folder/"summary.json",result)
    print(json.dumps({"group":GROUPS[index],"pages":n,"counts":stats["counts"],"extended":result["extended"],"accepted":accepted}),flush=True)
    require(accepted,"observed discrepancy requires arbitration")

def worker(root,out,index):
    with (out/(GROUPS[index]+".log")).open("xb") as log:
        p=subprocess.run([sys.executable,"-B","-m","experiments.agenty_dev29_matrix","batch",
            "--root",str(root),"--output",str(out),"--index",str(index)],stdout=log,stderr=subprocess.STDOUT,
            timeout=1800,check=False)
    require(p.returncode==0,f"group {GROUPS[index]} not accepted; preserve evidence")
    return index,read(out/GROUPS[index]/"summary.json")

def run(root,out,workers):
    require(workers in (1,2),"bounded workers")
    out.mkdir(parents=True,exist_ok=False);write(out/"plan.json",prepare(root))
    print(json.dumps({"stage":"prepared","observed":199,"planned":200,"groups":11,"workers":workers,
                     "plan_sha256":digest(out/"plan.json")}),flush=True)
    cursor=0;pending={};seen=set();n=0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        def submit():
            nonlocal cursor
            if cursor<len(GROUPS):
                i=cursor;cursor+=1;pending[pool.submit(worker,root,out,i)]=i
        for _ in range(workers):submit()
        while pending:
            finished,_=wait(pending,return_when=FIRST_COMPLETED)
            for f in sorted(finished,key=lambda f:pending[f]):
                pending.pop(f);i,s=f.result();seen.add(i);n+=s["pages"]
                print(json.dumps({"stage":"accepted_group","group":GROUPS[i],"pages":n,
                    "content_counts":s["extended"]["counts"],"preview_paths":s["extended"]["preview_changed_paths"]}),flush=True)
            for _ in finished:submit()
    require(len(seen)==11 and n==199,"complete matrix")
    seal(root,out,out/"summary.json")

def seal(root,out,dest):
    plan=read(out/"plan.json");require(prepare(root)==plan,"sealed matrix plan")
    counts=Counter();states=Counter();errors=Counter();rules=Counter();products=Counter();content=Counter();totals=Counter();paths=Counter();durable=Counter();receipts=[];env=Counter()
    for i,name in enumerate(GROUPS):
        records,pages,assets,manifest,oldref,old,identity=baseline(root,i)
        folder=out/name;s=read(folder/"summary.json")
        require(s["engine"]==VERSION and s["identity"]==identity and s["accepted_partial_scope"] and s["network_requests"]==0,"accepted group")
        for file,key in (("reference.json","reference_sha256"),("snapshot.json","snapshot_sha256"),("content.json","content_sha256"),("rows.json","rows_sha256")):
            require(digest(folder/file)==s[key],"saved output identity")
        ref=read(folder/"reference.json");report=read(folder/"snapshot.json")
        rows,stats=scale.summarize(records,pages,assets,manifest,ref,report,s["native"],folder)
        require(rows==read(folder/"rows.json") and all(stats[k]==s[k] for k in stats),"recomputed group")
        ext=extended(records,pages,manifest,ref,report)
        require(ext==read(folder/"content.json") and not ext["differences"] and
                {k:v for k,v in ext.items() if k!="rows"}==s["extended"],"recomputed content")
        require(reconcile_batch(folder,pages)==s["durable_projection"],"durable projection")
        counts.update(stats["counts"]);states.update(stats["render_states"]);rules.update(stats["rule_states"])
        products.update(stats["products"]);errors.update(stats["native_errors"]);env.update(stats["environment"])
        content.update(ext["counts"]);totals.update(ext["totals"]);paths.update(ext["preview_changed_paths"]);durable.update(s["durable_projection"])
        receipts.append({"group":name,"summary_sha256":digest(folder/"summary.json")})
    require(states=={"partial":199} and all(counts.get(k+":match")==199 for k in FIELDS)
        and all(content.get(k+":match")==199 for k in CONTENT_FIELDS) and products.get("structural_match")==199,"complete compared population")
    result={"engine":VERSION,"historical_sha256":PRIOR_SHA,"plan_sha256":digest(out/"plan.json"),
        "observed":199,"planned":200,"unresolved":1,"counts":dict(counts),"render_states":dict(states),
        "native_errors":dict(errors),"environment":dict(env),"rule_states":dict(rules),"products":dict(products),
        "content_counts":dict(content),"content_totals":dict(totals),"preview_changed_paths":dict(paths),
        "durable":dict(durable),"receipts":receipts,"accepted_partial_scope":True,
        "full_dom_accepted":False,"network_requests":0}
    write(dest,result);print(json.dumps(result),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("prepare","run","batch","seal"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path);p.add_argument("--receipt",type=Path)
    p.add_argument("--index",type=int);p.add_argument("--workers",type=int,choices=(1,2),default=2)
    a=p.parse_args()
    if a.mode=="prepare":print(json.dumps(prepare(a.root)),flush=True)
    elif a.mode=="run":require(a.output is not None,"fresh output");run(a.root,a.output,a.workers)
    elif a.mode=="batch":require(a.output is not None and a.index is not None,"batch inputs");batch(a.root,a.output,a.index)
    else:require(a.output is not None and a.receipt is not None,"receipt inputs");seal(a.root,a.output,a.receipt)
