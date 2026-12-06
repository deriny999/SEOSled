"""Paired offline experiment isolating the cost of cross-pass media deferral.

Compare exact current Dev29 against an in-process research-only intervention.
The intervention is NOT a proposed production replacement: known-answer
critical-starvation and stale-media controls must remain passing in production.
No network, changed wait, request cap, dependency authorization or DB policy.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

import crawl_render
import render_check as rc
from crawler_cli import VERSION
from experiments import echarts_replay_cost_audit as cost
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

CONDITION="if (not reason and verified_pass and critical_added and _dependency_order(item)>=2"
def digest(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))

@contextmanager
def intervention(enabled):
    candidate=None
    if enabled:
        source=inspect.getsource(rc._render_with_assets)
        require(source.count(CONDITION)==1,"exact reviewed deferral condition")
        changed=source.replace(CONDITION,CONDITION.replace("not reason","False and not reason"),1)
        namespace=dict(vars(rc))
        exec(compile(changed,"<research-no-deferral>","exec"),namespace)
        candidate=namespace["_render_with_assets"]
    # render_page captures renderer as a keyword default. Keep the exact
    # production path and override only that argument for this experiment.
    original=crawl_render.render_page
    calls=[]
    def render_page(*args,**kwargs):
        require("renderer" not in kwargs,"unexpected renderer override")
        calls.append(args[1].url)
        if enabled:return original(*args,renderer=candidate,**kwargs)
        return original(*args,**kwargs)
    # Both runners import render_page locally at call time. Patch the
    # source module, and verify every expected page passed this wrapper.
    import crawl_runner,concurrent_runner
    require(all(getattr(m,"render_page",None) is None for m in (crawl_runner,concurrent_runner)),
            "reviewed local renderer imports")
    with patch.object(crawl_render,"render_page",render_page):
        yield calls

def chart_trial(root,out,enabled):
    from experiments import render_cross_pass_regression as regression
    out.mkdir(parents=True,exist_ok=False)
    start=time.perf_counter()
    with intervention(enabled) as calls:
        value=regression.echarts(root,out)
    seconds=time.perf_counter()-start
    r=read(out/"result.json")
    tasks,edges,attempts=projection(out/"batch-1/crawl.sqlite")
    rows={t["url"]:cost.metric(t["observation"]["rendering"]) for t in tasks if t["kind"]=="page"}
    require(len(rows)==12 and Counter(calls)==Counter(rows.keys()),"measured ECharts population and actual intervention invocation")
    result={"mode":"no_deferral" if enabled else "current","elapsed_seconds":round(seconds,6),
        "matrix_seconds":r["seconds"],"pages":12,"field_differences":r["field_differences"],
        "states":r["states"],"frame_count_matches":r["frame_count_matches"],
        "pass_total":sum(v["passes"] for v in rows.values()),"requests":sum(v["requests"] for v in rows.values()),
        "fetched":sum(v["fetched"] for v in rows.values()),"fetched_bytes":sum(v["fetched_bytes"] for v in rows.values()),
        "render_rows":rows,"matrix_sha256":digest(out/"result.json"),
        "selection_sha256":digest(out/"selection.json"),"network_requests":0}
    write(out/"trial.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="render_rows"}),flush=True)
    return result

def tutorial_trial(root,out,enabled):
    from experiments import react_docs_scale as scale
    from experiments import agenty_browser_review as agenty
    from experiments import react_docs_browser as react
    from unittest.mock import patch
    manifest,corpus,pages,records,assets,_=scale.load(root/"react-docs-tree-db4c455.json",
        root/"react-docs-scale-plan-dev28.json",1,root,root/"react-docs-scale-capture-dev28"/"batch-01")
    u="https://react.dev/learn/tutorial-tic-tac-toe"
    require(u in pages,"known-answer tutorial")
    # Retain the exact original independent reference and asset policy.
    parent=root/"react-docs-scale-b01-py314"
    reference_path=next(p for p in sorted(parent.glob("browser-*/reference.json")) if u in read(p))
    reference={u:read(reference_path)[u]}
    out.mkdir(parents=True,exist_ok=False)
    with intervention(enabled) as calls,patch.multiple(agenty,BASE=scale.source.BASE,ROBOTS=scale.source.ROBOTS,
                        UA=scale.source.collector.AGENT,PROJECT=react.PROJECT):
        report,ledger=agenty.production(records,(u,),assets,out)
        rows,stats=agenty.compare(records,(u,),reference,report)
    require(calls==[u],"actual tutorial intervention invocation")
    tasks,edges,attempts=projection(out/"crawl.sqlite")
    t=next(t for t in tasks if t["kind"]=="page")
    info=t["observation"]["rendering"]
    result={"mode":"no_deferral" if enabled else "current","reference_sha256":digest(reference_path),
        "counts":stats["counts"],"render_states":stats["render_states"],"passes":info["replay_passes"],
        "requests":len(info["requests"]),"successful_scripts":sum(x["type"]=="script" and x["status"]=="fetched" for x in info["discoveries"]),
        "different_pages":stats["different_pages"],"network_requests":0}
    write(out/"trial.json",result);print(json.dumps(result),flush=True)
    return result

def run(root,out):
    require(VERSION=="0.6.0-dev.29" and sys.version_info[:2]==(3,14),"reviewed current engine/interpreter")
    out.mkdir(parents=True,exist_ok=False)
    source_sha=digest(Path(rc.__file__))
    chart_trials=[]
    # ABBA order; avoid concurrent benchmark lanes outside existing 2-lane profile.
    for i,enabled in enumerate((False,True,True,False),1):
        chart_trials.append(chart_trial(root,out/f"charts-{i}",enabled))
    require(len({x["selection_sha256"] for x in chart_trials})==1,"identical chart population")
    base=chart_trials[0]
    controls=[tutorial_trial(root,out/f"tutorial-{i}",enabled) for i,enabled in enumerate((False,True),1)]
    require(controls[0]["different_pages"]==0,"accepted tutorial baseline")
    require(all(x["reference_sha256"]==controls[0]["reference_sha256"] for x in controls),"same tutorial reference")
    # Evidence of whether a narrowly isolated change saves passes. Do not
    # silently allow new root/frame/state failures or failed negative controls.
    equal_sets=[]
    for t in chart_trials:
        equal_sets.append(sum(t["render_rows"][u]["fetched_multiset"]==base["render_rows"][u]["fetched_multiset"] for u in base["render_rows"]))
    comparison={"engine":VERSION,"source_sha256":source_sha,"order":["current","no_deferral","no_deferral","current"],
        "chart_trials":[{k:v for k,v in t.items() if k!="render_rows"} for t in chart_trials],
        "equal_fetched_multiset_pages_vs_first":equal_sets,"tutorial_controls":controls,
        "production_changed":False,"network_requests":0,
        "production_candidate_accepted":False,
        "decision":"Keep verified priority behavior; research-only isolated intervention, not a safe general optimization."}
    require(digest(Path(rc.__file__))==source_sha,"production source unchanged")
    write(out/"summary.json",comparison);print(json.dumps(comparison),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.output)
