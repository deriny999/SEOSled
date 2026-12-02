"""Measure parse, transport and durable transaction cost on sealed large DOMs.

A separate small List crawl, not the ongoing scale DB. Read exact staged
bodies and verify hashes and saved observations against the accepted full
same-byte comparison. No network, no changes to production runtime.
"""
from __future__ import annotations
import argparse,cProfile,hashlib,json,pstats,sys,time
from collections import Counter,defaultdict
from contextlib import contextmanager
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl,Profile
from crawler_cli import VERSION
from crawl_runner import run_crawl
from http_transport import HttpTransport
from experiments.specsqa_dom_review import load_manifest,verify_archive,LIMIT
from experiments.specsqa_scale_review import (selected_captures,load_receipts,stored_comparison,BASE,
                                               FixtureResolver,BodyStream,sha)

def sample(rows):
    # A deterministic size-spaced selection spanning normal and oversized
    # captures, independent of timings. Avoid repeated retrieval identities.
    groups=[sorted((r for r in rows if predicate(r["size"])),key=lambda r:(r["size"],r["sha256"]))
            for predicate in (lambda n:n<=2*1024**2,lambda n:n>2*1024**2)]
    chosen=[]
    for group,n in zip(groups,(12,4)):
        if len(group)<n:raise ValueError("sample stratum insufficient")
        chosen.extend(group[i*(len(group)-1)//(n-1)] for i in range(n))
    return chosen

class MeasuredCrawl(Crawl):
    def __init__(self,*args,**kwargs):
        self.times=defaultdict(list)
        super().__init__(*args,**kwargs)
        self.times.clear()
    def _prepare_finish(self,*args,**kwargs):
        t=time.perf_counter();cpu=time.process_time()
        try:return super()._prepare_finish(*args,**kwargs)
        finally:self.times["prepare"].append((time.perf_counter()-t,time.process_time()-cpu))
    def _apply_finish(self,*args,**kwargs):
        t=time.perf_counter();cpu=time.process_time()
        try:return super()._apply_finish(*args,**kwargs)
        finally:self.times["apply"].append((time.perf_counter()-t,time.process_time()-cpu))
    @contextmanager
    def _write(self):
        t=time.perf_counter();cpu=time.process_time()
        try:
            with super()._write():yield
        finally:self.times["write_inclusive"].append((time.perf_counter()-t,time.process_time()-cpu))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--full-receipts",type=Path,required=True)
    p.add_argument("--staged",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();verify_archive(a.archive)
    chosen=sample(list(selected_captures(load_manifest(a.manifest)).values()))
    selected={r["url"].split("#",1)[0]:r for r in chosen}
    if len(selected)!=16:raise ValueError("sample URL collision")
    receipts=load_receipts(a.full_receipts)
    bodies={}
    for url,r in selected.items():
        path=a.staged/(r["sha256"]+".html")
        if path.is_symlink() or path.stat().st_size!=r["size"]:raise ValueError("staged member identity")
        b=path.read_bytes()
        if sha(b)!=r["sha256"]:raise ValueError("staged hash mismatch")
        bodies[url]=b
    mapping={httpx.URL(u).raw_path:u for u in selected}
    if len(mapping)!=16:raise ValueError("wire collision")
    a.output.mkdir(parents=True,exist_ok=False)
    results=[]
    for mode in ("timed","cprofile"):
        calls=Counter();fetch_times=[]
        def handler(request):
            if (request.method!="GET" or request.url.host!="8.8.8.8"
                    or request.headers.get("host")!="www.samsung.com"
                    or request.extensions.get("sni_hostname")!="www.samsung.com"):
                raise ValueError("fixture authority")
            if request.url.raw_path==b"/robots.txt":
                calls[BASE+"robots.txt"]+=1
                return httpx.Response(404,stream=BodyStream(b""))
            url=mapping[request.url.raw_path];calls[url]+=1
            return httpx.Response(200,headers={"content-type":"text/html; charset=utf-8"},stream=BodyStream(bodies[url]))
        profile=Profile(next(iter(selected)),entry_urls=tuple(selected),mode="list",request_interval=0,
                        max_attempts=1,max_discovered=40,max_document_bytes=LIMIT)
        with HttpTransport(BASE,resolver=FixtureResolver(),transport=httpx.MockTransport(handler),
                           max_response_bytes=LIMIT,reuse_responses=False) as transport:
            def fetch(claim,**kw):
                start=time.perf_counter();cpu=time.process_time()
                try:return transport(claim,**kw)
                finally:fetch_times.append((time.perf_counter()-start,time.process_time()-cpu))
            with MeasuredCrawl(a.output/(mode+".sqlite"),profile) as c:
                pr=cProfile.Profile()
                t=time.perf_counter();cpu=time.process_time()
                if mode=="cprofile":pr.enable()
                result=run_crawl(c,fetch,max_requests=17,deadline=time.monotonic()+180)
                if mode=="cprofile":pr.disable()
                elapsed=time.perf_counter()-t;cpu_elapsed=time.process_time()-cpu
                fields,edges=stored_comparison(c.db,selected,receipts)
                integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
                fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
                if integrity!="ok" or fk or calls!=Counter([BASE+"robots.txt",*selected]) or result.network_attempts!=17:
                    raise ValueError("profile run identity/integrity")
                timing={k:{"calls":len(v),"wall_seconds":round(sum(x[0] for x in v),4),
                           "cpu_seconds":round(sum(x[1] for x in v),4)}
                        for k,v in {**c.times,"transport":fetch_times}.items()}
                row={"mode":mode,"elapsed":round(elapsed,4),"cpu":round(cpu_elapsed,4),"timing":timing,
                     "fields":fields,"anchors":edges}
                if mode=="cprofile":
                    stats=pstats.Stats(pr)
                    # Emit only function locations and cost, not raw strings
                    # or values from the archived pages.
                    ranked=sorted(stats.stats.items(),key=lambda item:item[1][2],reverse=True)[:20]
                    row["top_self"]=[{"file":Path(f[0]).name,"line":f[1],"function":f[2],
                        "calls":v[1],"self_seconds":round(v[2],5),"cumulative_seconds":round(v[3],5)}
                        for f,v in ranked]
                results.append(row)
                print(json.dumps(row),flush=True)
    if results[0]["fields"]!=results[1]["fields"] or results[0]["anchors"]!=results[1]["anchors"]:
        raise ValueError("profile run evidence mismatch")
    summary={"scope":"16 exact sealed DOMs, local instrumented serial List, not throughput or live-network benchmark; overlapping host workload",
             "engine":VERSION,"pages":len(selected),"bytes":sum(len(x) for x in bodies.values()),"results":results}
    with (a.output/"summary.json").open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)

if __name__=="__main__":main()
