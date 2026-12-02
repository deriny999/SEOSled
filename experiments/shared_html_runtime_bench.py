"""Controlled ABBA benchmark of actual inspect_response on sealed inputs.

Fresh process per trial, same input population and response headers.
Timing excludes fixture I/O and evidence serialization; peak process RSS
includes interpreter, loaded input bytes and verification. No network or
database writes. Run without other corpus workers for useful timings.
"""
from __future__ import annotations
import argparse,hashlib,json,subprocess,sys,time
from dataclasses import asdict
from pathlib import Path
from statistics import median
from unittest.mock import patch
from contextlib import nullcontext
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crawler
from crawler import Claim,Response,inspect_response
from experiments.analytics_bench import peak_rss
from experiments.specsqa_dom_review import verify_archive,load_manifest
from experiments.specsqa_scale_review import selected_captures
from experiments.specsqa_runtime_profile import sample
from experiments.woocommerce_catalogue_acceptance import EXPECTED,load_capture

LIMIT=4*1024**2
def sha(data):return hashlib.sha256(data).hexdigest()

def load(root,kind):
    rows=[]
    if kind=="specsqa":
        verify_archive(root/"specsqa-pinned.tar.xz")
        selected=selected_captures(load_manifest(root/"specsqa-pinned-manifest.json"))
        for r in sample(list(selected.values())):
            path=root/"specsqa-dev22-durable-full"/"bodies"/(r["sha256"]+".html")
            if path.is_symlink() or path.stat().st_size!=r["size"]:raise ValueError("fixture identity")
            b=path.read_bytes()
            if sha(b)!=r["sha256"]:raise ValueError("fixture hash")
            rows.append((r["url"],Response(200,b,{"content-type":"text/html; charset=utf-8"})))
    else:
        folder=root/"woocommerce-full-catalogue-recovery-dev22"/"captures"
        groups=[sorted(u for u in EXPECTED if (int(u.rstrip("/").rsplit("-",1)[1])%10==0)==variable)
                for variable in (False,True)]
        for group,n in zip(groups,(12,4)):
            for i in range(n):
                u=group[i*(len(group)-1)//(n-1)]
                response,_=load_capture(folder,u);rows.append((u,response))
    if len(rows)!=16 or sum(len(r.body) for _,r in rows)>64*1024**2:raise ValueError("fixture budget")
    return rows

def worker(root,kind,mode,resources):
    rows=load(root,kind)
    receipts=[];elapsed=cpu=0.0
    context=(patch.object(crawler,"_inspect_html_components",crawler._inspect_html_separate)
             if mode=="separate" else nullcontext())
    with context, patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources):
        for i,(u,response) in enumerate(rows):
            t=time.perf_counter();c=time.process_time()
            o=inspect_response(Claim(i+1,"page",u,1,"bench"),response,resources,max_document_bytes=LIMIT)
            elapsed+=time.perf_counter()-t;cpu+=time.process_time()-c
            if o.reason!="html":raise ValueError("unexpected HTML result")
            receipts.append(sha(json.dumps(asdict(o),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()))
            del o
    return {"corpus":kind,"mode":mode,"resources":resources,"documents":len(rows),
            "seconds":round(elapsed,6),"cpu_seconds":round(cpu,6),"peak_rss_bytes":peak_rss(),
            "evidence_sha256":sha("".join(receipts).encode())}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--worker",choices=("separate","shared"))
    p.add_argument("--corpus",choices=("specsqa","woocommerce"),default="specsqa")
    p.add_argument("--resources",action="store_true")
    a=p.parse_args()
    if a.worker:
        print(json.dumps(worker(a.root,a.corpus,a.worker,a.resources)),flush=True);return
    if a.output is None:p.error("--output required")
    result=[]
    for kind in ("specsqa","woocommerce"):
        for resources in (False,True):
            trials=[]
            for mode in ("separate","shared","shared","separate"):
                command=[sys.executable,"-B",str(Path(__file__).resolve()),"--root",str(a.root),
                         "--worker",mode,"--corpus",kind]
                if resources:command.append("--resources")
                completed=subprocess.run(command,capture_output=True,text=True,timeout=120,check=True)
                row=json.loads(completed.stdout)
                trials.append(row)
            if len({r["evidence_sha256"] for r in trials})!=1:raise ValueError("trial evidence mismatch")
            left=median(r["seconds"] for r in trials if r["mode"]=="separate")
            right=median(r["seconds"] for r in trials if r["mode"]=="shared")
            row={"corpus":kind,"resources":resources,"documents":16,
                 "separate_median_seconds":round(left,6),"shared_median_seconds":round(right,6),
                 "reduction_percent":round(100*(1-right/left),2),
                 "separate_peak_rss_bytes":max(r["peak_rss_bytes"] for r in trials if r["mode"]=="separate"),
                 "shared_peak_rss_bytes":max(r["peak_rss_bytes"] for r in trials if r["mode"]=="shared"),
                 "trials":trials}
            result.append(row)
            print(json.dumps({k:v for k,v in row.items() if k!="trials"}),flush=True)
    summary={"scope":"actual inspect_response ABBA, fresh process per trial, sealed inputs, no network/SQLite speed claim",
             "python":sys.version.split()[0],"cases":result}
    with a.output.open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)

if __name__=="__main__":main()
