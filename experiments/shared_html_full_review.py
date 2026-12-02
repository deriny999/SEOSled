"""Paired full Observation comparison on sealed large real/synthetic corpora.

No HTTP, browser execution or DB mutation. Bounded process pool, at most
two tasks per worker outstanding. Compare actual production inspect_response
with its unchanged independent-extraction fallback on identical bytes.
Only hashes, counts and differences in field names are recorded.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crawler
from crawler import Claim,Response,inspect_response,origin
from experiments.wcxb_review import items
from experiments.specsqa_dom_review import verify_archive,load_manifest
from experiments.specsqa_scale_review import selected_captures
from experiments.woocommerce_catalogue_acceptance import EXPECTED,load_capture

LIMIT=8*1024**2
HTML={"content-type":"text/html; charset=utf-8"}

def sha(b):return hashlib.sha256(b).hexdigest()

def corpus(root,name):
    if name=="wcxb":
        for _,member,kind,meta,body in items(root/"acceptance-1.0-wcxb"/"corpus.zip"):
            url=meta.get("url")
            try:valid=isinstance(url,str) and origin(url) is not None and len(url)<=8192 and not any(ord(c)<32 for c in url)
            except ValueError:valid=False
            if valid:yield member,url,body,HTML
    elif name=="specsqa":
        verify_archive(root/"specsqa-pinned.tar.xz")
        selected=selected_captures(load_manifest(root/"specsqa-pinned-manifest.json"))
        if len(selected)!=2030:raise ValueError("unexpected retrieval population")
        stage=root/"specsqa-dev22-durable-full"/"bodies"
        for url,row in selected.items():
            path=stage/(row["sha256"]+".html")
            if path.is_symlink() or path.stat().st_size!=row["size"]:raise ValueError("staged member identity")
            body=path.read_bytes()
            if sha(body)!=row["sha256"]:raise ValueError("staged member hash")
            yield row["member"],url,body,HTML
    elif name=="woocommerce":
        folder=root/"woocommerce-full-catalogue-recovery-dev22"/"captures"
        for u in sorted(EXPECTED):
            r,meta=load_capture(folder,u)
            yield u,u,r.body,dict(r.headers)
    else:raise ValueError("unknown corpus")

def compare(job):
    name,url,body,headers=job
    claim=Claim(1,"page",url,1,"paired")
    response=Response(200,body,headers)
    t=time.perf_counter()
    with (patch.object(crawler,"_inspect_html_components",crawler._inspect_html_separate),
          patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources)):
        old=inspect_response(claim,response,True,max_document_bytes=LIMIT)
    baseline=time.perf_counter()-t
    t=time.perf_counter()
    with (patch.object(crawler,"_inspect_html_separate",wraps=crawler._inspect_html_separate) as fallback,
          patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources)):
        new=inspect_response(claim,response,True,max_document_bytes=LIMIT)
    candidate=time.perf_counter()-t
    changed=sorted(k for k in set(old.data)|set(new.data) if old.data.get(k)!=new.data.get(k))
    equal=old==new
    return {"body_sha256":sha(body),"member_sha256":sha(name.encode()),"bytes":len(body),
            "equal":equal,"changed_fields":changed,"references_equal":old.references==new.references,
            "state_equal":(old.state,old.reason)==(new.state,new.reason),
            "reason":new.reason,"fallbacks":fallback.call_count,
            "references":len(new.references),"resource_references":sum(r.relation=="resource" for r in new.references),
            "baseline_seconds":round(baseline,6),"candidate_seconds":round(candidate,6)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--corpus",choices=("wcxb","specsqa","woocommerce"),required=True)
    p.add_argument("--workers",type=int,choices=(1,2,3,4),default=4)
    a=p.parse_args()
    expected={"wcxb":2002,"specsqa":2030,"woocommerce":1050}[a.corpus]
    counts=Counter();elapsed=Counter();changed=Counter();start=time.monotonic()
    a.output.mkdir(parents=True,exist_ok=False)
    with (a.output/"pages.jsonl").open("x",encoding="utf-8") as log,ProcessPoolExecutor(max_workers=a.workers) as pool:
        pending=set()
        def harvest(block=False):
            if not pending:return
            done,_=wait(pending,return_when=FIRST_COMPLETED) if block else ({f for f in pending if f.done()},set())
            for f in done:
                pending.remove(f)
                r=f.result()
                log.write(json.dumps(r,sort_keys=True)+"\n")
                counts["compared"]+=1
                counts["equal" if r["equal"] else "different"]+=1
                counts["html"]+=int(r["reason"]=="html")
                counts["bytes"]+=r["bytes"]
                counts["references"]+=r["references"]
                counts["resource_references"]+=r["resource_references"]
                counts["fallbacks"]+=r["fallbacks"]
                changed.update(r["changed_fields"])
                elapsed["baseline_worker_seconds"]+=r["baseline_seconds"]
                elapsed["candidate_worker_seconds"]+=r["candidate_seconds"]
                if counts["compared"]%100==0 or not r["equal"]:
                    log.flush()
                    print(json.dumps({"compared":counts["compared"],"expected":expected,
                        "different":counts["different"],"fallbacks":counts["fallbacks"],
                        "seconds":round(time.monotonic()-start,3)}),flush=True)
        for job in corpus(a.root,a.corpus):
            pending.add(pool.submit(compare,job))
            while len(pending)>=a.workers*2:harvest(True)
            harvest()
        while pending:harvest(True)
    if counts["compared"]!=expected:raise ValueError("corpus population mismatch")
    result={"scope":"full paired Observation equality, resources enabled; prior sealed bytes, no network; worker timings not a controlled speed benchmark",
            "corpus":a.corpus,"python":sys.version.split()[0],"workers":a.workers,
            "expected":expected,"counts":dict(counts),"changed_fields":dict(changed),
            "worker_times":{k:round(v,3) for k,v in elapsed.items()},
            "elapsed_seconds":round(time.monotonic()-start,3)}
    with (a.output/"summary.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
    if counts["different"] or counts["html"]!=expected:raise SystemExit("paired review requires arbitration")

if __name__=="__main__":main()
