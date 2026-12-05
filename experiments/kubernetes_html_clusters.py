"""Bounded public multilingual documentation cluster capture.

Select twelve deterministic en/de pairs from the verified published maps.
One lane, fresh robots, no redirect following, retry, assets or additional
target discovery. Real response history stays separate from offline replay.
"""
from __future__ import annotations
import argparse
from collections import defaultdict,deque
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.kubernetes_sitemap_hreflang import (
    BASE,ROBOTS,INDEX,CHILDREN,AGENT,TOKEN,reference,require,digest,dump,
)
from experiments.kubernetes_sitemap_hreflang_review import verified

PAIR_COUNT=12
MIN_INTERVAL=5.0
MAX_SECONDS=210
MAX_BODY=2*1024**2
MAX_TOTAL=32*1024**2
HEADERS=("content-type","content-encoding","retry-after","location","link","x-robots-tag")
STATUSES={200,301,302,303,307,308,404,410}


def selection(docs,n=PAIR_COUNT):
    require(1<=n<=PAIR_COUNT,"pair budget")
    en,ea=reference(docs[CHILDREN[0]][0],"urlset")
    de,da=reference(docs[CHILDREN[1]][0],"urlset")
    es,ds=set(en),set(de)
    back={(p,t) for p,l,t in da if l.strip().lower()=="en"}
    groups=defaultdict(list)
    for p,l,t in ea:
        if l.strip().lower()!="de" or p not in es or t not in ds or (t,p) not in back:continue
        a,b=urlsplit(p).path,urlsplit(t).path
        if not a.startswith("/docs/") or not b.startswith("/de/docs/"):continue
        # Published read-only documentation paths; no API/admin endpoints.
        if "%" in a+b or any(s in ("admin","login","search","account","checkout") for s in (a+b).lower().split("/")):continue
        groups[a.split("/")[2] or "root"].append((p,t))
    queues=deque((k,deque(sorted(set(v),key=lambda pair:sha256(("\n".join(pair)).encode()).hexdigest()))) for k,v in sorted(groups.items()))
    pairs=[]
    while queues and len(pairs)<n:
        k,q=queues.popleft();a,b=q.popleft()
        pairs.append({"group":k,"en":a,"de":b})
        if q:queues.append((k,q))
    require(len(pairs)==n and len({p[k] for p in pairs for k in ("en","de")})==2*n,"sample population")
    return pairs


def plan(root,continuation):
    docs,lineage=verified(root,continuation)
    return {"maps":{k:digest(v[0]) for k,v in docs.items()},
            "lineage":lineage,"pairs":selection(docs)}


def atomic(path,value):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w",encoding="utf-8") as f:
        json.dump(value,f,ensure_ascii=True,indent=2)
        f.flush()
        import os
        os.fsync(f.fileno())
    tmp.replace(path)


