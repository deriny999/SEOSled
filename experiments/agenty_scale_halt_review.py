"""Offline review of the exact observed prefix of a halted Agenty batch.

A read timeout is not an HTTP observation. Preserve the original capture
and count only its verified response/witness prefix. Never resume live.
"""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from experiments.agenty_capture import ROBOTS,UA,INTERVAL,MIME,require,digest,declared,mime
from experiments.agenty_scale_capture import read_records,policy_for,product_witness
from experiments.agenty_scale_review import completed,response,reference,production,summarize
from experiments.agenty_browser_review import load as load_pilot,dump


def load_halt(capture,pilot):
    plan,state=completed(capture,pilot)
    require(state["complete"] is False and state["halt"]=="ReadTimeout: The read operation timed out","not reviewed transport halt")
    n=len(state["completed_batches"])+1
    require(1<=n<=len(plan["batches"]),"halted batch number")
    name=f"batch-{n:02d}";folder=capture/name
    state_raw=(capture/"state.json").read_bytes()
    require(json.loads(state_raw)==state,"capture state changed")
    raw=(folder/"manifest.json").read_bytes();m=json.loads(raw)
    rows=plan["batches"][n-1];expected=[ROBOTS,*(r["url"] for r in rows)]
    require(m["phase"]==name and m["plan_sha256"]==state["plan_sha256"] and m["agent"]==UA
            and m["expected"]==expected and m["complete"] is False and m["halt"]==state["halt"],"halt lineage")
    attempted=m["attempts"];observed=[r["url"] for r in m["responses"]]
    require(2<=len(attempted)<=len(expected) and attempted==expected[:len(attempted)]
            and observed==attempted[:-1] and observed[0]==ROBOTS,"observed prefix")
    pages=observed[1:]
    require(pages and set(m["witnesses"])==set(pages),"halted witness population")
    # Adapt a private in-memory ledger solely for the existing exact-body
    # verifier. No manifest is rewritten or marked complete.
    docs=read_records(folder,{**m,"attempts":observed})
    build_dir=capture/"build";build_raw=(build_dir/"manifest.json").read_bytes()
    require(digest(build_raw)==state["build_sha256"],"build manifest hash")
    bm=json.loads(build_raw)
    require(bm["phase"]=="build" and bm["agent"]==UA and bm["plan_sha256"]==state["plan_sha256"]
            and bm["complete"] is True and bm["halt"] is None
            and bm["expected"]==bm["attempts"]==[ROBOTS,*plan["assets"]],"build lineage")
    build=read_records(build_dir,bm)
    pilot_records,_,_=load_pilot(pilot)
    require(docs[ROBOTS][1]==build[ROBOTS][1]==pilot_records[ROBOTS].body,"robots identity")
    assets={u:x["kind"] for u,x in plan["assets"].items()}
    require(m["interval"]>=policy_for(docs[ROBOTS][1],docs[ROBOTS][0]["headers"],[*pages,*assets],INTERVAL)
            and bm["interval"]>=policy_for(build[ROBOTS][1],build[ROBOTS][0]["headers"],[*assets,*pages],INTERVAL),"robots evidence")
    for u,x in plan["assets"].items():
        r,b=build[u]
        require(r["kind"]==x["kind"] and mime(r["headers"]) in MIME[x["kind"]]
                and digest(b)==x["sha256"] and len(b)==x["bytes"],"build bytes")
    for row in rows[:len(pages)]:
        u=row["url"];r,b=docs[u]
        require(r["kind"]=="page" and mime(r["headers"])=="text/html" and declared(u,b)==assets
                and product_witness(b,row["id"])==m["witnesses"][u],"observed product receipt")
    # Reconcile actual full-phase plus halted-prefix accounting.
    requests=len(bm["attempts"])+len(attempted);body_bytes=bm["bytes"]+m["bytes"]
    from experiments.agenty_scale_review import load_batch
    for item in state["completed_batches"]:
        _,_,_,prior,_=load_batch(capture,pilot,item["batch"])
        requests+=len(prior["attempts"]);body_bytes+=prior["bytes"]
    require(requests==state["requests"] and body_bytes==state["bytes"],"actual capture totals")
    all_candidates=[r["url"] for batch in plan["batches"] for r in batch]
    completed_pages=sum(len(plan["batches"][i-1]) for i in range(1,n))
    require(all_candidates[completed_pages:completed_pages+len(pages)+1]==attempted[1:],"fixed candidate sequence")
    records={u:response(*v) for u,v in docs.items()}
    records.update({u:response(*build[u]) for u in assets})
    lineage={"plan_sha256":state["plan_sha256"],"build_sha256":state["build_sha256"],
             "halt_manifest_sha256":digest(raw),"capture_state_sha256":digest(state_raw),
             "halted_batch":n,"observed_prefix_pages":len(pages),"unresolved_attempts":1,
             "never_attempted_pages":len(all_candidates)-completed_pages-len(pages)-1,
             "actual_capture_requests":requests,"actual_capture_bytes":body_bytes,
             "unresolved_url":attempted[-1],"live_resume_authorized":False}
    return records,pages,assets,m,lineage


def run(capture,pilot,out):
    records,pages,assets,m,lineage=load_halt(capture,pilot)
    out.mkdir(parents=True,exist_ok=False)
    ref=reference(records,pages,assets,m,out)
    report,receipt=production(records,pages,assets,out)
    rows,stats=summarize(records,pages,assets,m,ref,report,receipt,out)
    _,_,_,_,after=load_halt(capture,pilot)
    require(after==lineage,"halted evidence changed")
    result={"engine":VERSION,"pages":len(pages),"scope":"observed prefix only; no full batch or sample completion",
            **lineage,"native":receipt,**stats,"live_requests":0}
    dump(out/"rows.json",rows);dump(out/"summary.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="unresolved_url"}),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("capture","pilot","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();run(a.capture,a.pilot,a.output)
