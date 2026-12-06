"""Read-only arbitration of the completed IPC codec chart trials.

Do not overwrite a failed candidate or normalize arbitrary request queries.
Only the exact unavailable cache-buster requests witnessed on circle-packing
may be classified as volatile. This does not alter production URL identity.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
from experiments.echarts_replay_cost_audit import metric
from experiments.echarts_dev29_durable_review import reconcile_batch
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

ROUTE="https://echarts.apache.org/examples/en/view.html?c=circle-packing-with-d3"
VOLATILE=re.compile(r"https://echarts\.apache\.org/en/js/vendors/d3-hierarchy@2\.0\.0/dist/d3-hierarchy\.min\.js\?_=\d{13}")
def sha(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def classify(route,rows):
    counter=Counter()
    for key,n in rows:
        u,kind,status,error,reused=key
        if route==ROUTE and VOLATILE.fullmatch(u) and kind=="render_asset" and status is None and error=="dependency_unavailable" and reused is False:
            u="exact_d3_unavailable_volatile_timestamp"
        counter[(u,kind,status,error,reused)]+=n
    return counter

def review(root,out):
    trials=[];metrics=[];hashes=[]
    for i in range(1,5):
        folder=root/f"charts-{i}";s=read(folder/"trial.json")
        require(sha(folder/"selection.json")==s["selection_sha256"] and sha(folder/"result.json")==s["matrix_sha256"],"saved trial identity")
        require(reconcile_batch(folder/"batch-1",read(folder/"selection.json")["routes"])==s["durable"],"durable counts")
        tasks,_,_=projection(folder/"batch-1/crawl.sqlite")
        metrics.append({x["url"]:metric(x["observation"]["rendering"]) for x in tasks if x["kind"]=="page"})
        trials.append(s);hashes.append(sha(folder/"trial.json"))
    require([s["mode"] for s in trials]==["raw","compressed","compressed","raw"] and len({s["selection_sha256"] for s in trials})==1,"fixed paired scope")
    require(len({s["selected_evidence_sha256"] for s in trials})==1 and all(s["wire"]["roundtrips"]==63 and s["durable"]["render_reservations"]==237 for s in trials),"selected evidence parity")
    base=metrics[0];deltas=[]
    for i,rows in enumerate(metrics,1):
        require(set(rows)==set(base) and len(rows)==12,"same page scope")
        for u,v in rows.items():
            a=base[u]
            require(a["passes"]==v["passes"] and a["fetched_multiset"]==v["fetched_multiset"],"exact fetched and pass parity")
            if a["request_multiset"]!=v["request_multiset"]:
                require(classify(u,a["request_multiset"])==classify(u,v["request_multiset"]),"unreviewed request difference")
                deltas.append({"trial":i,"url":u,"base_requests":a["request_multiset"],"current_requests":v["request_multiset"]})
    require(len(deltas)==3 and all(r["url"]==ROUTE for r in deltas),"observed volatile-only difference")
    require(not (root/"summary.json").exists(),"original strict acceptance unexpectedly exists")
    raw=[x for x in trials if x["mode"]=="raw"];comp=[x for x in trials if x["mode"]=="compressed"]
    before=median(x["elapsed_seconds"] for x in raw);after=median(x["elapsed_seconds"] for x in comp)
    rb=median(x["wire"]["wire_bytes"] for x in raw);cb=median(x["wire"]["wire_bytes"] for x in comp)
    result={"engine":"0.6.0-dev.29","original_strict_gate_failed":True,"chart_trial_sha256":hashes,
        "trials":trials,"exact_selected_seo_and_frame_evidence_equal":True,
        "exact_successful_resource_multisets_equal":True,"exact_all_request_multisets_equal":False,
        "classified_volatile_unavailable_requests_only":True,"request_deltas":deltas,
        "median_wall_seconds":{"raw":before,"compressed":after},
        "wall_reduction_percent":100*(before-after)/before,"wire_bytes":{"raw":rb,"compressed":cb},
        "wire_reduction_percent":100*(rb-cb)/rb,
        "production_candidate_accepted":False,"reason":"no material measured elapsed benefit; original strict request gate not met",
        "network_requests":0}
    with out.open("xb") as f:f.write(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k not in ("trials","request_deltas")}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();review(a.root,a.output)
