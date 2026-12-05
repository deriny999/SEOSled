"""Final read-only receipt for a stopped scale collection and its observed subset."""
from __future__ import annotations
import argparse,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from experiments.agenty_capture import require,digest
from experiments.agenty_scale_receipt import verify
from experiments.agenty_scale_halt_review import load_halt
from experiments.agenty_scale_review import summarize
from experiments.agenty_browser_review import FIELDS,dump


def merge_counts(a,b):
    c=Counter(a);c.update(b);return dict(c)


def verify_observed(capture,pilot,reviews,halt_review):
    complete=verify(capture,pilot,reviews)
    records,pages,assets,m,lineage=load_halt(capture,pilot)
    s=json.loads((halt_review/"summary.json").read_bytes())
    rows=json.loads((halt_review/"rows.json").read_bytes())
    ref=json.loads((halt_review/"reference.json").read_bytes())
    report=json.loads((halt_review/"snapshot.json").read_bytes())
    require(s["engine"]==VERSION and s["pages"]==len(pages) and s["live_requests"]==0 and
            all(s[k]==v for k,v in lineage.items()),"halt review identity")
    calculated,stats=summarize(records,pages,assets,m,ref,report,s["native"],halt_review)
    require(calculated==rows and all(s[k]==v for k,v in stats.items()),"halt review receipt")
    require(complete["capture_requests"]==lineage["actual_capture_requests"] and complete["capture_bytes"]==lineage["actual_capture_bytes"],"combined collection receipt")
    observed=complete["completed_capture_pages"]+len(pages)
    reviewed=complete["reviewed_pages"]+len(pages)
    require(observed+lineage["unresolved_attempts"]+lineage["never_attempted_pages"]==complete["planned_pages"],"candidate accounting")
    counts=merge_counts(complete["counts"],s["counts"])
    products=merge_counts(complete["products"],s["products"])
    different=complete["unaccepted_pages"]+[
        {"url":r["url"],"native_status":r["native_status"],"field_states":r.get("field_states",{})}
        for r in rows if not r["native_verified"] or not r["reference_verified"] or
        any(v!="match" for v in r.get("field_states",{}).values())]
    require(sum(counts.get(f+":"+status,0) for f in FIELDS for status in ("match","different","unavailable"))==reviewed*len(FIELDS),"combined field denominator")
    db=merge_counts(complete["durable"],{k:v for k,v in s["durable"].items() if type(v) is int})
    return {"engine":VERSION,"plan_sha256":lineage["plan_sha256"],"build_sha256":lineage["build_sha256"],
            "capture_state_sha256":lineage["capture_state_sha256"],"halt_manifest_sha256":lineage["halt_manifest_sha256"],
            "planned_pages":complete["planned_pages"],"observed_pages":observed,"reviewed_pages":reviewed,
            "complete_batches":len(complete["reviewed_batches"]),"observed_halt_prefix":len(pages),
            "unresolved_attempts":lineage["unresolved_attempts"],"never_attempted_pages":lineage["never_attempted_pages"],
            "capture_halt":complete["capture_halt"],"actual_capture_requests":lineage["actual_capture_requests"],
            "actual_capture_bytes":lineage["actual_capture_bytes"],"counts":counts,"products":products,
            **{k:merge_counts(complete[k],s[k]) for k in ("categories","vendors","stock","variants","render_states","rule_states","native_errors","environment")},
            "durable":db,"unaccepted_pages":different,"complete_batch_receipts":complete["reviewed_batches"],
            "halt_review_summary_sha256":digest((halt_review/"summary.json").read_bytes()),
            "halt_review_rows_sha256":digest((halt_review/"rows.json").read_bytes()),
            "accepted_observed_subset":observed==reviewed and not different and products.get("structural_different",0)==0,
            "accepted_fixed_sample":False,"live_resume_authorized":False,"live_requests":0}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("capture","pilot","reviews","halt-review","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();result=verify_observed(a.capture,a.pilot,a.reviews,a.halt_review)
    dump(a.output,result);print(json.dumps(result),flush=True)
