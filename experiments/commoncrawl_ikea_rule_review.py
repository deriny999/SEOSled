"""Independent rule and observed-graph acceptance for the sealed IKEA population.

Only actually archived HTTP observations. No independent historical robots
claim, no complete-site depth/orphan or redirect inference.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
import json
import re
from pathlib import Path

from crawler import origin
from crawler_cli import VERSION
from experiments import commoncrawl_ikea_full as full
from experiments import commoncrawl_ikea_warc as w
from experiments.usgs_products26 import encoded,require

def run(docs,review,out,*,canonical_header_scope=None):
    from scrapy.http import HtmlResponse
    from audit import audit_report
    from findings import collect
    from experiments import govuk_rule_review as oracle
    from experiments.scrapy_public_reference import extraction
    from experiments.compare_external import key
    from experiments.wcxb_review import independent as content_reference
    from experiments.govuk_markup_replay import independent_markup
    P,F,U,N=oracle.PASS,oracle.FAIL,oracle.UNKNOWN,oracle.NA
    header_scope=canonical_header_scope or oracle.canonical_oracle_header_scope
    tasks,links=oracle.saved_rows(review/"crawl.sqlite")
    require(len(tasks)==len(docs) and {t["url"] for t in tasks}==set(docs),"observed population")
    refs={};omitted=Counter()
    for u,response in docs.items():
        require(response.status==200 and re.fullmatch(r"text/html\s*;\s*charset\s*=\s*utf-8",response.header("content-type"),re.I) is not None,"reviewed source")
        hr=HtmlResponse(url=u,status=response.status,body=response.body,headers=dict(response.header_lines))
        _,m=extraction(hr)
        r={"status":200,"html":True,"meta":m,"robots":oracle.reference_robots(hr,m["x_robots_tag"],True),
            "links":Counter(key(v) for v in m["links"] if origin(v)==origin(u)),
            "content":content_reference(u,response.body),
            "scripts":independent_markup(u,response.body,dict(response.header_lines))[0],"canonical":None}
        hc,lc=m["html_canonicals"],m["http_canonicals"]
        if (hc is not None and lc==[] and header_scope(response.header_lines.get("link",()))
                and not m["canonical_outside_head"] and all(key(v) is not None for v in hc)):
            r["canonical"]=set(key(v) for v in hc+lc)
        refs[u]=r
    report={"profile":{"seed":next(iter(docs)),"mode":"list","rendering":"static","resources":False},
        "complete":False,"ready_for_analysis":False,
        "coverage":{"limited":True,"scope_mode":"list","reasons":["observed_historical_archive"]},
        "tasks":tasks,"links":links,"sitemap_gaps":[]}
    audit=audit_report(report,profile="standard");findings=collect(report,audit)
    actual={(x["rule_id"],x["url"],x["target"],x["discriminator"]):x["status"]
            for x in findings.values() if x["rule_id"]=="index.noindex" or x["discriminator"] is None}
    checks=Counter();states=defaultdict(Counter);diffs=[]
    def check(rule,url,want,target=None,agent=None):
        got=actual.get((rule,url,target,agent))
        checks[rule+(":match" if got==want else ":different")]+=1
        states[rule][want]+=1
        if want!=got:diffs.append({"rule":rule,"url":url,"target":target,"agent":agent,"expected":want,"actual":got})
    dup=defaultdict(lambda:defaultdict(list))
    available={}
    for rule,field in (("dup.title","titles"),("dup.description","descriptions")):
        available[rule]=all(len(r["meta"][field])<=1 for r in refs.values())
    available["dup.text"]=True
    for u,r in refs.items():
        for rule,field in (("dup.title","titles"),("dup.description","descriptions")):
            val=r["meta"][field]
            if len(val)==1 and val[0].strip():dup[rule][" ".join(val[0].split())].append(u)
        c=r["content"]
        if c["word_count"]>=20 and c["text_sha256"]:dup["dup.text"][c["text_sha256"]].append(u)
    duplicate={k:{u for members in groups.values() if len(members)>1 for u in members} for k,groups in dup.items()}
    canonical_expected=set()
    for u,r in refs.items():
        check("http.page",u,P);check("http.network",u,P);check("render.incomplete",u,oracle.NOT_RUN)
        check("http.redirect_chain",u,P)
        if r["robots"] is None:omitted["complex_header_robots"]+=1
        else:
            for agent in oracle.AGENTS:
                val=r["robots"][agent]
                check("index.noindex",u,N if agent!="*" and r["robots"]["*"] is True else F if val is True else P if val is False else U,agent=agent)
        for field,n in (("titles","title"),("descriptions","description"),("h1","h1")):
            vals=r["meta"][field]
            check("meta."+n+".missing",u,P if vals else F)
            check("meta."+n+".empty",u,(F if any(not x.strip() for x in vals) else P) if vals else N)
            check("meta."+n+".multiple",u,(F if len(vals)>1 else P) if vals else N)
        if r["canonical"] is None:omitted["complex_canonical_oracle"]+=1
        else:
            c=r["canonical"];check("canonical.missing",u,F if not c else P);check("canonical.invalid",u,P)
            check("canonical.conflict",u,F if len(c)>1 else P)
            check("canonical.cycle",u,oracle.canonical_cycle_reference(u,refs))
            for target in c:
                canonical_expected.add((u,target));check("canonical.target",u,oracle.canonical_target_reference(target,refs),target=target)
        for rule in available:
            if not available[rule]:omitted[rule]+=1;continue
            check(rule,u,F if u in duplicate.get(rule,set()) else U)
        c=r["content"];check("image.alt",u,N if not c["image_count"] else F if c["image_alt_missing"] else P)
        check("markup.jsonld",u,F if any(not s["valid_json"] for s in r["scripts"]) else P if r["scripts"] else N)
        check("graph.orphan",u,U)
    got_can={(u,t) for rule,u,t,a in actual if rule=="canonical.target" and refs[u]["canonical"] is not None}
    require(got_can==canonical_expected,"canonical target population")
    pairs={(u,v) for u,r in refs.items() for v in r["links"]}
    require({(u,v) for rule,u,v,a in actual if rule=="link.target"}==pairs,"internal link target population")
    for u,v in sorted(pairs):
        check("link.target",u,P if v in refs else U,target=v)
        check("link.network",u,P if v in refs else U,target=v)
    inbound=defaultdict(Counter)
    for u,r in refs.items():
        for v,n in r["links"].items():inbound[v][u]+=n
    graph=Counter();site={r["url"]:r for r in audit["site"]["pages"]}
    require(set(site)==set(refs) and audit["site"]["graph_status"]=="partial","observed graph scope")
    for u,r in refs.items():
        for field,want in (("inlinks",sum(inbound[u].values())),("unique_inlink_sources",len(inbound[u])),
                           ("outlinks",sum(r["links"].values())),("unique_outlinks",len(r["links"])),("depth",None)):
            got=site[u][field]
            graph[field+(":match" if got==want else ":different")]+=1
            if got!=want:diffs.append({"rule":"graph."+field,"url":u,"expected":want,"actual":got})
    result={"engine":VERSION,"pages":len(docs),"checked_rule_count":len(states),"rule_checks":dict(checks),
        "expected_states":{k:dict(v) for k,v in sorted(states.items())},"graph_checks":dict(graph),"graph_status":"partial",
        "internal_link_pairs":len(pairs),"observed_link_pairs":sum(v in refs for u,v in pairs),
        "unobserved_link_pairs":sum(v not in refs for u,v in pairs),
        "duplicate_pages":{k:len(duplicate.get(k,set())) for k in available},"omitted":dict(omitted),
        "differences":sorted(diffs,key=lambda d:json.dumps(d,sort_keys=True,ensure_ascii=True)),
        "actual_origin_robots_observed":False,"network_requests":0,"full_site_claim":False}
    with out.open("xb") as f:f.write(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k!="differences"}|{"differences":len(diffs)}),flush=True)
    require(not diffs,"independent selected rule or graph discrepancy")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--cohort",type=int,choices=(1,2,3),required=True);p.add_argument("--version",choices=full.V,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    if a.cohort==1:docs,*_=full.anchor(a.root)
    else:docs,*_=full.population(a.root,a.cohort)
    run(docs,full.review_path(a.root,a.cohort,a.version),a.output)
