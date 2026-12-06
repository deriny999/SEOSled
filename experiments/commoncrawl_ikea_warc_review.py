"""Independent source, content, markup and durable review of sealed IKEA WARC responses.

No actual origin network or browser requests. A synthetic fixture robots
response permits the offline List scheduler only; original robots not observed.
Unobserved target pages and ambiguous source semantics stay explicit.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
import re
from pathlib import Path

from crawler import Claim,Crawl,Profile,Response,inspect_response,origin
from crawl_runner import run_crawl
from crawler_cli import VERSION
from experiments import commoncrawl_ikea_warc as warc
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

FIELDS=("titles","descriptions","h1","meta_robots","x_robots_tag","html_canonicals","http_canonicals")
CONTENT_FIELDS=("h2_count","image_count","image_alt_missing","word_count","content_source","text_sha256")
MARKUP_FIELDS=("json_ld_scripts","json_ld_types","html_hreflang")
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))
def digest(b):return sha256(b).hexdigest()

def value(x):
    """Stable JSON representation of independent literal projections."""
    if isinstance(x,Counter):return sorted((list(k) if isinstance(k,tuple) else k,n) for k,n in x.items())
    return x
def hash_value(x):return digest(encoded(value(x)))

def markup_witness(body,url):
    from lxml import html
    tree=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    nodes=[];invalid=0
    for s in tree.xpath("//script[not(ancestor::template or ancestor::svg or ancestor::math)]"):
        if s.get("type","").split(";",1)[0].strip().lower()!="application/ld+json":continue
        try:data=json.loads(s.text or "")
        except ValueError:invalid+=1;continue
        todo=[data]
        while todo:
            v=todo.pop()
            if isinstance(v,dict):nodes.append(v);todo.extend(v.values())
            elif isinstance(v,list):todo.extend(v)
    def has(v,k):
        t=v.get("@type",[])
        if isinstance(t,str):t=[t]
        return isinstance(t,list) and any(isinstance(x,str) and x.rsplit("/",1)[-1]==k for x in t)
    products=[x for x in nodes if has(x,"Product")]
    groups=[x for x in nodes if has(x,"ProductGroup")]
    offers=[x for x in nodes if has(x,"Offer") or has(x,"AggregateOffer")]
    variants=[x for x in nodes if "hasVariant" in x]
    # Positive literal source witnesses, not price/stock validity or rich-result eligibility.
    return {"product_nodes":len(products),"product_group_nodes":len(groups),"offer_nodes":len(offers),
        "has_variant_nodes":len(variants),"is_variant_of_nodes":sum("isVariantOf" in x for x in nodes),
        "product_sku_nodes":sum(bool(x.get("sku")) for x in products),
        "product_id_nodes":sum(bool(x.get("productID")) for x in products),
        "invalid_json_ld":invalid}

def content_projection(url,response,data):
    from experiments.wcxb_review import independent
    from experiments.govuk_markup_replay import independent_markup,stored_markup
    ref=independent(url,response.body)
    scripts,langs=independent_markup(url,response.body,dict(response.header_lines))
    actual_scripts,actual_langs=stored_markup(data);c=data["content"]
    left={"h2_count":c["h2"]["count"],"image_count":c["images"]["count"],
        "image_alt_missing":c["images"]["alt_missing"],"word_count":c["text"]["word_count"],
        "content_source":c["text"]["source"],"text_sha256":c["text"]["fingerprint_sha256"],
        "json_ld_scripts":actual_scripts,"json_ld_types":data["markup"]["json_ld"]["types"],
        "html_hreflang":actual_langs}
    right={k:ref[k] for k in CONTENT_FIELDS}
    right.update(json_ld_scripts=scripts,json_ld_types=sorted({t for s in scripts for t in s["types"]}),html_hreflang=langs)
    states={}
    for k in (*CONTENT_FIELDS,*MARKUP_FIELDS):
        a,b=left[k],right[k]
        state="unavailable" if a is None and b is None else "match" if a==b else "different"
        states[k]={"state":state,"native_sha256":hash_value(a),"reference_sha256":hash_value(b)}
    totals={"h2":right["h2_count"],"images":right["image_count"],"missing_alt":right["image_alt_missing"],
        "words":right["word_count"],"json_ld_scripts":len(scripts),"json_ld_invalid":sum(not x["valid_json"] for x in scripts),
        "html_hreflang":sum(langs.values())}
    return states,totals

def review_docs(docs,candidates,out,manifest_hash,*,fixture_robots=None):
    from scrapy.http import HtmlResponse
    from experiments.scrapy_public_reference import extraction
    from experiments.same_response_review import review
    from experiments.compare_external import key
    from audit import audit_report
    from findings import collect
    require(docs and len(docs)<=724 and len({origin(u) for u in docs})==1,"one observed archive origin")
    by_url={r["url"]:r for r in candidates}
    require(set(docs)<=set(by_url),"observed subset")
    pages=tuple(u for u in by_url if u in docs)
    seed=pages[0];robots=fixture_robots or "https://www.ikea.com/robots.txt"
    require(origin(seed)==origin(robots) and robots not in docs,"fixture origin")
    out.mkdir(parents=True,exist_ok=False)
    profile=Profile(seed,entry_urls=pages,mode="list",product_token="SeoAuditCrawler",
        rendering="static",request_interval=0,max_attempts=1,max_discovered=len(pages)+20,
        canonical_targets=False,resources=False,probe_sitemap=False)
    tasks=[];edges=[];rows=[];content={};witness={}
    for i,u in enumerate(pages,1):
        response=docs[u]
        require(response.status==200 and re.fullmatch(r"text/html\s*;\s*charset\s*=\s*utf-8",response.header("content-type"),re.I) is not None,"observed UTF-8 HTML")
        response.body.decode("utf-8",errors="strict")
        native=inspect_response(Claim(i,"page",u,1,"archive"),response)
        require(native.reason=="html" and native.state=="done","native source outcome")
        row,fields=extraction(HtmlResponse(url=u,status=200,body=response.body,headers=dict(response.header_lines)))
        row.update(state="observed",independent_fields=fields);rows.append(row)
        tasks.append({"kind":"page","url":u,"state":native.state,"reason":native.reason,"http_status":200,"observation":native.data})
        edges.extend({"source":u,"source_kind":"page","relation":e.relation,"target":e.target,
                      "raw":e.raw,"in_scope":origin(e.target)==origin(seed)} for e in native.references)
        content[u]=content_projection(u,response,native.data)
        witness[u]=markup_witness(response.body,u)
    direct=review({"profile":asdict(profile),"rendering":"static_html","tasks":tasks,"links":edges},{"rows":rows},pages)
    write(out/"direct.json",direct)
    calls=Counter()
    def fetch(c,**kw):
        require((c.kind=="page" and c.url in docs) or (c.kind=="robots" and c.url==robots),"fixed fixture task")
        calls[c.url]+=1;require(calls[c.url]==1,"duplicate fixture")
        return Response(404) if c.kind=="robots" else docs[c.url]
    clock=lambda:1000.
    with Crawl(out/"crawl.sqlite",profile) as crawl:
        result=run_crawl(crawl,fetch,max_requests=len(pages)+5,deadline=clock()+3600,
            wall_clock=clock,monotonic_clock=clock,wait=lambda seconds:None)
        report=crawl.report()
        require(crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not crawl.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
    require(calls==Counter([robots,*pages]) and report["complete"] and not result.stop_reason,"complete offline replay")
    stored=review(report,{"rows":rows},pages);write(out/"stored.json",stored)
    actual_tasks={r["url"]:r for r in report["tasks"] if r["kind"]=="page"}
    require(set(actual_tasks)==set(pages),"stored population")
    actual_edges=defaultdict(Counter)
    for e in report["links"]:
        if e["relation"]=="link" and e["in_scope"]:actual_edges[e["source"]][key(e["target"])]+=1
    native_pairs=set();reference_pairs=set();links=Counter();fields=Counter();totals=Counter();witness_counts=Counter();by_kind=defaultdict(Counter);differences=[];detail=[]
    expected_tasks={r["url"]:r for r in tasks}
    for r in rows:
        u=r["address"];group=warc.strata(by_url[u]);c=by_kind[group];c["pages"]+=1
        expected=Counter(key(x) for x in r["independent_fields"]["links"] if origin(x)==origin(seed))
        got=actual_edges[u]
        links["native"]+=sum(got.values());links["reference"]+=sum(expected.values())
        links["equal_pages"]+=got==expected
        c["internal_link_occurrences"]+=sum(got.values())
        if got!=expected:differences.append({"url":u,"field":"internal_links","native_only":list((got-expected).items()),"reference_only":list((expected-got).items())})
        native_pairs.update((u,t) for t in got if t in docs);reference_pairs.update((u,t) for t in expected if t in docs)
        states,values=content[u]
        s2,v2=content_projection(u,docs[u],actual_tasks[u]["observation"])
        require(states==s2 and values==v2,"direct/stored content projection")
        for k,v in states.items():
            fields[k+":"+v["state"]]+=1;c[k+":"+v["state"]]+=1
            if v["state"]=="different":differences.append({"url":u,"field":k,**v})
        totals.update(values);witness_counts.update(witness[u])
        c["product_positive_pages"]+=bool(witness[u]["product_nodes"])
        c["offer_positive_pages"]+=bool(witness[u]["offer_nodes"])
        c["variant_positive_pages"]+=bool(witness[u]["has_variant_nodes"] or witness[u]["is_variant_of_nodes"])
        # All source extraction observations except transport-specific fetch evidence.
        a={k:v for k,v in expected_tasks[u]["observation"].items() if k!="fetch_evidence"}
        b={k:v for k,v in actual_tasks[u]["observation"].items() if k!="fetch_evidence"}
        require(a==b,"direct/stored native observation")
        detail.append({"url":u,"kind":group,"body_sha256":digest(docs[u].body),"fields":states,"totals":values,"markup_witness":witness[u]})
    for label,v in (("direct",direct),("stored",stored)):
        for e in v["all_value_differences"]:differences.append({"comparison":label,**e})
        for field,states in v["field_counts"].items():
            require(sum(states.values())==len(pages),"first/status denominator")
            if states["different"]:
                differences.append({"comparison":label,"field":field,"first_status_differences":states["different"]})
        require(set(v["all_value_counts"])<={f+":"+state for f in FIELDS for state in ("match","different")},
                "metadata family set")
        for field in FIELDS:
            require(sum(v["all_value_counts"].get(field+":"+k,0) for k in ("match","different"))==len(pages),
                    "metadata family denominator")
    aud=audit_report(report,profile="standard");rules=Counter()
    for r in collect(report,aud).values():
        if r["rule_id"] in ("http.page","http.soft404_candidate","index.noindex","canonical.missing",
            "canonical.invalid","canonical.conflict","canonical.target","markup.jsonld","markup.hreflang.conflict"):
            rules[r["rule_id"]+":"+r["status"]]+=1
    tt,ee,aa=projection(out/"crawl.sqlite")
    require(len(tt)==len(aa)==len(pages)+1 and len(ee)==len(report["links"]),"durable task/edge counts")
    result={"engine":VERSION,"manifest_sha256":manifest_hash,"observed_pages":len(pages),
        "fixture_robots_status":404,"original_robots_observed":False,"original_origin_requests":0,
        "archive_body_bytes":sum(len(d.body) for d in docs.values()),"direct_metadata":direct["all_value_counts"],
        "stored_metadata":stored["all_value_counts"],"direct_first_status":direct["field_counts"],
        "stored_first_status":stored["field_counts"],"links":dict(links),
        "within_observed_graph_pairs":{"native":len(native_pairs),"reference":len(reference_pairs),"equal":native_pairs==reference_pairs},
        "content_markup_fields":dict(fields),"totals":dict(totals),"literal_product_witness":dict(witness_counts),
        "by_kind":{k:dict(v) for k,v in sorted(by_kind.items())},"rule_inventory":dict(rules),
        "durable":{"tasks":len(tt),"edges":len(ee),"attempts":len(aa)},
        "differences":len(differences),"network_replay":0,"full_live_site_claim":False}
    write(out/"pages.json",detail);write(out/"differences.json",differences);write(out/"summary.json",result)
    print(json.dumps({k:v for k,v in result.items() if k not in ("by_kind","direct_first_status","stored_first_status")}),flush=True)
    require(not differences and native_pairs==reference_pairs,"comparison discrepancies need arbitration")

def pilot(root,out):
    p,m,docs,_=warc.load(root,root/"commoncrawl-ikea-warc-pilot-dev29")
    review_docs(docs,p["candidates"],out,warc.digest((root/"commoncrawl-ikea-warc-pilot-dev29"/"manifest.json").read_bytes()))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();pilot(a.root,a.output)
