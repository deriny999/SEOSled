"""Separate reviewed React.dev continuation after accepted Dev.29 correction.

Only the next fixed nine routes. Original pilot/batch evidence stays read-only.
No retry or automated expansion; subsequent scope requires reviewed acceptance.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
from unittest.mock import patch

from crawler_cli import VERSION
from experiments import react_docs_scale as scale
from experiments.usgs_products26 import encoded,require,acceptance
from experiments.govuk_link_flag_delta import projection

INDEX=2
PLAN_SHA="d0058fc74d204acbab061091bba14e267d3afda5f429c58e68f00ae2541694da"
FIRST_SHA="72e16127f30fddda919a950b5d8218d6af6afef883af5dd9d80145fd01331a3e"
REVIEW314_SHA="bd1f23e11101ffd58f397754e06a038f8e13d0c7590c7142bb0e52b84112a639"
REVIEW311_SHA="14b4728986c568eba353f33be97b9486a9edcc8e54df2b9668958b67a5186cff"
ACCEPTED_ENGINE="0.6.0-dev.29"
ACCEPTED_MAIN="5ccad88b2b218e7d936650b739be3456f7a04bf2"
FIELDS=("titles","h1","descriptions","meta_robots","canonicals","links")

def digest(path):
    return scale.digest(path.read_bytes())

def read(path,sha=None):
    raw=path.read_bytes()
    require(len(raw)<=32*1024**2,"receipt bound")
    require(sha is None or scale.digest(raw)==sha,"reviewed receipt identity")
    return json.loads(raw)

def counts_ok(counts,n):
    return (counts.get("native_verified")==n and counts.get("reference_verified")==n and
            counts.get("reference_react")==n and
            all(counts.get(f+":match")==n for f in FIELDS) and
            not any(v for k,v in counts.items() if k.endswith((":different",":unavailable"))))

def prior(root,tree,plan):
    require(VERSION==ACCEPTED_ENGINE,"reviewed engine identity")
    p,ph=scale.get_plan(tree,plan)
    require(ph==PLAN_SHA,"reviewed plan identity")
    first=scale.capture_destination(root,1)
    require(digest(first/"manifest.json")==FIRST_SHA,"first capture identity")
    m,_,pages,_,assets,_=scale.load(tree,plan,1,root,first)
    a=root/"react-docs-scale-b01-dev29-final-py314"
    b=root/"render-priority-dev29-react-py311"
    x=read(a/"batch-review.json",REVIEW314_SHA)
    y=read(b/"regression.json",REVIEW311_SHA)
    require(x["batch"]==1 and x["pages"]==9 and x["build"]==scale.BUILD
            and x["accepted_partial_scope"] is True and x["network_replay"]==0
            and counts_ok(x["browser_counts"],9) and x["render_states"]=={"partial":9},
            "first-batch acceptance")
    require(y["engine"]==ACCEPTED_ENGINE and y["case"]=="react" and y["network_requests"]==0
            and y["metrics"]["pages"]==9 and counts_ok(y["metrics"]["counts"],9)
            and y["metrics"]["render_states"]=={"partial":9}
            and y["metrics"]["dependency_attempts"]==268,"cross-version acceptance")
    sm=read(a/"summary.json")
    require(sm["engine"]==ACCEPTED_ENGINE,"source engine")
    acceptance(sm,len(pages),FIRST_SHA)
    tasks,edges,attempts=projection(a/"crawl.sqlite")
    require({t["url"] for t in tasks if t["kind"]=="page"}==set(pages)
            and len(attempts)==len(pages)+1,"stored source population")
    for folder in (a,b):
        seen=set();total=0
        for part in sorted(folder.glob("browser-*")):
            tasks,edges,attempts=projection(part/"crawl.sqlite")
            for t in tasks:
                if t["kind"]!="page":continue
                require(t["url"] in pages and t["url"] not in seen and t["state"]=="done"
                        and t["http_status"]==200,"stored DOM page identity")
                seen.add(t["url"])
                o=t["observation"];info=o["rendering"];cap=info["capture"]
                require(info["status"]=="partial" and cap["reason"]=="captured" and cap["final_url"]==t["url"]
                        and any(o.get("titles",[])) and any(o.get("h1",[])),"verified nonempty DOM")
                require(len(info["requests"])<=40 and info["replay_passes"]<=6,"render cap")
                rows=info["discoveries"];denied=info["denied"]
                require(all(row["status"] in ("fetched","blocked") for row in rows) and
                        Counter((row["url"],row["type"],row["reason"]) for row in rows if row["status"]=="blocked")==
                        Counter((row["url"],row["type"],row["reason"]) for row in denied),"terminal evidence")
                total+=len(info["requests"])
        require(seen==set(pages) and total==268,"review population/attempts")
    next_pages=scale.batch_pages(p,INDEX)
    require(len(next_pages)==len(set(next_pages))==9 and not set(next_pages)&(set(pages)|set(p["pilot_pages"])),"new scope")
    require(len(assets)==19,"sealed dependencies")
    return {"schema":"react-continuation-dev29-v1","engine":ACCEPTED_ENGINE,
            "accepted_main":ACCEPTED_MAIN,"plan_sha256":ph,
            "first_manifest_sha256":FIRST_SHA,"review_py314_sha256":REVIEW314_SHA,
            "review_py311_sha256":REVIEW311_SHA,"batch":INDEX,"pages":list(next_pages),
            "sealed_assets":len(assets),"minimum_interval":5,"max_requests":10,
            "max_seconds":scale.MAX_SECONDS,"max_total":scale.MAX_TOTAL}

def destination(root):
    return root.resolve()/"react-docs-scale-continuation-dev29"/"batch-02"

def capture(root,tree,plan,out):
    require(out.resolve()==destination(root),"canonical continuation destination")
    require(not out.exists(),"continuation already attempted")
    lineage=prior(root,tree,plan)
    scale._capture_fixed_batch(tree,plan,INDEX,root,out,lineage=lineage)
    require(read(out/"manifest.json")["continuation"]==lineage,"continuation binding")
    require(prior(root,tree,plan)==lineage,"prior evidence changed")

def reviewed_database(part,pages):
    tasks,edges,attempts=projection(part/"crawl.sqlite")
    snap=read(part/"snapshot.json")
    require(sorted(snap["tasks"],key=lambda t:(t["kind"],t["url"]))==tasks,"snapshot task projection")
    def link_key(kind,url,relation,raw,target,inside,context):
        return (kind,url,relation,raw,target,bool(inside),json.dumps(context,sort_keys=True,ensure_ascii=True))
    durable=Counter(link_key(e[0],e[1],e[3],e[4],e[5],e[6],{**json.loads(e[7] or "{}"),**({"container":e[8]} if e[8] is not None else {})}) for e in edges)
    saved=Counter(link_key(e["source_kind"],e["source"],e["relation"],e["raw"],e["target"],e["in_scope"],e.get("context",{})) for e in snap["links"])
    require(durable==saved,"snapshot edge projection")
    actual={t["url"]:t for t in tasks if t["kind"]=="page"}
    require(set(actual)==set(pages) and len(attempts)==len(pages)+1,"DOM task/attempt population")
    total=0
    for u,t in actual.items():
        o=t["observation"];info=o["rendering"];cap=info["capture"]
        require(t["state"]=="done" and t["http_status"]==200 and info["status"] in ("partial","complete")
                and cap["reason"]=="captured" and cap["final_url"]==u and any(o.get("titles",[]))
                and any(o.get("h1",[])),"verified nonempty DOM")
        require(len(info["requests"])<=40 and info["replay_passes"]<=6 and len(info["discoveries"])<=100,"render cap")
        rows=info["discoveries"];denied=info["denied"]
        require(len({(r["url"],r["type"]) for r in rows})==len(rows)
                and all(r["status"] in ("fetched","blocked") for r in rows)
                and Counter((r["url"],r["type"],r["reason"]) for r in rows if r["status"]=="blocked")==
                Counter((r["url"],r["type"],r["reason"]) for r in denied),"terminal evidence")
        total+=len(info["requests"])
    return snap,{"tasks":len(tasks),"edges":len(edges),"attempts":len(attempts),"dependency_attempts":total}

def verify_batch(root,tree,plan,source,out,*,index=INDEX):
    from experiments import agenty_browser_review as browser
    from experiments.react_docs_browser import accepted_comparison
    m,corpus,pages,records,assets,_=scale.load(tree,plan,index,root,source)
    manifest_sha=digest(source/"manifest.json")
    summary=read(out/"summary.json")
    require(summary["engine"]==ACCEPTED_ENGINE,"review engine")
    acceptance(summary,len(pages),manifest_sha)
    result=read(out/"batch-review.json")
    require(result["batch"]==index and result["pages"]==len(pages)
            and result["accepted_partial_scope"] is True and result["network_replay"]==0
            and counts_ok(result["browser_counts"],len(pages)),"DOM acceptance")
    total=Counter();states=Counter();db=Counter();rows=[]
    for i in range(0,len(pages),3):
        group=pages[i:i+3];part=out/f"browser-{i//3+1:02d}"
        snap,metrics=reviewed_database(part,group)
        db.update(metrics)
        ref=read(part/"reference.json")
        with patch.object(browser,"BASE",scale.source.BASE):
            rr,stats=browser.compare(records,group,ref,snap)
        positive=sum(any(v.strip() for v in x["fields"]["titles"]) and any(v.strip() for v in x["fields"]["h1"])
                     and bool(x["fields"]["anchors"]) for x in ref.values())
        require(accepted_comparison(stats,len(group),positive) and counts_ok(stats["counts"],len(group)),"independent saved comparison")
        require(stats==read(part/"comparison.json")["comparison"],"comparison receipt")
        total.update(stats["counts"]);states.update(stats["render_states"]);rows.extend(rr)
    require(rows==result["rows"] and dict(total)==result["browser_counts"] and dict(states)==result["render_states"],"aggregate review identity")
    tasks,edges,attempts=projection(out/"crawl.sqlite")
    require({t["url"] for t in tasks if t["kind"]=="page"}==set(pages) and len(attempts)==len(pages)+1,"stored source population")
    return {"manifest_sha256":manifest_sha,"review_sha256":digest(out/"batch-review.json"),
            "source_summary_sha256":digest(out/"summary.json"),"source_internal_links":summary["links"]["native"],
            "browser_counts":dict(total),"render_states":dict(states),"durable_dom":dict(db),
            "durable_source":{"tasks":len(tasks),"edges":len(edges),"attempts":len(attempts)}}

def replay(root,tree,plan,source,out,*,phase="all"):
    require(source.resolve()==destination(root),"continuation source")
    require(phase in ("all","source","browser"),"review phase")
    lineage=prior(root,tree,plan)
    require(read(source/"manifest.json")["continuation"]==lineage,"continuation binding")
    if phase=="all":
        scale.replay(tree,plan,INDEX,root,source,out)
    elif phase=="source":
        scale.replay_source(tree,plan,INDEX,root,source,out)
        require(prior(root,tree,plan)==lineage,"prior evidence changed")
        return
    else:
        scale.replay_dom(tree,plan,INDEX,root,source,out)
    evidence=verify_batch(root,tree,plan,source,out)
    require(prior(root,tree,plan)==lineage,"prior evidence changed")
    receipt={"engine":VERSION,"lineage":lineage,**evidence,"accepted_partial_scope":True,"network_replay":0}
    with (out/"continuation-acceptance.json").open("xb") as f:f.write(encoded(receipt))
    print(json.dumps(receipt),flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("prepare","capture","replay","source-review","browser-review"))
    ap.add_argument("--parent",type=Path,required=True)
    ap.add_argument("--output",type=Path)
    ap.add_argument("--live",action="store_true")
    a=ap.parse_args();root=a.parent;tree=root/"react-docs-tree-db4c455.json";plan=root/"react-docs-scale-plan-dev28.json"
    if a.mode=="prepare":
        require(not a.live and a.output is None,"offline prepare")
        print(json.dumps(prior(root,tree,plan)),flush=True)
    elif a.mode=="capture":
        require(a.live and a.output is None,"explicit live continuation")
        capture(root,tree,plan,destination(root))
    else:
        require(not a.live and a.output is not None,"offline replay output")
        replay(root,tree,plan,destination(root),a.output,phase={"replay":"all","source-review":"source","browser-review":"browser"}[a.mode])
