"""Explicit bounded acquisition of the public Agenty scraping practice site.

Source: https://github.com/Agenty/scrapingsandbox/tree/db031e8d9f3560b8391e48e5df8321cd9194c692
Only read-only public product HTML and declared Next.js build scripts/styles/fonts.
One lane, robots, no retry/redirect/cookies/auth/interaction or browser network.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json,os,re,sys,time
from pathlib import Path
from urllib.parse import urljoin,urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.kubernetes_html_clusters import atomic
BASE="https://scrapingsandbox.com"
ROBOTS=BASE+"/robots.txt"
SITEMAP=BASE+"/sitemap.xml"
UA="SeoAuditCrawler/1.0-evaluation (+https://github.com/deriny999/SEOSled)"
TOKEN="SeoAuditCrawler"
INTERVAL=3.
MAX_BODY=2*1024**2
MAX_TOTAL=32*1024**2
MAX_ASSETS=32
MAX_SECONDS=240
HEADERS=("content-type","content-encoding","retry-after","location","link","x-robots-tag","content-security-policy","content-security-policy-report-only")
TYPES={"script":{".js",".mjs"},"stylesheet":{".css"},"font":{".woff",".woff2",".ttf",".otf"}}
MIME={"script":{"application/javascript","text/javascript","application/x-javascript"},"stylesheet":{"text/css"},"font":{"font/woff","font/woff2","application/font-woff","font/ttf","font/otf","application/octet-stream"}}
def require(ok,message):
    if not ok:raise ValueError(message)
def digest(b):return sha256(b).hexdigest()
def path_only(url):
    p=urlsplit(url)
    require(p.scheme=="https" and p.netloc=="scrapingsandbox.com" and not p.query and not p.fragment and "%" not in p.path and "\\" not in p.path and not any(x in (".","..") for x in p.path.split("/")),"outside literal origin/path scope")
    return p.path
def asset_kind(url):
    try:p=path_only(url)
    except ValueError:return None
    if not re.fullmatch(r"/_next/static/[A-Za-z0-9_./-]+",p):return None
    return next((k for k,ext in TYPES.items() if Path(p).suffix.lower() in ext),None)
def declared(url,body):
    from lxml import html
    body.decode("utf-8",errors="strict")
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    require(not doc.xpath("//base[@href]"),"unexpected document base")
    result={}
    for n in doc.xpath("//script[@src] | //link[@href]"):
        if n.tag=="script":raw=n.get("src");kind="script"
        else:
            raw=n.get("href");rel=n.get("rel","").lower().split()
            kind="stylesheet" if "stylesheet" in rel else n.get("as","").lower() if "preload" in rel else None
        if not raw or kind not in TYPES:continue
        target=urljoin(url,raw)
        if asset_kind(target)==kind:result[target]=kind
    return result
def product_links(url,body):
    from lxml import html
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    result=set()
    for raw in doc.xpath("//a[@href]/@href"):
        u=urljoin(url,raw)
        try:p=path_only(u)
        except ValueError:continue
        if re.fullmatch(r"/product/[1-9][0-9]{0,2}",p) and int(p.rsplit("/",1)[1])<=500:result.add(u)
    return sorted(result,key=lambda u:int(u.rsplit("/",1)[1]))
def select_pages(body):
    products=product_links(BASE+"/",body)
    require(len(products)>=3,"insufficient observed product links")
    # Select three distinct observed product routes over the initial list.
    return [BASE+"/",products[0],products[len(products)//2],products[-1]]
def mime(h):return h.get("content-type",[""])[0].split(";",1)[0].strip().lower()
def capture(out):
    import httpx
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    mp=out/"manifest.json";m={"agent":UA,"attempts":[],"responses":[],"complete":False,"halt":None,"pages":[],"assets":{}}
    atomic(mp,m);total=0;last=None;interval=INTERVAL;started=time.monotonic()
    allowed={ROBOTS,SITEMAP,BASE+"/"}
    try:
        with httpx.Client(timeout=12,trust_env=False,follow_redirects=False,headers={"User-Agent":UA,"Accept-Encoding":"identity"}) as client:
            def get(u,kind):
                nonlocal last,total
                require(u in allowed and u not in m["attempts"] and len(m["attempts"])<MAX_ASSETS+6,"fixed request scope")
                if last is not None:time.sleep(max(0,last+interval-time.monotonic()))
                require(time.monotonic()-started<MAX_SECONDS,"collection time budget")
                m["attempts"].append(u);atomic(mp,m);client.cookies.clear()
                try:
                    with client.stream("GET",u) as r:
                        require(str(r.url)==u and r.headers.get("content-encoding","identity").lower()=="identity","unexpected URL/encoding")
                        h={k:r.headers.get_list(k) for k in HEADERS if k in r.headers};b=bytearray()
                        for ch in r.iter_bytes(65536):
                            require(len(b)+len(ch)<=MAX_BODY and total+len(b)+len(ch)<=MAX_TOTAL and time.monotonic()-started<MAX_SECONDS,"body/time budget");b.extend(ch)
                        b=bytes(b);name=f"bodies/{len(m['responses']):03d}.body"
                        with (out/name).open("xb") as f:f.write(b);f.flush();os.fsync(f.fileno())
                        total+=len(b);m["responses"].append({"url":u,"kind":kind,"status":r.status_code,"headers":h,"body":name,"bytes":len(b),"sha256":digest(b)})
                        atomic(mp,m)
                        require(r.status_code==200 and not h.get("retry-after"),"unaccepted HTTP status "+str(r.status_code))
                        return b,h
                finally:last=time.monotonic()
            rb,h=get(ROBOTS,"robots")
            require(mime(h)=="text/plain" and rb.strip() and len(rb)<=512*1024,"unexpected robots")
            rt=rb.decode("utf-8-sig",errors="strict")
            policy=Protego.parse(rt);native=RobotsPolicy.parse(rt,TOKEN)
            require(SITEMAP in list(policy.sitemaps),"robots sitemap declaration")
            interval=max(INTERVAL,float(policy.crawl_delay(TOKEN) or 0))
            require(interval<=10,"crawl delay exceeds pilot budget")
            def permits(u):return policy.can_fetch(u,TOKEN) and native.can_fetch(u)
            require(permits(SITEMAP) and permits(BASE+"/"),"robots disallow or disagreement")
            sm,h=get(SITEMAP,"sitemap")
            require(mime(h) in ("application/xml","text/xml") and b"<!DOCTYPE" not in sm.upper(),"unexpected sitemap")
            home,h=get(BASE+"/","page")
            require(mime(h)=="text/html","unexpected HTML MIME")
            m["pages"]=select_pages(home);allowed.update(m["pages"]);atomic(mp,m)
            require(all(permits(u) for u in m["pages"]),"robots disallow or disagreement")
            documents={BASE+"/":home}
            for u in m["pages"][1:]:
                b,h=get(u,"page");require(mime(h)=="text/html","unexpected product MIME");documents[u]=b
            assets={}
            for u,b in documents.items():assets.update(declared(u,b))
            require(0<len(assets)<=MAX_ASSETS,"declared asset count bound")
            require(all(permits(u) for u in assets),"asset robots disallow or disagreement")
            m["assets"]=dict(sorted(assets.items()));allowed.update(assets);atomic(mp,m)
            print(json.dumps({"pages":len(documents),"product_links":len(product_links(BASE+"/",home)),"assets":dict(Counter(assets.values()))}),flush=True)
            for u,k in m["assets"].items():
                _,h=get(u,k);require(mime(h) in MIME[k],"unexpected asset MIME")
            m["complete"]=True
    except Exception as exc:m["halt"]=type(exc).__name__+": "+str(exc)[:180]
    finally:
        m.update(bytes=total,interval=interval,seconds=round(time.monotonic()-started,3));atomic(mp,m)
    print(json.dumps({"requests":len(m["attempts"]),"responses":len(m["responses"]),"complete":m["complete"],"halt":m["halt"],"bytes":total,"seconds":m["seconds"],"kinds":dict(Counter(x["kind"] for x in m["responses"]))}),flush=True)
    if not m["complete"]:raise SystemExit(1)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True);p.add_argument("--live",action="store_true");a=p.parse_args()
    if not a.live:p.error("explicit --live required")
    capture(a.output)
