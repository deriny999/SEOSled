"""Paired end-to-end scheduler/SQLite replay, resource events enabled.

Use verified sealed Samsung DOMs and synthetic local WooCommerce captures.
MockTransport does not connect to either origin. Explicit asset fixture
responses are unavailable (404); no claim of real dependency coverage.
Compare complete saved observations/references and request accounting.
Run with no competing corpus workers; fresh process and DB per trial.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time,subprocess
from contextlib import contextmanager,nullcontext
from collections import Counter
from pathlib import Path
from statistics import median
from unittest.mock import patch
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
import crawler
from crawler import Crawl,Profile,Response,origin
from crawl_runner import run_crawl
from crawl_status import progress_from_db
from http_transport import HttpTransport
from experiments.shared_html_runtime_bench import load,LIMIT,sha
from experiments.specsqa_runtime_profile import MeasuredCrawl
from experiments.specsqa_durable_review import BodyStream
from experiments.analytics_bench import peak_rss
from url_resolution import normalize_retrieval_url

class Resolver:
    def __init__(self,host,port):self.host=host;self.port=port
    def resolve(self,host,port):
        if (host,port)!=(self.host,self.port):raise OSError("outside fixture scope")
        return ("8.8.8.8",)

def stable(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def worker(root,kind,mode,database):
    rows=load(root,kind)
    docs={normalize_retrieval_url(u):r for u,r in rows}
    if len(docs)!=16:raise ValueError("fixture identity")
    seed=next(iter(docs));scheme,host,port=origin(seed)
    # The WooCommerce capture origin is loopback. Use a strict injected
    # sealed-response adapter for that corpus, not a production private-IP
    # exemption. Samsung exercises the real transport with MockTransport.
    robots=f"{scheme}://{urlsplit(seed).netloc}/robots.txt"
    profile=Profile(seed,entry_urls=tuple(docs),mode="list",request_interval=0,
                    max_attempts=1,max_discovered=1500,max_document_bytes=LIMIT,
                    max_assets=100,resources=True,canonical_targets=False,probe_sitemap=False)
    calls=Counter()
    def response_for(kind,url):
        if origin(url)!=origin(seed):raise ValueError("outside fixture origin")
        calls[(kind,url)]+=1
        if calls[(kind,url)]!=1:raise ValueError("unexpected duplicate request")
        if kind=="robots" and url==robots:return Response(404,b"")
        if kind=="page" and url in docs:return docs[url]
        if kind=="asset":return Response(404,b"",{"content-type":"text/plain"})
        raise ValueError("unexpected fixture request")
    @contextmanager
    def transport():
        if kind=="woocommerce":
            def fetch(c,**kw):return response_for(c.kind,c.url)
            yield fetch
            return
        mapping={httpx.URL(u).raw_path:u for u in docs}
        mapping[b"/robots.txt"]=robots
        def handler(req):
            if (req.method!="GET" or req.url.host!="8.8.8.8" or req.headers.get("host")!=host
                    or req.extensions.get("sni_hostname")!=host):
                raise ValueError("fixture authority")
            path=req.url.raw_path
            if path in mapping:
                url=mapping[path];taskkind="robots" if url==robots else "page"
            else:
                url=f"{scheme}://{host}"+path.decode("ascii");taskkind="asset"
            r=response_for(taskkind,url)
            return httpx.Response(r.status,headers=dict(r.headers),stream=BodyStream(r.body))
        with HttpTransport(seed,resolver=Resolver(host,port),transport=httpx.MockTransport(handler),
                           max_response_bytes=LIMIT,reuse_responses=False) as t:
            yield t
    toggle=patch.object(crawler,"_inspect_html_with_resources",crawler._inspect_html_with_separate_resources) if mode=="separate" else nullcontext()
    if database.exists():raise ValueError("fresh DB required")
    with toggle,transport() as fetch,MeasuredCrawl(database,profile) as c:
        start=time.perf_counter();cpu=time.process_time()
        result=run_crawl(c,fetch,max_requests=117,deadline=time.monotonic()+180)
        elapsed=time.perf_counter()-start;cpu_elapsed=time.process_time()-cpu
        progress=progress_from_db(c.db);report=c.report()
        if c.db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or c.db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("database integrity")
        pages=[t for t in report["tasks"] if t["kind"]=="page"]
        if len(pages)!=16 or any(t["state"]!="done" or t["reason"]!="html" for t in pages):
            raise ValueError("incomplete page population")
        if progress["counts"]["leased"] or result.network_attempts!=sum(calls.values()):
            raise ValueError("attempt/reservation reconciliation")
        for t in report["tasks"]:
            t["observation"].get("fetch_evidence",{}).pop("observed_at",None)
        evidence={k:report[k] for k in ("tasks","links","counts","coverage","complete","sitemap_gaps")}
        evidence["calls"]=sorted((k,u,n) for (k,u),n in calls.items())
        timing={k:{"calls":len(v),"wall_seconds":round(sum(x[0] for x in v),6),"cpu_seconds":round(sum(x[1] for x in v),6)}
                for k,v in c.times.items()}
        return {"mode":mode,"corpus":kind,"seconds":round(elapsed,6),"cpu_seconds":round(cpu_elapsed,6),
                "peak_rss_bytes":peak_rss(),"evidence_sha256":stable(evidence),
                "pages":len(pages),"counts":progress["counts"],"deferred":progress["deferred_tasks"],
                "attempts":result.network_attempts,"stop":result.stop_reason,
                "reference_count":len(report["links"]),"timing":timing,
                "calls_by_kind":dict(Counter(k for k,u in calls))}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--worker",choices=("separate","shared"))
    p.add_argument("--corpus",choices=("specsqa","woocommerce"),default="specsqa")
    a=p.parse_args()
    if a.worker:
        print(json.dumps(worker(a.root,a.corpus,a.worker,a.output)),flush=True);return
    a.output.mkdir(parents=True,exist_ok=False)
    cases=[]
    for kind in ("specsqa","woocommerce"):
        trials=[]
        for i,mode in enumerate(("separate","shared","shared","separate")):
            cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--root",str(a.root),
                 "--output",str(a.output/f"{kind}-{i}.sqlite"),"--worker",mode,"--corpus",kind]
            c=subprocess.run(cmd,capture_output=True,text=True,timeout=240)
            if c.returncode:raise RuntimeError(c.stderr[-3000:])
            row=json.loads(c.stdout);trials.append(row)
        if len({r["evidence_sha256"] for r in trials})!=1:raise ValueError("durable evidence mismatch")
        b=median(r["seconds"] for r in trials if r["mode"]=="separate")
        n=median(r["seconds"] for r in trials if r["mode"]=="shared")
        row={"corpus":kind,"baseline_seconds":round(b,6),"shared_seconds":round(n,6),
             "reduction_percent":round(100*(1-n/b),2),"trials":trials}
        cases.append(row);print(json.dumps({k:v for k,v in row.items() if k!="trials"}),flush=True)
    with (a.output/"summary.json").open("x",encoding="utf-8") as f:json.dump({
        "scope":"sealed 16-page per corpus real serial scheduler/durable SQLite; synthetic unavailable assets, not live crawl speed",
        "python":sys.version.split()[0],"cases":cases},f,indent=2)
if __name__=="__main__":main()
