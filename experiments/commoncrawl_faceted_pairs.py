"""Paired archived category/facet controls from the fixed retail index.

Each selected base has an independently indexed filtered response. Preserve
the exact source address and capture time; no generated live filter URL.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from pathlib import Path
import json
from urllib.parse import urlsplit

from crawler_cli import VERSION
from experiments import commoncrawl_faceted_index as index
from experiments import commoncrawl_ikea_warc as warc
from experiments.usgs_products26 import encoded,require

INVENTORY_SHA="64d9d7a97460e501997a75a14a0e5225e51014cb915a6f4c35dbc0b856493f36"
PILOT_PAIRS_PER_HOST=6
TOTAL_PAIRS_PER_HOST=30
HOSTS=("www.homedepot.com","www.rei.com")
PILOT_DIR="commoncrawl-faceted-pilot-dev29"

def inventory(root):
    p=root/"commoncrawl-faceted-index-dev29-candidates.json"
    raw=p.read_bytes();require(index.digest(raw)==INVENTORY_SHA,"pinned faceted inventory")
    m=json.loads(raw);rows=m["candidates"]
    require(len(rows)==len({r["url"] for r in rows})==13025 and m["verified_html"]==0,"fixed candidate inventory")
    for r in rows:
        require(index.candidate({"url":r["url"],"status":"200","mime-detected":"text/html",
            "filename":r["filename"],"offset":r["offset"],"length":r["length"],"digest":r["payload_digest"]},
            r["timestamp"])==r,"candidate identity")
    return rows

def parent_candidate(row):
    u=row["url"];p=urlsplit(u)
    if row["kind"]=="rei_facet":return u.split("/f/",1)[0]
    if row["kind"]=="home_depot_multi_facet" and "/N-" in p.path:
        path,code=p.path.rsplit("/N-",1);parts=path.split("/");codes=code.split("Z")
        if len(parts)>=4 and len(codes)>=3:
            return "https://"+p.netloc+"/".join(parts[:-1])+"/N-"+"Z".join(codes[:2])
    return None

def paired(rows):
    by={r["url"]:r for r in rows};groups=defaultdict(lambda:defaultdict(list))
    for r in rows:
        p=parent_candidate(r)
        if p not in by:continue
        host=urlsplit(r["url"]).netloc
        require(urlsplit(p).netloc==host,"same-origin base/facet pair")
        groups[host][p].append(r["url"])
    require({host:sum(len(v) for v in groups[host].values()) for host in HOSTS}=={
        HOSTS[0]:203,HOSTS[1]:377} and {host:len(groups[host]) for host in HOSTS}=={
        HOSTS[0]:99,HOSTS[1]:184},"paired index denominator")
    result=[]
    for host in HOSTS:
        bases=sorted(groups[host])
        chosen=index.idx.spaced(bases,TOTAL_PAIRS_PER_HOST)
        require(len(chosen)==TOTAL_PAIRS_PER_HOST,"fixed distinct base selection")
        for u in chosen:
            # One deterministic facet per base; no overlap, keep actual index row.
            v=sorted(groups[host][u])[0]
            result.append({"host":host,"base":u,"facet":v})
    require(len({u for pair in result for u in (pair["base"],pair["facet"])})==120,"disjoint selected URLs")
    return by,result

def plans(root):
    by,pairs=paired(inventory(root));pilot=[];remaining=[]
    for host in HOSTS:
        group=[p for p in pairs if p["host"]==host]
        control=index.idx.spaced(group,PILOT_PAIRS_PER_HOST)
        pilot.extend(control);remaining.extend(p for p in group if p not in control)
    def make(name,group):
        candidates=[by[u] for p in group for u in (p["base"],p["facet"])]
        return {"schema":f"faceted-warc-{name}-v1","engine":VERSION,"inventory_sha256":INVENTORY_SHA,
            "paired_scope_sha256":index.digest(encoded(pairs)),"pairs":group,"candidates":candidates,
            "max_requests":len(candidates),"max_bytes":sum(r["length"] for r in candidates),
            "minimum_interval":1.0,"max_seconds":120 if name=="pilot" else 480,
            "origin_requests":0,"cdx_api_requests":0}
    return make("pilot",pilot),make("continuation",remaining)

def inspect(root,out,plan):
    from lxml import html
    p,m,docs,outcomes=warc._load_plan(plan,out)
    rows=[];counts=Counter();mimes=Counter()
    for pair in p["pairs"]:
        for role in ("base","facet"):
            u=pair[role];r=docs.get(u)
            if r is None:continue
            mimes[r.header("content-type")]+=1
            try:r.body.decode("utf-8",errors="strict")
            except UnicodeError:counts["invalid_utf8"]+=1;continue
            tree=html.fromstring(r.body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
            titles=tree.xpath("//title/text()");h1=tree.xpath("//h1//text()")
            products=Counter()
            for n in tree.xpath("//a[@href]"):
                from urllib.parse import urljoin
                try:
                    target=urljoin(u,n.get("href"));q=urlsplit(target)
                    if q.netloc==pair["host"] and (q.path.startswith("/p/") if pair["host"]==HOSTS[0] else q.path.startswith("/product/")):
                        products[target]+=1
                except ValueError:continue
            positive=bool(titles and any(x.strip() for x in h1) and products)
            counts[pair["host"]+":"+role+":positive"]+=positive
            counts[pair["host"]+":"+role+":observed"]+=1
            rows.append({"url":u,"host":pair["host"],"role":role,"positive_listing_witness":positive,
                "product_anchor_occurrences":sum(products.values()),"unique_product_anchor_targets":len(products),
                "title_count":len(titles),"h1_text_count":len(h1),"body_sha256":index.digest(r.body)})
    result={"engine":VERSION,"plan_sha256":index.digest((out/"plan.json").read_bytes()),
        "capture_sha256":index.digest((out/"manifest.json").read_bytes()),"planned":len(p["candidates"]),
        "verified_html":len(docs),"outcomes":dict(outcomes),"mimes":dict(mimes),"counts":dict(counts),"rows":rows,
        "origin_requests":0,"network_requests":0}
    index.write(out/"listing-witness.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
    require(len(docs)==len(p["candidates"]) and all(r["positive_listing_witness"] for r in rows)
        and len(rows)==len(docs),"positive archived listing gate")
    return docs,result

def pilot(root):
    p,_=plans(root);out=root/PILOT_DIR
    warc._capture_plan(p,out);inspect(root,out,p)

if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("mode",choices=("prepare","pilot"))
    a.add_argument("--root",type=Path,required=True);a.add_argument("--archive",action="store_true");p=a.parse_args()
    if p.mode=="prepare":
        require(not p.archive,"offline plan")
        for row in plans(p.root):print(json.dumps({k:v for k,v in row.items() if k not in ("candidates","pairs")}),flush=True)
    else:require(p.archive,"explicit paired archive pilot");pilot(p.root)
