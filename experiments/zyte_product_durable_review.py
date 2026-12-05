"""Actual durable List replay by origin of the sealed Zyte snapshots.

HTTP 200/UTF-8 and robots 404 are synthetic fixture envelopes. Each
original capture retains its independent identity, including query-bearing
addresses. Never fetch an archived link or treat synthetic status as live.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response,origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from url_resolution import normalize_retrieval_url
from experiments.zyte_product_snapshot_review import archive_members,ARCHIVE_SHA,REVISION,HEADERS,require
from experiments.specsqa_durable_review import projection
from experiments.wcxb_review import FIELD_NAMES,digest


def markup_projection(task):
    m=task["observation"]["markup"]
    return {"json_ld":[{k:s[k] for k in ("valid_json","root_kind","types")} for s in m["json_ld"]["scripts"]],
            "hreflang_raw":sorted((l,h,n) for (l,h),n in Counter(
                (r["hreflang"],r["href"]) for r in m["hreflang"] if r["source"]=="html").items())}


def run(archive,review,out):
    summary_raw=(review/"summary.json").read_bytes()
    summary=json.loads(summary_raw)
    require(summary["engine"]==VERSION and summary["revision"]==REVISION
            and summary["archive_sha256"]==ARCHIVE_SHA and summary["different_fields"]==0,"unaccepted source review")
    rows=json.loads((review/"pages.json").read_text(encoding="utf-8"))
    saved={r["id"]:r for r in rows}
    require(len(rows)==len(saved)==140,"source receipt population")
    groups=defaultdict(dict);identities=set()
    for key,u,b in archive_members(archive):
        url=normalize_retrieval_url(u)
        require(url not in identities,"ambiguous normalized retrieval identity")
        identities.add(url)
        require(saved[key]["body_sha256"]==sha256(b).hexdigest() and
                saved[key]["bytes"]==len(b) and all(v["state"]=="match" for v in saved[key]["fields"].values()),
                "reference receipt identity")
        groups[origin(url)][url]=(key,b)
    require(len(groups)==62 and len(identities)==140,"sealed retrieval population")
    out.mkdir(parents=True,exist_ok=False)
    counts=Counter();diffs=[];states=Counter()
    for i,group in enumerate(sorted(groups),1):
        docs=groups[group]
        scheme,host,port=group
        authority=host if port==(443 if scheme=="https" else 80) else host+":"+str(port)
        robots=scheme+"://"+authority+"/robots.txt"
        require(robots not in docs,"page/robots collision")
        calls=Counter()
        def fetch(c,**kw):
            calls[c.url]+=1
            if c.kind=="robots" and c.url==robots:return Response(404)
            require(c.kind=="page" and c.url in docs,"unapproved fixture request")
            return Response(200,docs[c.url][1],HEADERS)
        tick=[1000.]
        def clock():return tick[0]
        def wait(s):tick[0]+=s
        profile=Profile(next(iter(docs)),mode="list",entry_urls=tuple(docs),
                        request_interval=0,max_attempts=1,max_discovered=len(docs)+20,
                        canonical_targets=False,resources=False,probe_sitemap=False)
        with Crawl(out/f"crawl-{i:02d}.sqlite",profile) as c:
            result=run_crawl(c,fetch,max_requests=len(docs)+5,deadline=clock()+3600,
                             wall_clock=clock,monotonic_clock=clock,wait=wait)
            report=c.report()
            require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and
                    not c.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
        pages={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
        require(set(pages)==set(docs) and report["complete"] and not result.stop_reason
                and calls==Counter([robots,*docs]),"durable replay population")
        links=defaultdict(list)
        for e in report["links"]:links[e["source"]].append(e)
        for u,t in pages.items():
            require(t["state"]=="done" and t["reason"]=="html" and t["http_status"]==200,"saved task outcome")
            key=docs[u][0];ref=saved[key]["fields"]
            value=projection(t,links[u])|markup_projection(t)
            require(set(value)==set(ref),"stored field population")
            for name,v in value.items():
                state="match" if digest(v)==ref[name]["reference"] else "different"
                states[name+":"+state]+=1
                if state=="different":diffs.append({"id":key,"field":name})
            counts["pages"]+=1
            counts["anchor_occurrences"]+=sum(e["relation"]=="link" for e in links[u])
            counts["same_origin_occurrences"]+=sum(e["relation"]=="link" and origin(e["target"])==origin(u) for e in links[u])
        counts["databases"]+=1
        counts["fixture_attempts"]+=sum(calls.values())
        counts["edges"]+=len(report["links"])
        if i%10==0:print("origins",i,"pages",counts["pages"],flush=True)
    result={"engine":VERSION,"revision":REVISION,"archive_sha256":ARCHIVE_SHA,
            "source_summary_sha256":sha256(summary_raw).hexdigest(),
            "counts":dict(counts),"field_states":dict(states),"differences":len(diffs),
            "live_requests":0}
    for name,value in (("summary.json",result),("differences.json",diffs)):
        (out/name).write_text(json.dumps(value,indent=2,ensure_ascii=True),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("archive","review","output"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    run(a.archive,a.review,a.output)
