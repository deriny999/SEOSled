"""Fixed six-page public Pololu catalogue candidate pilot.

Only reviewed existing category/product/comparison URLs. Fresh robots is
mandatory on both policy implementations. No form submission, arbitrary
search, query enumeration, external assets, redirect following or retry.
A denied path stops its whole fixed scope before any HTML acquisition.
"""
from __future__ import annotations
import argparse,json,re
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from unittest.mock import patch
from crawler import Response,origin
from experiments import next_intl_http_link as collector
from experiments.usgs_products26 import encoded,require,acceptance

BASE="https://www.pololu.com"
ROBOTS=BASE+"/robots.txt"
PAGES=tuple(BASE+x for x in ("/category/51/pololu-metal-dc-gearmotors",
    "/category/60/micro-metal-gearmotors","/category/167/20d-metal-gearmotors",
    "/search/compare/51","/search/compare/60","/product/3036"))
MAX_TOTAL=12*1024**2
MAX_SECONDS=120
INTERVAL=5.
PRODUCT=re.compile(re.escape(BASE)+r"/product/[1-9][0-9]*")
CATEGORY=re.compile(re.escape(BASE)+r"/category/[1-9][0-9]*(?:/[a-z0-9-]+)?")
COMPARE=re.compile(re.escape(BASE)+r"/search/compare/[1-9][0-9]*")

def classify(u):
    for name,pattern in (("product",PRODUCT),("category",CATEGORY),("comparison",COMPARE)):
        if pattern.fullmatch(u):return name
    return None

def decisions(status,body,headers):
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    require(status==200 and not headers.get("retry-after") and
            headers.get("content-type",[""])[0].split(";",1)[0].strip().lower()=="text/plain",
            "fresh robots unavailable")
    text=body.decode("utf-8-sig",errors="strict")
    require(re.search(r"(?im)^\s*user-agent\s*:",text) is not None and
            not re.search(r"(?im)^\s*request-rate\s*:",text) and
            not text.lstrip().lower().startswith(("<html","<!doctype")),"unexpected robots syntax")
    a,b=Protego.parse(text),RobotsPolicy.parse(text,collector.TOKEN)
    delay=b.crawl_delay
    require(delay.state not in ("unsupported","invalid") and delay.invalid_records==0,"unreviewed native crawl-delay")
    pdelay=a.crawl_delay(collector.TOKEN)
    seconds=max(INTERVAL,float(pdelay or 0),float(delay.seconds or 0))
    require(seconds<=10,"robots delay above bounded pilot budget")
    rows=[{"url":u,"reference_allowed":a.can_fetch(u,collector.TOKEN),
           "native_allowed":b.can_fetch(u)} for u in PAGES]
    return {"rows":rows,"interval":seconds,"all_allowed":all(x["reference_allowed"] and x["native_allowed"] for x in rows),
            "all_agree":all(x["reference_allowed"]==x["native_allowed"] for x in rows)}

def policy(status,body,headers):
    d=decisions(status,body,headers)
    print(json.dumps({"robots_decisions":d}),flush=True)
    require(d["all_allowed"] and d["all_agree"],"fixed catalogue robots denial or disagreement")
    return d["interval"]

@contextmanager
def scoped():
    with patch.multiple(collector,BASE=BASE,ROBOTS=ROBOTS,PAGES=PAGES,MAX_TOTAL=MAX_TOTAL,
                       MAX_SECONDS=MAX_SECONDS,INTERVAL=INTERVAL,policy=policy):
        yield

def capture(out):
    with scoped():collector.capture(out)

def load(root):
    with scoped():records=collector.load(root)
    m=json.loads((root/"manifest.json").read_bytes())
    require(m["seconds"]<=MAX_SECONDS,"capture time")
    return m,{u:Response(status,b,{k:", ".join(v) for k,v in h.items()},
                         header_lines={k:tuple(v) for k,v in h.items()}) for u,(status,b,h) in records.items()}

