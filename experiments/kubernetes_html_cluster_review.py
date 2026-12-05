"""Independent mixed-method review of actual public multilingual clusters.

The 24 sealed HTML responses and prior XML maps have separate collection
windows. Only observed evidence is compared. No unobserved target becomes
an HTTP status, and no return is inferred from a language name.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import urljoin
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from crawler import Claim,Crawl,Profile,Response,inspect_response
from crawl_runner import run_crawl
from crawler_cli import VERSION
from audit import audit_report
from findings import collect
from experiments.kubernetes_sitemap_hreflang import BASE,ROBOTS,INDEX,CHILDREN,normalized,reference,require,digest,dump,LANG
from experiments.kubernetes_sitemap_hreflang_review import verified
from experiments.kubernetes_html_clusters import load
from experiments.vendure_hreflang_review import header_rows,ACTIVE


def target(base,raw):
    require(raw and raw==raw.strip() and not any(c.isspace() for c in raw) and "\\" not in raw,
            "unsupported HTML alternate URL")
    return normalized(urljoin(base,raw))


def html_reference(url,body,headers):
    from lxml import html
    ct=headers.get("content-type",[""])[0].lower().replace(" ","")
    require(ct.startswith("text/html;") and "charset=utf-8" in ct,"unsupported HTML MIME/charset")
    body.decode("utf-8",errors="strict")
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    bases=doc.xpath("//base[@href and "+ACTIVE+"]/@href")
    base=target(url,bases[0]) if bases else url
    rows=[]
    for node in doc.xpath("//link[@hreflang and "+ACTIVE+"]"):
        if "alternate" not in node.get("rel","").lower().split():continue
        rows.append(("html",node.get("hreflang"),node.get("href",""),
                     bool(node.xpath("ancestor::head")),bool(node.xpath("ancestor::body"))))
    rows+=header_rows(headers.get("link",[]))
    result=[]
    for method,lang,href,head,bodyflag in rows:
        require(LANG.fullmatch(lang.strip()) is not None,"unsupported language shape")
        result.append((method,lang,href,lang.strip().lower(),target(base if method=="html" else url,href),head,bodyflag,None))
    return result


def native_annotation(row):
    return (row["source"],row["hreflang"],row["href"],row["language"],row["target"],
            row["in_explicit_head"],row["in_explicit_body"],row.get("sitemap"))


def effective(r):
    return r[3] is not None and r[4] is not None and r[6] is not True


def expected(url,refs,statuses,html_urls):
    items=refs.get(url,[])
    valid=[r for r in items if effective(r)]
    groups=defaultdict(lambda:defaultdict(list))
    for r in valid:groups[r[3]][r[4]].append(r[0])
    self_langs=sorted({r[3] for r in valid if r[4]==url})
    complete=url in html_urls
    self_state="present" if self_langs else "unavailable" if not complete else "not_observed" if items else "no_annotations"
    bymethod={}
    for m in ("html","http_link","sitemap"):
        seq=[r for r in items if r[0]==m]
        available=complete if m!="sitemap" else bool(seq)
        bymethod[m]="present" if any(effective(r) and r[4]==url for r in seq) else "unavailable" if not available else "not_observed" if seq else "no_annotations"
    duplicates=[{"language":l,"target":t,"count":len(s),"sources":sorted(s)}
                for l,targets in sorted(groups.items()) for t,s in sorted(targets.items()) if len(s)>1]
    conflicts=[{"language":l,"targets":sorted(targets)} for l,targets in sorted(groups.items()) if len(targets)>1]
    enriched=[];rules={}
    for r in items:
        method,lang,href,norm,t,head,bodyflag,sitemap=r
        backs=[]
        if not effective(r):state=same="invalid_annotation"
        elif t==url:state=same="self"
        else:
            backs=[b for b in refs.get(t,[]) if effective(b) and b[4]==url]
            state="observed" if backs else "not_observed" if t in html_urls else "unavailable"
            if any(b[0]==method for b in backs):same="observed"
            elif method=="sitemap" and any(b[0]=="sitemap" for b in refs.get(t,[])):same="not_observed"
            elif method!="sitemap" and t in html_urls:same="not_observed"
            else:same="unavailable"
        status=statuses.get(t)
        enriched.append((*r,state,same,"observed" if status is not None else "unobserved",
                         status,status!=200 if status is not None else None,
                         tuple(sorted((b[0],b[3],b[7] or "") for b in backs))))
        # Production professional return findings exclude sitemap method;
        # audit still preserves actual XML return evidence.
        if url in statuses and t!=url and method!="sitemap":
            k=(url,t,norm,method)
            v="PASS" if state=="observed" else "FAIL" if state=="not_observed" else "UNKNOWN"
            weight={"PASS":1,"UNKNOWN":2,"FAIL":3}
            if k not in rules or weight[v]>weight[rules[k]]:rules[k]=v
    return {"self_reference":self_state,"self_reference_languages":self_langs,
            "self_reference_by_method":bymethod,"duplicates":duplicates,
            "conflicts":conflicts,"annotations":Counter(enriched)},rules


def actual(row):
    return {k:row[k] for k in ("self_reference","self_reference_languages","self_reference_by_method","duplicates","conflicts")} | {
        "annotations":Counter((*native_annotation(r),r["reciprocity"],r["same_method_reciprocity"],
                               r["target_observation"]["state"],r["target_observation"]["http_status"],
                               r["target_observation"]["non_200"],
                               tuple(sorted((b["source"],b["language"],b["sitemap"] or "") for b in r["reciprocity_evidence"])))
                              for r in row["annotations"])}


def run(root,continuation,captured,out):
    maps,lineage=verified(root,continuation)
    manifest,records=load(root,continuation,captured)
    refs=defaultdict(list);tasks=[];edges=[];members=defaultdict(Counter);counts=Counter();diffs=[]
    for u,(body,headers) in maps.items():
        kind="sitemapindex" if u==INDEX else "urlset"
        locs,alts=reference(body,kind)
        h={k:tuple(v) for k,v in headers.items()}
        obs=inspect_response(Claim(len(tasks)+1,"sitemap",u,1,"xml"),Response(200,body,{k:", ".join(v) for k,v in h.items()},header_lines=h))
        require(obs.state=="done" and obs.reason==kind,"sitemap parse state")
        require(Counter((r.raw,r.target) for r in obs.references if r.relation=="sitemap_entry")==Counter((v,v) for v in locs),"sitemap loc comparison")
        require(Counter((r.context["page"],r.context["lang"],r.raw,r.target) for r in obs.references if r.relation=="sitemap_alternate")==Counter((p,l,t,t) for p,l,t in alts),"sitemap alternate comparison")
        if kind=="urlset":
            for p in locs:members[p][u]+=1
            for p,l,t in alts:refs[p].append(("sitemap",l,t,l.strip().lower(),t,None,None,u))
        tasks.append({"url":u,"kind":"sitemap","state":"done","reason":kind,"http_status":200,"observation":obs.data})
        edges.extend({"source":u,"source_kind":"sitemap","relation":r.relation,"raw":r.raw,"target":r.target,"in_scope":True,"context":r.context} for r in obs.references)
    docs={};html_refs={};statuses={}
    for u,(status,body,headers) in records.items():
        h={k:tuple(v) for k,v in headers.items()}
        docs[u]=Response(status,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)
        if u==ROBOTS:continue
        statuses[u]=status
        if status==200:
            html_refs[u]=html_reference(u,body,headers)
            refs[u].extend(html_refs[u])
    # Redirects may be replayed only when their exact targets were already
    # independently acquired in the fixed sample. No extra target response
    # is invented and no new network fetch is authorized.
    redirects={}
    for u,(status,body,headers) in records.items():
        if status not in (301,302,303,307,308):continue
        locations=headers.get("location",[])
        require(len(locations)==1,"ambiguous redirect Location")
        raw=locations[0].strip()
        t=target(u,raw)
        require(t in statuses,"redirect outside sealed population")
        redirects[u]=(raw,t)
    out.mkdir(parents=True,exist_ok=False)
    calls=Counter()
    def fetch(c,**kw):
        require(c.url in docs and c.kind in ("page","robots"),"unapproved fixture request")
        calls[c.url]+=1
        return docs[c.url]
    tick=[1000.]
    def clock():return tick[0]
    def wait(s):tick[0]+=s
    with Crawl(out/"crawl.sqlite",Profile(BASE+"/",mode="list",entry_urls=tuple(statuses),
        product_token="SeoAuditCrawler",request_interval=0,max_attempts=1,max_discovered=100,
        canonical_targets=False,resources=False,probe_sitemap=False)) as c:
        result=run_crawl(c,fetch,max_requests=len(docs)+5,deadline=clock()+3600,
                         wall_clock=clock,monotonic_clock=clock,wait=wait)
        report=c.report()
        require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and
                not c.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
    pages={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    require(set(pages)==set(statuses) and calls==Counter(docs.keys()) and not result.stop_reason
            and report["complete"],"durable replay population")
    for u,t in pages.items():
        require(t["state"]=="done" and t["http_status"]==statuses[u]
                and t["reason"]==("html" if u in html_refs else "redirect" if u in redirects else "http_response"),"saved HTTP outcome")
        counts["http_status_checks"]+=1
        if u in redirects:
            raw,tgt=redirects[u]
            require([(r["raw"],r["target"]) for r in report["links"] if r["source"]==u and r["relation"]=="redirect"]==[(raw,tgt)],"redirect edge")
            counts["redirect_checks"]+=1
        if u not in html_refs:continue
        m=t["observation"]["markup"]
        require(m["http_link_warnings"]==[],"unresolved Link warning")
        n=[native_annotation(r) for r in m["hreflang"]]
        for method in ("html","http_link"):
            a,b=Counter(x for x in n if x[0]==method),Counter(x for x in html_refs[u] if x[0]==method)
            counts[method+"_page_checks"]+=1;counts[method+"_occurrences"]+=sum(b.values())
            counts[method+"_positive_pages"]+=bool(b)
            if a!=b:diffs.append({"url":u,"field":method,"missing":list((b-a).elements()),"extra":list((a-b).elements())})
    detail={}
    if not diffs:
        merged={"profile":{"seed":BASE+"/","mode":"list","rendering":"static","resources":False},
                "complete":False,"ready_for_analysis":False,
                "coverage":{"limited":True,"scope_mode":"list","reasons":["two_maps_and_fixed_html_clusters"]},
                "tasks":tasks+list(pages.values()),"links":edges+report["links"],"sitemap_gaps":[INDEX]}
        audited=audit_report(merged,profile="standard")
        by={r["url"]:r for r in audited["markup"]["hreflang"]["pages"]}
        expected_pages=set(refs)|set(html_refs)
        require(set(by)==expected_pages,"mixed graph population")
        expected_rules={};conflict_rules={};states=Counter();method_states=Counter()
        targets=Counter();back_methods=Counter();pairs=defaultdict(set);agreement=Counter()
        for u in sorted(expected_pages):
            want,rr=expected(u,refs,statuses,set(html_refs));got=actual(by[u]);expected_rules.update(rr)
            for k in want:
                counts["graph_checks"]+=1
                if want[k]!=got[k]:diffs.append({"url":u,"field":"graph."+k})
            counts["duplicate_groups"]+=len(want["duplicates"])
            counts["conflict_groups"]+=len(want["conflicts"])
            if u in statuses:
                conflict_rules[(u,None,None,None)]="NOT_APPLICABLE" if u not in html_refs else "FAIL" if want["conflicts"] else "PASS" if refs[u] else "NOT_APPLICABLE"
            for k,n in want["annotations"].items():
                states[k[8]]+=n;method_states[k[0]+":"+k[9]]+=n;targets[k[10]]+=n
                if k[8]=="observed":
                    pairs["combined"].add(tuple(sorted((u,k[4]))))
                    if k[9]=="observed":pairs[k[0]].add(tuple(sorted((u,k[4]))))
                    if u in statuses and k[4] in statuses:pairs["both_http_observed"].add(tuple(sorted((u,k[4]))))
                if k[8]=="observed" and k[9]!="observed":back_methods[k[0]]+=n
            if u in html_refs:
                html_set={(r[3],r[4]) for r in refs[u] if r[0]=="html" and effective(r)}
                xml_set={(r[3],r[4]) for r in refs[u] if r[0]=="sitemap" and effective(r)}
                agreement["equal_sets" if html_set==xml_set else "different_sets"]+=1
                agreement["shared_values"]+=len(html_set&xml_set)
                agreement["html_only_values"]+=len(html_set-xml_set)
                agreement["xml_only_values"]+=len(xml_set-html_set)
                agreement["xml_only_self_values"]+=sum(t==u for _,t in xml_set-html_set)
                agreement["xml_only_other_values"]+=sum(t!=u for _,t in xml_set-html_set)
                agreement["xml_only_self_pages"]+=bool(xml_set-html_set) and not html_set-xml_set and all(t==u for _,t in xml_set-html_set)
        found={"markup.hreflang.return":{},"markup.hreflang.conflict":{}}
        for f in collect(merged,audited).values():
            if f["rule_id"] not in found:continue
            d=f["discriminator"] or [None,None]
            found[f["rule_id"]][(f["url"],f["target"],*d)]=f["status"]
        for k,want in (("markup.hreflang.return",expected_rules),("markup.hreflang.conflict",conflict_rules)):
            for identity in sorted(set(want)|set(found[k]),key=str):
                counts["rule_checks"]+=1
                if want.get(identity)!=found[k].get(identity):diffs.append({"rule":k,"identity":identity,"expected":want.get(identity),"actual":found[k].get(identity)})
        detail={"graph_pages":len(by),"graph_status":audited["site"]["graph_status"],
                "reciprocity_states":dict(states),"same_method_states":dict(method_states),
                "target_states":dict(targets),"reciprocal_pairs_by_basis":{k:len(v) for k,v in sorted(pairs.items())},
                "cross_method_only_return_occurrences":dict(back_methods),"html_xml_set_agreement":dict(agreement),
                "rule_states":{k:dict(Counter(v.values())) for k,v in found.items()}}
    summary={"engine":VERSION,"capture_manifest_sha256":digest((captured/"manifest.json").read_bytes()),
             "map_lineage":lineage,"observed_pages":len(pages),"html_pages":len(html_refs),
             "statuses":dict(Counter(map(str,statuses.values()))),"pairs":len(manifest["plan"]["pairs"]),
             "counts":dict(counts),**detail,"fixture_attempts":sum(calls.values()),"differences":len(diffs),"live_requests":0}
    dump(out/"summary.json",summary);dump(out/"differences.json",diffs)
    print(json.dumps(summary),flush=True)
    return summary


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","continuation","captured","output"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    run(a.root,a.continuation,a.captured,a.output)
