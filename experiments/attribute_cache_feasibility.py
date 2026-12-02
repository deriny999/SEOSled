"""Uncommitted narrow feasibility review: share only per-event correction."""
import argparse,hashlib,json,sys,time,subprocess
from dataclasses import asdict
from pathlib import Path
from statistics import median
from unittest.mock import patch
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import html_source
from crawler import Claim,inspect_response
from experiments.shared_html_runtime_bench import load,LIMIT,sha
from experiments.analytics_bench import peak_rss
def run(root,kind,mode):
    rows=load(root,kind)
    html_source._SHARE_CORRECTIONS=mode=="cached"
    values=[];elapsed=0
    for i,(u,response) in enumerate(rows):
        t=time.perf_counter()
        o=inspect_response(Claim(i+1,"page",u,1,"bench"),response,True,max_document_bytes=LIMIT)
        elapsed+=time.perf_counter()-t
        if o.reason!="html":raise ValueError("unexpected HTML")
        values.append(sha(json.dumps(asdict(o),sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()))
        del o
    digest=sha("".join(values).encode())
    # Count lexer and decoder calls separately from the timed pass.
    counts=Counter()
    raw=html_source._raw_attributes;decode=html_source.decode_attribute
    def counted_raw(*a,**kw):
        counts["raw_lex"]+=1
        return raw(*a,**kw)
    def counted_decode(*a,**kw):
        counts["decode"]+=1
        return decode(*a,**kw)
    with patch.object(html_source,"_raw_attributes",counted_raw),patch.object(html_source,"decode_attribute",counted_decode):
        for i,(u,response) in enumerate(rows):
            o=inspect_response(Claim(i+1,"page",u,1,"bench"),response,True,max_document_bytes=LIMIT)
            del o
    return {"mode":mode,"corpus":kind,"seconds":round(elapsed,6),"evidence_sha256":digest,"calls":dict(counts),"peak_rss_bytes":peak_rss()}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--worker",choices=("base","cached"))
    p.add_argument("--corpus",choices=("specsqa","woocommerce"),default="specsqa")
    a=p.parse_args()
    if a.worker:print(json.dumps(run(a.root,a.corpus,a.worker)),flush=True);return
    if a.output is None:p.error("output required")
    result=[]
    for kind in ("specsqa","woocommerce"):
        trials=[]
        for mode in ("base","cached","cached","base"):
            c=subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--root",str(a.root),"--worker",mode,"--corpus",kind],
                             capture_output=True,text=True,timeout=120,check=True)
            row=json.loads(c.stdout);trials.append(row)
        if len({r["evidence_sha256"] for r in trials})!=1:raise ValueError("evidence changed")
        base=median(r["seconds"] for r in trials if r["mode"]=="base")
        new=median(r["seconds"] for r in trials if r["mode"]=="cached")
        row={"corpus":kind,"base_seconds":base,"cached_seconds":new,"reduction_percent":round(100*(1-new/base),2),
             "base_calls":trials[0]["calls"],"cached_calls":trials[1]["calls"],"trials":trials}
        result.append(row)
        print(json.dumps({k:v for k,v in row.items() if k!="trials"}),flush=True)
    with a.output.open("x",encoding="utf-8") as f:json.dump({"scope":"local uncommitted feasibility with resources enabled, concurrent host load; no release claim","python":sys.version.split()[0],"cases":result},f,indent=2)
if __name__=="__main__":main()
