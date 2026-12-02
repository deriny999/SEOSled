"""Bounded durable List replay of the verified SpecsQA pilot DOMs.

No live network. HTTP status, UTF-8 MIME, robots 404 and request pacing
are synthetic fixtures, not observations of the original store. Raw
database and snapshots stay local, as required for the CC BY-ND corpus.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl, Profile
from url_resolution import normalize_retrieval_url
from crawler_cli import VERSION
from crawl_runner import run_crawl
from http_transport import HttpTransport
from audit import audit_report
from findings import collect
from experiments.specsqa_dom_review import verify_archive, load_manifest, select, members, LIMIT, ARCHIVE_SHA, MANIFEST_SHA
from experiments.wcxb_review import FIELD_NAMES, digest
from experiments.real_docs_archive_review import clean

BASE="https://www.samsung.com/"
MAX_BYTES=256*1024*1024

class FixtureResolver:
    def resolve(self,host,port):
        if host!="www.samsung.com" or port!=443:raise OSError("outside fixture scope")
        # Synthetic public IP only. No connection can occur via MockTransport.
        return ("8.8.8.8",)

class BodyStream(httpx.SyncByteStream):
    def __init__(self,body):self.body=body
    def __iter__(self):yield self.body

def load_pilot(archive,manifest):
    selected=select(load_manifest(manifest),3)
    if len(selected)!=93:raise ValueError("unexpected pilot sample")
    pending={r["member"]:r for r in selected}
    corpus={}
    total=0
    for member,tar in members(archive):
        if member.name not in pending:continue
        row=pending.pop(member.name)
        body=tar.extractfile(member).read(member.size+1)
        if len(body)!=row["size"] or hashlib.sha256(body).hexdigest()!=row["sha256"]:
            raise ValueError("member identity")
        total+=len(body)
        if total>MAX_BYTES:raise ValueError("pilot body budget")
        key=normalize_retrieval_url(row["url"])
        if key in corpus:
            raise ValueError("pilot contains multiple captures for one retrieval URL")
        corpus[key]=(row,body)
        if not pending:break
    if pending or len(corpus)!=93 or total!=156206415:
        raise ValueError("incomplete pilot")
    return corpus

def projection(task,links):
    d=task["observation"];c=d["content"]
    value={k:[clean(x) for x in d[k]] for k in ("titles","descriptions","h1","meta_robots")}
    value.update(html_canonical_raw=[x["raw"] for x in d["canonical_evidence"] if x["source"]=="html" and x["applicable"]],
                 h2_count=c["h2"]["count"],image_count=c["images"]["count"],
                 image_alt_missing=c["images"]["alt_missing"],word_count=c["text"]["word_count"],
                 content_source=c["text"]["source"],text_sha256=c["text"]["fingerprint_sha256"],
                 raw_anchor_occurrences=dict(Counter(x["raw"] for x in links if x["relation"]=="link")))
    if set(value)!=set(FIELD_NAMES):raise ValueError("projection inventory")
    return value

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--pilot-receipts",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    verify_archive(a.archive)
    corpus=load_pilot(a.archive,a.manifest)
    receipts={}
    for line in a.pilot_receipts.read_text(encoding="utf-8").splitlines():
        row=json.loads(line)
        if row["member"] in receipts or "error" in row:raise ValueError("invalid pilot receipt")
        receipts[row["member"]]=row
    if set(receipts)!={r["member"] for r,b in corpus.values()}:
        raise ValueError("receipt inventory")
    a.output.mkdir(parents=True,exist_ok=False)
    calls=[]
    wire_paths={httpx.URL(u).raw_path:u for u in corpus}
    if len(wire_paths)!=len(corpus) or b"/robots.txt" in wire_paths:
        raise ValueError("ambiguous wire identity")
    def handler(request):
        # Production transport connects to the validated numeric address,
        # retaining the original authority in Host and TLS SNI. Match the
        # exact checked raw path, not the numeric connection URL.
        if (request.method!="GET" or request.url.host!="8.8.8.8"
                or request.headers.get("host")!="www.samsung.com"
                or request.extensions.get("sni_hostname")!="www.samsung.com"
                or len(calls)>=94):
            raise AssertionError("fixture scope/budget")
        raw_path=request.url.raw_path
        if raw_path==b"/robots.txt":
            calls.append(BASE+"robots.txt")
            return httpx.Response(404,stream=BodyStream(b""))
        if raw_path not in wire_paths:raise AssertionError("unapproved fixture URL")
        url=wire_paths[raw_path]
        calls.append(url)
        return httpx.Response(200,headers={"content-type":"text/html; charset=utf-8"},stream=BodyStream(corpus[url][1]))
    profile=Profile(next(iter(corpus)),entry_urls=tuple(corpus),mode="list",
                    max_attempts=1,max_discovered=len(corpus)+20,request_interval=0,
                    max_document_bytes=LIMIT,resources=False,probe_sitemap=False,canonical_targets=False)
    start=time.monotonic()
    with HttpTransport(BASE,resolver=FixtureResolver(),transport=httpx.MockTransport(handler),
                       max_response_bytes=LIMIT,reuse_responses=False) as fetch:
        with Crawl(a.output/"crawl.sqlite",profile) as crawl:
            result=run_crawl(crawl,fetch,max_requests=94,deadline=time.monotonic()+240)
            report=crawl.report()
            integrity=crawl.db.execute("PRAGMA quick_check").fetchone()[0]
            fk=len(crawl.db.execute("PRAGMA foreign_key_check").fetchall())
    expected=Counter([BASE+"robots.txt",*corpus])
    if Counter(calls)!=expected or not report["complete"] or integrity!="ok" or fk:
        raise ValueError("fixture replay incomplete or invalid")
    if result.network_attempts!=94 or result.stop_reason not in (None,"request_budget"):
        raise ValueError("unexpected invocation budget")
    pages={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    if set(pages)!=set(corpus) or any(t["reason"]!="html" or t["http_status"]!=200 for t in pages.values()):
        raise ValueError("saved page identity")
    links=defaultdict(list)
    for edge in report["links"]:links[edge["source"]].append(edge)
    counts=Counter();differences=[]
    for url,t in pages.items():
        row=corpus[url][0]
        ref=receipts[row["member"]]
        if ref["sha256"]!=row["sha256"]:raise ValueError("receipt body identity")
        value=projection(t,links[url])
        for field in FIELD_NAMES:
            equal=digest(value[field])==ref["fields"][field]["native_sha256"]
            counts["same" if equal else "different"]+=1
            if not equal:differences.append({"member":row["member"],"field":field})
    if differences:raise ValueError("durable observation differs from prior independent native projection")
    audited=audit_report(report,profile="standard")
    findings=collect(report,audited)
    rules=Counter(row["status"] for row in findings.values())
    summary={"scope":"93 saved-DOM pilot List replay through production MockTransport/scheduler/audit; synthetic HTTP and robots; no site crawl claim",
             "engine":VERSION,"archive_sha256":ARCHIVE_SHA,"manifest_sha256":MANIFEST_SHA,
             "pilot_receipts_sha256":hashlib.sha256(a.pilot_receipts.read_bytes()).hexdigest(),
             "pages":len(pages),"fixture_attempts":len(calls),"complete":report["complete"],
             "sqlite_quick_check":integrity,"foreign_key_errors":fk,"field_checks":dict(counts),
             "link_occurrences":sum(1 for e in report["links"] if e["relation"]=="link"),
             "rules":dict(rules),"rule_rows":len(findings),"seconds":round(time.monotonic()-start,3)}
    with (a.output/"summary.json").open("x",encoding="utf-8") as f:json.dump(summary,f,indent=2)
    print(json.dumps(summary),flush=True)

if __name__=="__main__":main()
