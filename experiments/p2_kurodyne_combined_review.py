"""Offline combined category/pagination and content/markup review.

Use only the two sealed public marketplace batches already accepted.
No network, script collection, seller details or new live scope.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json,re,sys
from pathlib import Path
from urllib.parse import urljoin,urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Response
from crawler_cli import VERSION
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_content_review import review as content_review
from experiments.scrapy_public_reference import extraction
from scrapy.http import HtmlResponse
from lxml import html
from protego import Protego
from robots_rfc9309 import RobotsPolicy

BASE="https://kurodyne.com"
ROBOTS=BASE+"/robots.txt"
CAT=BASE+"/catalog"
BATCHES=(
 ("kurodyne-catalog-pilot-dev29-20261207","kurodyne-catalog-review",
  "b0d88f84cfca5cb704fa007492b4c56ae4bb8fb2c65145f32fe24bd3db2c35b2",
  "2f33578ba83be44053a5034244d49f95fdd743d86bdc2380da96025609fb5e5a"),
 ("kurodyne-catalog-extension-dev29-20261207","kurodyne-catalog-extension-review",
  "da9d1f255ba8495d9d0bbc2308d91c26049b06049470c9aba0b0ae748573f5ca",
  "982051223d2a3c13dd7be36b512fd1de2dade925fc4ff308957ff69c7c846d9f"))
PAGES=(CAT,CAT+"/ai-automation",CAT+"/finance-budgeting",CAT+"/software-development",
       CAT+"?page=2",CAT+"/business-operations",CAT+"/marketing-sales",
       CAT+"/productivity-organization",CAT+"/websites-apps")
def digest(b):return sha256(b).hexdigest()
def sig(v):return digest(json.dumps(v,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode())
def product(u):
    x=urlsplit(u)
    return x.scheme=="https" and x.netloc=="kurodyne.com" and re.fullmatch(r"/products/[a-f0-9]{8}/[^/]+/?",x.path) is not None and not x.query
def read_batch(root,cap,review,msha,rsha):
    folder=root/cap
    raw=(folder/"manifest.json").read_bytes()
    assert digest(raw)==msha
    m=json.loads(raw);pages=tuple(m["pages"])
    assert m["complete"] and not m["halt"] and m["interval"]>=5
    assert m["attempts"]==[ROBOTS,*pages]
    assert [r["url"] for r in m["responses"]]==[ROBOTS,*pages]
    corpus={}
    for row in m["responses"]:
        p=(folder/row["body"]).resolve();assert p.parent==(folder/"bodies").resolve()
        b=p.read_bytes();assert len(b)==row["bytes"]<=2*1024**2 and digest(b)==row["sha256"] and row["status"]==200
        hs={k:tuple(v) for k,v in row["headers"].items()}
        corpus[row["url"]]=Response(200,b,{k:", ".join(v) for k,v in hs.items()},header_lines=hs)
    assert sum(len(v.body) for v in corpus.values())==m["bytes"]
    text=corpus[ROBOTS].body.decode("utf-8-sig")
    native=RobotsPolicy.parse(text,"SeoAuditCrawler");ind=Protego.parse(text)
    assert all(native.can_fetch(u) and ind.can_fetch(u,"SeoAuditCrawler") for u in pages)
    assert not native.can_fetch(BASE+"/api/") and not ind.can_fetch(BASE+"/api/","SeoAuditCrawler")
    projections=[]
    for variant in ("py311","py314"):
        folder=root/(review+"-"+variant)
        receipt=(folder/"acceptance.json").read_bytes();assert digest(receipt)==rsha
        projections.append(projection(folder/"crawl.sqlite"))
    assert projections[0]==projections[1],"saved interpreter projections differ"
    return pages,corpus,projections[0]
def main(root,out):
    assert VERSION=="0.6.0-dev.29"
    assert not out.exists()
    results=[];sets={};nav={};observed_pages=[];all_edges=0
    content_totals=Counter()
    for cap,rev,msha,rsha in BATCHES:
        pages,corpus,(tasks,edges,attempts)=read_batch(root,cap,rev,msha,rsha)
        assert set(pages)=={t["url"] for t in tasks if t["kind"]=="page"}
        assert len(attempts)==len(pages)+1
        observed_pages.extend(pages)
        content=content_review(corpus,pages,root/(rev+"-py314")/"crawl.sqlite")
        for k,v in content["summary"]["content_checks"].items():assert v=={"match":len(pages),"different":0,"unavailable":0},k
        for k,v in content["summary"]["markup_checks"].items():assert v=={"match":len(pages),"different":0,"unavailable":0},k
        content_totals.update(content["summary"]["totals"])
        for u in pages:
            resp=corpus[u]
            _,ref=extraction(HtmlResponse(url=u,status=200,body=resp.body,headers=dict(resp.header_lines)))
            native=Counter(e[5] for e in edges if e[0]=="page" and e[1]==u and e[3]=="link")
            expected=Counter(v for v in ref["links"] if product(v))
            actual=Counter({v:n for v,n in native.items() if product(v)})
            assert expected==actual and actual
            sets[u]=set(actual)
            doc=html.fromstring(resp.body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
            hrefs=Counter(urljoin(u,x) for x in doc.xpath("//a[@href]/@href"))
            links={v:n for v,n in hrefs.items() if v in PAGES}
            native_nav={v:n for v,n in native.items() if v in PAGES}
            # Fragment-only in-document navigation is not a separate catalog edge.
            fragmentless=Counter()
            for h,n in hrefs.items():
                t=urlsplit(h)
                if t.fragment:
                    v=t._replace(fragment="").geturl()
                    if v!=u and v in PAGES:fragmentless[v]+=n
            for v,n in fragmentless.items():links[v]=links.get(v,0)+n
            # The independent Scrapy reference retains retrieval URL identity,
            # including same-page anchors; use the exact shared projection.
            expected_nav=Counter(v for v in ref["links"] if v in PAGES)
            assert expected_nav==Counter(native_nav),u
            nav[u]=set(expected_nav)
            all_edges+=sum(expected_nav.values())
            results.append({"url":u,"product_occurrences":sum(actual.values()),"distinct_products":len(actual),
                "catalog_occurrences":sum(expected_nav.values()),"catalog_targets":len(expected_nav),
                "source_controls":sorted(set(x.get("aria-label") or " ".join(x.text_content().split()) for x in doc.xpath('//button[@role="combobox"]|//button[@aria-label="Filters"]'))),
                "content_checks":content["pages"][pages.index(u)]["checks"]})
    assert tuple(observed_pages)==PAGES
    listings=sets[CAT]|sets[CAT+"?page=2"]
    cats=[u for u in PAGES if u not in (CAT,CAT+"?page=2")]
    category_union=set().union(*(sets[u] for u in cats))
    assert all(u in nav[CAT] for u in cats+[CAT+"?page=2"]),"observed catalog graph"
    receipt={"engine":VERSION,"pages":len(PAGES),"exact_saved_interpreter_projections":True,
        "catalog_navigation_occurrences":all_edges,"product_occurrences":sum(r["product_occurrences"] for r in results),
        "listings_distinct_products":len(listings),"pagination_overlap":len(sets[CAT]&sets[CAT+"?page=2"]),
        "category_distinct_products":len(category_union),"category_union_minus_listing":len(category_union-listings),
        "listing_minus_category_union":len(listings-category_union),
        "category_counts":{u:len(sets[u]) for u in cats},
        "content_field_checks":6*len(PAGES),"markup_family_checks":3*len(PAGES),
        "content_totals":dict(content_totals),"records":results,"network_requests":0,
        "source_only":True,"multi_facet_interaction_verified":False,"hydration_verified":False,
        "scope":"two observed batches; not a single atomic site inventory"}
    raw=json.dumps(receipt,sort_keys=True,indent=2,ensure_ascii=True).encode()
    with out.open("xb") as f:f.write(raw)
    print(json.dumps({k:v for k,v in receipt.items() if k!="records"},ensure_ascii=True),flush=True)
    print("RECEIPT_SHA256="+digest(raw),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();main(a.root,a.output)
