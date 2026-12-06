"""Read-only replay-cost attribution over the exact accepted ECharts matrices.

First-seen pass is discovery time, NOT actual fetch pass. Timing fields here
are configured dwell opportunities, not measured browser waits. Compare
generations descriptively; do not infer a Dev28->29 causal effect.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
from experiments.govuk_link_flag_delta import projection
from experiments import echarts_dev29_durable_review as durable
from experiments.usgs_products26 import encoded,require
from crawler_cli import VERSION

OLD_AUDIT=durable.OLD_AUDIT_SHA
NEW_AUDIT="2980b4b25af4d3bb17b47c4f91f86d819fc3613f839fff8ef6e1bdb7c08fa1e8"
NEW_RESULT="f313f4428a0aaee8a22c3a1113c3c27028500f383d656642bf56bab813bc7f43"
PRIOR_REVIEW="d83fdc7684c8e4367fc783cb1e24eb77493aec16c21fbc50cc323dc428a027c4"

def sha(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))
def dep_class(k):
    return "critical" if k in ("script","xhr","fetch","stylesheet") else "lower" if k in ("image","font","media","other") else "other"

def metric(info):
    require(type(info["replay_passes"]) is int and 1<=info["replay_passes"]<=6,"bounded replay")
    counts=Counter();first=defaultdict(Counter)
    rows=info["discoveries"];requests=info["requests"]
    require(len(rows)<=100 and len(requests)<=40,"bounded dependency evidence")
    terminal=Counter();seen=set()
    for row in rows:
        u,k,p=row["url"],row["type"],row["first_seen_pass"]
        require((u,k) not in seen and type(p) is int and 1<=p<=info["replay_passes"],"discovery identity")
        seen.add((u,k))
        require(row["status"] in ("fetched","blocked"),"terminal dependency")
        cls=dep_class(k)
        counts[cls+":"+row["status"]]+=1
        first[str(p)][cls+":"+row["status"]]+=1
        if row["status"]=="blocked":terminal[(u,k,row["reason"])]+=1
    require(terminal==Counter((r["url"],r["type"],r["reason"]) for r in info["denied"]),"terminal denials")
    return {"passes":info["replay_passes"],"status":info["status"],"requests":len(requests),
        "fetched":sum(r["status"]=="fetched" for r in rows),
        "fetched_bytes":sum(r.get("bytes",0) for r in rows if r["status"]=="fetched"),
        "by_class":dict(counts),"first_discovery":{k:dict(v) for k,v in sorted(first.items(),key=lambda x:int(x[0]))},
        "denials":dict(Counter(r["reason"] for r in info["denied"])),
        "request_multiset":[[list(k),n] for k,n in sorted(Counter((r["url"],r["kind"],r["status"],r["error"],bool(r.get("reused"))) for r in requests).items(),key=lambda x:repr(x[0]))],
        "fetched_multiset":[[list(k),n] for k,n in sorted(Counter((r["url"],r["type"],r.get("bytes",0)) for r in rows if r["status"]=="fetched").items())],
        "error_count":len(info.get("errors") or [])}

def load_matrix(base,name,routes):
    m=base/name;result=read(m/"result.json")
    require(result["processed"]==result["verified"]==result["compared"]==297,"accepted population")
    require({r["url"] for r in result["rows"]}==set(routes),"exact route scope")
    out={};totals=Counter();profiles={}
    for i,start in enumerate(range(0,len(routes),75),1):
        folder=m/f"batch-{i}"
        expected=routes[start:start+75]
        if name=="matrix-dev29-full":
            totals.update(durable.reconcile_batch(folder,expected))
        tasks,edges,attempts=projection(folder/"crawl.sqlite")
        require({t["url"] for t in tasks if t["kind"]=="page"}==set(expected),"durable route population")
        require(len(tasks)==len(attempts)==len(expected)+1,"durable population")
        report=read(folder/"snapshot.json")
        profiles[i]=report["profile"].get("render_wait")
        for row in tasks:
            if row["kind"]!="page":continue
            u=row["url"];require(u not in out,"disjoint matrix")
            info=row["observation"]["rendering"]
            require(info["capture"]["final_url"]==u and info["capture"]["reason"]=="captured","verified capture")
            out[u]=metric(info)
    require(set(out)==set(routes),"complete trace scope")
    return out,result,dict(totals),profiles

def run(base,out):
    require(VERSION=="0.6.0-dev.29","current engine identity")
    require(sha(base/"matrix-dev9-audit-final.json")==OLD_AUDIT and
            sha(base/"matrix-dev29-audit-final.json")==NEW_AUDIT and
            sha(base/"matrix-dev29-full/result.json")==NEW_RESULT and
            sha(base/"matrix-dev29-durable-review.json")==PRIOR_REVIEW,"pinned accepted evidence")
    manifest=read(base/"matrix-dev29-full/manifest.json")
    require(manifest==read(base/"matrix-dev9/manifest.json")==read(base/"matrix-reference/manifest.json"),"same archive identity")
    routes=manifest["routes"]
    old,old_result,_,old_wait=load_matrix(base,"matrix-dev9",routes)
    new,new_result,dur,new_wait=load_matrix(base,"matrix-dev29-full",routes)
    old_pass=sum(v["passes"] for v in old.values());new_pass=sum(v["passes"] for v in new.values())
    require((old_pass,new_pass)==(1256,1548),"known pass totals")
    counts=Counter();transitions=Counter();by_state=defaultdict(Counter);first={"old":defaultdict(Counter),"new":defaultdict(Counter)}
    rows=[]
    for u in routes:
        a,b=old[u],new[u];delta=b["passes"]-a["passes"];state=a["status"]+"->"+b["status"]
        transitions[str(a["passes"])+"->"+str(b["passes"])]+=1;by_state[state]["pages"]+=1;by_state[state]["pass_delta"]+=delta
        counts["extra_pass_pages"]+=delta>0;counts["fewer_pass_pages"]+=delta<0
        counts["same_pass_pages"]+=delta==0
        counts["equal_request_multisets"]+=a["request_multiset"]==b["request_multiset"]
        counts["equal_fetched_multisets"]+=a["fetched_multiset"]==b["fetched_multiset"]
        counts["same_status_extra_pass_pages"]+=delta>0 and a["status"]==b["status"]
        counts["same_fetched_extra_pass_pages"]+=delta>0 and a["fetched_multiset"]==b["fetched_multiset"]
        counts["same_request_extra_pass_pages"]+=delta>0 and a["request_multiset"]==b["request_multiset"]
        for label,v in (("old",a),("new",b)):
            for k in ("passes","requests","fetched","fetched_bytes","error_count"):counts[label+"_"+k]+=v[k]
            for pass_num,c in v["first_discovery"].items():first[label][pass_num].update(c)
        rows.append({"url":u,"old":{k:v for k,v in a.items() if not k.endswith("_multiset")},
                     "new":{k:v for k,v in b.items() if not k.endswith("_multiset")},
                     "pass_delta":delta,"same_request_multiset":a["request_multiset"]==b["request_multiset"],
                     "same_fetched_multiset":a["fetched_multiset"]==b["fetched_multiset"]})
    report={"engine":VERSION,"pages":297,"counts":dict(counts),"pass_transitions":dict(transitions),
        "by_state":{k:dict(v) for k,v in sorted(by_state.items())},
        "first_discovery":{k:{p:dict(v) for p,v in sorted(groups.items(),key=lambda x:int(x[0]))} for k,groups in first.items()},
        "profile_wait":{"old":old_wait,"new":new_wait},"recorded_wall_seconds":{"old":old_result["seconds"],"new":new_result["seconds"]},
        "current_durable":dur,"first_seen_is_actual_fetch_pass":False,"isolated_causal_effect_established":False,
        "network_requests":0}
    out.mkdir(parents=True,exist_ok=False);write(out/"rows.json",rows);write(out/"summary.json",report)
    print(json.dumps(report),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--base",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.base,a.output)
