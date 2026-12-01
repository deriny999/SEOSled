"""Replay a sealed local commerce source sample into the durable production audit.

Explicit List scope; a synthetic robots 404 permits fixture replay only.
This does not measure live robots acquisition, SSRF policy, full-site
coverage or search-engine indexing. No actual network calls.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response,origin
from crawl_runner import run_crawl
from audit import audit_report
from findings import collect
from crawler_cli import VERSION

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--manifest-sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    raw=(a.corpus/"manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=a.manifest_sha256:raise ValueError("manifest hash mismatch")
    m=json.loads(raw);base=m["origin"];parts=urlsplit(base)
    if not m["completed"] or parts.scheme!="http" or parts.hostname!="127.0.0.1" or not parts.port:
        raise ValueError("expected completed loopback fixture")
    if not 1<=len(m["responses"])<=5000:raise ValueError("unsupported sample size")
    corpus={};total=0
    for r in m["responses"]:
        u=r["url"]
        if origin(u)!=origin(base) or u in corpus or r["status"]!=200:
            raise ValueError("unexpected URL or response status")
        path=(a.corpus/r["body"]).resolve()
        if path.parent!=(a.corpus/"bodies").resolve() or path.stat().st_size>2*1024*1024:
            raise ValueError("unsafe body path or size")
        b=path.read_bytes();total+=len(b)
        if len(b)!=r["bytes"] or hashlib.sha256(b).hexdigest()!=r["sha256"]:
            raise ValueError("body hash mismatch")
        if total>768*1024*1024:raise ValueError("corpus budget")
        h={k:tuple(v) for k,v in r["headers"].items()}
        corpus[u]=Response(r["status"],b,{k:", ".join(v) for k,v in h.items()},header_lines=h)
    if total!=m["bytes"]:raise ValueError("corpus byte count mismatch")
    a.output.mkdir(parents=True,exist_ok=False)
    calls=[]
    def fetch(c,**kw):
        calls.append(c.url)
        if c.kind=="robots":
            if c.url!=base.rstrip("/")+"/robots.txt":raise ValueError("unexpected robots request")
            return Response(404)
        return corpus[c.url]
    with Crawl(a.output/"crawl.sqlite",Profile(base,entry_urls=tuple(corpus),mode="list",request_interval=0,
            max_attempts=1,max_discovered=len(corpus)+20)) as c:
        result=run_crawl(c,fetch,max_requests=len(corpus)+5,deadline=time.monotonic()+600)
        report=c.report()
        integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
        foreign_keys=c.db.execute("PRAGMA foreign_key_check").fetchall()
    if integrity!="ok" or foreign_keys or result.stop_reason or not report["complete"] or len(calls)!=len(corpus)+1:
        raise RuntimeError("replay did not finish in its declared scope")
    audited=audit_report(report,profile="standard");rows=collect(report,audited)
    selected=("http.page","http.soft404_candidate","index.noindex","meta.h1.missing","canonical.missing",
              "canonical.invalid","canonical.conflict","canonical.target")
    checks={rid:dict(Counter(r["status"] for r in rows.values() if r["rule_id"]==rid)) for rid in selected}
    missing=[{"url":r["url"],"rule":r["rule_id"],"status":r["status"],"target":r.get("target")}
             for r in rows.values() if urlsplit(r["url"]).path.endswith("/product/nonexistent-seosled-fixture")
             and r["rule_id"] in selected]
    summary={"engine":VERSION,"scope":"durable List scheduler and professional audit on sealed source responses; synthetic robots 404",
             "manifest_sha256":a.manifest_sha256,"pages":len(corpus),"fixture_attempts":len(calls),
             "complete":report["complete"],"stop":result.stop_reason,"quick_check":integrity,
             "foreign_key_errors":len(foreign_keys),"rule_states":checks,"missing_product_findings":missing}
    (a.output/"summary.json").write_text(json.dumps(summary,ensure_ascii=True,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in summary.items() if k!="missing_product_findings"}),flush=True)

if __name__=="__main__":main()
