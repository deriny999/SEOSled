"""Bounded public USGS store source pilot; query URLs explicitly excluded."""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urldefrag
from unittest.mock import patch
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Response
from experiments import next_intl_http_link as collector

BASE="https://store.usgs.gov"
ROBOTS=BASE+"/robots.txt"
PAGES=tuple(BASE+p for p in ("/maps","/filter-products","/product/16448","/product/101517","/product/112265","/product/112799"))
MAX_TOTAL=16*1024**2
MAX_SECONDS=120

def scoped():
    # Reuse the strict fixed-response research capture; no production policy change.
    return patch.multiple(collector,BASE=BASE,ROBOTS=ROBOTS,PAGES=PAGES,
                          MAX_TOTAL=MAX_TOTAL,MAX_SECONDS=MAX_SECONDS)

def capture(out):
    with scoped():
        collector.capture(out)

def load(root):
    with scoped():
        records=collector.load(root)
    corpus={u:Response(status,b,{k:", ".join(v) for k,v in h.items()},
                        header_lines={k:tuple(v) for k,v in h.items()})
            for u,(status,b,h) in records.items()}
    manifest=json.loads((root/"manifest.json").read_bytes())
    return manifest,corpus

def product_url(url):
    return isinstance(url,str) and re.fullmatch(re.escape(BASE)+r"/product/[0-9]+",url) is not None

def inventory(corpus):
    from lxml import html
    rows={}
    for u in PAGES:
        d=html.fromstring(corpus[u].body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
        hrefs=[urljoin(u,raw) for raw in d.xpath("//a[@href]/@href")]
        internal=[v for v in hrefs if urlsplit(v).scheme=="https" and urlsplit(v).netloc==urlsplit(BASE).netloc]
        products=sorted({urldefrag(v).url for v in internal if product_url(urldefrag(v).url)})
        rows[u]={"title":d.xpath("string(//title)"),"h1":d.xpath("//h1//text()"),
                 "internal_anchor_occurrences":len(internal),"product_link_targets":products,
                 "query_targets":len({v for v in internal if urlsplit(v).query}),
                 "json_ld_scripts":len(d.xpath("//script[@type='application/ld+json']")),
                 "render_claim":"not_tested"}
    return rows

def candidate_inventory(corpus, rows, database):
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    from experiments.govuk_link_flag_delta import projection
    from experiments.kubernetes_sitemap_hreflang import TOKEN
    ref={u for row in rows.values() for u in row["product_link_targets"]} - set(PAGES)
    _,edges,_=projection(database)
    native={e[5] for e in edges if e[3]=="link" and product_url(e[5])} - set(PAGES)
    if native!=ref:
        raise ValueError("candidate discovery differs from durable observations")
    rt=corpus[ROBOTS].body.decode("utf-8-sig")
    a,b=Protego.parse(rt),RobotsPolicy.parse(rt,TOKEN)
    allowed=[];blocked=[]
    for u in sorted(ref):
        x,y=a.can_fetch(u,TOKEN),b.can_fetch(u)
        if x!=y:
            raise ValueError("candidate robots disagreement")
        (allowed if x else blocked).append(u)
    return {"allowed":allowed,"blocked":blocked,"discovered":len(ref),
            "native_matches":True,"live_requests":0}

def replay(root,out):
    from experiments import govuk_p2_pilot as pilot
    manifest,corpus=load(root)
    with patch.multiple(pilot,SEED=BASE+"/",ROBOTS=ROBOTS,URLS=PAGES,
                        load=lambda source:(manifest,corpus,set())):
        pilot.replay(root,out)
    rows=inventory(corpus)
    (out/"catalog-inventory.json").write_text(json.dumps(rows,indent=2,ensure_ascii=True),encoding="utf-8")
    candidates=candidate_inventory(corpus,rows,out/"crawl.sqlite")
    (out/"candidate-inventory.json").write_text(json.dumps(candidates,indent=2),encoding="utf-8")
    print(json.dumps({"discovered":candidates["discovered"],"allowed":len(candidates["allowed"]),
                      "blocked":len(candidates["blocked"]),"native_matches":True}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("capture","replay"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if a.mode=="capture":
        if not a.live or a.output:p.error("explicit --live required")
        capture(a.root)
    else:
        if a.live or not a.output:p.error("offline --output required")
        replay(a.root,a.output)
