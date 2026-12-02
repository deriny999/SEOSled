"""Durable full-retrieval List replay of the sealed SpecsQA DOM corpus.

Prefer an original fragment-free capture per retrieval URL, then choose
the lexicographically first member. The unused captures remain separate
DOM evidence. No origin network calls, no original HTTP status claim.
Bound memory by staging verified immutable bytes in a private directory,
and comparing saved projections one page at a time. No production changes.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import hashlib,json,sys,time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl,Profile
from crawler_cli import VERSION
from crawl_runner import run_crawl
from crawl_status import progress_from_db,open_crawl_readonly
from http_transport import HttpTransport
from url_resolution import normalize_retrieval_url,resolve_reference
from experiments.specsqa_dom_review import verify_archive,load_manifest,members,LIMIT,ARCHIVE_SHA,MANIFEST_SHA
from experiments.specsqa_durable_review import BASE,FixtureResolver,BodyStream,projection
from experiments.wcxb_review import FIELD_NAMES,digest
from workspace_app.graph_studio import graph_studio

N=2030
FULL_RECEIPTS_SHA="d8f34d00653cf79ce9e392e0a90fb298f91372b3001949004c66542813539fdb"
MAX_STAGE=4*1024**3

def sha(data):return hashlib.sha256(data).hexdigest()

def selected_captures(rows):
    grouped=defaultdict(list)
    for row in rows:
        url=normalize_retrieval_url(row["url"])
        if url!=resolve_reference(BASE,url):
            raise ValueError("unexpected retrieval resolution")
        grouped[url].append(row)
    chosen={}
    for url,group in sorted(grouped.items()):
        chosen[url]=min(group,key=lambda r:(r["url"]!=url,r["member"]))
    return chosen

def stage(archive,selected,out):
    out.mkdir()
    wanted={r["member"]:(url,r) for url,r in selected.items()}
    total=0
    for member,tar in members(archive):
        if member.name not in wanted:continue
        url,row=wanted.pop(member.name)
        body=tar.extractfile(member).read(member.size+1)
        if len(body)!=row["size"] or sha(body)!=row["sha256"]:
            raise ValueError("member identity mismatch")
        total+=len(body)
        if total>MAX_STAGE:raise ValueError("stage exceeds budget")
        name=row["sha256"]+".html"
        with (out/name).open("xb") as f:f.write(body)
        if not wanted:break
    if wanted:raise ValueError("missing staged member")
    return total

def load_receipts(path):
    raw=path.read_bytes()
    if len(raw)>32*1024**2 or sha(raw)!=FULL_RECEIPTS_SHA:
        raise ValueError("unexpected full comparison receipts")
    rows={}
    for line in raw.splitlines():
        row=json.loads(line)
        if row["member"] in rows or "error" in row or not all(f["same"] for f in row["fields"].values()):
            raise ValueError("invalid independent comparison row")
        rows[row["member"]]=row
    if len(rows)!=2162:raise ValueError("incomplete comparison receipts")
    return rows

def stored_comparison(db,selected,receipts,require_all=True):
    counts=Counter();edges=Counter()
    rows=db.execute("SELECT id,url,state,reason,http_status,observation FROM task WHERE kind='page' AND state='done' ORDER BY id")
    seen=set()
    for row in rows:
        url=row["url"]
        if url in seen or url not in selected or row["state"]!="done" or row["reason"]!="html" or row["http_status"]!=200:
            raise ValueError("saved page identity")
        seen.add(url)
        chosen=selected[url]
        ref=receipts[chosen["member"]]
        if ref["sha256"]!=chosen["sha256"]:raise ValueError("comparison body mismatch")
        links=[dict(e) for e in db.execute("SELECT relation,raw,target,in_scope FROM edge WHERE source_id=? ORDER BY position",(row["id"],))]
        value=projection({"observation":json.loads(row["observation"])},links)
        for field in FIELD_NAMES:
            if digest(value[field])!=ref["fields"][field]["native_sha256"]:
                raise ValueError("stored field mismatch: "+field+" / "+chosen["member"])
            counts[field]+=1
        anchors=[e for e in links if e["relation"]=="link"]
        if len(anchors)!=ref["anchor_occurrences"] or sum(e["in_scope"] for e in anchors)!=ref["same_origin_occurrences"]:
            raise ValueError("anchor inventory differs")
        edges["anchors"]+=len(anchors)
        edges["same_origin"]+=sum(e["in_scope"] for e in anchors)
        edges["in_sample_target"]+=sum(e["target"] in selected and e["in_scope"] for e in anchors)
    if require_all and seen!=set(selected):raise ValueError("incomplete stored sample")
    if any(counts[k]!=len(seen) for k in FIELD_NAMES):
        raise ValueError("inconsistent stored field denominator")
    return dict(counts),dict(edges)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--full-receipts",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    verify_archive(a.archive)
    rows=load_manifest(a.manifest)
    selected=selected_captures(rows)
    if len(rows)!=2162 or len(selected)!=N:raise ValueError("unexpected population")
    receipts=load_receipts(a.full_receipts)
    a.output.mkdir(parents=True,exist_ok=False)
    start=time.monotonic()
    total=stage(a.archive,selected,a.output/"bodies")
    print(json.dumps({"phase":"staged","pages":N,"bytes":total,"seconds":round(time.monotonic()-start,3)}),flush=True)
    mapping={httpx.URL(url).raw_path:url for url in selected}
    if len(mapping)!=N or b"/robots.txt" in mapping:raise ValueError("wire collision")
    calls=Counter()
    def handler(request):
        if (request.method!="GET" or request.url.host!="8.8.8.8" or request.headers.get("host")!="www.samsung.com"
                or request.extensions.get("sni_hostname")!="www.samsung.com"):
            raise AssertionError("unexpected transport authority")
        path=request.url.raw_path
        if path==b"/robots.txt":
            calls[BASE+"robots.txt"]+=1
            return httpx.Response(404,stream=BodyStream(b""))
        url=mapping[path]
        calls[url]+=1
        if calls[url]!=1:raise ValueError("duplicate request")
        row=selected[url]
        body=(a.output/"bodies"/(row["sha256"]+".html")).read_bytes()
        if len(body)!=row["size"] or sha(body)!=row["sha256"]:raise ValueError("staged body mismatch")
        return httpx.Response(200,headers={"content-type":"text/html; charset=utf-8"},stream=BodyStream(body))
    profile=Profile(next(iter(selected)),entry_urls=tuple(selected),mode="list",request_interval=0,
                    max_attempts=1,max_discovered=N+20,max_document_bytes=LIMIT,
                    resources=False,probe_sitemap=False,canonical_targets=False)
    database=a.output/"crawl.sqlite"
    crawl_start=time.monotonic()
    # Stop after 128 page fetches plus robots, then close/reopen with
    # identical profile. No data deletion or new queue in the second run.
    phases=[]
    for phase,budget in (("checkpoint",129),("resume",N-128)):
        with HttpTransport(BASE,resolver=FixtureResolver(),transport=httpx.MockTransport(handler),
                           max_response_bytes=LIMIT,reuse_responses=False) as fetch:
            with Crawl(database,profile) as c:
                before=progress_from_db(c.db)
                result=run_crawl(c,fetch,max_requests=budget,deadline=time.monotonic()+1200)
                after=progress_from_db(c.db)
                integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
                fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
                phase_row={"phase":phase,"before":before["counts"],"after":after["counts"],
                           "network_attempts":result.network_attempts,"stop":result.stop_reason,
                           "quick_check":integrity,"fk_errors":fk}
                print(json.dumps(phase_row),flush=True)
                phases.append(phase_row)
                if (integrity!="ok" or fk or not 0<result.network_attempts<=budget
                        or after["counts"]["leased"] or after["counts"]["failed"]
                        or result.stop_reason not in (None,"request_budget","time_budget")):
                    raise ValueError("checkpoint integrity or request budget")
        if result.stop_reason=="time_budget":break
    with open_crawl_readonly(database) as db:
        progress=progress_from_db(db)
        complete=progress["queue_drained"]
        saved_calls=Counter(u for u, in db.execute("SELECT url FROM task WHERE state='done'"))
        if (calls!=saved_calls or progress["deferred_tasks"] or progress["discovery_limited"]
                or progress["network_attempts"]!=sum(calls.values())):
            raise ValueError("list replay request reconciliation")
        if complete and calls!=Counter([BASE+"robots.txt",*selected]):raise ValueError("request set mismatch")
        counts,edges=stored_comparison(db,selected,receipts,require_all=complete)
        pages=counts.get("titles",0)
        if pages+1!=progress["counts"]["done"] or (complete and pages!=N):
            raise ValueError("field count mismatch")
        graphs={}
        for limit in ((250,1000,2000,10000) if complete else ()):
            t=time.monotonic()
            r=graph_studio(db,limit=limit,depth=2)
            if (sum(x["pages"] for x in r["clusters"])!=r["sampled_pages"]
                    or sum(x["occurrences"] for x in r["links"])+r["outside_sample_occurrences"]!=r["sampled_occurrences"]
                    or r["total_saved_pages"]!=N):
                raise ValueError("graph projection reconciliation")
            graphs[str(limit)]={k:r[k] for k in ("sampled_pages","sampled_occurrences","edges_truncated","pages_truncated","outside_sample_occurrences")}
            graphs[str(limit)]["seconds"]=round(time.monotonic()-t,3)
    result={"scope":"Full unique-retrieval sealed DOM List replay; synthetic HTTP/robots, no origin network",
            "engine":VERSION,"archive_sha256":ARCHIVE_SHA,"manifest_sha256":MANIFEST_SHA,
            "full_receipts_sha256":FULL_RECEIPTS_SHA,"original_captures":len(rows),"retrieval_urls":N,
            "other_captures":len(rows)-N,"bytes_staged":total,"fixture_attempts":sum(calls.values()),
            "complete":complete,"pages_verified":pages,"pending":progress["counts"]["pending"],
            "phases":phases,"field_checks":counts,"anchor_counts":edges,"graphs":graphs,
            "db_bytes":database.stat().st_size,"seconds":round(time.monotonic()-start,3),
            "crawl_and_verify_seconds":round(time.monotonic()-crawl_start,3)}
    with (a.output/"summary.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)

if __name__=="__main__":main()
