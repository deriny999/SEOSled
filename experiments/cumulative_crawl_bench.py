"""Compare two exact installed engines, dev.22 and dev.26, on sealed inputs.

No live network. The Samsung population is a stratified selection of
unique retrieval captures; WooCommerce is a stratified selection of actual
local HTTP bodies. Synthetic robots/asset 404s; no site completeness or
dependency availability claim. Fresh process and durable SQLite per
trial, ABBA order. Keep captures and per-page evidence private.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time,subprocess
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

COMMITS={"0.6.0-dev.22":"bd31304a59dfefc88a3be7a96a1ac7ed42ae398d",
         "0.6.0-dev.26":"1179abd4f6d6c68640548ffca7c8648d37537e63"}
LIMIT=4*1024**2
def sha(data):return hashlib.sha256(data).hexdigest()
def stable(value):
    return sha(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode())
def write_json(path,value):
    with path.open("x",encoding="utf-8") as f:json.dump(value,f,ensure_ascii=True,indent=2)

def spread(rows,n):
    if len(rows)<n:raise ValueError("insufficient stratum")
    return [rows[i*(len(rows)-1)//(n-1)] for i in range(n)]

def prepare(root,out):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from experiments.specsqa_dom_review import verify_archive,load_manifest,select
    from experiments.specsqa_scale_review import selected_captures
    from experiments.woocommerce_catalogue_acceptance import EXPECTED,load_capture
    verify_archive(root/"specsqa-pinned.tar.xz")
    selected=selected_captures(load_manifest(root/"specsqa-pinned-manifest.json"))
    samsung=select(list(selected.values()),3)
    if not 60<=len(samsung)<=100:raise ValueError("unexpected Samsung selection")
    bodydir=root/"specsqa-dev22-durable-full"/"bodies"
    stages=[]
    for r in samsung:
        p=bodydir/(r["sha256"]+".html")
        if p.is_symlink() or p.stat().st_size!=r["size"]:raise ValueError("body identity")
        body=p.read_bytes()
        if sha(body)!=r["sha256"]:raise ValueError("body hash")
        stages.append(("specsqa",r["url"].split("#",1)[0],body,{"content-type":"text/html; charset=utf-8"}))
    folder=root/"woocommerce-full-catalogue-recovery-dev22"/"captures"
    groups=[sorted(u for u in EXPECTED if (int(u.rstrip("/").rsplit("-",1)[1])%10==0)==variable)
            for variable in (False,True)]
    for group,n in zip(groups,(112,16)):
        for url in spread(group,n):
            r,_=load_capture(folder,url)
            stages.append(("woocommerce",url,r.body,dict(r.headers)))
    if sum(len(r[2]) for r in stages)>256*1024**2:raise ValueError("sample byte budget")
    out.mkdir();(out/"bodies").mkdir();rows=[]
    for i,(kind,url,body,headers) in enumerate(stages):
        name=f"{i:04}.body"
        with (out/"bodies"/name).open("xb") as f:f.write(body)
        rows.append({"corpus":kind,"url":url,"body":name,"size":len(body),"sha256":sha(body),"headers":headers})
    write_json(out/"manifest.json",{"scope":"sealed stratified installed-engine benchmark","rows":rows})
    return {"manifest_sha256":sha((out/"manifest.json").read_bytes()),
            "pages":dict(Counter(r["corpus"] for r in rows)),
            "bytes":sum(r["size"] for r in rows)}

def installed(app,version):
    m=json.loads((app/"release-manifest.json").read_bytes())
    if (m["version"],m["engine_version"],m["commit"])!=(version,version,COMMITS[version]):
        raise ValueError("unexpected installed runtime")
    return m["commit"]

def worker(app,version,fixtures,manifest_sha,kind,database):
    commit=installed(app,version)
    sys.path.insert(0,str(app.resolve()))
    import crawler,crawler_cli,crawl_runner,http_transport,resource_audit
    from crawler import Crawl,Profile,Response,origin
    from crawl_status import progress_from_db
    from crawl_runner import run_crawl
    from http_transport import HttpTransport
    import httpx
    if any(Path(m.__file__).resolve().parent!=app.resolve() for m in (crawler,crawler_cli,crawl_runner,http_transport,resource_audit)):
        raise ValueError("not using installed runtime")
    if crawler_cli.VERSION!=version or sys.version.split()[0]!="3.14.7":raise ValueError("interpreter/engine mismatch")
    raw=(fixtures/"manifest.json").read_bytes()
    if sha(raw)!=manifest_sha:raise ValueError("fixture manifest changed")
    rows=json.loads(raw)["rows"];docs={}
    for r in rows:
        if r["corpus"]!=kind:continue
        p=fixtures/"bodies"/r["body"]
        if p.is_symlink() or p.resolve().parent!=(fixtures/"bodies").resolve() or p.stat().st_size>LIMIT:
            raise ValueError("fixture body path")
        b=p.read_bytes()
        if len(b)!=r["size"] or sha(b)!=r["sha256"]:raise ValueError("body hash")
        if r["url"] in docs:raise ValueError("duplicate URL")
        docs[r["url"]]=Response(200,b,r["headers"])
    seed=next(iter(docs));scheme,host,port=origin(seed)
    if any(origin(u)!=(scheme,host,port) for u in docs):raise ValueError("fixture origin")
    robots=f"{scheme}://{urlsplit(seed).netloc}/robots.txt"
    profile=Profile(seed,entry_urls=tuple(docs),mode="list",request_interval=0,max_attempts=1,
                    max_discovered=10000,max_document_bytes=LIMIT,max_assets=128,resources=True,
                    canonical_targets=False,probe_sitemap=False)
    calls=Counter();active=[None]
    def choose(c):
        if origin(c.url)!=origin(seed):raise ValueError("outside fixture origin")
        calls[(c.kind,c.url)]+=1
        if calls[(c.kind,c.url)]!=1:raise ValueError("duplicate request")
        if c.kind=="robots" and c.url==robots:return Response(404,b"")
        if c.kind=="page" and c.url in docs:return docs[c.url]
        if c.kind=="asset":return Response(404,b"",{"content-type":"text/plain"})
        raise ValueError("unexpected fixture request")
    class Resolver:
        def resolve(self,h,p):
            if (h,p)!=(host,port):raise OSError("outside fixture DNS scope")
            return ("8.8.8.8",)
    class Stream(httpx.SyncByteStream):
        def __init__(self,b):self.b=b
        def __iter__(self):yield self.b
    @contextmanager
    def transport():
        if kind=="woocommerce":
            yield lambda c,**kw:choose(c)
            return
        def handler(req):
            c=active[0]
            if c is None or req.method!="GET" or req.url.host!="8.8.8.8" or req.headers.get("host")!=host or req.extensions.get("sni_hostname")!=host or req.url.raw_path!=httpx.URL(c.url).raw_path:
                raise ValueError("unexpected fixture wire identity")
            r=choose(c)
            return httpx.Response(r.status,headers=dict(r.headers),stream=Stream(r.body))
        with HttpTransport(seed,resolver=Resolver(),transport=httpx.MockTransport(handler),
                           max_response_bytes=LIMIT,reuse_responses=False) as t:
            def fetch(c,**kw):
                active[0]=c
                try:return t(c,**kw)
                finally:active[0]=None
            yield fetch
    if database.exists():raise ValueError("fresh database required")
    with transport() as fetch,Crawl(database,profile) as c:
        start=time.perf_counter();cpu=time.process_time()
        result=run_crawl(c,fetch,max_requests=len(docs)+129,deadline=time.monotonic()+360)
        elapsed=time.perf_counter()-start;cpu_elapsed=time.process_time()-cpu
        progress=progress_from_db(c.db);report=c.report()
        if c.db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or c.db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("SQLite integrity")
        pages=[t for t in report["tasks"] if t["kind"]=="page"]
        if len(pages)!=len(docs) or any(t["state"]!="done" or t["reason"]!="html" for t in pages):
            raise ValueError("incomplete page population")
        if progress["counts"]["leased"] or progress["counts"]["pending"] or progress["counts"]["failed"] or result.network_attempts!=sum(calls.values()):
            raise ValueError("task/reservation/attempt mismatch")
        for t in report["tasks"]:t["observation"].get("fetch_evidence",{}).pop("observed_at",None)
        for t in report["attempts"]:t.pop("timings_ms",None)
        evidence={k:report[k] for k in ("tasks","links","counts","coverage","complete","sitemap_gaps","attempts")}
        evidence["deferred"]=[list(row) for row in c.db.execute("SELECT kind,url FROM deferred_task ORDER BY kind,url")]
        evidence["calls"]=sorted((k,u,n) for (k,u),n in calls.items())
        counts=Counter(e["relation"] for e in report["links"])
        return {"version":version,"commit":commit,"corpus":kind,"pages":len(pages),
                "seconds":round(elapsed,6),"cpu_seconds":round(cpu_elapsed,6),
                "evidence_sha256":stable(evidence),"projection_sha256":{k:stable(v) for k,v in evidence.items()},
                "attempts":result.network_attempts,"calls_by_kind":dict(Counter(k for k,u in calls)),
                "counts":progress["counts"],"deferred":progress["deferred_tasks"],"complete":report["complete"],
                "stop":result.stop_reason,"references":dict(counts),"db_bytes":database.stat().st_size}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--old-install",type=Path)
    p.add_argument("--new-install",type=Path)
    p.add_argument("--worker",choices=tuple(COMMITS))
    p.add_argument("--app",type=Path)
    p.add_argument("--fixtures",type=Path)
    p.add_argument("--manifest-sha")
    p.add_argument("--corpus",choices=("specsqa","woocommerce"))
    a=p.parse_args()
    if a.worker:
        print(json.dumps(worker(a.app,a.worker,a.fixtures,a.manifest_sha,a.corpus,a.output)),flush=True);return
    if not all((a.root,a.old_install,a.new_install)):p.error("fixture root and installed roots required")
    installs={"0.6.0-dev.22":a.old_install,"0.6.0-dev.26":a.new_install}
    for v,path in installs.items():installed(path/"app",v)
    a.output.mkdir(parents=True,exist_ok=False)
    fixtures=a.output/"fixtures";meta=prepare(a.root,fixtures)
    print(json.dumps({"phase":"fixtures",**meta}),flush=True)
    cases=[]
    for kind in ("specsqa","woocommerce"):
        trials=[]
        for i,v in enumerate(("0.6.0-dev.22","0.6.0-dev.26","0.6.0-dev.26","0.6.0-dev.22")):
            path=installs[v]
            cmd=[str(path/"venv"/"Scripts"/"python.exe"),"-B",str(Path(__file__).resolve()),
                 "--worker",v,"--app",str(path/"app"),"--fixtures",str(fixtures),
                 "--manifest-sha",meta["manifest_sha256"],"--corpus",kind,
                 "--output",str(a.output/f"{kind}-{i}.sqlite")]
            r=subprocess.run(cmd,capture_output=True,text=True,timeout=420)
            if r.returncode:raise RuntimeError(r.stderr[-3000:])
            row=json.loads(r.stdout);trials.append(row)
            write_json(a.output/f"{kind}-{i}.json",row)
            print(json.dumps({"phase":"trial","corpus":kind,"version":v,"seconds":row["seconds"],
                              "pages":row["pages"],"attempts":row["attempts"],"evidence_sha256":row["evidence_sha256"]}),flush=True)
        if len({r["evidence_sha256"] for r in trials})!=1:
            changes=[k for k in trials[0]["projection_sha256"] if len({r["projection_sha256"][k] for r in trials})!=1]
            raise ValueError("installed engine evidence differs: "+str(changes))
        b=median(r["seconds"] for r in trials if r["version"]=="0.6.0-dev.22")
        n=median(r["seconds"] for r in trials if r["version"]=="0.6.0-dev.26")
        row={"corpus":kind,"baseline_seconds":round(b,6),"candidate_seconds":round(n,6),
             "reduction_percent":round(100*(1-n/b),2),"trials":trials}
        cases.append(row);print(json.dumps({k:v for k,v in row.items() if k!="trials"}),flush=True)
    write_json(a.output/"summary.json",{"scope":"actual installed dev.22/dev.26 sealed static serial scheduler comparison, not live speed",
        "fixtures":meta,"cases":cases})
if __name__=="__main__":main()