def capture(root,continuation,out):
    import httpx
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy

    p=plan(root,continuation)
    rows=[r[k] for r in p["pairs"] for k in ("en","de")]
    out.mkdir(parents=True,exist_ok=False)
    (out/"bodies").mkdir()
    m={"agent":AGENT,"plan":p,"attempts":[],"responses":[],"halt":None,"complete":False}
    path=out/"manifest.json"
    atomic(path,m)
    total=0;last=None;interval=MIN_INTERVAL;started=time.monotonic()
    try:
        with httpx.Client(timeout=12,follow_redirects=False,trust_env=False,
                          headers={"User-Agent":AGENT,"Accept-Encoding":"identity"}) as client:
            def get(url,cap):
                nonlocal last,total
                require(url in (ROBOTS,*rows) and url not in m["attempts"] and len(m["attempts"])<len(rows)+1,"request scope")
                if last is not None:time.sleep(max(0,last+interval-time.monotonic()))
                require(time.monotonic()-started<MAX_SECONDS,"collection budget")
                m["attempts"].append(url);atomic(path,m)
                client.cookies.clear()
                try:
                    with client.stream("GET",url) as r:
                        require(str(r.url)==url,"unexpected response address")
                        require(r.headers.get("content-encoding","identity").lower()=="identity","unexpected encoding")
                        h={k:r.headers.get_list(k) for k in HEADERS if k in r.headers}
                        b=bytearray()
                        for chunk in r.iter_bytes(65536):
                            require(len(b)+len(chunk)<=cap and total+len(b)+len(chunk)<=MAX_TOTAL
                                    and time.monotonic()-started<MAX_SECONDS,"response/body budget")
                            b.extend(chunk)
                        b=bytes(b)
                        name=f"bodies/{len(m['responses']):03d}.body"
                        with (out/name).open("xb") as f:
                            f.write(b);f.flush()
                            import os
                            os.fsync(f.fileno())
                        total+=len(b)
                        m["responses"].append({"url":url,"status":r.status_code,"headers":h,
                            "body":name,"bytes":len(b),"sha256":digest(b)})
                        atomic(path,m)
                        require(r.status_code in STATUSES and not h.get("retry-after"),"unaccepted HTTP status "+str(r.status_code))
                        return r.status_code,b,h
                finally:last=time.monotonic()
            status,rb,h=get(ROBOTS,512*1024)
            require(status==200 and h.get("content-type",[""])[0].split(";",1)[0].strip().lower()=="text/plain"
                    and rb.strip(),"unexpected robots response")
            rt=rb.decode("utf-8-sig",errors="strict")
            policy=Protego.parse(rt);native=RobotsPolicy.parse(rt,TOKEN)
            require(INDEX in list(policy.sitemaps),"robots no longer advertises index")
            interval=max(MIN_INTERVAL,float(policy.crawl_delay(TOKEN) or 0))
            require(interval<=10,"robots crawl-delay exceeds budget")
            require(all(policy.can_fetch(u,TOKEN) and native.can_fetch(u) for u in rows),"robots disallow or disagreement")
            for u in rows:
                get(u,MAX_BODY)
                if (len(m["responses"])-1)%6==0:
                    print("observed",len(m["responses"])-1,flush=True)
            m["complete"]=True
    except Exception as exc:m["halt"]=type(exc).__name__+": "+str(exc)[:180]
    finally:
        m.update(bytes=total,interval=interval,seconds=round(time.monotonic()-started,3))
        atomic(path,m)
    print(json.dumps({k:v for k,v in m.items() if k not in ("plan","attempts","responses")} | {"requests":len(m["attempts"]),"observed_pages":len(m["responses"])-1}),flush=True)
    if not m["complete"]:raise SystemExit(1)


def load(root,continuation,captured):
    m=json.loads((captured/"manifest.json").read_text(encoding="utf-8"))
    require(m["agent"]==AGENT and m["plan"]==plan(root,continuation),"capture plan identity")
    rows=[r[k] for r in m["plan"]["pairs"] for k in ("en","de")]
    require(m["attempts"]==[ROBOTS,*rows] and m["attempts"]==[r["url"] for r in m["responses"]]
            and m["complete"] is True and m["halt"] is None,"incomplete capture")
    result={};total=0
    for r in m["responses"]:
        u=r["url"];p=(captured/r["body"]).resolve()
        require(u not in result and p.parent==(captured/"bodies").resolve()
                and p.stat().st_size<=MAX_BODY,"response identity/bound")
        b=p.read_bytes()
        require(len(b)==r["bytes"] and digest(b)==r["sha256"] and r["status"] in STATUSES
                and not r["headers"].get("retry-after"),"response receipt")
        total+=len(b);result[u]=(r["status"],b,r["headers"])
    require(total==m["bytes"] and total<=MAX_TOTAL,"corpus bytes")
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    status,rb,h=result[ROBOTS]
    require(status==200 and h.get("content-type",[""])[0].split(";",1)[0].strip().lower()=="text/plain","robots status")
    rt=rb.decode("utf-8-sig",errors="strict")
    p=Protego.parse(rt);native=RobotsPolicy.parse(rt,TOKEN)
    require(INDEX in list(p.sitemaps) and all(p.can_fetch(u,TOKEN) and native.can_fetch(u) for u in rows)
            and m["interval"]>=max(MIN_INTERVAL,float(p.crawl_delay(TOKEN) or 0)),"robots receipt")
    return m,result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","continuation","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if not a.live:p.error("explicit --live required")
    capture(a.root,a.continuation,a.output)
