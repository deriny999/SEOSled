"""Bounded Open Book Publishers catalogue preflight.

Seven reviewed public HTML addresses, not an arbitrary query crawl.
Publisher catalogue material is openly licensed; original live robots
must permit the entire fixed scope on both policy implementations.
No login, commerce action, script/data request, redirect or retry.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from unittest.mock import patch
import json,re
from crawler import Response,origin
from experiments import next_intl_http_link as collector
from experiments.usgs_products26 import encoded,require,acceptance

BASE="https://www.openbookpublishers.com"
ROBOTS=BASE+"/robots.txt"
PAGES=tuple(BASE+x for x in ("/books","/categories","/categories/history",
    "/categories/textbooks_and_learning_guides","/textbooks",
    "/books/10.11647/obp.0333","/books/10.11647/obp.0526"))
MAX_TOTAL=14*1024**2
MAX_SECONDS=120

def policy(status,body,headers):
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    require(status==200 and headers.get("content-type",[""])[0].split(";",1)[0].strip().lower()=="text/plain"
            and not headers.get("retry-after"),"fresh robots unavailable")
    text=body.decode("utf-8-sig",errors="strict")
    # Previously reviewed public policy: wildcard, empty Disallow.
    # Any changed directive requires a new explicit scope review.
    lines=[s.strip().lower() for s in text.splitlines() if s.strip()]
    require(lines==["user-agent: *","disallow:"],"changed robots requires review")
    a,b=Protego.parse(text),RobotsPolicy.parse(text,collector.TOKEN)
    require(all(a.can_fetch(u,collector.TOKEN) and b.can_fetch(u) for u in PAGES),"robots denial or disagreement")
    return 5.0

@contextmanager
def scoped():
    with patch.multiple(collector,BASE=BASE,ROBOTS=ROBOTS,PAGES=PAGES,
                        MAX_TOTAL=MAX_TOTAL,MAX_SECONDS=MAX_SECONDS,INTERVAL=5.0,
                        policy=policy):
        yield

def capture(out):
    with scoped():collector.capture(out)

def load(root):
    with scoped():records=collector.load(root)
    m=json.loads((root/"manifest.json").read_bytes())
    require(m["seconds"]<=MAX_SECONDS,"elapsed budget")
    return m,{u:Response(status,b,{k:", ".join(v) for k,v in h.items()},
                         header_lines={k:tuple(v) for k,v in h.items()}) for u,(status,b,h) in records.items()}

BOOK_RE=re.compile(re.escape(BASE)+r"/books/10\.11647/obp\.[0-9]+")
CATEGORY_RE=re.compile(re.escape(BASE)+r"/categories/[a-z0-9_/-]+")

def classify(url):
    if BOOK_RE.fullmatch(url):return "book"
    if CATEGORY_RE.fullmatch(url):return "category"
    return None

def inventory(corpus,db):
    from lxml import html
    from scrapy.http import HtmlResponse
    from experiments.scrapy_public_reference import extraction
    from experiments.govuk_link_flag_delta import projection
    tasks,edges,attempts=projection(db)
    require(len(tasks)==len(attempts)==len(PAGES)+1,"durable population")
    require({t["url"] for t in tasks if t["kind"]=="page"}==set(PAGES),"saved pages")
    rows={};counts=Counter();targets=set();scripts=set()
    for u in PAGES:
        r=corpus[u];d=html.fromstring(r.body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
        _,ref=extraction(HtmlResponse(url=u,status=r.status,body=r.body,headers=dict(r.header_lines)))
        a=Counter(v for v in ref["links"] if classify(v))
        b=Counter(e[5] for e in edges if e[0]=="page" and e[1]==u and e[3]=="link" and classify(e[5]))
        require(a==b,"book/category link occurrence disagreement")
        same=[];external=[]
        for src in d.xpath("//script[@src]/@src"):
            v=urljoin(u,src)
            if urlsplit(v).scheme not in ("http","https"):continue
            (same if origin(v)==origin(BASE) else external).append(v)
        scripts.update(same)
        targets.update(a)
        book_count=sum(n for v,n in a.items() if classify(v)=="book")
        category_count=sum(n for v,n in a.items() if classify(v)=="category")
        qs=sorted(set(v for v in ref["links"] if origin(v)==origin(BASE) and urlsplit(v).query))
        controls=Counter(x.get("type","text").lower() for x in d.xpath("//input"))
        row={"url":u,"body_sha256":sha256(r.body).hexdigest(),"title_count":len(ref["titles"]),
             "description_count":len(ref["descriptions"]),"h1_count":len(ref["h1"]),
             "book_link_occurrences":book_count,"category_link_occurrences":category_count,
             "distinct_book_targets":sum(classify(v)=="book" for v in a),
             "distinct_category_targets":sum(classify(v)=="category" for v in a),
             "internal_query_targets":qs,"input_types":dict(controls),"select_count":len(d.xpath("//select")),
             "same_origin_script_declarations":sorted(set(same)),
             "external_script_declarations":sorted(set(external)),
             "inline_scripts":len(d.xpath("//script[not(@src)]")),
             "json_ld_scripts":len(d.xpath("//script[@type='application/ld+json']")),
             "source_dom_claim":False}
        rows[u]=row
        counts.update(pages=1,book_occurrences=book_count,category_occurrences=category_count,
                      positive_book_pages=bool(book_count),positive_category_pages=bool(category_count),
                      query_link_pages=bool(qs))
    return {"rows":rows,"totals":dict(counts),"distinct_book_targets":sum(classify(v)=="book" for v in targets),
            "distinct_category_targets":sum(classify(v)=="category" for v in targets),
            "distinct_same_origin_script_declarations":len(scripts),
            "source_only":True,"live_filtered_urls_verified":False,"new_network_requests":0}

def replay(root,out):
    from experiments import govuk_p2_pilot as review
    m,docs=load(root)
    with patch.multiple(review,SEED=BASE+"/",ROBOTS=ROBOTS,URLS=PAGES,
                        load=lambda source:(m,docs,set())):
        review.replay(root,out)
    raw=(root/"manifest.json").read_bytes()
    summary=json.loads((out/"summary.json").read_bytes())
    acceptance(summary,len(PAGES),sha256(raw).hexdigest())
    inv=inventory(docs,out/"crawl.sqlite")
    with (out/"catalog-inventory.json").open("xb") as f:f.write(encoded(inv))
    result={"engine":summary["engine"],"pages":len(PAGES),"manifest_sha256":sha256(raw).hexdigest(),
            "metadata_families":7*len(PAGES),"first_status_fields":8*len(PAGES),
            "internal_link_occurrences":summary["links"]["native"],"inventory_totals":inv["totals"],
            "distinct_book_targets":inv["distinct_book_targets"],"distinct_category_targets":inv["distinct_category_targets"],
            "distinct_same_origin_script_declarations":inv["distinct_same_origin_script_declarations"],
            "inventory_sha256":sha256((out/"catalog-inventory.json").read_bytes()).hexdigest(),
            "accepted_source_scope":True,"live_filtered_urls_verified":False,"full_dom_claim":False,"network_replay":0}
    with (out/"acceptance.json").open("xb") as f:f.write(encoded(result))
    print(json.dumps(result),flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("capture","replay"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path);p.add_argument("--live",action="store_true");a=p.parse_args()
    if a.mode=="capture":
        require(a.live and a.output is None,"explicit bounded live capture");capture(a.root)
    else:
        require(not a.live and a.output is not None,"offline replay only");replay(a.root,a.output)

