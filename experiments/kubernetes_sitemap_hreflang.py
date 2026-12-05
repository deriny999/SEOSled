"""Bounded public Kubernetes sitemap capture and independent offline review.

Only robots, declared sitemap index and two advertised language maps.
No HTML page requests, retries, redirect following or alternate origins.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit,unquote_to_bytes
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

BASE="https://kubernetes.io"
ROBOTS=BASE+"/robots.txt"
INDEX=BASE+"/sitemap.xml"
CHILDREN=(BASE+"/en/sitemap.xml",BASE+"/de/sitemap.xml")
AGENT="SeoAuditCrawler/1.0-evaluation (+https://github.com/deriny999/SEOSled)"
TOKEN="SeoAuditCrawler"
INTERVAL=5.0
MAX_BODY=16*1024**2
MAX_TOTAL=32*1024**2
SM="http://www.sitemaps.org/schemas/sitemap/0.9"
XHTML="http://www.w3.org/1999/xhtml"
HEADERS=("content-type","content-encoding","retry-after","location")
LANG=re.compile(r"[A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*")


def require(ok,message):
    if not ok:raise ValueError(message)


def digest(b):return sha256(b).hexdigest()


def dump(path,data):path.write_text(json.dumps(data,indent=2,ensure_ascii=True),encoding="utf-8")


def xml(body):
    from lxml import etree
    require(len(body)<=MAX_BODY and b"\x00" not in body and b"<!DOCTYPE" not in body.upper(),"unsafe XML or size bound")
    return etree.fromstring(body,parser=etree.XMLParser(resolve_entities=False,no_network=True,
                                                        load_dtd=False,huge_tree=False))


def normalized(raw):
    # Independent simple absolute URL grammar for these published maps.
    # Withhold any unsupported identity, do not silently normalize it.
    require(raw and raw==raw.strip() and not any(c.isspace() or ord(c)<32 or ord(c)>126 for c in raw)
            and "\\" not in raw,"unsupported XML URL shape")
    u=urlsplit(raw)
    require(u.scheme=="https" and u.netloc=="kubernetes.io" and not u.fragment
            and not u.query and u.path.startswith("/") and
            not any(s in (".","..") for s in u.path.split("/")),"outside XML URL oracle")
    # The captured multilingual map has UTF-8 percent-encoded non-ASCII
    # path segments. Accept only well-formed uppercase octets for those
    # code points, not escaped ASCII separators, controls or dot segments.
    for segment in u.path.split("/"):
        if "%" in segment:
            require(not re.search(r"%(?![0-9A-F]{2})",segment)
                    and all(int(x,16)>=128 for x in re.findall(r"%([0-9A-F]{2})",segment)),
                    "unsupported percent encoding")
            decoded=unquote_to_bytes(segment).decode("utf-8",errors="strict")
            require(not any(c in "/\\?#" or c.isspace() or ord(c)<32 for c in decoded),
                    "unsupported decoded path")
    return raw


def reference(body,kind):
    root=xml(body)
    require(root.tag==f"{{{SM}}}"+kind,"unexpected sitemap namespace/root")
    tag="sitemap" if kind=="sitemapindex" else "url"
    locs=[];alternates=[]
    for node in root.findall(f"{{{SM}}}"+tag):
        values=node.findall(f"{{{SM}}}loc")
        require(len(values)==1 and values[0].text is not None,"ambiguous sitemap location")
        raw=values[0].text.strip()
        page=normalized(raw)
        locs.append(page)
        if kind=="urlset":
            for a in node.findall(f"{{{XHTML}}}link"):
                if "alternate" not in a.get("rel","").lower().split() or a.get("hreflang") is None:
                    continue
                lang=a.get("hreflang")
                href=a.get("href","").strip()
                normalized(href)
                require(bool(LANG.fullmatch(lang.strip())),"unsupported language shape")
                alternates.append((page,lang,href))
        require(len(locs)<=50000 and len(alternates)<=50000,"entry/annotation bound")
    return locs,alternates


def capture(root,prior=None):
    import httpx
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy

    # Only the specific prior local oracle halt may be continued. A
    # transport, access, rate or robots failure is not eligible.
    prior_hash=None
    if prior is not None:
        prior_raw=(prior/"manifest.json").read_bytes()
        old=json.loads(prior_raw)
        require(old["agent"]==AGENT and old["attempts"]==[ROBOTS,INDEX,CHILDREN[0]]
                and old["halt"]=="ValueError: unsupported XML URL shape"
                and old["complete"] is False and len(old["responses"])==3,
                "not an eligible local oracle halt")
        bodies=load_records(prior,old)
        require(set(bodies)=={ROBOTS,INDEX,CHILDREN[0]},"prior response population")
        locs,_=reference(bodies[INDEX][0],"sitemapindex")
        require(set(CHILDREN)<=set(locs),"prior advertised children")
        reference(bodies[CHILDREN[0]][0],"urlset")
        prior_hash=digest(prior_raw)
    root.mkdir(parents=True,exist_ok=False)
    m={"agent":AGENT,"attempts":[],"responses":[],"halt":None,"complete":False}
    if prior_hash is not None:
        m["prior_manifest_sha256"]=prior_hash
    allowed_scope=(ROBOTS,CHILDREN[1]) if prior is not None else (ROBOTS,INDEX,*CHILDREN)
    started=time.monotonic()
    last=None
    interval=INTERVAL
    total=0
    dump(root/"manifest.json",m)
    try:
        with httpx.Client(timeout=15,follow_redirects=False,trust_env=False,
                          headers={"User-Agent":AGENT,"Accept-Encoding":"identity"}) as client:
            def get(url,cap):
                nonlocal last,total
                require(url in allowed_scope,"request outside fixed scope")
                require(len(m["attempts"])<len(allowed_scope) and url not in m["attempts"],"request accounting")
                if last is not None:time.sleep(max(0,last+interval-time.monotonic()))
                require(time.monotonic()-started<=120,"collection deadline")
                m["attempts"].append(url)
                dump(root/"manifest.json",m)
                client.cookies.clear()
                try:
                    with client.stream("GET",url) as r:
                        require(str(r.url)==url and r.headers.get("content-encoding","identity").lower()=="identity",
                                "unexpected URL or encoding")
                        b=bytearray()
                        for chunk in r.iter_bytes(65536):
                            require(len(b)+len(chunk)<=cap and total+len(b)+len(chunk)<=MAX_TOTAL
                                    and time.monotonic()-started<=120,"body or time bound")
                            b.extend(chunk)
                        b=bytes(b)
                        h={k:r.headers.get_list(k) for k in HEADERS if k in r.headers}
                        name=f"response-{len(m['responses'])}.body"
                        (root/name).write_bytes(b)
                        total+=len(b)
                        m["responses"].append({"url":url,"status":r.status_code,"headers":h,
                                               "file":name,"bytes":len(b),"sha256":digest(b)})
                        dump(root/"manifest.json",m)
                        require(r.status_code==200 and not h.get("retry-after"),"unaccepted HTTP status "+str(r.status_code))
                        return b,h
                finally:last=time.monotonic()
            rb,h=get(ROBOTS,512*1024)
            rt=rb.decode("utf-8-sig",errors="strict")
            require(h.get("content-type",[""])[0].split(";",1)[0].lower()=="text/plain"
                    and rb.strip(),"unexpected robots response")
            policy=Protego.parse(rt);native=RobotsPolicy.parse(rt,TOKEN)
            require(INDEX in list(policy.sitemaps),"sitemap not declared by robots")
            interval=max(INTERVAL,float(policy.crawl_delay(TOKEN) or 0))
            require(interval<=10,"robots delay exceeds collection budget")
            def allowed(u):
                require(policy.can_fetch(u,TOKEN) and native.can_fetch(u),"robots disallow or disagreement")
            allowed(INDEX)
            if prior is None:
                ib,_=get(INDEX,MAX_BODY)
                locs,_=reference(ib,"sitemapindex")
                require(len(locs)==len(set(locs)) and set(CHILDREN)<=set(locs),"expected language maps not advertised")
                chosen=CHILDREN
            else:
                require(rb==bodies[ROBOTS][0],"robots changed since initial capture")
                require(digest((prior/"manifest.json").read_bytes())==prior_hash,"prior manifest changed")
                chosen=(CHILDREN[1],)
            for u in chosen:
                allowed(u)
                body,_=get(u,MAX_BODY)
                reference(body,"urlset")
            m["complete"]=True
    except Exception as exc:
        m["halt"]=type(exc).__name__+": "+str(exc)[:200]
    finally:
        m.update(bytes=total,interval=interval,seconds=round(time.monotonic()-started,3))
        dump(root/"manifest.json",m)
    print(json.dumps({k:v for k,v in m.items() if k!="responses"}),flush=True)
    if not m["complete"]:raise SystemExit(1)


def load_records(root,manifest):
    require(manifest["agent"]==AGENT and manifest["attempts"]==[r["url"] for r in manifest["responses"]],
            "request accounting")
    result={};total=0
    for r in manifest["responses"]:
        u=r["url"]
        require(u in (ROBOTS,INDEX,*CHILDREN) and u not in result and r["status"]==200,
                "response identity/status")
        path=(root/r["file"]).resolve()
        require(path.parent==root.resolve() and path.stat().st_size<=MAX_BODY,"body path/size")
        b=path.read_bytes()
        require(len(b)==r["bytes"] and digest(b)==r["sha256"] and not r["headers"].get("retry-after"),
                "response checksum/status")
        total+=len(b)
        require(total<=MAX_TOTAL,"corpus bound")
        result[u]=(b,r["headers"])
    require(total==manifest["bytes"],"corpus byte count")
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--live",action="store_true")
    p.add_argument("--continue-from",type=Path)
    a=p.parse_args()
    if not a.live:p.error("capture requires --live")
    capture(a.root,a.continue_from)
