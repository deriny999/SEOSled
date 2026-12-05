"""Reconcile sealed completed Agenty batches and exact browser receipts."""
from __future__ import annotations
import argparse
from collections import Counter
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from experiments.agenty_capture import require,digest
from experiments.agenty_scale_capture import BATCH,SAMPLE,TOTAL_BUDGET
from experiments.agenty_scale_review import completed,load_batch,summarize
from experiments.agenty_browser_review import FIELDS,dump


def verify(capture,pilot,reviews):
    plan,state=completed(capture,pilot)
    counts=Counter();products=Counter();categories=Counter();vendors=Counter();variants=Counter()
    stock=Counter();renders=Counter();rules=Counter();native_errors=Counter();env=Counter();dbs=Counter()
    captured=set();reviewed=set();receipts=[];omitted=[];differences=[]
    captured_witnesses={}
    build_raw=(capture/"build"/"manifest.json").read_bytes()
    require(digest(build_raw)==state.get("build_sha256"),"build receipt")
    build=json.loads(build_raw)
    require(build["complete"] is True and build["halt"] is None and len(build["attempts"])==1+len(plan["assets"]),"build phase completion")
    sealed_requests=len(build["attempts"]);sealed_bytes=build["bytes"]
    for item in state["completed_batches"]:
        n=item["batch"]
        records,pages,assets,m,lineage=load_batch(capture,pilot,n)
        require(not captured.intersection(pages),"duplicate capture")
        captured.update(pages);captured_witnesses.update(m["witnesses"])
        sealed_requests+=len(m["attempts"]);sealed_bytes+=m["bytes"]
        out=reviews/f"batch-{n:02d}"
        if not (out/"summary.json").is_file():
            omitted.append(n);continue
        s=json.loads((out/"summary.json").read_bytes())
        ref=json.loads((out/"reference.json").read_bytes())
        report=json.loads((out/"snapshot.json").read_bytes())
        rows=json.loads((out/"rows.json").read_bytes())
        require(s["engine"]==VERSION and s["batch"]==n and s["pages"]==BATCH and s["live_requests"]==0 and all(s[k]==v for k,v in lineage.items()),"batch receipt identity")
        computed,stats=summarize(records,pages,assets,m,ref,report,s["native"],out)
        require(computed==rows and all(s[k]==v for k,v in stats.items()),"batch comparison receipt")
        require(not reviewed.intersection(pages),"duplicate reviewed page")
        reviewed.update(pages)
        for r in rows:
            if not r["native_verified"] or not r["reference_verified"] or any(v!="match" for v in r.get("field_states",{}).values()):
                differences.append({"batch":n,"url":r["url"],"native_status":r["native_status"],
                                    "field_states":r.get("field_states",{})})
        for target,k in ((counts,"counts"),(products,"products"),(categories,"categories"),(vendors,"vendors"),
                         (variants,"variants"),(stock,"stock"),(renders,"render_states"),(rules,"rule_states"),
                         (native_errors,"native_errors"),(env,"environment")):
            target.update(s[k])
        dbs.update({k:v for k,v in s["durable"].items() if type(v) is int})
        receipts.append({"batch":n,"summary_sha256":digest((out/"summary.json").read_bytes()),
                         "rows_sha256":digest((out/"rows.json").read_bytes())})
    require(len(captured)==BATCH*len(state["completed_batches"]) and len(reviewed)==BATCH*len(receipts),"population denominator")
    require(sum(counts.get(f+":"+status,0) for f in FIELDS for status in ("match","different","unavailable"))==len(reviewed)*len(FIELDS),"comparison denominator")
    accepted=(state["complete"] is True and state["halt"] is None and len(captured)==len(reviewed)==SAMPLE
              and not differences and products["structural_different"]==0)
    require(sealed_requests<=state["requests"] and sealed_bytes<=state["bytes"],"sealed phase accounting")
    if state["complete"]:
        require(state["requests"]==sealed_requests==1+len(plan["assets"])+10*(BATCH+1) and
                state["bytes"]==sealed_bytes<=TOTAL_BUDGET,"final acquisition totals")
        require(len(state["completed_batches"])==10,"capture completeness")
    return {"engine":VERSION,"plan_sha256":state["plan_sha256"],"build_sha256":state.get("build_sha256"),
            "planned_pages":SAMPLE,"completed_capture_pages":len(captured),"reviewed_pages":len(reviewed),
            "capture_requests":state["requests"],"capture_bytes":state["bytes"],"capture_halt":state["halt"],
            "sealed_phase_requests":sealed_requests,"sealed_phase_bytes":sealed_bytes,
            "capture_complete":state["complete"],"reviewed_batches":receipts,"pending_review_batches":omitted,
            "counts":dict(counts),"products":dict(products),"categories":dict(categories),"vendors":dict(vendors),
            "stock":dict(stock),"variants":dict(variants),"render_states":dict(renders),"rule_states":dict(rules),
            "native_errors":dict(native_errors),"environment":dict(env),"durable":dict(dbs),
            "observed_capture_categories":len({r["category"] for r in captured_witnesses.values()}),
            "unaccepted_pages":differences,"accepted_fixed_sample":accepted,"live_requests":0}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("capture","pilot","reviews","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    result=verify(a.capture,a.pilot,a.reviews);dump(a.output,result)
    print(json.dumps(result),flush=True)
