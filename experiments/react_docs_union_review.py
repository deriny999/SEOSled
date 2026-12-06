"""Unified offline source/content/hreflang graph acceptance for 39 sealed React pages.

Only previously captured documents; no new origins or synthetic HTTP outcomes.
The union manifest is provenance for offline replay, not a new capture receipt.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from crawler_cli import VERSION
from experiments import react_docs_scale as scale
from experiments import react_docs_batch_chain as chain
from experiments.usgs_products26 import acceptance,encoded,require
from experiments.usgs_content_review import review as content_review
from experiments.govuk_link_flag_delta import projection
from experiments import vendure_hreflang_review as oracle

LANGS={"x-default","en","zh-hans","es","fr","ja","tr","ko"}
HOSTS={"react.dev",*(f"{lang}.react.dev" for lang in LANGS-{"x-default","en"})}
CAPTURES={
    0:scale.SOURCE_SHA,
    1:chain.first.FIRST_SHA,
    2:chain.ANCHOR_MANIFEST,
    3:"48a0d1ac2a15794bdf369eb1768b69b5e26f2e4c9f0d7d72d0f5645067b894bd",
    4:"6e7aac02cdd69cbbd1db05fc717cf44f3b8df15b8dfff6b4655977713c876d87",
}

def digest(raw):return sha256(raw).hexdigest()

def population(root):
    require(VERSION=="0.6.0-dev.29","reviewed engine")
    tree,plan=chain.paths(root)
    lineage=chain.next_lineage(root,5)
    require(len(lineage["accepted_prior"])==3,"accepted chain population")
    paths=[root/"react-docs-source-capture-dev28",scale.capture_destination(root,1),
           *(chain.destination(root,i) for i in range(2,5))]
    corpus={};pages=[];parts=[]
    for i,path in enumerate(paths):
        raw=(path/"manifest.json").read_bytes()
        require(digest(raw)==CAPTURES[i],"capture identity")
        if i==0:
            m,docs=scale.source.load(path);selected=scale.source.PAGES
        else:
            m,docs,selected,_,_,_=scale.load(tree,plan,i,root,path)
        robots=docs[scale.source.ROBOTS]
        if scale.source.ROBOTS in corpus:
            require(robots.body==corpus[scale.source.ROBOTS].body,"identical sealed robots body")
        require(not set(selected)&set(pages),"disjoint page population")
        corpus.update(docs);pages.extend(selected)
        parts.append({"batch":i,"manifest_sha256":digest(raw),"pages":list(selected)})
    require(len(pages)==39 and set(corpus)=={scale.source.ROBOTS,*pages},"sealed union population")
    manifest={"schema":"react-docs-offline-union-v1","engine":VERSION,"source_plan_sha256":lineage["plan_sha256"],
        "parts":parts,"accepted_prior":lineage["accepted_prior"],
        "body_sha256":{u:digest(r.body) for u,r in corpus.items()},"network_collection":False}
    return manifest,corpus,tuple(pages)

def reference(url,response):
    from lxml import html
    doc=html.fromstring(response.body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    require(not doc.xpath("//base[@href]"),"unexpected base")
    require(not oracle.header_rows(response.header_lines.get("link",())),"unexpected HTTP alternate")
    rows=[]
    for n in doc.xpath("//link[@hreflang and "+oracle.ACTIVE+"]"):
        if "alternate" not in n.get("rel","").lower().split():continue
        lang=n.get("hreflang");href=n.get("href","")
        p=urlsplit(href)
        require(lang in LANGS and p.scheme=="https" and p.netloc in HOSTS and p.path.startswith("/")
            and not p.query and not p.fragment and not any(c.isspace() for c in href)
            and "%" not in href and "\\" not in href and all(x not in (".","..") for x in p.path.split("/")),
            "alternate outside reviewed reference grammar")
        rows.append(("html",lang,href,lang,href,bool(n.xpath("ancestor::head")),bool(n.xpath("ancestor::body"))))
    require(len(rows)==8 and {r[1] for r in rows}==LANGS,"expected eight declared languages")
    return rows

def expected_graph(url,refs):
    want,rules=oracle.expected(url,refs)
    # The earlier oracle covered a same-origin local commerce sample.
    # A declared translation on a distinct HTTPS origin is external and
    # unobserved in this English-only union, not an observed missing return.
    annotations=Counter()
    for key,n in want["annotations"].items():
        values=list(key)
        if key[9]=="unobserved" and urlsplit(key[4]).netloc!=urlsplit(url).netloc:
            values[9]="external_unobserved"
        annotations[tuple(values)]+=n
    return {**want,"annotations":annotations},rules

def hreflang(corpus,pages,database):
    from experiments.govuk_rule_review import saved_rows
    from audit import audit_report
    from findings import collect
    tasks,links=saved_rows(database)
    actual={t["url"]:t for t in tasks}
    require(set(actual)==set(pages),"observed graph population")
    refs={u:reference(u,corpus[u]) for u in pages}
    counts=Counter();states=Counter();targets=Counter();self_states=Counter()
    expected_rules={};conflicts={};differences=[]
    for u in pages:
        rows=oracle.native_rows(actual[u])
        counts["extraction_pages"]+=1
        counts["annotations"]+=len(refs[u])
        if Counter(rows)!=Counter(refs[u]):differences.append({"url":u,"field":"annotation extraction"})
    report={"profile":{"seed":scale.source.BASE+"/","mode":"list","rendering":"static","resources":False},
        "complete":False,"ready_for_analysis":False,"coverage":{"limited":True,"scope_mode":"list","reasons":["sealed_observed_sample"]},
        "tasks":tasks,"links":links,"sitemap_gaps":[]}
    audit=audit_report(report,profile="standard")
    got={r["url"]:r for r in audit["markup"]["hreflang"]["pages"]}
    require(set(got)==set(refs),"audit graph population")
    for u in pages:
        want,rules=expected_graph(u,refs);value=oracle.actual(got[u])
        expected_rules.update(rules)
        conflicts[(u,None,None,None)]="FAIL" if want["conflicts"] else "PASS"
        for field in want:
            counts["graph_checks"]+=1
            if want[field]!=value[field]:differences.append({"url":u,"field":"graph."+field})
        self_states[want["self_reference"]]+=1
        for row in got[u]["annotations"]:
            info=row["target_observation"];status=200 if row["target"] in refs else None
            counts["target_status_checks"]+=1
            if info["http_status"]!=status or info["non_200"]!=(False if status==200 else None):
                differences.append({"url":u,"field":"target_status"})
        for key,n in want["annotations"].items():
            states[key[7]]+=n;targets[key[9]]+=n
    actual_rules={"markup.hreflang.return":{},"markup.hreflang.conflict":{}}
    for f in collect(report,audit).values():
        if f["rule_id"] in actual_rules:
            discr=f["discriminator"] or [None,None]
            actual_rules[f["rule_id"]][(f["url"],f["target"],*discr)]=f["status"]
    for rule,want in (("markup.hreflang.return",expected_rules),("markup.hreflang.conflict",conflicts)):
        observed=actual_rules[rule]
        for key in set(want)|set(observed):
            counts["rule_checks"]+=1
            if want.get(key)!=observed.get(key):differences.append({"rule":rule,"key":key,"actual":observed.get(key),"expected":want.get(key)})
    return {"counts":dict(counts),"reciprocity_states":dict(states),"target_states":dict(targets),
        "self_states":dict(self_states),"rule_states":{k:dict(Counter(v.values())) for k,v in actual_rules.items()},
        "differences":differences,"network_requests":0}

def write(path,value):
    with path.open("xb") as f:f.write(encoded(value))

def run(root,out):
    from experiments import govuk_p2_pilot as pilot
    manifest,corpus,pages=population(root)
    out.mkdir(parents=True,exist_ok=False)
    source=out/"union";source.mkdir()
    write(source/"manifest.json",manifest)
    replay=out/"source-review"
    with patch.multiple(pilot,SEED=scale.source.BASE+"/",ROBOTS=scale.source.ROBOTS,URLS=pages,
                        load=lambda ignored:(manifest,corpus,set())):
        pilot.replay(source,replay)
    summary=json.loads((replay/"summary.json").read_bytes())
    acceptance(summary,len(pages),digest((source/"manifest.json").read_bytes()))
    db=replay/"crawl.sqlite"
    content=content_review(corpus,pages,db)
    write(out/"content-review.json",content)
    lang=hreflang(corpus,pages,db)
    write(out/"hreflang-review.json",lang)
    tasks,edges,attempts=projection(db)
    result={"engine":VERSION,"pages":len(pages),"union_sha256":digest((source/"manifest.json").read_bytes()),
        "metadata_matches":len(pages)*7,"first_status_matches":len(pages)*8,
        "internal_links":summary["links"]["native"],"content":content["summary"],
        "hreflang":{k:v for k,v in lang.items() if k!="differences"},
        "hreflang_differences":len(lang["differences"]),
        "durable":{"tasks":len(tasks),"edges":len(edges),"attempts":len(attempts)},
        "network_requests":0,"full_site_claim":False}
    write(out/"summary.json",result)
    print(json.dumps(result),flush=True)
    require(not lang["differences"],"hreflang comparison differs")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();run(a.root,a.output)
