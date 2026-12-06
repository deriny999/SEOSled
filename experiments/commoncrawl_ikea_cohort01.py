"""First expanded IKEA archived cohort, with immutable pilot and full partition.

Partition the 712 never-attempted indexed candidates into three disjoint
stratified groups. Only the first cohort is admitted by this adapter.
All range requests go to the public archive, not the merchant.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
import json

from crawler_cli import VERSION
from experiments import commoncrawl_ikea_warc as w
from experiments.commoncrawl_ikea_warc_review import review_docs
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import require,encoded

PILOT_SHA="ea382e2c4fb847b7ce5877c286071eef2aaf1f1398236cbd2eb62749ed3179dd"
PILOT="commoncrawl-ikea-warc-pilot-dev29"
EXPANDED="commoncrawl-ikea-warc-cohort01-dev29"
FIELDS=("summary.json","pages.json","direct.json","stored.json","differences.json")

def partition(inventory,pilot):
    seen={x["url"] for x in pilot}
    require(len(seen)==12 and seen<={x["url"] for x in inventory},"pilot subset")
    groups=defaultdict(list)
    for r in inventory:
        if r["url"] not in seen:groups[w.strata(r)].append(r)
    require({k:len(v) for k,v in groups.items()}=={"category_plain":112,"product_plain":600},"remaining strata")
    cohorts=[]
    for i in range(3):
        candidates=[]
        for kind in ("category_plain","product_plain"):
            candidates.extend(sorted(groups[kind],key=lambda x:x["url"])[i::3])
        cohorts.append(candidates)
    flat=[x["url"] for batch in cohorts for x in batch]
    require([len(v) for v in cohorts]==[238,237,237] and len(flat)==len(set(flat))==712
        and set(flat)|seen=={r["url"] for r in inventory} and not seen.intersection(flat),"complete partition")
    return cohorts

def pilot_acceptance(root):
    source=root/PILOT
    require(w.digest((source/"manifest.json").read_bytes())==PILOT_SHA,"pinned pilot capture")
    p,m,docs,counts=w.load(root,source)
    require(len(docs)==12 and counts=={"verified_html":12},"complete pilot evidence")
    a,b=[root/f"commoncrawl-ikea-warc-pilot-review-{v}" for v in ("py314","py311")]
    hashes={}
    for f in FIELDS:
        left=(a/f).read_bytes();right=(b/f).read_bytes()
        require(left==right,"pilot cross-version receipt")
        hashes[f]=w.digest(left)
    summary=w.read(a/"summary.json")
    require(summary["engine"]==VERSION and summary["manifest_sha256"]==PILOT_SHA and
        summary["observed_pages"]==12 and summary["differences"]==0 and summary["links"]=={"native":1169,"reference":1169,"equal_pages":12}
        and summary["within_observed_graph_pairs"]["equal"] and summary["content_markup_fields"]==
        {f+":match":12 for f in ("h2_count","image_count","image_alt_missing","word_count","content_source","text_sha256","json_ld_scripts","json_ld_types","html_hreflang")},
        "pilot acceptance")
    require(projection(a/"crawl.sqlite")==projection(b/"crawl.sqlite"),"pilot durable equality")
    return p,docs,hashes

def plan(root):
    require(VERSION=="0.6.0-dev.29","reviewed engine")
    p,_,hashes=pilot_acceptance(root)
    cohorts=partition(w.inventory(root),p["candidates"])
    frozen={"schema":"ikea-remaining-archive-partition-v1","inventory_sha256":w.INVENTORY_SHA,
            "pilot_manifest_sha256":PILOT_SHA,"cohorts":cohorts}
    rows=cohorts[0]
    return {"schema":"ikea-warc-cohort01-v1","engine":VERSION,"inventory_sha256":w.INVENTORY_SHA,
            "pilot_manifest_sha256":PILOT_SHA,"pilot_acceptance_sha256":hashes,
            "partition_sha256":w.digest(encoded(frozen)),"cohort":1,"candidates":rows,
            "future_cohort_sizes":[len(v) for v in cohorts[1:]],
            "max_requests":len(rows),"max_bytes":sum(x["length"] for x in rows),
            "minimum_interval":1.0,"max_seconds":900,"origin_requests":0,"cdx_api_requests":0}

def capture(root):
    p=plan(root);out=root/EXPANDED
    require(not out.exists(),"cohort already attempted")
    w._capture_plan(p,out)
    require(plan(root)==p,"prior evidence changed")

def review(root,out):
    p=plan(root);old,base,_=pilot_acceptance(root)
    _,m,docs,counts=w._load_plan(p,root/EXPANDED)
    require(not set(base)&set(docs),"disjoint captures")
    lineage={"pilot_manifest_sha256":PILOT_SHA,"cohort_manifest_sha256":w.digest((root/EXPANDED/"manifest.json").read_bytes()),
            "partition_sha256":p["partition_sha256"],"observed_pages":len(base)+len(docs),
            "candidate_count":250,"cohort_outcomes":dict(counts),"original_origin_requests":0}
    review_docs({**base,**docs},[*old["candidates"],*p["candidates"]],out,w.digest(encoded(lineage)))
    w.write(out/"lineage.json",lineage)

if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("mode",choices=("prepare","capture","review"))
    a.add_argument("--root",type=Path,required=True);a.add_argument("--output",type=Path);a.add_argument("--archive",action="store_true");p=a.parse_args()
    if p.mode=="prepare":
        require(not p.archive and p.output is None,"offline prepare");x=plan(p.root)
        print(json.dumps({k:v for k,v in x.items() if k!="candidates"}|{"strata":dict(Counter(w.strata(v) for v in x["candidates"]))}),flush=True)
    elif p.mode=="capture":require(p.archive and p.output is None,"explicit one archive cohort");capture(p.root)
    else:require(not p.archive and p.output is not None,"offline review");review(p.root,p.output)
