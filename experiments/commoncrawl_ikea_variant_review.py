"""Positive link/variant and pagination evidence from the actual sealed IKEA HTML.

Compare explicit product-variation anchors to durable edge occurrences. Do
not infer variant discovery from a script or a UI control; do not invent
responses for unobserved links. Product values are literal archive evidence.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from crawler_cli import VERSION
from experiments import commoncrawl_ikea_warc as w
from experiments import commoncrawl_ikea_cohort01 as cohort
from experiments.govuk_link_flag_delta import readonly,projection
from experiments.usgs_products26 import encoded,require

PRODUCT=r"/us/en/p/[A-Za-z0-9_-]+/"
CATEGORY=r"/us/en/cat/[A-Za-z0-9_-]+/"
VARIANT_CLASS="plp-product-variant__link"
PARENTS={"pip-product-variation-section","pip-product-styles__color"}

def absolute_product(href):
    if not isinstance(href,str) or not href.startswith("https://www.ikea.com/"):return False
    p=urlsplit(href)
    return p.netloc=="www.ikea.com" and not p.query and not p.fragment and re.fullmatch(PRODUCT,p.path) is not None

def variant_witness(body):
    from lxml import html
    t=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    expected=Counter();unsupported=Counter()
    for a in t.xpath("//a[@href]"):
        classes=set(a.get("class","").split())
        kind="listing_variant" if VARIANT_CLASS in classes else "product_variant" if any(
            set(n.get("class","").split())&PARENTS for n in a.iterancestors()) else None
        if kind is None:continue
        href=a.get("href")
        if absolute_product(href):expected[(kind,href)]+=1
        else:unsupported[kind]+=1
    filter_bars=len(t.xpath("//*[contains(concat(' ',normalize-space(@class),' '),' plp-filter-bar__options ')]"))
    filter_links=len(t.xpath("//*[contains(concat(' ',normalize-space(@class),' '),' plp-filter-bar__options ')]//a[@href]"))
    return expected,unsupported,filter_bars,filter_links

def product_list_witness(url,body,kind):
    from lxml import html
    t=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    rows=[]
    for n in t.xpath("//script[not(ancestor::template or ancestor::svg or ancestor::math)]"):
        if n.get("type","").split(";",1)[0].strip().lower()!="application/ld+json":continue
        try:v=json.loads(n.text or "")
        except ValueError:continue
        if isinstance(v,dict):rows.append(v)
    counts=Counter();targets=Counter();anchors=Counter(n.get("href") for n in t.xpath("//a[@href]") if absolute_product(n.get("href")))
    if kind=="product":
        p=[v for v in rows if v.get("@type")=="Product"]
        counts["product_jsonld_pages"]+=bool(p)
        counts["one_top_level_product_pages"]+=len(p)==1
        if len(p)==1:
            obj=p[0];sku=obj.get("sku");mpn=obj.get("mpn")
            suffix=re.search(r"-(?:s)?(\d{8})/$",urlsplit(url).path)
            counts["product_url_matches"]+=obj.get("url")==url
            counts["product_sku_path_matches"]+=bool(suffix and isinstance(sku,str) and
                    re.fullmatch(r"\d{3}\.\d{3}\.\d{2}",sku) and sku.replace(".","")==suffix[1])
            counts["product_sku_mpn_equal"]+=isinstance(sku,str) and bool(sku) and sku==mpn
            counts["product_offer_pages"]+=isinstance(obj.get("offers"),dict) and obj["offers"].get("@type")=="Offer"
    else:
        lists=[v for v in rows if v.get("@type")=="ItemList"]
        counts["itemlist_pages"]+=bool(lists);counts["one_top_level_itemlist_pages"]+=len(lists)==1
        if len(lists)==1:
            obj=lists[0];items=obj.get("itemListElement")
            counts["itemlist_url_self"]+=obj.get("url")==url
            counts["itemlist_url_query_free"]+=obj.get("url")==url.split("?",1)[0]
            if isinstance(items,list):
                counts["itemlist_rows"]+=len(items)
                counts["itemlist_number_consistent"]+=type(obj.get("numberOfItems")) is int and obj["numberOfItems"]==len(items)
                counts["itemlist_positions_consistent"]+=all(isinstance(x,dict) and type(x.get("position")) is int
                        and x["position"]==i for i,x in enumerate(items,1))
                for x in items:
                    if isinstance(x,dict) and absolute_product(x.get("url")):
                        targets[x["url"]]+=1;counts["itemlist_product_urls"]+=1
                    else:counts["itemlist_other_rows"]+=1
    counts["itemlist_product_rows_with_html_anchor"]+=sum(n for h,n in targets.items() if anchors[h])
    counts["itemlist_product_rows_without_html_anchor"]+=sum(n for h,n in targets.items() if not anchors[h])
    return counts,Counter({h:n for h,n in anchors.items() if h in targets})

def run(root,review,out,*,pilot=False):
    if pilot:
        p,_,docs,_=w.load(root,root/cohort.PILOT)
        candidates=p["candidates"]
    else:
        p,base,_=cohort.pilot_acceptance(root)
        q=cohort.plan(root);_,_,docs,_=w._load_plan(q,root/cohort.EXPANDED)
        require(not set(base)&set(docs),"separate source scopes")
        docs={**base,**docs};candidates=p["candidates"]+q["candidates"]
    review_variant_docs(docs,candidates,review,out)

def review_variant_docs(docs,candidates,review,out):
    summary=w.read(review/"summary.json")
    require(summary["engine"]==VERSION and summary["observed_pages"]==len(docs)
        and summary["differences"]==0,"accepted static projection")
    tasks,edges,attempts=projection(review/"crawl.sqlite")
    require({t["url"] for t in tasks if t["kind"]=="page"}==set(docs),"durable page population")
    available=defaultdict(Counter);contexts=defaultdict(Counter)
    for kind,url,pos,relation,raw,target,inside,ctx,container in edges:
        if kind!="page" or relation!="link" or not inside:continue
        available[url][(raw,target)]+=1
        c=json.loads(ctx or "{}")
        tag=c.get("html_tag","")
        classes=set(tag.split(".")[1:])
        # Positive listing link classification is possible via saved tag class;
        # ancestor contexts may be truncated. Do not use a guessed container
        # to classify product variation links. Check their raw/target occurrence.
        if VARIANT_CLASS in classes:contexts[url][(raw,target)]+=1
    counts=Counter();diffs=[];rows=[];pairs=set();outside=set();within=set()
    for r in candidates:
        u=r["url"]
        if u not in docs:continue
        expected,unsupported,filter_bars,filter_links=variant_witness(docs[u].body)
        product_counts,product_anchors=product_list_witness(u,docs[u].body,r["kind"])
        counts.update(product_counts)
        for h,n in product_anchors.items():
            if available[u][(h,h)]!=n:
                diffs.append({"url":u,"field":"itemlist_html_anchor_occurrence","target":h,
                              "expected":n,"stored":available[u][(h,h)]})
        counts["itemlist_html_anchor_occurrences_verified"]+=sum(product_anchors.values())
        counts["pages"]+=1;counts["filter_ui_pages"]+=filter_bars>0
        counts["filter_anchor_occurrences"]+=filter_links
        if expected:counts["variant_link_positive_pages"]+=1
        by_href=Counter()
        listing=Counter()
        for (kind,h),n in expected.items():
            by_href[h]+=n;counts[kind+"_occurrences"]+=n
            if kind=="listing_variant":listing[(h,h)]+=n
            pairs.add((u,h))
            if h in docs:within.add((u,h))
            else:outside.add((u,h))
        for h,n in by_href.items():
            if available[u][(h,h)]<n:
                diffs.append({"url":u,"field":"variant_link_occurrence","target":h,
                              "expected_at_least":n,"stored":available[u][(h,h)]})
        if listing!=contexts[u]:
            diffs.append({"url":u,"field":"listing_variant_tag_context",
                "expected":sum(listing.values()),"stored":sum(contexts[u].values())})
        counts["unsupported_variant_links"]+=sum(unsupported.values())
        counts["listing_variant_context_occurrences"]+=sum(contexts[u].values())
        counts["verified_variant_occurrence_lower_bounds"]+=sum(by_href.values())
        counts["pagination_pages"]+=bool(r["query_names"])
        # Preserve the exact query identity even when the page canonical points
        # to the query-free category. No inference of crawl depth or indexability.
        if r["query_names"]:
            require(urlsplit(u).query=="page=2","fixed pagination shape")
            base=u.split("?",1)[0]
            observed=next(t["observation"] for t in tasks if t["kind"]=="page" and t["url"]==u)
            canon=[x.get("target") for x in observed.get("canonical_evidence",[]) if x.get("applicable") is True]
            counts["pagination_self_canonical"]+=canon==[u]
            counts["pagination_base_canonical"]+=canon==[base]
            counts["pagination_base_observed"]+=base in docs
        rows.append({"url":u,"kind":w.strata(r),"variant_links":sum(expected.values()),"listing_links":sum(listing.values()),
            "unsupported_variant_links":sum(unsupported.values()),"filter_bar":bool(filter_bars),"filter_anchors":filter_links,"product_list_witness":dict(product_counts)})
    require(counts["pages"]==len(docs),"review population")
    result={"engine":VERSION,"scope":"literal source variation anchors and positive tag-context evidence",
        "pages":len(docs),"counts":dict(counts),"distinct_variant_pairs":len(pairs),
        "within_observed_variant_pairs":len(within),"outside_observed_variant_pairs":len(outside),
        "distinct_variant_targets":len({t for _,t in pairs}),"differences":diffs,
        "no_live_filter_execution":True,"network_requests":0,"rows":rows}
    with out.open("xb") as f:f.write(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
    require(not diffs,"variant occurrence evidence requires arbitration")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--review",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--pilot",action="store_true");a=p.parse_args();run(a.root,a.review,a.output,pilot=a.pilot)
