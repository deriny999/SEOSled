"""Measured single-database lane scaling with sealed local commerce HTML.

Run only supported lane counts: static 1/2/4/8, isolated JS 1/2. The
fixture fetcher returns verified bytes without network, so throughput is
local processing/coordination, not a live-site speed ranking. Each case
owns a fresh database. Measure machine-wide available memory (not browser
process RSS). Recompute field, link and professional-rule agreement.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
import ctypes
import hashlib
import json
from pathlib import Path
import sys
from threading import Event,Lock,Thread
from time import monotonic,process_time,sleep
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response,origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from concurrent_runner import run_concurrent
from audit import audit_report
from findings import collect
from experiments.vendure_browser_review import BASE,UA,documents,load_assets,compare,require,dump

FIELDS=("titles","h1","descriptions","meta_robots","canonicals","links")
COUNTS={"static":(1,2,4,8),"javascript":(1,2)}
ASSET_SHA="2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be"
SAMPLE_SHA="2c66929fe4e4b8d4a7ce7c1d4990e89e20214d8defe181560176c526c7a53b4e"

def available_bytes():
    if sys.platform=="win32":
        class MemoryStatus(ctypes.Structure):
            _fields_=[("length",ctypes.c_uint32),("load",ctypes.c_uint32)]+[
                (k,ctypes.c_uint64) for k in ("total_phys","avail_phys","total_page",
                    "avail_page","total_virtual","avail_virtual","avail_extended")]
        m=MemoryStatus();m.length=ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return int(m.avail_phys)
    elif sys.platform.startswith("linux"):
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):return int(line.split()[1])*1024
    return None

@contextmanager
def memory_sample():
    samples=[];stop=Event()
    def sample():
        while not stop.is_set():
            v=available_bytes()
            if v is not None:samples.append(v)
            stop.wait(.25)
    first=available_bytes()
    if first is not None:samples.append(first)
    worker=Thread(target=sample,daemon=True);worker.start()
    try:yield samples
    finally:stop.set();worker.join(timeout=2)

def memory_summary(samples):
    return {"basis":"sampled host-wide available RAM, not per-process memory",
            "samples":len(samples),"initial_available_bytes":samples[0] if samples else None,
            "min_available_bytes":min(samples) if samples else None,
            "max_available_drop_bytes":samples[0]-min(samples) if samples else None}

def stable(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True)

def digest(value):
    return hashlib.sha256(stable(value).encode()).hexdigest()

def projection(report):
    pages={};render={};deps=Counter()
    for task in report["tasks"]:
        if task["kind"]!="page":continue
        u=task["url"];data=task["observation"]
        pages[u]={"state":task["state"],"reason":task["reason"],"status":task["http_status"],
                  "observation":{k:v for k,v in data.items() if k not in {"fetch_evidence","rendering"}}}
        if "rendering" in data:
            r=data["rendering"]
            render[u]={"status":r.get("status"),"basis":r.get("basis"),
                       "initial":r.get("initial"),"capture":r.get("capture"),
                       "passes":r.get("replay_passes"),"events_truncated":r.get("events_truncated"),
                       "blocked":sorted(stable(v) for v in r.get("blocked_resources",[])),
                       "denied":sorted(stable(v) for v in r.get("denied",[])),
                       "errors":sorted(stable(v) for v in r.get("errors",[]))}
    for row in report.get("render_requests",[]):
        deps[stable({k:row[k] for k in ("page_url","url","kind","http_status","error","body_bytes")})]+=1
    audit=collect(report,audit_report(report,profile="standard"))
    rules=sorted(stable({k:r.get(k) for k in ("url","rule_id","status","target","rule_version")})
                 for r in audit.values())
    return {"pages":pages,"render":render,"edges":sorted(stable(v) for v in report["links"]),
            "dependencies":dict(deps),"rules":rules}

def compare_projections(left,right):
    require(set(left["pages"])==set(right["pages"]),"different page identity sets")
    changed=Counter()
    for url,a in left["pages"].items():
        b=right["pages"][url]
        for k in ("state","reason","status"):
            if a[k]!=b[k]:changed[k]+=1
        for k in set(a["observation"])|set(b["observation"]):
            if a["observation"].get(k)!=b["observation"].get(k):changed["observation."+k]+=1
    return {"changed_page_fields":dict(changed),
            "render_evidence_equal":left["render"]==right["render"],
            "link_multisets_equal":left["edges"]==right["edges"],
            "dependency_multisets_equal":left["dependencies"]==right["dependencies"],
            "rule_rows_equal":left["rules"]==right["rules"]}

def run_case(mode,lanes,docs,assets,out,reference,delay):
    out.mkdir(parents=True,exist_ok=False)
    calls=Counter();lock=Lock()
    def fetch(claim,**kw):
        require(origin(claim.url)==origin(BASE),"unexpected off-origin fixture")
        with lock:calls[(claim.kind,claim.url)]+=1
        if delay:sleep(delay)
        if claim.kind=="robots" and claim.url==BASE+"/robots.txt":return Response(404)
        if claim.kind=="page" and claim.url in docs:return docs[claim.url]
        if mode=="javascript" and claim.kind=="render_asset" and claim.url in assets:return assets[claim.url]
        raise AssertionError("unapproved fixture request")
    fetch.user_agent=UA
    @contextmanager
    def factory():yield fetch
    profile=Profile(BASE,mode="list",entry_urls=tuple(docs),product_token="SeoAuditCrawler",
        rendering=mode,render_strategy="full",render_wait=1.2,render_timeout=45,
        render_max_requests=40,request_interval=.005,lease_seconds=90,max_attempts=1,
        max_discovered=len(docs)+20,canonical_targets=False,resources=False,probe_sitemap=False,
        concurrency=lanes)
    started=monotonic();cpu=process_time()
    with memory_sample() as mem:
        with Crawl(out/"crawl.sqlite",profile) as c:
            budget=1+len(docs)*(42 if mode=="javascript" else 2)+20
            limit=monotonic()+600
            result=run_crawl(c,fetch,max_requests=budget,deadline=limit) if lanes==1 else run_concurrent(c,factory,max_requests=budget,deadline=limit)
            report=c.report()
            require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok","SQLite integrity")
            require(not c.db.execute("PRAGMA foreign_key_check").fetchall(),"SQLite FK integrity")
            require(not c.db.execute("SELECT 1 FROM render_request WHERE finished IS NULL LIMIT 1").fetchone(),"unfinished dependency reservation")
            task_count=c.db.execute("SELECT COUNT(*) FROM task").fetchone()[0]
    elapsed=monotonic()-started
    parent_cpu=process_time()-cpu
    require(result.stop_reason is None,"invocation stopped")
    require(task_count==len(docs)+1,"unexpected task population")
    tasks={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    require(set(tasks)==set(docs) and all(t["state"]=="done" for t in tasks.values()),"incomplete page queue")
    require(all(calls[("page",u)]==1 for u in docs) and calls[("robots",BASE+"/robots.txt")]==1,"duplicate/missing page request")
    require(sum(calls.values())==result.network_attempts==1+len(docs)+len(report.get("render_requests",[])),"request accounting")
    if mode=="static":
        require(report["complete"] is True,"static incomplete")
    else:
        rows,comparison=compare(docs,reference,report)
        require(comparison["native_verified"]==len(docs) and comparison["reference_verified"]==len(docs),"unverified DOM")
        require(comparison["render_status"]=={"partial":len(docs)},"changed partial coverage")
        require(all(comparison["field_counts"].get(f+":match")==len(docs) for f in FIELDS),"DOM reference mismatch")
        dump(out/"comparison.json",comparison)
    p=projection(report)
    dump(out/"snapshot.json",report)
    summary={"mode":mode,"lanes":lanes,"pages":len(docs),"seconds":round(elapsed,6),
             "pages_per_second":round(len(docs)/elapsed,6),"parent_cpu_seconds":round(parent_cpu,6),
             "memory":memory_summary(mem),"fixture_delay_seconds":delay,"configured_request_interval":.005,
             "render_wait":1.2 if mode=="javascript" else None,"network_attempts":result.network_attempts,
             "dependency_observations":len(report.get("render_requests",[])),
             "projection_sha256":digest(p),"sqlite_quick_check":"ok","foreign_key_errors":0,
             "complete":report["complete"],"rendering_counts":report.get("rendering_counts",{}),
             "reference_matches":len(docs)*6 if mode=="javascript" else None}
    dump(out/"summary.json",summary);print(json.dumps(summary),flush=True)
    return summary,p

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",choices=COUNTS,required=True)
    p.add_argument("--corpus",type=Path,required=True);p.add_argument("--assets",type=Path)
    p.add_argument("--reference",type=Path);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--delay-seconds",type=float,default=0.)
    a=p.parse_args()
    if not 0<=a.delay_seconds<=.1:p.error("bounded synthetic fixture delay required")
    if a.mode=="javascript":
        if a.assets is None or a.reference is None:p.error("verified assets/reference required")
        docs=documents(a.corpus);assets,_=load_assets(a.assets,ASSET_SHA)
        ref=json.loads(a.reference.read_text(encoding="utf-8"))
        require(set(ref)==set(docs),"reference identities")
    else:
        docs={}
        for i in range(10):
            batch=documents(a.corpus,"scale",SAMPLE_SHA,i)
            require(not set(batch)&set(docs),"duplicate sample batch")
            docs.update(batch)
        require(len(docs)==200,"static sample size");assets={};ref={}
    a.output.mkdir(parents=True,exist_ok=False)
    cases=[];baseline=None
    for lanes in COUNTS[a.mode]:
        s,projection_=run_case(a.mode,lanes,docs,assets,a.output/f"lanes-{lanes}",ref,a.delay_seconds)
        if baseline is None:baseline=projection_
        s["agreement_vs_one_lane"]=compare_projections(baseline,projection_)
        cases.append(s)
        print(json.dumps({"stage":"agreement","lanes":lanes,**s["agreement_vs_one_lane"]}),flush=True)
    result={"engine":VERSION,"scope":"sequential cases, one SQLite per case, identical sealed HTML and offline mock transport; no live network ranking",
            "cases":cases}
    dump(a.output/"summary.json",result)
    print("summary_sha256",hashlib.sha256((a.output/"summary.json").read_bytes()).hexdigest(),flush=True)
if __name__=="__main__":main()
