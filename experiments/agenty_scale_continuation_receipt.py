"""Read-only reconciliation of original Agenty halt and separate continuation.

Count actual observed pages and actual requests separately. A missing response
never becomes a synthetic HTTP status or a successful full-sample result.
"""
from __future__ import annotations
import argparse,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from experiments.agenty_capture import require,digest
from experiments.agenty_scale_capture import TOTAL_BUDGET,read_records
from experiments.agenty_scale_review import summarize
from experiments.agenty_scale_observed_receipt import verify_observed
from experiments.agenty_scale_continuation import completed_remaining,load_remaining
from experiments.agenty_browser_review import FIELDS,dump

GROUPS=("counts","products","categories","vendors","stock","variants","render_states",
        "rule_states","native_errors","environment","durable")


def verify(original,pilot,original_reviews,halt_review,capture,reviews):
    base=verify_observed(original,pilot,original_reviews,halt_review)
    require(base["accepted_observed_subset"] and base["observed_pages"]==base["reviewed_pages"]==86
            and base["unresolved_attempts"]==1 and base["never_attempted_pages"]==113,"original accepted subset")
    p,s=completed_remaining(original,pilot,capture)
    require(p["original"]["capture_state_sha256"]==base["capture_state_sha256"] and
            p["original"]["halt_manifest_sha256"]==base["halt_manifest_sha256"],"original receipt binding")
    counters={k:Counter(base[k]) for k in GROUPS}
    got=set();reviewed=set();receipts=[];unaccepted=[]
    build_dir=capture/"build";raw=(build_dir/"manifest.json").read_bytes()
    require(digest(raw)==s["build_sha256"],"build receipt")
    bm=json.loads(raw)
    require(bm["complete"] is True and bm["halt"] is None and len(bm["attempts"])==1+len(p["assets"]),"build complete")
    read_records(build_dir,bm)
    requests=len(bm["attempts"]);body_bytes=bm["bytes"]
    for item in s["completed_batches"]:
        n=item["batch"]
        records,pages,assets,m,lineage=load_remaining(original,pilot,capture,n)
        require(not got.intersection(pages),"duplicate continuation capture")
        got.update(pages);requests+=len(m["attempts"]);body_bytes+=m["bytes"]
        out=reviews/f"batch-{n:02d}"
        if not (out/"summary.json").is_file():continue
        summ=json.loads((out/"summary.json").read_bytes())
        rows=json.loads((out/"rows.json").read_bytes())
        ref=json.loads((out/"reference.json").read_bytes())
        report=json.loads((out/"snapshot.json").read_bytes())
        require(summ["engine"]==VERSION and summ["batch"]==n and summ["pages"]==len(pages)
                and summ["live_requests"]==0 and all(summ[k]==v for k,v in lineage.items()),"continuation review identity")
        computed,stats=summarize(records,pages,assets,m,ref,report,summ["native"],out)
        require(computed==rows and all(summ[k]==v for k,v in stats.items()),"continuation review receipt")
        require(not reviewed.intersection(pages),"duplicate reviewed URL")
        reviewed.update(pages)
        for k in GROUPS:
            v=summ[k]
            counters[k].update({x:y for x,y in v.items() if type(y) is int})
        for r in rows:
            if not r["native_verified"] or not r["reference_verified"] or any(v!="match" for v in r.get("field_states",{}).values()):
                unaccepted.append({"url":r["url"],"native_status":r["native_status"],"field_states":r.get("field_states",{})})
        receipts.append({"batch":n,"pages":len(pages),"summary_sha256":digest((out/"summary.json").read_bytes()),
                         "rows_sha256":digest((out/"rows.json").read_bytes())})
    require(requests<=s["requests"] and body_bytes<=s["bytes"],"sealed continuation accounting")
    total=86+len(reviewed)
    require(sum(counters["counts"].get(f+":"+status,0) for f in FIELDS for status in ("match","different","unavailable"))==total*len(FIELDS),
            "comparison denominator")
    if s["complete"]:
        require(s["halt"] is None and len(s["completed_batches"])==len(p["batches"])==6 and len(got)==113 and
                requests==s["requests"]==1+len(p["assets"])+6+113 and body_bytes==s["bytes"]<=TOTAL_BUDGET,
                "final continuation accounting")
    fully_accounted=s["complete"] is True and len(got)==113
    accepted=fully_accounted and total==199 and not unaccepted and counters["products"].get("structural_different",0)==0
    return {"engine":VERSION,"original_state_sha256":base["capture_state_sha256"],
            "original_halt_sha256":base["halt_manifest_sha256"],"continuation_plan_sha256":s["plan_sha256"],
            "continuation_state_sha256":digest((capture/"state.json").read_bytes()),
            "original_observed_pages":86,"continuation_sealed_pages":len(got),"continuation_reviewed_pages":len(reviewed),
            "observed_pages_in_sealed_phases":86+len(got),"reviewed_pages":total,
            "original_unresolved_attempts":1,"planned_pages":200,
            "all_candidates_accounted":fully_accounted,"full_200_responses":False,
            "accepted_observed_subset":accepted,"capture_complete":s["complete"],"capture_halt":s["halt"],
            "original_requests":base["actual_capture_requests"],"continuation_requests":s["requests"],
            "actual_capture_requests":base["actual_capture_requests"]+s["requests"],
            "actual_capture_bytes":base["actual_capture_bytes"]+s["bytes"],
            **{k:dict(v) for k,v in counters.items()},"unaccepted_pages":unaccepted,
            "continuation_receipts":receipts,"live_resume_authorized":False,"live_requests":0}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("original","pilot","original-reviews","halt-review","capture","reviews","output"):
        p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    result=verify(a.original,a.pilot,a.original_reviews,a.halt_review,a.capture,a.reviews)
    dump(a.output,result)
    print(json.dumps(result),flush=True)
