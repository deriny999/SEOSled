"""Resumable, bounded GOV.UK P2 collection and offline independent replay.

One request lane, fresh robots each batch, no redirects/retries/assets.
A private SQLite ledger commits each response with its hash. An interrupted
attempt or rate/access/outage halt requires review; never silently re-fetch.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from contextlib import contextmanager, closing
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Crawl, Profile, Response, inspect_response, origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from robots_rfc9309 import RobotsPolicy
from experiments.compare_external import key
from experiments.same_response_review import review
from experiments.scrapy_public_reference import extraction
from experiments.govuk_p2_pilot import SEED, ROBOTS, TOKEN, AGENT, HEADERS, robots_policy
from experiments.govuk_sitemap_inventory import QUOTAS, TARGET, group

INTERVAL=2.5
MAX_BODY=2*1024**2
MAX_CORPUS=1024**3
MAX_BATCH=60
MAX_SECONDS=240
STATUSES={200,301,302,303,307,308,404,410}
SCHEMA="""
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, state TEXT NOT NULL,
 robots_body BLOB, robots_hash TEXT, robots_headers TEXT, halt TEXT,
 requests INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS captures(url TEXT PRIMARY KEY, grp TEXT NOT NULL,
 batch_id INTEGER NOT NULL REFERENCES batches(id), state TEXT NOT NULL,
 status INTEGER, headers TEXT, body BLOB, hash TEXT, reason TEXT);
