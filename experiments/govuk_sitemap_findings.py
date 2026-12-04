"""Read-only combined real sitemap membership and saved-page findings review.

No live requests, no full-site discovery or search-index status claim. The
captured maps and page responses have distinct collection windows. Only
three sealed child maps and actually observed page tasks are represented.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Response, inspect_response, origin
from crawler_cli import VERSION
from audit import audit_report
from findings import collect
from experiments.compare_external import key
from experiments.govuk_sitemap_inventory import INDEX, load_body, parse_xml
from experiments.govuk_rule_review import saved_rows, reference_robots, canonical_oracle_header_scope
from experiments.govuk_p2_batch import candidates, digest, response
from experiments.govuk_markup_replay import readonly
from experiments.scrapy_public_reference import extraction


def require(condition,reason):
    if not condition:
        raise ValueError(reason)


def expected_status(url,status,robots,canonicals):
    if status!=200:
        return "ineligible"
    if robots is None or canonicals is None:
        return "unknown"
    if robots["*"] is True:
        return "ineligible"
    if any(v is True for a,v in robots.items() if a!="*"):
        return "conditional"
    if len(canonicals)>1:
        return "unknown"
    if canonicals and url not in canonicals:
        return "alternate"
    return "eligible"


def expected_rule(status):
    return "PASS" if status=="eligible" else "UNKNOWN" if status=="unknown" else "FAIL"


def compare_entries(memberships,pages,expected,site,findings):
    entries={r["url"]:r for r in site["sitemaps"]["entries"]}
    require(len(entries)==len(site["sitemaps"]["entries"]) and set(entries)==set(memberships),"sitemap population")
    found={r["url"]:r["status"] for r in findings if r["rule_id"]=="sitemap.target"}
    require(set(found)==set(entries),"sitemap finding population")
    counts=Counter()
    rules=Counter()
    for u,m in memberships.items():
        e=entries[u]
        status=expected.get(u,"unknown")
        require(e["sitemaps"]==sorted(m),"sitemap identity")
        require(e["occurrences"]==sum(m.values()),"sitemap occurrence count")
        require(e["http_status"]==(pages[u]["http_status"] if u in pages else None),"sitemap HTTP status")
        require(e["indexability"]["status"]==status,"sitemap eligibility")
        require(found[u]==expected_rule(status),"sitemap finding status")
        counts[status]+=1
        rules[found[u]]+=1
    return counts,rules,5*len(entries)


def run(root,base_review,error_review,index_root,child_root,manifest,checksum,out,through_batch):
    from scrapy.http import HtmlResponse

    require(through_batch>=1,"positive batch bound required")
    selected={r["url"]:r["group"] for r in candidates(manifest,checksum)}
    receipt_path=child_root/"summary.json"
    require(receipt_path.stat().st_size<=64*1024,"receipt bound")
    rec=json.loads(receipt_path.read_text(encoding="utf-8"))
    require(rec["halt"] is None and len(rec["children"])==3 and rec["index"]["url"]==INDEX,"incomplete acquisition")
    k,child_urls=parse_xml(load_body(index_root/"sitemap.xml",rec["index"]))
    require(k=="sitemapindex" and len(child_urls)>=3,"index population")
    require([r["url"] for r in rec["children"]]==[child_urls[i] for i in (0,len(child_urls)//2-1,len(child_urls)-1)],"child identity")
    memberships=defaultdict(Counter)
    tasks=[];edges=[]
    for j,r in enumerate(rec["children"]):
        u=r["url"]
        body=load_body(child_root/f"child-{j}.xml",r)
        kind,locs=parse_xml(body)
        obs=inspect_response(Claim(1,"sitemap",u,1,"review"),Response(200,body,{"content-type":"application/xml"}))
        require(kind=="urlset" and obs.reason=="urlset" and obs.state=="done","sitemap parser state")
        tasks.append({"kind":"sitemap","url":u,"state":obs.state,"reason":obs.reason,"http_status":200,"observation":obs.data})
        for v in locs:
            normalized=key(v)
            require(normalized is not None and origin(normalized)==origin(INDEX),"sitemap URL scope")
            memberships[normalized][u]+=1
        for e in obs.references:
            edges.append({"source":u,"source_kind":"sitemap","relation":e.relation,"raw":e.raw,"target":e.target,"in_scope":origin(e.target)==origin(INDEX),"context":e.context})
    pages={}
    for i in range(1,through_batch+1):
        for p in (base_review/f"crawl-{i}.sqlite",error_review/f"errors-{i}.sqlite"):
            ts,es=saved_rows(p);edges.extend(es)
            for t in ts:
                require(t["url"] not in pages,"duplicate saved page")
                pages[t["url"]]=t
    tasks.extend(pages.values())
    expected={}
    withheld=0
    with closing(readonly(root/"capture.sqlite")) as db:
        require(dict(db.execute("SELECT k,v FROM meta")).get("candidates_sha256")==checksum,"ledger identity")
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not db.execute("PRAGMA foreign_key_check").fetchone(),"ledger integrity")
        batches=db.execute("SELECT id,state FROM batches WHERE id<=? ORDER BY id",(through_batch,)).fetchall()
        require([x["id"] for x in batches]==list(range(1,through_batch+1)) and all(x["state"]=="done" for x in batches),"batch scope")
        for r in db.execute("SELECT * FROM captures WHERE batch_id<=?",(through_batch,)):
            u=r["url"]
            require(selected.get(u)==r["grp"] and u in memberships,"candidate scope")
            if r["state"]=="blocked":
                require(u not in pages,"unexpected blocked page")
                withheld+=1
                continue
            b=r["body"]
            require(r["state"]=="observed" and b is not None and len(b)<=2*1024**2 and digest(b)==r["hash"],"capture integrity")
            rr=response(r["status"],json.loads(r["headers"]),b)
            is_html=rr.status==200 and rr.headers.get("content-type","").split(";",1)[0].strip().lower()=="text/html"
            if not is_html and rr.status not in (404,410):
                require(u not in pages,"unsupported saved response")
                withheld+=1
                continue
            require(u in pages and rr.status==pages[u]["http_status"] and pages[u]["state"]=="done" and pages[u]["reason"]==("html" if is_html else "http_response"),"saved response population")
            if rr.status!=200:
                expected[u]=expected_status(u,rr.status,None,None)
                continue
            hr=HtmlResponse(url=u,status=rr.status,body=b,headers=dict(rr.header_lines))
            _,ref=extraction(hr)
            robots=reference_robots(hr,ref["x_robots_tag"],True)
            hc,lc=ref["html_canonicals"],ref["http_canonicals"]
            require(robots is not None and hc is not None and lc==[] and canonical_oracle_header_scope(rr.header_lines.get("link",())) and not ref["canonical_outside_head"] and all(key(v) is not None for v in hc),"outside independent status oracle")
            expected[u]=expected_status(u,rr.status,robots,{key(v) for v in hc})
    require(set(expected)==set(pages),"saved population mismatch")
    report={"profile":{"seed":"https://www.gov.uk/","mode":"list","rendering":"static","resources":False},"complete":False,"ready_for_analysis":False,"coverage":{"limited":True,"scope_mode":"list","reasons":["three_sealed_sitemaps_and_partial_sample"]},"tasks":tasks,"links":edges,"sitemap_gaps":[INDEX]}
    audit=audit_report(report,profile="quick")
    require(audit["site"]["graph_status"]=="partial","unexpected full graph claim")
    status_counts,rule_counts,checks=compare_entries(memberships,pages,expected,audit["site"],collect(report,audit).values())
    result={"engine":VERSION,"through_batch":through_batch,"sitemap_children":3,"index_child_count":len(child_urls),"sitemap_loc_occurrences":sum(sum(m.values()) for m in memberships.values()),"unique_memberships":len(memberships),"observed_page_tasks":len(pages),"withheld":withheld,"checks":checks,"status_counts":dict(status_counts),"rule_counts":dict(rule_counts),"differences":0,"graph_status":"partial","live_requests":0}
    out.mkdir(parents=True,exist_ok=False)
    (out/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","base-review","error-review","index-root","child-root","candidates","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--through-batch",type=int,required=True)
    a=p.parse_args()
    run(a.root,a.base_review,a.error_review,a.index_root,a.child_root,a.candidates,a.sha256,a.output,a.through_batch)