def inventory(corpus,db):
    from lxml import html
    from scrapy.http import HtmlResponse
    from experiments.scrapy_public_reference import extraction
    from experiments.govuk_link_flag_delta import projection
    tasks,edges,attempts=projection(db)
    require(len(tasks)==len(attempts)==len(PAGES)+1,"durable population")
    require({t["url"] for t in tasks if t["kind"]=="page"}==set(PAGES),"saved population")
    rows={};totals=Counter();targets=set()
    for u in PAGES:
        r=corpus[u]
        d=html.fromstring(r.body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
        _,ref=extraction(HtmlResponse(url=u,status=r.status,body=r.body,headers=dict(r.header_lines)))
        a=Counter(v for v in ref["links"] if classify(v))
        b=Counter(e[5] for e in edges if e[0]=="page" and e[1]==u and e[3]=="link" and classify(e[5]))
        require(a==b,"catalogue target occurrence difference")
        counts=Counter()
        for v,n in a.items():counts[classify(v)]+=n
        targets.update(a);totals.update(counts)
        table_links=Counter()
        for href in d.xpath("//table//a[@href]/@href"):
            target=urljoin(u,href)
            if PRODUCT.fullmatch(target):table_links[target]+=1
        require(not table_links-(Counter(v for v in ref["links"] if PRODUCT.fullmatch(v))),"table product targets outside source anchors")
        rows[u]={"kind":classify(u),"body_sha256":sha256(r.body).hexdigest(),
                 "occurrences":dict(counts),"distinct_product_targets":sum(PRODUCT.fullmatch(v) is not None for v in a),
                 "product_targets":{v:n for v,n in sorted(a.items()) if PRODUCT.fullmatch(v)},
                 "table_product_occurrences":sum(table_links.values()),
                 "tables":len(d.xpath("//table")),"inputs":len(d.xpath("//input")),"selects":len(d.xpath("//select")),
                 "form_methods":dict(Counter((x.get("method") or "get").lower() for x in d.xpath("//form"))),
                 "generic_robots":ref["meta_robots"],"canonical_declarations":ref["html_canonicals"],
                 "canonical_outside_head":ref["canonical_outside_head"],
                 "script_declarations":len(d.xpath("//script[@src]")),
                 "query_target_count":len({v for v in ref["links"] if origin(v)==origin(BASE) and urlsplit(v).query})}
    pairs=[]
    for u in PAGES:
        if classify(u)!="comparison":continue
        number=u.rsplit("/",1)[-1]
        base=next(v for v in PAGES if v.startswith(BASE+"/category/"+number+"/"))
        a=set(rows[base]["product_targets"]);b=set(rows[u]["product_targets"])
        require(a and b,"positive category/comparison product witness")
        pairs.append({"category":base,"comparison":u,"category_products":len(a),"comparison_products":len(b),
                      "shared_products":len(a&b),"category_only":len(a-b),"comparison_only":len(b-a),
                      "membership_differs":a!=b})
    return {"rows":rows,"totals":dict(totals),"distinct_targets":dict(Counter(classify(v) for v in targets)),
            "pairs":pairs,"source_only":True,"filter_interaction_verified":False,"network_replay":0}

def replay(root,out):
    from experiments import govuk_p2_pilot as review
    m,docs=load(root)
    with patch.multiple(review,SEED=BASE+"/",ROBOTS=ROBOTS,URLS=PAGES,load=lambda source:(m,docs,set())):
        review.replay(root,out)
    raw=(root/"manifest.json").read_bytes()
    summary=json.loads((out/"summary.json").read_bytes())
    acceptance(summary,len(PAGES),sha256(raw).hexdigest())
    inv=inventory(docs,out/"crawl.sqlite")
    with (out/"catalog-inventory.json").open("xb") as f:f.write(encoded(inv))
    receipt={"engine":summary["engine"],"pages":len(PAGES),"manifest_sha256":sha256(raw).hexdigest(),
             "metadata_families":7*len(PAGES),"first_status_fields":8*len(PAGES),
             "internal_link_occurrences":summary["links"]["native"],"inventory_totals":inv["totals"],
             "distinct_targets":inv["distinct_targets"],"pairs":inv["pairs"],
             "inventory_sha256":sha256((out/"catalog-inventory.json").read_bytes()).hexdigest(),
             "accepted_source_scope":True,"filter_interaction_verified":False,"full_dom_claim":False,"network_replay":0}
    with (out/"acceptance.json").open("xb") as f:f.write(encoded(receipt))
    print(json.dumps(receipt),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("capture","replay"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path);p.add_argument("--live",action="store_true");a=p.parse_args()
    if a.mode=="capture":
        require(a.live and a.output is None,"explicit fixed live scope");capture(a.root)
    else:
        require(not a.live and a.output is not None,"offline output");replay(a.root,a.output)

