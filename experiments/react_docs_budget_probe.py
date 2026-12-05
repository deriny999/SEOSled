"""Offline diagnostic only: cross-pass dependency priority under the existing caps.

The candidate is deliberately local to a fresh research process. It is not a
runtime change or an acceptance of unrestricted DOM.
"""
from __future__ import annotations
from collections import Counter
import inspect
import json
from pathlib import Path
import sys
from unittest.mock import patch

from experiments import react_docs_scale as scale
from experiments import agenty_browser_review as browser
from experiments.react_docs_browser import PROJECT
from experiments.usgs_products26 import encoded, require
import crawl_render
import render_check as rc


def candidate():
    from crawler_cli import VERSION
    require(VERSION == "0.6.0-dev.28", "historical probe requires Dev.28 (PR #84)")
    # Keep every existing policy check, request/byte/time/pass limit, browser
    # call and response validation. Change only when noncritical candidates
    # are considered. This source-bound experiment fails on anchor drift.
    src=inspect.getsource(rc._render_with_assets)
    changes=(
        ("    last_verified=None\n", "    deferred={}\n    last_verified=None\n"),
        ("        if full_crawl:candidates=sorted(candidates,key=_dependency_order)\n",
         """        if full_crawl:
            candidates=sorted([*deferred.values(),*candidates],key=_dependency_order)
            deferred={}
        critical_added=False
"""),
        ("            seen.add(key)\n",
         """            if full_crawl and _dependency_order(item)>=2 and critical_added and pass_number<MAX_REPLAY_PASSES-1:
                if key not in deferred:
                    if len(discoveries)+len(deferred)>=MAX_EVENTS:
                        truncated=True
                        continue
                    deferred[key]={**item,"_probe_first_seen":item.get("_probe_first_seen",pass_number)}
                continue
            seen.add(key)
"""),
        ('"first_seen_pass": pass_number,',
         '"first_seen_pass": item.get("_probe_first_seen",pass_number),'),
        ("                    added += 1\n",
         """                    added += 1
                    if _dependency_order(item)<2:
                        critical_added=True
"""),
    )
    for before,after in changes:
        require(src.count(before)==1,"candidate source anchor")
        src=src.replace(before,after)
    # This prototype may retain pending candidates on an early failure.
    # Such runs are diagnostic only; explicit summary reports the limitation.
    ns=dict(vars(rc))
    exec(compile(src,"<cross-pass-priority-probe>","exec"),ns)
    return ns["_render_with_assets"]


def run(root,out):
    base=Path(root);out=Path(out)
    tree=base/"react-docs-tree-db4c455.json";plan=base/"react-docs-scale-plan-dev28.json"
    capture=base/"react-docs-scale-capture-dev28"/"batch-01"
    old=base/"react-docs-scale-b01-py314"
    manifest,corpus,pages,records,assets,_=scale.load(tree,plan,1,base,capture)
    require(len(pages)==9 and len(assets)==19,"sealed population")
    original=json.loads((old/"batch-review.json").read_bytes())
    require(original["browser_counts"]["titles:different"]==1,"baseline receipt")
    out.mkdir(parents=True,exist_ok=False)
    renderer=candidate()
    summary=[]
    for start in range(0,len(pages),3):
        group=pages[start:start+3];tag=f"browser-{start//3+1:02d}"
        folder=out/tag;folder.mkdir()
        refpath=old/tag/"reference.json"
        refraw=refpath.read_bytes()
        ref=json.loads(refraw)
        require(set(ref)==set(group),"reference population")
        with patch.multiple(browser,BASE=scale.source.BASE,ROBOTS=scale.source.ROBOTS,
                            UA=scale.source.collector.AGENT,PROJECT=PROJECT), \
                patch.dict(crawl_render.render_page.__kwdefaults__,{"renderer":renderer}):
            report,ledger=browser.production(records,group,assets,folder)
            rows,comparison=browser.compare(records,group,ref,report)
        require(refpath.read_bytes()==refraw,"baseline reference changed")
        task_rows=[]
        for t in report["tasks"]:
            if t["kind"]!="page":continue
            info=t["observation"].get("rendering",{})
            requests=info.get("requests",[])
            require(len(requests)<=40,"native request cap")
            task_rows.append({"url":t["url"],"requests":len(requests),
                "passes":info.get("replay_passes"),"status":info.get("status"),
                "sealed_script_fetches":sum(x.get("status")==200 and assets.get(x["url"])=="script" for x in requests),
                "denied":dict(Counter(x["reason"] for x in info.get("denied",[])))})
        data={"rows":rows,"comparison":comparison,"ledger":ledger,"task_rows":task_rows}
        (folder/"comparison.json").write_bytes(encoded(data))
        summary.append(data)
        print(json.dumps({"group":tag,"comparison":comparison,"task_rows":task_rows}),flush=True)
    total=Counter()
    for data in summary:total.update(data["comparison"]["counts"])
    result={"scope":"offline unaccepted candidate","caps":{"assets":rc.MAX_ASSETS_PER_PAGE,
        "passes":rc.MAX_REPLAY_PASSES,"bytes":rc.MAX_ASSET_BYTES_PER_PAGE},
        "baseline_counts":original["browser_counts"],"candidate_counts":dict(total),
        "groups":summary,"network_requests":0,"runtime_changed":False,
        "limitations":["candidate defers lower-priority resources across replay passes",
                       "pending resource finalization on early failures needs production contracts",
                       "all comparisons use the existing partial reference, not full DOM"]}
    (out/"summary.json").write_bytes(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k!="groups"}),flush=True)

if __name__=="__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))
