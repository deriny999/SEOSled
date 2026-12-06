"""Complete the pinned IKEA archive inventory, two explicitly bounded cohorts.

The accepted first 250 responses are immutable. Cohort 03 is admitted only
after the full observed cohort 02 has independently passed both reviews.
No merchant requests, retries, CDX queries, new candidates or policy changes.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
import json
import subprocess

from crawler_cli import VERSION
from experiments import commoncrawl_ikea_warc as w
from experiments import commoncrawl_ikea_cohort01 as first
from experiments.commoncrawl_ikea_warc_review import review_docs
from experiments.commoncrawl_ikea_variant_review import review_variant_docs
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

PARTITION_SHA="7fabebdad886ab10f3afd6c9df2cb8fd4f8aa1e5d7814ab16c35e893bcae01bc"
FIRST_SHA="7c47bd56037de90c7da2be123fde0e9efd19105c878f762a5239e58d33889408"
FIRST_FILES={
 "summary.json":"6ec58e43b1c1930ab633d868a05c306043306479db93bb04e679432af1ca5957",
 "pages.json":"eb7265c9596250df0daf5ad8a5ce809541bc859bd454edcb14562ef6c8bb998c",
 "direct.json":"4c106c5a3ec83e83a31e6640f4561a061e12dbc4e2d242e73751fefb31036ddc",
 "stored.json":"4c106c5a3ec83e83a31e6640f4561a061e12dbc4e2d242e73751fefb31036ddc",
 "differences.json":"4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
 "lineage.json":"ce79d47b5efcbf0d2ef9dad7d7c0c8ea82ed3264dd90c7b857d53709c14f89fe",
}
FIRST_VARIANTS="da6bb9c5abb22cef438200b221c223ed583c0be7997d73cddb9f7a2f7052bd7e"
FILES=tuple(FIRST_FILES)
V=("py314","py311")
def capture_path(root,i):return root/f"commoncrawl-ikea-warc-cohort{i:02d}-dev29"
def review_path(root,i,v):return root/f"commoncrawl-ikea-warc-cohort{i:02d}-review-{v}"
def variant_path(root,i,v):return root/f"commoncrawl-ikea-warc-cohort{i:02d}-variant-{v}.json"
def pair_path(root,i):return root/f"commoncrawl-ikea-warc-cohort{i:02d}-pair.json"

def compare_files(a,b,names):
    hashes={}
    for f in names:
        x,y=(a/f).read_bytes(),(b/f).read_bytes()
        require(x==y,"cross-version receipt "+f);hashes[f]=w.digest(x)
    return hashes

def verify_pair(root,i,docs,candidates,expected_lineage):
    a,b=[review_path(root,i,v) for v in V]
    hashes=compare_files(a,b,FILES)
    summary=w.read(a/"summary.json");lineage=w.read(a/"lineage.json")
    require(lineage==expected_lineage and summary["manifest_sha256"]==hashes["lineage.json"]
        and summary["engine"]==VERSION and summary["observed_pages"]==len(docs)
        and summary["differences"]==0 and w.read(a/"differences.json")==[]
        and summary["within_observed_graph_pairs"]["equal"]
        and summary["links"]["equal_pages"]==len(docs),"accepted source scope")
    for field in ("direct_metadata","stored_metadata"):
        require(len(summary[field])==7 and all(k.endswith(":match") and v==len(docs) for k,v in summary[field].items()),"metadata scope")
    require(sum(summary["content_markup_fields"].values())==9*len(docs)
        and all(k.endswith((":match",":unavailable")) for k in summary["content_markup_fields"]),"content scope")
    x,y,z=projection(a/"crawl.sqlite");q,r,s=projection(b/"crawl.sqlite")
    require((x,y,z)==(q,r,s),"durable cross-version projection")
    require(len(x)==len(z)==len(docs)+1 and len(y)==summary["durable"]["edges"]
        and {t["url"] for t in x if t["kind"]=="page"}==set(docs)
        and all(t["state"]=="done" and t["http_status"]==200 for t in x if t["kind"]=="page"),"durable population")
    pages=w.read(a/"pages.json");require(len(pages)==len(docs) and {t["url"] for t in pages}==set(docs),"page receipt population")
    require(all(t["body_sha256"]==w.digest(docs[t["url"]].body) for t in pages),"page body receipt")
    left,right=[variant_path(root,i,v).read_bytes() for v in V]
    require(left==right,"variant cross-version receipt")
    vs=json.loads(left)
    require(vs["engine"]==VERSION and vs["pages"]==len(docs) and not vs["differences"]
        and {r["url"] for r in vs["rows"]}==set(docs),"variant acceptance")
    return {"cohort":i,"lineage":lineage,"files":hashes,"variant_sha256":w.digest(left),
        "observed":len(docs),"durable":summary["durable"],"network_replay":0}

def anchor(root):
    p,base,_=first.pilot_acceptance(root)
    initial=first.plan(root);capture=root/first.EXPANDED
    require(w.digest((capture/"manifest.json").read_bytes())==FIRST_SHA and initial["partition_sha256"]==PARTITION_SHA,"accepted first capture identity")
    _,m,docs,counts=w._load_plan(initial,capture)
    require(len(docs)==238 and counts=={"verified_html":238} and not set(base)&set(docs),"accepted first population")
    combined={**base,**docs};candidates=p["candidates"]+initial["candidates"]
    lineage={"pilot_manifest_sha256":first.PILOT_SHA,"cohort_manifest_sha256":FIRST_SHA,
        "partition_sha256":PARTITION_SHA,"observed_pages":250,"candidate_count":250,
        "cohort_outcomes":{"verified_html":238},"original_origin_requests":0}
    pair=verify_pair(root,1,combined,candidates,lineage)
    require(pair["files"]==FIRST_FILES and pair["variant_sha256"]==FIRST_VARIANTS,"pinned first review identity")
    cohorts=first.partition(w.inventory(root),p["candidates"])
    require(cohorts[0]==initial["candidates"],"fixed partition")
    return combined,candidates,cohorts,pair

def plan(root,i):
    require(VERSION=="0.6.0-dev.29" and type(i) is int and i in (2,3),"fixed remaining cohort")
    base,candidates,cohorts,prior=anchor(root)
    previous=[]
    if i==3:
        p2=make_plan(cohorts,2,prior,[])
        _,m,docs,counts=w._load_plan(p2,capture_path(root,2))
        require(len(docs)==237 and counts=={"verified_html":237},"complete second cohort before continuation")
        lineage=scope_lineage(p2,m,root,2,docs,counts,cohort_only=True)
        pair=verify_pair(root,2,docs,p2["candidates"],lineage)
        raw=pair_path(root,2).read_bytes()
        require(raw==encoded(pair),"immutable second pair receipt")
        previous=[{"cohort":2,"pair_sha256":w.digest(raw),"manifest_sha256":lineage["capture_manifest_sha256"]}]
    return make_plan(cohorts,i,prior,previous)

def make_plan(cohorts,i,prior,previous):
    rows=cohorts[i-1]
    require(len(rows)==237 and len({x["url"] for x in rows})==237,"fixed cohort population")
    return {"schema":f"ikea-warc-cohort{i:02d}-v1","engine":VERSION,
        "inventory_sha256":w.INVENTORY_SHA,"partition_sha256":PARTITION_SHA,
        "accepted_first":w.digest(encoded(prior)),"accepted_previous":previous,
        "cohort":i,"candidates":rows,"max_requests":len(rows),
        "max_bytes":sum(x["length"] for x in rows),"minimum_interval":1.0,
        "max_seconds":900,"origin_requests":0,"cdx_api_requests":0}

def capture(root,i):
    p=plan(root,i);out=capture_path(root,i)
    require(not out.exists() and not any(capture_path(root,j).exists() for j in range(i+1,4)),"cohort already attempted or later scope exists")
    w._capture_plan(p,out)
    require(plan(root,i)==p,"prior acceptance changed")
    _,_,docs,counts=w._load_plan(p,out)
    require(len(docs)==237 and counts=={"verified_html":237},"record integrity gap; no further acquisition")

def scope_lineage(p,m,root,i,docs,counts,*,cohort_only):
    return {"partition_sha256":PARTITION_SHA,"capture_manifest_sha256":w.digest((capture_path(root,i)/"manifest.json").read_bytes()),
        "plan_sha256":w.digest(encoded(p)),"scope":"cohort_only" if cohort_only else "full_union",
        "cohort":i,"candidate_count":237 if cohort_only else 724,"observed_pages":len(docs),
        "cohort_outcomes":dict(counts),"original_origin_requests":0}

def population(root,i):
    p=plan(root,i);_,m,docs,counts=w._load_plan(p,capture_path(root,i))
    require(len(docs)==237 and counts=={"verified_html":237},"fully verified current cohort")
    if i==2:return docs,p["candidates"],scope_lineage(p,m,root,i,docs,counts,cohort_only=True)
    base,candidates,cohorts,prior=anchor(root)
    p2=make_plan(cohorts,2,prior,[])
    _,_,second,_=w._load_plan(p2,capture_path(root,2))
    require(not set(base)&set(second) and not (set(base)|set(second))&set(docs),"disjoint observed corpus")
    all_docs={**base,**second,**docs};all_candidates=candidates+p2["candidates"]+p["candidates"]
    require(len(all_docs)==len(all_candidates)==724 and set(all_docs)=={r["url"] for r in w.inventory(root)},"entire fixed population")
    lineage=scope_lineage(p,m,root,i,all_docs,counts,cohort_only=False)
    lineage.update(prior_manifest_sha256=[first.PILOT_SHA,FIRST_SHA,p["accepted_previous"][0]["manifest_sha256"]])
    return all_docs,all_candidates,lineage

def review(root,i,v):
    import sys
    require(v in V and sys.version_info[:2]==((3,14) if v=="py314" else (3,11)),"actual interpreter label")
    docs,candidates,lineage=population(root,i);out=review_path(root,i,v)
    review_docs(docs,candidates,out,w.digest(encoded(lineage)))
    w.write(out/"lineage.json",lineage)
    review_variant_docs(docs,candidates,out,variant_path(root,i,v))

def seal(root,i):
    docs,candidates,lineage=population(root,i)
    pair=verify_pair(root,i,docs,candidates,lineage)
    w.write(pair_path(root,i),pair)
    print(json.dumps(pair),flush=True)

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("mode",choices=("prepare","capture","review","seal"))
    a.add_argument("--root",type=Path,required=True);a.add_argument("--cohort",type=int,choices=(2,3),required=True)
    a.add_argument("--version",choices=V);a.add_argument("--archive",action="store_true");p=a.parse_args()
    if p.mode=="prepare":
        require(not p.archive and p.version is None,"offline plan")
        x=plan(p.root,p.cohort);print(json.dumps({k:v for k,v in x.items() if k!="candidates"}),flush=True)
    elif p.mode=="capture":
        require(p.archive and p.version is None,"explicit fixed archive acquisition");capture(p.root,p.cohort)
    elif p.mode=="review":
        require(not p.archive and p.version,"offline review");review(p.root,p.cohort,p.version)
    else:
        require(not p.archive and p.version is None,"offline pair seal");seal(p.root,p.cohort)
if __name__=="__main__":main()
