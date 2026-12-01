"""Measure actual isolated browser replay costs without changing runtime policy.

Uses the verified ten-route Vendure pilot, public build assets and existing
independent Chromium reference. No real network, source rewriting, disabled
sandbox or changed wait. Timer wrappers only; results compared again.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import hashlib,json,statistics,sys,time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawl_render import ReplayBrowser,RenderBudget
from experiments import vendure_browser_review as lab
from crawler import Crawl
from crawler_cli import VERSION
from experiments.vendure_browser_review import (
    documents,load_assets,production,compare,require,WAIT,dump,
)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def measure(docs,assets,out,reference):
    stages=defaultdict(list)
    passes=[]
    original_browser=ReplayBrowser.__call__
    original_get=RenderBudget.get
    original_finish=Crawl.finish
    original_reserve=Crawl.reserve_render_request
    original_finish_asset=Crawl.finish_render_request
    substage=defaultdict(list)
    def browser(self,payload,timeout):
        t=time.perf_counter()
        try:
            return original_browser(self,payload,timeout)
        finally:
            elapsed=time.perf_counter()-t
            stages["browser_roundtrip"].append(elapsed)
            passes.append({"url":payload["document"]["url"],"assets":len(payload.get("assets",[])),
                           "seconds":elapsed,"configured_wait_seconds":payload["wait_seconds"]})
    def get(self,*args,**kwargs):
        t=time.perf_counter()
        try:return original_get(self,*args,**kwargs)
        finally:stages["dependency_reserve_fetch_commit"].append(time.perf_counter()-t)
    def finish(self,*args,**kwargs):
        t=time.perf_counter()
        try:return original_finish(self,*args,**kwargs)
        finally:stages["observation_parse_and_commit"].append(time.perf_counter()-t)
    def reserve(self,*args,**kwargs):
        t=time.perf_counter()
        try:return original_reserve(self,*args,**kwargs)
        finally:substage["reserve"].append(time.perf_counter()-t)
    def finish_asset(self,*args,**kwargs):
        t=time.perf_counter()
        try:return original_finish_asset(self,*args,**kwargs)
        finally:substage["finish"].append(time.perf_counter()-t)
    start=time.perf_counter()
    cpu=time.process_time()
    with patch.object(ReplayBrowser,"__call__",browser),patch.object(RenderBudget,"get",get),patch.object(Crawl,"finish",finish),patch.object(Crawl,"reserve_render_request",reserve),patch.object(Crawl,"finish_render_request",finish_asset):
        report,timing=production(docs,assets,out)
    elapsed=time.perf_counter()-start
    parent_cpu=time.process_time()-cpu
    rows,comparisons=compare(docs,reference,report)
    require(comparisons["native_verified"]==len(docs),"unverified native capture")
    require(comparisons["reference_verified"]==len(docs),"unverified reference")
    require(all(comparisons["field_counts"].get(f+":match")==len(docs) for f in
                ("titles","h1","descriptions","meta_robots","canonicals","links")),"comparison mismatch")
    require(comparisons["render_status"]=={"partial":len(docs)},"coverage changed from verified pilot")
    require(all(sum(1 for p in passes if p["url"]==u)==3 for u in docs),"unexpected replay count")
    measured={k:{"calls":len(v),"seconds":round(sum(v),6),
                 "median_ms":round(statistics.median(v)*1000,3),
                 "max_ms":round(max(v)*1000,3)} for k,v in stages.items()}
    other=elapsed-sum(sum(v) for v in stages.values())
    require(other>=0,"overlapping timer stages")
    result={"engine":VERSION,"scope":"single native isolated List invocation; mock offline fetch, no live latency; wall timers and parent CPU only",
            "sample":len(docs),"elapsed_seconds":round(elapsed,6),"parent_cpu_seconds":round(parent_cpu,6),
            "stages":measured,"other_seconds":round(other,6),
            "nested_dependency_stages":{k:{"calls":len(v),"seconds":round(sum(v),6)} for k,v in substage.items()},
            "browser_passes":len(passes),"configured_wait_seconds_sum":round(sum(p["configured_wait_seconds"] for p in passes),6),
            "configured_wait_is_measured":False,
            "pass_asset_histogram":dict(Counter(p["assets"] for p in passes)),
            "asset_observations":sum(x["kind"]=="render_asset" for x in report["render_requests"]),
            "distinct_asset_addresses":len({x["url"] for x in report["render_requests"] if x["kind"]=="render_asset"}),
            "production":timing,"comparison":comparisons}
    dump(out/"rows.json",rows);dump(out/"passes.json",passes);dump(out/"summary.json",result)
    print(json.dumps(result,ensure_ascii=True),flush=True)
    print("summary_sha256",digest(out/"summary.json"),flush=True)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",type=Path,required=True);p.add_argument("--assets",type=Path,required=True)
    p.add_argument("--asset-sha256",required=True);p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--wait-seconds",type=float,default=1.2)
    a=p.parse_args()
    if not 0<=a.wait_seconds<=10:p.error("wait out of bounds")
    docs=documents(a.corpus);assets,_=load_assets(a.assets,a.asset_sha256)
    reference=json.loads(a.reference.read_text(encoding="utf-8"))
    require(set(reference)==set(docs),"reference identity mismatch")
    a.output.mkdir(parents=True,exist_ok=False)
    with patch.object(lab,"WAIT",a.wait_seconds):
        measure(docs,assets,a.output,reference)
if __name__=="__main__":main()
