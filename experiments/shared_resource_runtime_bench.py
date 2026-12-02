"""ABBA actual four-consumer runtime versus accepted dev.25 resource pass.

Use the pinned 16-document populations. Fresh process per trial, resource
extraction enabled, identical full observations. No concurrent corpus
workers, network access or durable scheduler speed claim.
"""
from __future__ import annotations
import argparse,json,sys,time,subprocess
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path
from statistics import median
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crawler
from crawler import Claim,inspect_response
from experiments.shared_html_runtime_bench import load,LIMIT,sha
from experiments.analytics_bench import peak_rss

def worker(root,kind,mode):
    docs=load(root,kind)
    receipts=[];elapsed=cpu=0.0
    toggle=patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources) if mode=="separate" else nullcontext()
    with toggle:
        for i,(u,response) in enumerate(docs):
            t=time.perf_counter();c=time.process_time()
            o=inspect_response(Claim(i+1,"page",u,1,"bench"),response,True,max_document_bytes=LIMIT)
            elapsed+=time.perf_counter()-t;cpu+=time.process_time()-c
            if o.reason!="html":raise ValueError("unexpected HTML result")
            receipts.append(sha(json.dumps(asdict(o),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()))
            del o
    return {"mode":mode,"seconds":round(elapsed,6),"cpu_seconds":round(cpu,6),
            "peak_rss_bytes":peak_rss(),"evidence_sha256":sha("".join(receipts).encode())}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--worker",choices=("separate","shared"))
    p.add_argument("--corpus",choices=("specsqa","woocommerce"),default="specsqa")
    a=p.parse_args()
    if a.worker:print(json.dumps(worker(a.root,a.corpus,a.worker)),flush=True);return
    if a.output is None:p.error("output required")
    if a.output.exists():p.error("fresh output required")
    cases=[]
    for kind in ("specsqa","woocommerce"):
        trials=[]
        for mode in ("separate","shared","shared","separate"):
            cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--root",str(a.root),
                 "--worker",mode,"--corpus",kind]
            c=subprocess.run(cmd,capture_output=True,text=True,timeout=120,check=True)
            trials.append(json.loads(c.stdout))
        if len({r["evidence_sha256"] for r in trials})!=1:raise ValueError("full observation mismatch")
        b=median(r["seconds"] for r in trials if r["mode"]=="separate")
        n=median(r["seconds"] for r in trials if r["mode"]=="shared")
        row={"corpus":kind,"documents":16,"baseline_seconds":round(b,6),"shared_seconds":round(n,6),
             "reduction_percent":round(100*(1-n/b),2),
             "baseline_peak_rss_bytes":max(r["peak_rss_bytes"] for r in trials if r["mode"]=="separate"),
             "shared_peak_rss_bytes":max(r["peak_rss_bytes"] for r in trials if r["mode"]=="shared"),
             "trials":trials}
        cases.append(row);print(json.dumps({k:v for k,v in row.items() if k!="trials"}),flush=True)
    with a.output.open("x",encoding="utf-8") as f:json.dump({
        "scope":"actual production inspect_response, resources on, no network/SQLite speed claim",
        "python":sys.version.split()[0],"cases":cases},f,indent=2)
if __name__=="__main__":main()
