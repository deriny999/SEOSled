"""Independent category/facet pair comparison on verified archive responses.

Preserve the initial positive-only pilot gate as evidence. Explicitly empty
listings require two positive text/class witnesses and zero product anchors.
This is source-only, dates may differ; no causal filter or current index claim.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
import json,re
from urllib.parse import urlsplit

from crawler import origin
from crawler_cli import VERSION
from experiments import commoncrawl_faceted_pairs as pair
from experiments import commoncrawl_faceted_index as index
from experiments import commoncrawl_ikea_warc as warc
from experiments.commoncrawl_ikea_warc_review import review_docs
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

PILOT_SHA="3438cec09fad15fd720886fbe53db4295b239f869073609c3ee706e1d0797129"
PILOT_WITNESS="listing-witness.json"
CONTINUATION="commoncrawl-faceted-continuation-dev29"
FILES=("summary.json","pages.json","direct.json","stored.json","differences.json")
V=("py314","py311")

def product_target(url,host):
    if not isinstance(url,str):return False
    try:p=urlsplit(url)
    except ValueError:return False
    return (p.scheme=="https" and p.netloc==host and
        (p.path.startswith("/p/") if host==pair.HOSTS[0] else p.path.startswith("/product/")))

def listing_state(host,tree,product_count,structured_product_count=0):
    title=tree.xpath("//title/text()")
    heading=tree.xpath("//h1//text()")
    if not title or not any(x.strip() for x in heading):return "unavailable"
    if product_count:return "product_links_present"
    if host==pair.HOSTS[0]:
        text=" ".join(" ".join(tree.xpath("//body//text()[not(ancestor::script or ancestor::style or ancestor::noscript or ancestor::template)]")).split())
        markers=tree.xpath("//*[contains(concat(' ',normalize-space(@class),' '),' results-wrapped--no-products ')]")
        if markers and re.search(r"\b0 Results\b",text,re.I) and "there are no products available online or in your local store" in text.lower():
            return "confirmed_empty"
    if structured_product_count>0:return "structured_products_without_anchors"
    return "unavailable"

def load(root,stage):
    p,q=pair.plans(root)
    folder=root/pair.PILOT_DIR
    require(index.digest((folder/"manifest.json").read_bytes())==PILOT_SHA,"pinned pilot capture")
    _,_,docs,states=warc._load_plan(p,folder)
    receipt=index.read(folder/PILOT_WITNESS)
    require(receipt["capture_sha256"]==PILOT_SHA and receipt["verified_html"]==24 and len(receipt["rows"])==24
        and states=={"verified_html":24},"complete pilot receipt")
    if stage=="pilot":return docs,p["candidates"],p["pairs"],{"pilot":PILOT_SHA}
    extra=root/CONTINUATION
    plan=continuation_plan(root)
    _,_,other,states=warc._load_plan(plan,extra)
    require(len(other)==96 and states=={"verified_html":96} and not set(docs)&set(other),"complete disjoint continuation")
    return {**docs,**other},p["candidates"]+q["candidates"],p["pairs"]+q["pairs"],{
        "pilot":PILOT_SHA,"continuation":index.digest((extra/"manifest.json").read_bytes())}

def review_path(root,stage,host,version):
    return root/f"commoncrawl-faceted-{stage}-{host.split('.')[1]}-{version}"

def pair_path(root,stage,version):
    return root/f"commoncrawl-faceted-{stage}-pair-review-{version}.json"

def compare_pairs(docs,candidates,pairs,folders,stage,lineage,out):
    from scrapy.http import HtmlResponse
    from lxml import html
    from experiments.scrapy_public_reference import extraction
    from experiments.compare_external import key
    from experiments.govuk_rule_review import reference_robots
    by_url={r["url"]:r for r in candidates};observations={};actual_links=defaultdict(Counter);diffs=[]
    for host,folder in folders.items():
        tasks,edges,attempts=projection(folder/"crawl.sqlite")
        summary=index.read(folder/"summary.json")
        require(summary["differences"]==0 and summary["within_observed_graph_pairs"]["equal"],"accepted native source comparison")
        pages={u for u in docs if urlsplit(u).netloc==host}
        require({t["url"] for t in tasks if t["kind"]=="page"}==pages,"exact native origin population")
        observations.update({t["url"]:t["observation"] for t in tasks if t["kind"]=="page"})
        for k,u,pos,rel,raw,target,inside,ctx,container in edges:
            if k=="page" and rel=="link" and inside and product_target(target,host):
                actual_links[u][key(target)]+=1
    counts=Counter();rows=[]
    for p in pairs:
        host=p["host"];base,facet=p["base"],p["facet"]
        result={"host":host,"base":base,"facet":facet,"roles":{}}
        sets={}
        for role,u in (("base",base),("facet",facet)):
            d=docs[u];tree=html.fromstring(d.body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
            hr=HtmlResponse(url=u,status=d.status,body=d.body,headers=dict(d.header_lines))
            _,ref=extraction(hr)
            products=Counter(key(v) for v in ref["links"] if product_target(v,host))
            require(None not in products,"valid product references")
            sets[role]=set(products)
            from experiments.commoncrawl_ikea_warc_review import markup_witness
            witness=markup_witness(d.body,u)
            # Literal positive JSON-LD evidence is not an HTML product link.
            structured=witness["product_nodes"]
            native_types=observations[u]["markup"]["json_ld"]["types"]
            if structured and not any(x.rsplit("/",1)[-1]=="Product" for x in native_types):
                diffs.append({"url":u,"field":"literal_product_type_evidence"})
            state=listing_state(host,tree,sum(products.values()),structured)
            if stage=="full":counts["literal_structured_product_nodes"]+=structured
            counts[host+":"+role+":"+state]+=1
            counts["product_anchor_occurrences"]+=sum(products.values())
            if products!=actual_links[u]:
                diffs.append({"url":u,"field":"product_anchor_occurrences","reference":sum(products.values()),"native":sum(actual_links[u].values())})
            canon=ref["html_canonicals"]
            cls="self" if canon==[u] else "base" if canon==[base] else "other_or_absent"
            counts[host+":"+role+":canonical_"+cls]+=1
            robots=reference_robots(hr,ref["x_robots_tag"],True)
            counts[host+":"+role+":noindex_"+("unknown" if robots is None else str(robots["*"]).lower())]+=1
            row={"listing_state":state,"literal_structured_product_nodes":structured,
                "product_anchor_occurrences":sum(products.values()),"unique_product_targets":len(products),
                "canonical_class":cls,"canonical_targets":canon,"noindex_generic":None if robots is None else robots["*"],
                "body_sha256":index.digest(d.body),"timestamp":by_url[u]["timestamp"]}
            if stage=="pilot":row.pop("literal_structured_product_nodes")
            result["roles"][role]=row
        counts["pairs"]+=1;counts["pairs_with_changed_product_link_set"]+=sets["base"]!=sets["facet"]
        result["shared_product_targets"]=len(sets["base"]&sets["facet"])
        result["base_only_product_targets"]=len(sets["base"]-sets["facet"])
        result["facet_only_product_targets"]=len(sets["facet"]-sets["base"])
        delta=abs((datetime.strptime(by_url[base]["timestamp"],"%Y%m%d%H%M%S")-
                   datetime.strptime(by_url[facet]["timestamp"],"%Y%m%d%H%M%S")).total_seconds())
        result["capture_time_delta_seconds"]=int(delta)
        rows.append(result)
    require(len(rows)*2==len(docs) and len(observations)==len(docs),"complete paired population")
    result={"engine":VERSION,"stage":stage,"lineage":lineage,"pages":len(docs),"pairs":len(rows),"counts":dict(counts),
        "differences":diffs,"rows":rows,"network_requests":0,"current_live_claim":False,
        "causal_filter_claim":False}
    index.write(out,result)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
    require(not diffs and not any(v for k,v in counts.items() if k.endswith(":unavailable")),"pair source discrepancy or unavailable listing")
    return result

def review(root,stage,version):
    import sys
    require(sys.version_info[:2]==((3,14) if version=="py314" else (3,11)),"actual interpreter")
    docs,candidates,pairs,lineage=load(root,stage)
    folders={}
    for host in pair.HOSTS:
        selected={u:r for u,r in docs.items() if urlsplit(u).netloc==host}
        subset=[r for r in candidates if r["url"] in selected]
        folder=review_path(root,stage,host,version);folders[host]=folder
        review_docs(selected,subset,folder,index.digest(encoded({"lineage":lineage,"host":host,"stage":stage})),
                    fixture_robots="https://"+host+"/robots.txt")
    compare_pairs(docs,candidates,pairs,folders,stage,lineage,pair_path(root,stage,version))

def review_existing(root,stage,version):
    # Offline arbitration uses the existing accepted source databases and
    # writes a fresh pair receipt, never repeating capture or source replay.
    docs,candidates,pairs,lineage=load(root,stage)
    folders={host:review_path(root,stage,host,version) for host in pair.HOSTS}
    return compare_pairs(docs,candidates,pairs,folders,stage,lineage,pair_path(root,stage,version))

def verify(root,stage):
    docs,candidates,pairs,lineage=load(root,stage)
    hashes={}
    for host in pair.HOSTS:
        a,b=[review_path(root,stage,host,v) for v in V]
        for file in FILES:
            x,y=(a/file).read_bytes(),(b/file).read_bytes();require(x==y,"paired source receipt "+host+"/"+file)
            hashes[host+"/"+file]=index.digest(x)
        require(projection(a/"crawl.sqlite")==projection(b/"crawl.sqlite"),"equal durable origin observations")
        s=index.read(a/"summary.json");require(s["differences"]==0 and s["observed_pages"]==sum(urlsplit(u).netloc==host for u in docs),"observed origin coverage")
    a,b=[pair_path(root,stage,v).read_bytes() for v in V]
    require(a==b,"pair receipt equality");s=json.loads(a)
    require(s["engine"]==VERSION and s["lineage"]==lineage and s["pages"]==len(docs)
        and s["pairs"]*2==len(docs) and not s["differences"] and not any(v for k,v in s["counts"].items() if k.endswith(":unavailable")),"paired acceptance")
    return {"engine":VERSION,"stage":stage,"lineage":lineage,"pages":len(docs),"pairs":len(pairs),"source_hashes":hashes,
            "pair_sha256":index.digest(a),"network_requests":0}

def continuation_plan(root):
    accepted=verify(root,"pilot");p=root/"commoncrawl-faceted-pilot-acceptance.json"
    require(p.read_bytes()==encoded(accepted),"immutable pilot acceptance")
    _,q=pair.plans(root)
    return {**q,"prior_pair_sha256":index.digest(p.read_bytes()),"prior_capture_sha256":PILOT_SHA}

def capture(root):
    p=continuation_plan(root);out=root/CONTINUATION
    warc._capture_plan(p,out)
    require(continuation_plan(root)==p,"prior evidence unchanged")

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("mode",choices=("review","review-existing","seal","capture"))
    ap.add_argument("--root",type=Path,required=True);ap.add_argument("--stage",choices=("pilot","full"))
    ap.add_argument("--version",choices=V);ap.add_argument("--archive",action="store_true");a=ap.parse_args()
    if a.mode=="capture":
        require(a.archive and a.stage is None and a.version is None,"explicit bounded continuation");capture(a.root)
    elif a.mode in ("review","review-existing"):
        import sys
        require(not a.archive and a.stage and a.version and sys.version_info[:2]==((3,14) if a.version=="py314" else (3,11)),"offline review")
        (review if a.mode=="review" else review_existing)(a.root,a.stage,a.version)
    else:
        require(not a.archive and a.stage and a.version is None,"offline seal")
        v=verify(a.root,a.stage);index.write(a.root/f"commoncrawl-faceted-{a.stage}-acceptance.json",v);print(json.dumps(v),flush=True)
if __name__=="__main__":main()