"""


def digest(b):
    return sha256(b).hexdigest()


def candidates(path,expected):
    from protego import Protego

    if path.stat().st_size>1024**2:
        raise ValueError("candidate size")
    raw=path.read_bytes()
    if digest(raw)!=expected:
        raise ValueError("candidate checksum")
    rows=json.loads(raw)
    if not isinstance(rows,list) or len(rows)!=TARGET:
        raise ValueError("candidate population")
    permissive=Protego.parse("User-agent: *\nDisallow:\n")
    seen=set()
    by=defaultdict(deque)
    for r in rows:
        u,g=r["url"],r["group"]
        if u in seen or g not in QUOTAS or group(u,permissive)!=g:
            raise ValueError("candidate scope or duplication")
        seen.add(u)
        by[g].append(r)
    if Counter(r["group"] for r in rows)!=QUOTAS:
        raise ValueError("candidate quotas")
    ordered=[]
    while by:
        for g in QUOTAS:
            if g in by:
                ordered.append(by[g].popleft())
                if not by[g]:
                    del by[g]
    return ordered


def connect(root,expected,create=False):
    if create:
        root.mkdir(parents=True,exist_ok=True)
    path=root/"capture.sqlite"
    if not create and not path.is_file():
        raise ValueError("capture ledger missing")
    c=sqlite3.connect(path)
    c.row_factory=sqlite3.Row
    try:
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=FULL")
        if create:
            c.executescript(SCHEMA)
            with c:
                c.execute("INSERT OR IGNORE INTO meta VALUES('candidates_sha256',?)",(expected,))
                c.execute("INSERT OR IGNORE INTO meta VALUES('agent',?)",(AGENT,))
        meta=dict(c.execute("SELECT k,v FROM meta"))
        offline=meta.pop("offline_only",None)
        if offline is not None and (offline!="1" or create):
            raise ValueError("derived offline ledger cannot authorize live collection")
        if meta!={"candidates_sha256":expected,"agent":AGENT}:
            raise ValueError("capture identity mismatch")
        if c.execute("PRAGMA quick_check").fetchone()[0]!="ok" or c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("ledger integrity")
        return c
    except BaseException:
        c.close()
        raise


@contextmanager
def collector_lock(root):
    root.mkdir(parents=True,exist_ok=True)
    path=root/"collector.lock"
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    try:
        with os.fdopen(fd,"w") as f:
            f.write(str(os.getpid()))
        yield
    finally:
        path.unlink()


def response(status,headers,body):
    h={k:tuple(v) for k,v in headers.items()}
    if set(h)-set(HEADERS)-{"retry-after"}:
        raise ValueError("unknown retained header")
    return Response(status,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)


def collect(root,rows,expected,limit,*,minimum_interval=None):
    import httpx

    if not 1<=limit<=MAX_BATCH:
        raise ValueError("batch bound")
    if minimum_interval is not None and (type(minimum_interval) not in (int,float)
                                         or not INTERVAL<=minimum_interval<=10):
        raise ValueError("minimum interval bound")
    base_interval=INTERVAL if minimum_interval is None else minimum_interval
    if (root/"OFFLINE_ONLY").exists() or (root/"derivation.json").exists():
        raise ValueError("derived offline ledger cannot authorize live collection")
    scope={r["url"]:r["group"] for r in rows}
    with collector_lock(root), closing(connect(root,expected,True)) as db:
        if db.execute("SELECT 1 FROM batches WHERE state!='done'").fetchone():
            raise ValueError("prior halted/interrupted batch requires review")
        prior=dict(db.execute("SELECT url,grp FROM captures"))
        if any(scope.get(u)!=g for u,g in prior.items()):
            raise ValueError("ledger scope mismatch")
        pending=[r for r in rows if r["url"] not in prior][:limit]
        if not pending:
            return {"remaining":0,"new":0,"complete":True}
        total=db.execute("SELECT coalesce(sum(length(body)),0) FROM captures").fetchone()[0]
        if total>=MAX_CORPUS:
            raise ValueError("corpus budget")
        with db:
            batch=db.execute("INSERT INTO batches(state) VALUES('running')").lastrowid
        started=time.monotonic()
        last=None
        interval=base_interval
        requests=0
        halt=None
        try:
            # Consecutive invocations must honor the prior batch's delay
            # even before the fresh robots response. A conservative new
            # monotonic interval avoids relying on the wall clock or on
            # unverifiable process-to-process timestamps.
            prev=db.execute("SELECT robots_body,robots_hash,robots_headers FROM batches WHERE id<? ORDER BY id DESC LIMIT 1",(batch,)).fetchone()
            if prev is not None:
                b=prev["robots_body"]
                if b is None or digest(b)!=prev["robots_hash"]:
                    raise ValueError("previous robots checksum")
                old_policy,_=robots_policy(response(200,json.loads(prev["robots_headers"]),b))
                interval=max(base_interval,float(old_policy.crawl_delay(TOKEN) or 0))
                if interval>10:
                    raise ValueError("previous robots delay above batch budget")
                last=time.monotonic()
            with httpx.Client(timeout=8,follow_redirects=False,trust_env=False,
                              headers={"User-Agent":AGENT,"Accept-Encoding":"identity"}) as client:
                def get(u,maximum):
                    nonlocal last,requests
                    if u!=ROBOTS and u not in scope:
                        raise ValueError("request scope")
                    if last is not None:
                        time.sleep(max(0,last+interval-time.monotonic()))
                    if time.monotonic()-started>MAX_SECONDS:
                        raise TimeoutError("batch deadline")
                    client.cookies.clear()
                    requests+=1
                    with db:
                        db.execute("UPDATE batches SET requests=? WHERE id=?",(requests,batch))
                    try:
                        with client.stream("GET",u) as r:
                            if str(r.url)!=u or r.headers.get("content-encoding","identity").lower()!="identity":
                                raise ValueError("unexpected address or encoding")
                            b=bytearray()
                            for chunk in r.iter_bytes(65536):
                                if len(b)+len(chunk)>maximum or time.monotonic()-started>MAX_SECONDS:
                                    raise ValueError("body or time bound")
                                b.extend(chunk)
                            h={k:r.headers.get_list(k) for k in (*HEADERS,"retry-after") if k in r.headers}
                            return r.status_code,h,bytes(b)
                    finally:
                        last=time.monotonic()
                status,h,b=get(ROBOTS,512*1024)
                with db:
                    db.execute("UPDATE batches SET robots_body=?,robots_hash=?,robots_headers=? WHERE id=?",
                               (b,digest(b),json.dumps(h),batch))
                if h.get("retry-after"):
                    raise ValueError("robots retry-after")
                policy,rt=robots_policy(response(status,h,b))
                native_policy=RobotsPolicy.parse(rt,TOKEN)
                interval=max(base_interval,float(policy.crawl_delay(TOKEN) or 0))
                if interval>10:
                    raise ValueError("robots delay above batch budget")
                for r in pending:
                    u,g=r["url"],r["group"]
                    permitted=group(u,policy)==g
                    if permitted!=native_policy.can_fetch(u):
                        raise ValueError("robots or scope disagreement")
                    if not permitted:
                        with db:
                            db.execute("INSERT INTO captures(url,grp,batch_id,state,reason) VALUES(?,?,?,'blocked','robots')",(u,g,batch))
                        continue
                    if total>=MAX_CORPUS or time.monotonic()-started>MAX_SECONDS:
                        break
                    with db:
                        db.execute("INSERT INTO captures(url,grp,batch_id,state) VALUES(?,?,?,'attempting')",(u,g,batch))
                    status,h,b=get(u,min(MAX_BODY,MAX_CORPUS-total))
                    with db:
                        db.execute("UPDATE captures SET state='observed',status=?,headers=?,body=?,hash=? WHERE url=?",
                                   (status,json.dumps(h),b,digest(b),u))
                    total+=len(b)
                    if status not in STATUSES or h.get("retry-after"):
                        raise ValueError("unexpected access/rate/outage response "+str(status))
                    if (requests-1)%12==0:
                        print("observed in batch",requests-1,flush=True)
        except Exception as e:
            halt=type(e).__name__+": "+str(e)[:160]
        with db:
            db.execute("UPDATE batches SET state=?,halt=? WHERE id=?",
                       ("halt" if halt else "done",halt,batch))
        n=db.execute("SELECT count(*) FROM captures").fetchone()[0]
        result={"batch":batch,"new":n-len(prior),"total":n,"remaining":len(rows)-n,
                "requests":requests,"halt":halt,"seconds":round(time.monotonic()-started,3)}
        print(json.dumps(result),flush=True)
        if halt:
            raise SystemExit(2)
        return result


def replay(root,out,rows,expected):
    from scrapy.http import HtmlResponse

    scope={r["url"]:r["group"] for r in rows}
    out.mkdir(parents=True,exist_ok=False)
    totals=Counter()
    first=Counter()
    families=Counter()
    stored_families=Counter()
    stored_first=Counter()
    content=Counter()
    group_stats=defaultdict(Counter)
    statuses=Counter()
    differences=[]
    with closing(connect(root,expected)) as db:
        for batch in db.execute("SELECT * FROM batches ORDER BY id"):
            if batch["state"]!="done":
                raise ValueError("halted/interrupted batch not accepted")
            rb=batch["robots_body"]
            if rb is None or digest(rb)!=batch["robots_hash"]:
                raise ValueError("robots checksum")
            robots=response(200,json.loads(batch["robots_headers"]),rb)
            policy,rt=robots_policy(robots)
            native_policy=RobotsPolicy.parse(rt,TOKEN)
            capture={}
            tasks,edges,independent=[],[],[]
            batch_rows=db.execute("SELECT * FROM captures WHERE batch_id=? ORDER BY rowid",(batch["id"],)).fetchall()
            batch_urls=[]
            for i,r in enumerate(batch_rows,1):
                u,g=r["url"],r["grp"]
                if scope.get(u)!=g or r["state"] not in ("observed","blocked"):
                    raise ValueError("unexpected ledger row")
                batch_urls.append(u)
                group_stats[g]["selected"]+=1
                permitted=policy.can_fetch(u,TOKEN)
                if permitted!=native_policy.can_fetch(u) or permitted!=(r["state"]=="observed"):
                    raise ValueError("robots discrepancy")
                if not permitted:
                    totals["blocked"]+=1
                    group_stats[g]["blocked"]+=1
                    continue
                b=r["body"]
                if b is None or len(b)>MAX_BODY or digest(b)!=r["hash"]:
                    raise ValueError("body checksum")
                h=json.loads(r["headers"])
                if r["status"] not in STATUSES or h.get("retry-after"):
                    raise ValueError("unaccepted response")
                rr=response(r["status"],h,b)
                capture[u]=rr
                statuses[str(rr.status)]+=1
                group_stats[g]["observed"]+=1
                obs=inspect_response(Claim(i,"page",u,1,"govuk"),rr)
                row,fields=extraction(HtmlResponse(url=u,status=rr.status,body=b,headers=dict(rr.header_lines)))
                row.update(state="observed",independent_fields=fields)
                independent.append(row)
                tasks.append({"url":u,"kind":"page","state":obs.state,"reason":obs.reason,
                              "http_status":rr.status,"observation":obs.data})
                edges.extend({"source":u,"source_kind":"page","relation":x.relation,
                              "target":x.target,"raw":x.raw,"in_scope":origin(x.target)==origin(SEED)}
                             for x in obs.references)
            if batch["requests"]!=len(capture)+1:
                raise ValueError("request accounting")
            totals["requests"]+=batch["requests"]
            totals["observed"]+=len(capture)
            if not capture:
                continue
            urls=tuple(capture)
            html=tuple(t["url"] for t in tasks if t["http_status"]==200 and t["reason"]=="html")
            totals["html"]+=len(html)
            profile=Profile(SEED,product_token=TOKEN,mode="list",entry_urls=html or urls[:1],
                            resources=False,canonical_targets=False,probe_sitemap=False,
                            request_interval=0,max_attempts=1,max_discovered=10000,lease_seconds=90)
            direct=review({"profile":asdict(profile),"rendering":"static_html","tasks":tasks,"links":edges},
                          {"rows":independent},urls)
            if direct["population"]!={"shared":len(urls)}:
                raise ValueError("direct comparison population")
            for k,states in direct["field_counts"].items():
                for state,n in states.items():
                    first[k+":"+state]+=n
            for row in direct["rows"]:
                for k,v in row.get("fields",{}).items():
                    if v["state"]=="different":
                        differences.append({"phase":"direct_first","url":row["url"],"field":k,**v})
            families.update(direct["all_value_counts"])
            differences.extend({"phase":"direct",**d} for d in direct["all_value_differences"])
            write_json(out/f"direct-{batch['id']}.json",direct)
            if not html:
                continue
            calls=[]
            def offline(claim,**kwargs):
                if claim.url not in (ROBOTS,*html):
                    raise ValueError("unexpected replay request")
                calls.append(claim.url)
                return robots if claim.url==ROBOTS else capture[claim.url]
            vt=[1000.]
            def clock():
                return vt[0]
            def wait(seconds):
                vt[0]+=seconds
            with Crawl(out/f"crawl-{batch['id']}.sqlite",profile) as crawl:
                run=run_crawl(crawl,offline,max_requests=len(html)+1,deadline=clock()+3600,
                              wall_clock=clock,monotonic_clock=clock,wait=wait)
                snap=crawl.report()
                if crawl.db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or crawl.db.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("replay database integrity")
            saved={t["url"]:t for t in snap["tasks"] if t["kind"]=="page"}
            if set(saved)!=set(html) or any(t["reason"]!="html" for t in saved.values()) or Counter(calls)!=Counter((ROBOTS,*html)):
                raise ValueError("durable replay coverage")
            hrows=[r for r in independent if r["address"] in saved]
            cmp=review(snap,{"rows":hrows},html)
            if cmp["population"]!={"shared":len(html)}:
                raise ValueError("stored comparison population")
            for k,states in cmp["field_counts"].items():
                for state,n in states.items():
                    stored_first[k+":"+state]+=n
            for row in cmp["rows"]:
                for k,v in row.get("fields",{}).items():
                    if v["state"]=="different":
                        differences.append({"phase":"stored_first","url":row["url"],"field":k,**v})
            stored_families.update(cmp["all_value_counts"])
            differences.extend({"phase":"stored",**d} for d in cmp["all_value_differences"])
            write_json(out/f"stored-{batch['id']}.json",cmp)
            # Exact internal occurrence multisets, not merely equal totals.
            by=defaultdict(Counter)
            for x in snap["links"]:
                if x["relation"]=="link" and origin(x["target"])==origin(SEED):
                    by[x["source"]][key(x["target"])]+=1
            for r in hrows:
                u=r["address"]
                expected_links=Counter(key(v) for v in r["independent_fields"]["links"] if origin(v)==origin(SEED))
                actual=by[u]
                totals["native_links"]+=sum(actual.values())
                totals["reference_links"]+=sum(expected_links.values())
                totals["link_match_pages"]+=actual==expected_links
                group_stats[scope[u]]["html"]+=1
                # Extended independent content projections have explicit UTF-8
                # scope, and are compared against actual saved observations.
                from experiments.wcxb_review import independent as content_reference
                rr=capture[u]
                mime=rr.headers.get("content-type","").lower().replace(" ","")
                if "charset=utf-8" in mime:
                    try:
                        rr.body.decode("utf-8",errors="strict")
                    except UnicodeDecodeError:
                        content["unavailable_document"]+=1
                    else:
                        ref=content_reference(u,rr.body)
                        c=saved[u]["observation"]["content"]
                        native={"h2_count":c["h2"]["count"],
                                "image_count":c["images"]["count"],
                                "image_alt_missing":c["images"]["alt_missing"],
                                "word_count":c["text"]["word_count"],
                                "content_source":c["text"]["source"],
                                "text_sha256":c["text"]["fingerprint_sha256"]}
                        content["compared_documents"]+=1
                        for field,value in native.items():
                            right=ref[field]
                            state="unavailable" if value is None or right is None else "match" if value==right else "different"
                            content[field+":"+state]+=1
                            if state=="different":
                                differences.append({"phase":"stored_content","url":u,"field":field,
                                                    "seosled":value,"reference":right})
                else:
                    content["unavailable_document"]+=1
                if actual!=expected_links:
                    differences.append({"phase":"stored_links","url":u,"missing":sum((expected_links-actual).values()),"extra":sum((actual-expected_links).values())})
            totals["saved"]+=len(saved)
            totals["fixture_attempts"]+=len(calls)
            totals["accepted_batches"]+=1
    result={"engine":VERSION,"candidates_sha256":expected,"candidate_count":len(rows),
            "totals":dict(totals),"statuses":dict(statuses),"first_fields":dict(first),
            "direct_families":dict(families),"stored_families":dict(stored_families),
            "stored_first_fields":dict(stored_first),"content_fields":dict(content),
            "groups":{g:dict(v) for g,v in group_stats.items()},
            "differences":len(differences),"remaining":len(rows)-totals["observed"]-totals["blocked"],
            "live_replay_requests":0}
    write_json(out/"differences.json",differences)
    write_json(out/"summary.json",result)
    print(json.dumps(result),flush=True)
    return result


def write_json(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=True),encoding="utf-8")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("collect","replay"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--limit",type=int,default=36)
    p.add_argument("--output",type=Path)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    rows=candidates(a.candidates,a.sha256)
    if a.mode=="collect":
        if not a.live:
            p.error("collection requires --live")
        collect(a.root,rows,a.sha256,a.limit)
    else:
        if not a.output:
            p.error("replay requires --output")
        replay(a.root,a.output,rows,a.sha256)


if __name__=="__main__":
    main()
