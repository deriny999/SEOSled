"""Classify literal archive product/source anomalies and dependency declarations.

This is source evidence, not a live product, price, filter or JS result.
No asset collection, anti-bot interaction or origin network.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin,urlsplit
import json,re

from crawler_cli import VERSION
from experiments import commoncrawl_ikea_full as full
from experiments import commoncrawl_ikea_warc as w
from experiments import commoncrawl_ikea_variant_review as variants
from experiments.usgs_products26 import require,encoded

def sku_of_url(url):
    if not isinstance(url,str):return None
    m=re.search(r"-(?:s)?(\d{8})/$",urlsplit(url).path)
    return m[1] if m else None

def product_relation(url,product,canonicals):
    target=product.get("url")
    sku=product.get("sku")
    digits=sku.replace(".","") if isinstance(sku,str) and re.fullmatch(r"\d{3}\.\d{3}\.\d{2}",sku) else None
    original=sku_of_url(url);other=sku_of_url(target)
    if target==url and digits==original and original is not None:return "exact"
    if url.endswith("?") and target==url[:-1] and digits==original and canonicals==[target]:
        return "empty_query_canonical"
    if target!=url and canonicals==[target] and digits and other==digits and digits!=original:
        return "canonical_to_different_sku"
    if target!=url and canonicals==[target] and digits and other==digits==original:
        return "canonical_url_same_sku"
    return "other_source_difference"

def run(docs,candidates,variant_receipt,out):
    from lxml import html
    require(variant_receipt["pages"]==len(docs) and not variant_receipt["differences"],"accepted variant population")
    counts=Counter();offers=Counter();origins=Counter();assets=set();same_origin=set();issues=[];by_url={r["url"]:r for r in candidates}
    require(set(docs)<=set(by_url),"observed source scope")
    for u,response in docs.items():
        doc=html.fromstring(response.body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
        counts["pages"]+=1;counts["empty_query_separator_pages"]+=u.endswith("?")
        canon=[x.get("href") for x in doc.xpath("//head//link[@href and @rel]") if "canonical" in x.get("rel","").lower().split()]
        objects=[]
        for n in doc.xpath("//script[not(ancestor::template or ancestor::svg or ancestor::math)]"):
            if n.get("type","").split(";",1)[0].strip().lower()!="application/ld+json":continue
            try:x=json.loads(n.text or "")
            except ValueError:continue
            if isinstance(x,dict):objects.append(x)
        product=[x for x in objects if x.get("@type")=="Product"]
        items=[x for x in objects if x.get("@type")=="ItemList"]
        if by_url[u]["kind"]=="product":
            counts["product_pages"]+=1
            if len(product)==1:
                p=product[0];relation=product_relation(u,p,canon)
                counts["product_relation_"+relation]+=1
                if relation!="exact":issues.append({"url":u,"kind":relation,"product_url":p.get("url"),"sku":p.get("sku"),"canonical":canon})
                a=p.get("offers")
                offers["object_"+str(a.get("@type")) if isinstance(a,dict) else "list_"+str(len(a)) if isinstance(a,list) else type(a).__name__]+=1
            else:counts["product_top_level_unavailable"]+=1
        elif len(items)==1 and isinstance(items[0].get("itemListElement"),list):
            counts["itemlist_pages"]+=1
            item=items[0];anchors={a.get("href") for a in doc.xpath("//a[@href]")}
            missing=[x["url"] for x in item["itemListElement"] if isinstance(x,dict) and variants.absolute_product(x.get("url")) and x["url"] not in anchors]
            if missing:
                counts["itemlist_pages_missing_anchors"]+=1;counts["itemlist_missing_anchor_rows"]+=len(missing)
                issues.append({"url":u,"kind":"itemlist_without_html_anchor","rows":len(missing)})
        declared=set()
        for node in doc.xpath("//script[@src]"):
            src=node.get("src")
            target=urljoin(u,src);p=urlsplit(target)
            if p.scheme not in ("http","https") or not p.hostname:
                counts["unsupported_script_refs"]+=1;continue
            counts["script_src_occurrences"]+=1;origins[p.netloc]+=1;assets.add(target);declared.add(target)
            if p.scheme=="https" and p.netloc==urlsplit(u).netloc:
                counts["same_origin_script_occurrences"]+=1;same_origin.add(target)
            counts["query_script_occurrences"]+=bool(p.query)
            counts["module_script_occurrences"]+=node.get("type")=="module"
        counts["positive_script_pages"]+=bool(declared)
        counts["external_script_pages"]+=any(urlsplit(x).netloc!=urlsplit(u).netloc for x in declared)
    require(counts["pages"]==len(docs),"complete population")
    old=variant_receipt["counts"]
    require(counts["itemlist_missing_anchor_rows"]==old.get("itemlist_product_rows_without_html_anchor",0) and
            counts["itemlist_pages"]==old.get("itemlist_pages",0),"independent source list denominator")
    require(sum(v for k,v in counts.items() if k.startswith("product_relation_"))==old.get("one_top_level_product_pages",0),"product denominator")
    result={"engine":VERSION,"pages":len(docs),"counts":dict(counts),"offer_shapes":dict(offers),
        "distinct_script_urls":len(assets),"distinct_same_origin_script_urls":len(same_origin),
        "distinct_script_origins":len(origins),"script_origin_occurrences":dict(sorted(origins.items())),
        "source_issues":issues,"asset_requests":0,"network_requests":0,"live_site_claim":False}
    with out.open("xb") as f:f.write(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k!="source_issues"}|{"source_issue_rows":len(issues)}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--cohort",type=int,choices=(2,3),required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    docs,candidates,_=full.population(a.root,a.cohort)
    run(docs,candidates,w.read(full.variant_path(a.root,a.cohort,"py314")),a.output)
