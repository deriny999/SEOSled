"""Extended source review of the sealed 200-route multilingual Vendure sample."""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit

from crawler import Response,origin
from crawler_cli import VERSION
from experiments.vendure_browser_review import load_scale_sample,BASE
from experiments.vendure_hreflang_review import SAMPLE_SHA
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_content_review import review as content_review
from experiments.usgs_products26 import encoded,require

OLD_SUMMARY="vendure-hreflang-dev28-final"
VERSIONS=("py314","py311")

def read(path):return json.loads(path.read_bytes())
def digest(raw):return sha256(raw).hexdigest()
def write(path,value):
    with path.open("xb") as f:f.write(encoded(value))

def run(root,version,out):
    from experiments.govuk_rule_review import saved_rows
    from scrapy.http import HtmlResponse
    from experiments.scrapy_public_reference import extraction
    from experiments.same_response_review import review
    from experiments.compare_external import key
    from audit import audit_report
    from findings import collect
    require(VERSION=="0.6.0-dev.29" and version in VERSIONS,"engine/scope identity")
    sample=root/"acceptance-1.0-vendure"/"browser-sample-200-dev13"
    load_scale_sample(sample,SAMPLE_SHA,0)
    manifest=read(sample/"sample-manifest.json")
    pages=tuple(r["url"] for r in manifest["responses"])
    require(len(pages)==len(set(pages))==200,"sample population")
    by_url={r["url"]:r for r in manifest["responses"]}
    docs={};independent=[]
    for r in manifest["responses"]:
        u=r["url"];body=(sample/r["body"]).read_bytes()
        require(digest(body)==r["sha256"],"body identity")
        h={k:tuple(v) for k,v in r["headers"].items()}
        docs[u]=Response(200,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)
        row,fields=extraction(HtmlResponse(url=u,status=200,body=body,headers=h))
        row.update(state="observed",independent_fields=fields);independent.append(row)
    folder=root/f"vendure-hreflang-dev29-{version}"
    old=read(root/OLD_SUMMARY/"summary.json");new=read(folder/"summary.json")
    require(old["engine"]=="0.6.0-dev.28" and new["engine"]==VERSION and
            {k:v for k,v in old.items() if k!="engine"}=={k:v for k,v in new.items() if k!="engine"}
            and new["differences"]==0,"language graph parity")
    database=folder/"crawl.sqlite";tasks,links=saved_rows(database)
    t={r["url"]:r for r in tasks}
    require(set(t)==set(pages) and len(tasks)==200,"durable page set")
    report={"profile":{"seed":BASE,"mode":"list","rendering":"static","resources":False},
        "complete":False,"ready_for_analysis":False,"coverage":{"limited":True,"scope_mode":"list","reasons":["sealed_observed_sample"]},
        "tasks":tasks,"links":links,"sitemap_gaps":[]}
    compared=review(report,{"rows":independent},pages)
    require(compared["all_value_counts"]=={f+":match":200 for f in
        ("titles","descriptions","h1","meta_robots","x_robots_tag","html_canonicals","http_canonicals")}
        and not compared["all_value_differences"],"metadata comparison")
    actual=defaultdict(Counter)
    for e in links:
        if e["relation"]=="link" and e["in_scope"]:actual[e["source"]][key(e["target"])]+=1
    internal=0
    placement=Counter();groups=defaultdict(Counter)
    for r in independent:
        u=r["address"];ref=r["independent_fields"]
        expected=Counter(key(x) for x in ref["links"] if origin(x)==origin(BASE))
        require(actual[u]==expected,"internal anchor multiset")
        internal+=sum(expected.values())
        from lxml import html
        doc=html.fromstring(docs[u].body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
        refs=[(n.get("href",""),"head" if n.xpath("ancestor::head") else "body" if n.xpath("ancestor::body") else "outside")
              for n in doc.xpath("//link[@rel]") if "canonical" in n.get("rel","").lower().split()]
        native=[(n["raw"],n["placement"]) for n in t[u]["observation"]["canonical_evidence"] if n["source"]=="html"]
        require(refs==native,"canonical placement")
        label=refs[0][1] if refs else "absent"
        placement[label]+=1
        groups[by_url[u]["kind"]]["pages"]+=1;groups[by_url[u]["kind"]]["canonical_"+label]+=1
    content=content_review(docs,pages,database)
    audit=audit_report(report,profile="standard")
    findings=collect(report,audit)
    missing={u for u in pages if by_url[u]["kind"]=="known_missing"}
    soft={x["url"] for x in findings.values() if x["rule_id"]=="http.soft404_candidate" and x["status"]=="FAIL"}
    require(soft==missing and len(soft)==2,"known missing controls")
    rows,edges,attempts=projection(database)
    require(len(rows)==len(attempts)==201 and len({r["url"] for r in rows})==201,"durable population")
    result={"engine":VERSION,"pages":200,"sample_sha256":SAMPLE_SHA,"metadata_families":1400,
        "internal_links":internal,"canonical_placement":dict(placement),
        "by_kind":{k:dict(v) for k,v in sorted(groups.items())},"content":content["summary"],
        "known_missing_detected":len(soft),"false_positive_soft404":len(soft-missing),
        "hreflang":new["counts"],"durable":{"tasks":len(rows),"edges":len(edges),"attempts":len(attempts)},
        "network_requests":0,"full_corpus_claim":False}
    out.mkdir(parents=True,exist_ok=False)
    write(out/"content.json",content);write(out/"summary.json",result);print(json.dumps(result),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--version",choices=VERSIONS,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.version,a.output)
