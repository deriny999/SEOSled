"""Separate bounded acquisition of previously unattempted Agenty addresses.

The reviewed original capture is read-only. A timeout is not a status.
No unresolved URL retry, no automatic recovery from a second halt,
no changed agent/network path, and no new dependency expansion.
"""
from __future__ import annotations

import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from experiments.agenty_capture import BASE,ROBOTS,UA,MIME,require,digest,declared,mime
from experiments.agenty_scale_capture import _capture_plan,read_records,policy_for,product_witness
from experiments.agenty_scale_review import completed,response,reference,production,summarize
from experiments.agenty_scale_halt_review import load_halt
from experiments.agenty_browser_review import load as load_pilot,dump

INTERVAL=5.0
REVIEWED_STATE="9c2eaf4ea7880198b2f50acae3f69a16f1a33603383e88c3758eea9805f6d810"
REVIEWED_HALT="24ac7693e50cd0d4d58c4ef76f9f4f0568df1824c227b5202875b1c8a4ad5d26"


def continuation_plan(original,pilot):
    _,observed,_,_,lineage=load_halt(original,pilot)
    p,s=completed(original,pilot)
    require(lineage["capture_state_sha256"]==REVIEWED_STATE and lineage["halt_manifest_sha256"]==REVIEWED_HALT,
            "not the specifically reviewed original timeout")
    n=lineage["halted_batch"]
    remaining=[p["batches"][n-1][len(observed)+1:],*p["batches"][n:]]
    candidates=[r["url"] for batch in remaining for r in batch]
    prior=[r["url"] for batch in p["batches"][:n-1] for r in batch]+observed+[lineage["unresolved_url"]]
    require(len(candidates)==len(set(candidates))==lineage["never_attempted_pages"]==113 and
            len(prior)==len(set(prior))==87 and not set(candidates)&set(prior)
            and sum(map(len,remaining))==113 and [len(b) for b in remaining]==[13,20,20,20,20,20],
            "remaining fixed candidate scope")
    return {"source_revision":p["source_revision"],"pilot_sha256":p["pilot_sha256"],
            "kind":"reviewed_never_attempted_continuation","original":lineage,
            "assets":p["assets"],"batches":remaining,"sample":113,"batch_size":20}


def capture_remaining(original,pilot,out,through):
    p=continuation_plan(original,pilot)
    # Existing collector has fail-closed status, robots, hash, time and
    # byte gates. A separate run never appends to the original ledger.
    _capture_plan(pilot,out,p,through,minimum_interval=INTERVAL)
    require(continuation_plan(original,pilot)==p,"original evidence changed")


def completed_remaining(original,pilot,capture):
    raw=(capture/"plan.json").read_bytes()
    p=json.loads(raw);state=json.loads((capture/"state.json").read_bytes())
    require(p==continuation_plan(original,pilot) and state["plan_sha256"]==digest(raw),"continuation plan")
    batches=state["completed_batches"]
    require([x["batch"] for x in batches]==list(range(1,len(batches)+1)) and len(batches)<=len(p["batches"]),
            "continuation batch sequence")
    return p,state


def load_remaining(original,pilot,capture,n):
    p,s=completed_remaining(original,pilot,capture)
    require(type(n) is int and 1<=n<=len(s["completed_batches"]),"continuation batch not complete")
    def phase(name,checksum,expected):
        folder=capture/name;raw=(folder/"manifest.json").read_bytes()
        require(digest(raw)==checksum,"continuation manifest checksum")
        m=json.loads(raw)
        require(m["plan_sha256"]==s["plan_sha256"] and m["agent"]==UA and m["phase"]==name and
                m["complete"] is True and m["halt"] is None and m["expected"]==m["attempts"]==expected,
                "continuation phase identity")
        return m,read_records(folder,m)
    bm,build=phase("build",s["build_sha256"],[ROBOTS,*p["assets"]])
    rows=p["batches"][n-1];pages=[r["url"] for r in rows]
    checksum=s["completed_batches"][n-1]["sha256"]
    m,docs=phase(f"batch-{n:02d}",checksum,[ROBOTS,*pages])
    pilot_records,_,_=load_pilot(pilot)
    require(docs[ROBOTS][1]==build[ROBOTS][1]==pilot_records[ROBOTS].body,"continuation robots identity")
    assets={u:x["kind"] for u,x in p["assets"].items()}
    for ph,rec in ((bm,build),(m,docs)):
        require(ph["interval"]>=policy_for(rec[ROBOTS][1],rec[ROBOTS][0]["headers"],[*pages,*assets],INTERVAL),
                "continuation pacing")
    for u,x in p["assets"].items():
        r,b=build[u]
        require(r["kind"]==x["kind"] and mime(r["headers"]) in MIME[x["kind"]] and
                digest(b)==x["sha256"] and len(b)==x["bytes"],"continuation build bytes")
    require(set(m["witnesses"])==set(pages),"continuation witness population")
    for row in rows:
        u=row["url"];r,b=docs[u]
        require(r["kind"]=="page" and mime(r["headers"])=="text/html" and declared(u,b)==assets and
                product_witness(b,row["id"])==m["witnesses"][u],"continuation page identity")
    records={u:response(*v) for u,v in docs.items()}
    records.update({u:response(*build[u]) for u in assets})
    return records,pages,assets,m,{"plan_sha256":s["plan_sha256"],"build_sha256":s["build_sha256"],
            "batch_sha256":checksum,"original_state_sha256":REVIEWED_STATE,"original_halt_sha256":REVIEWED_HALT}


def review(original,pilot,capture,out,n):
    records,pages,assets,m,lineage=load_remaining(original,pilot,capture,n)
    out.mkdir(parents=True,exist_ok=False)
    ref=reference(records,pages,assets,m,out)
    report,receipt=production(records,pages,assets,out)
    rows,stats=summarize(records,pages,assets,m,ref,report,receipt,out)
    result={"engine":VERSION,"batch":n,"pages":len(pages),**lineage,"native":receipt,**stats,"live_requests":0}
    dump(out/"rows.json",rows);dump(out/"summary.json",result)
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("capture","review"))
    for k in ("original","pilot","output"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--capture",type=Path)
    p.add_argument("--through",type=int,default=6)
    p.add_argument("--batch",type=int)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if a.mode=="capture":
        if not a.live:p.error("explicit --live required")
        capture_remaining(a.original,a.pilot,a.output,a.through)
    else:
        if a.capture is None or a.batch is None or a.live:p.error("offline review requires --capture and --batch")
        review(a.original,a.pilot,a.capture,a.output,a.batch)
