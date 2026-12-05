"""Sealed multilingual Vendure/Next.js HTML + HTTP Link consistency review.

Same 200 actual loopback source responses as the isolated browser matrix.
No origin requests, archive execution or new network authorization.
The catalogue is a synthetic local lab; this is not public-site acceptance.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit,urljoin
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from crawler_cli import VERSION
from audit import audit_report
from findings import collect
from experiments.vendure_browser_review import load_scale_sample

BASE="http://127.0.0.1:18766"
SAMPLE_SHA="2c66929fe4e4b8d4a7ce7c1d4990e89e20214d8defe181560176c526c7a53b4e"
ACTIVE="not(ancestor::template or ancestor::svg or ancestor::math or ancestor::noscript or ancestor::iframe or ancestor::noembed or ancestor::noframes)"
# Entire-header grammar restricted to this observed fixture. Fail closed on
# unsupported forms rather than borrowing production's general RFC parser.
PNAME=r"[A-Za-z][A-Za-z0-9_-]*"
PVALUE=r'"(?:[^"\\]|\\.)*"|[^\s;,]+'
ENTRY=re.compile(r"\s*<([^<>]*)>((?:\s*;\s*"+PNAME+r"(?:\s*=\s*(?:"+PVALUE+r"))?)*)\s*(,|$)")
PAIR=re.compile(r"\s*;\s*("+PNAME+r")(?:\s*=\s*("+PVALUE+r"))?")


def require(ok,message):
    if not ok:raise ValueError(message)


def header_rows(lines):
    rows=[]
    for line in lines:
        offset=0
        while offset<len(line):
            m=ENTRY.match(line,offset)
            require(m is not None and m.end()>offset,"unrecognized fixture Link header")
            href,rawparams,separator=m.groups()
            params=defaultdict(list)
            end=0
            for p in PAIR.finditer(rawparams):
                require(p.start()==end,"unsupported Link parameter")
                name,value=p.groups()
                if value is not None and value.startswith('"'):
                    require("\\" not in value,"quoted escape outside fixture scope")
                    value=value[1:-1]
                params[name.lower()].append(value)
                end=p.end()
            require(end==len(rawparams),"incomplete Link parameters")
            rel=(params.get("rel",[None])[0] or "").lower().split()
            if "alternate" in rel and "hreflang" in params:
                require("anchor" not in params and len(params["rel"])==1,"unsupported fixture alternate context")
                for lang in params["hreflang"]:
                    require(lang is not None,"missing fixture hreflang value")
                    rows.append(("http_link",lang,href,None,None))
            offset=m.end()
            require(separator!="," or offset<len(line),"trailing Link delimiter")
    return rows


def target(base,href):
    require(href and href.strip()==href and not any(c.isspace() for c in href)
            and "\\" not in href and "%" not in href,"unsupported fixture href")
    u=urlsplit(urljoin(base,href))
    require(u.scheme=="http" and u.netloc=="127.0.0.1:18766" and not u.fragment
            and not any(x in (".","..") for x in u.path.split("/")),"unexpected fixture target")
    return BASE+(u.path or "/")+("?" +u.query if u.query else "")


def reference(url,body,headers):
    from lxml import html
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
    for method,lang,href,head,body_flag in rows:
        norm=lang.strip().lower()
        require(norm in ("en","de","x-default"),"unexpected locale in fixture")
        result.append((method,lang,href,norm,target(base if method=="html" else url,href),head,body_flag))
    return result


def native_rows(task):
    m=task["observation"]["markup"]
    require(m["http_link_warnings"]==[],"native Link header warnings")
    return [(r["source"],r["hreflang"],r["href"],r["language"],r["target"],
             r["in_explicit_head"],r["in_explicit_body"]) for r in m["hreflang"]]


def effective(row):
    return row[3] is not None and row[4] is not None and row[6] is not True


def expected(url,refs):
    rows=refs[url];valid=[r for r in rows if effective(r)]
    groups=defaultdict(lambda:defaultdict(list))
    for r in valid:groups[r[3]][r[4]].append(r[0])
    self_langs=sorted({r[3] for r in valid if r[4]==url})
    def self_state(seq):
        return "present" if any(effective(r) and r[4]==url for r in seq) else "not_observed" if seq else "no_annotations"
    duplicates=[{"language":l,"target":t,"count":len(s),"sources":sorted(s)}
                for l,targets in sorted(groups.items()) for t,s in sorted(targets.items()) if len(s)>1]
    conflicts=[{"language":l,"targets":sorted(targets)} for l,targets in sorted(groups.items()) if len(targets)>1]
    enriched=[];rules={}
    for r in rows:
        method,lang,href,norm,t,head,body=r
        backs=[]
        if not effective(r):state=same="invalid_annotation"
        elif t==url:state=same="self"
        elif t not in refs:state=same="unavailable"
        else:
            backs=[x for x in refs[t] if effective(x) and x[4]==url]
            state="observed" if backs else "not_observed"
            same="observed" if any(x[0]==method for x in backs) else "not_observed"
        enriched.append((method,lang,href,norm,t,head,body,state,same,
                         "observed" if t in refs else "unobserved",
                         tuple(sorted((b[0],b[3]) for b in backs))))
        if t!=url:
            identity=(url,t,norm,method)
            value="PASS" if state=="observed" else "FAIL" if state=="not_observed" else "UNKNOWN"
            # Independent merge of repeated finding identities: a missing
            # observed return dominates uncertainty, then positive evidence.
            weight={"PASS":1,"UNKNOWN":2,"FAIL":3}
            if identity not in rules or weight[value]>weight[rules[identity]]:
                rules[identity]=value
    return {"self_reference":self_state(rows),"self_reference_languages":self_langs,
            "self_reference_by_method":{m:self_state([r for r in rows if r[0]==m]) for m in ("html","http_link")} | {"sitemap":"unavailable"},
            "duplicates":duplicates,"conflicts":conflicts,"annotations":Counter(enriched)},rules


def actual(row):
    return {k:row[k] for k in ("self_reference","self_reference_languages","self_reference_by_method","duplicates","conflicts")} | {
        "annotations":Counter((r["source"],r["hreflang"],r["href"],r["language"],r["target"],
            r["in_explicit_head"],r["in_explicit_body"],r["reciprocity"],r["same_method_reciprocity"],
            r["target_observation"]["state"],tuple(sorted((b["source"],b["language"]) for b in r["reciprocity_evidence"])))
            for r in row["annotations"])}


def run(root,out):
    # The existing verifier checks all 200 selected identities and hashes.
    load_scale_sample(root,SAMPLE_SHA,0)
    raw=(root/"sample-manifest.json").read_bytes()
    require(sha256(raw).hexdigest()==SAMPLE_SHA,"sample changed")
    rows=json.loads(raw)["responses"]
    docs={};refs={};counts=Counter();by_kind=defaultdict(Counter);diffs=[]
    for r in rows:
        u=r["url"];body=(root/r["body"]).read_bytes()
        require(sha256(body).hexdigest()==r["sha256"] and r["status"]==200,"body identity")
        h={k:tuple(v) for k,v in r["headers"].items()}
        docs[u]=Response(200,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)
        refs[u]=reference(u,body,h)
        by_kind[r["kind"]]["pages"]+=1
        by_kind[r["kind"]]["annotations"]+=len(refs[u])
    out.mkdir(parents=True,exist_ok=False)
    calls=Counter()
    def fetch(c,**kw):
        calls[c.url]+=1
        if c.kind=="robots" and c.url==BASE+"/robots.txt":return Response(404)
        require(c.kind=="page" and c.url in docs,"unapproved fixture task")
        return docs[c.url]
    tick=[1000.]
    def clock():return tick[0]
    def wait(s):tick[0]+=s
    with Crawl(out/"crawl.sqlite",Profile(BASE,mode="list",entry_urls=tuple(docs),
            request_interval=0,max_attempts=1,max_discovered=220,canonical_targets=False,
            resources=False,probe_sitemap=False)) as crawl:
        result=run_crawl(crawl,fetch,max_requests=len(docs)+5,deadline=clock()+3600,
                         wall_clock=clock,monotonic_clock=clock,wait=wait)
        report=crawl.report()
        require(crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and
                not crawl.db.execute("PRAGMA foreign_key_check").fetchone(),"database integrity")
    pages={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    require(set(pages)==set(docs) and calls==Counter([*docs,BASE+"/robots.txt"]),"fixture population")
    require(report["complete"] and not result.stop_reason and all(t["state"]=="done" and t["reason"]=="html" for t in pages.values()),"fixture completion")
    for u in sorted(refs):
        n=native_rows(pages[u]);r=refs[u]
        counts["pages"]+=1
        for m in ("html","http_link"):
            a=Counter(x for x in n if x[0]==m)
            b=Counter(x for x in r if x[0]==m)
            counts[m+"_annotations"]+=sum(b.values())
            counts[m+"_positive_pages"]+=bool(b)
            counts[m+"_page_checks"]+=1
            if a!=b:
                diffs.append({"url":u,"field":m+"_extraction",
                              "native_only":sum((a-b).values()),"reference_only":sum((b-a).values()),
                              "native":list((a-b).elements()),"reference":list((b-a).elements())})
    # Do not derive graph expectations from a mismatched extraction.
    if not diffs:
        audit=audit_report(report,profile="standard")
        by={r["url"]:r for r in audit["markup"]["hreflang"]["pages"]}
        require(set(by)==set(refs),"audit page population")
        states=Counter();same_states=Counter();targets=Counter();self_states=Counter()
        expected_rules={};conflict_rules={}
        pairs=set();mutual=set()
        for u in sorted(refs):
            want,rr=expected(u,refs);got=actual(by[u])
            expected_rules.update(rr)
            conflict_rules[(u,None,None,None)]="FAIL" if want["conflicts"] else "PASS" if refs[u] else "NOT_APPLICABLE"
            for k in want:
                counts["graph_checks"]+=1
                if want[k]!=got[k]:diffs.append({"url":u,"field":"graph."+k})
            counts["duplicate_groups"]+=len(want["duplicates"])
            counts["duplicate_pages"]+=bool(want["duplicates"])
            counts["conflict_pages"]+=bool(want["conflicts"])
            counts["conflict_groups"]+=len(want["conflicts"])
            self_states[want["self_reference"]]+=1
            for a in by[u]["annotations"]:
                expected_status=200 if a["target"] in refs else None
                info=a["target_observation"]
                counts["target_status_checks"]+=1
                if info["http_status"]!=expected_status or info["non_200"]!=(False if expected_status==200 else None):
                    diffs.append({"url":u,"field":"target_status"})
            for key,n in want["annotations"].items():
                states[key[7]]+=n;same_states[key[8]]+=n;targets[key[9]]+=n
                if key[7]=="observed":
                    pairs.add((u,key[4]));mutual.add(tuple(sorted((u,key[4]))))
        native_rules={"markup.hreflang.return":{},"markup.hreflang.conflict":{}}
        for f in collect(report,audit).values():
            if f["rule_id"] not in native_rules:continue
            discr=f["discriminator"] or [None,None]
            native_rules[f["rule_id"]][(f["url"],f["target"],*discr)]=f["status"]
        for rule,expected_map in (("markup.hreflang.return",expected_rules),("markup.hreflang.conflict",conflict_rules)):
            got=native_rules[rule]
            for k in set(got)|set(expected_map):
                counts["rule_checks"]+=1
                if got.get(k)!=expected_map.get(k):diffs.append({"rule":rule,"key":k,"actual":got.get(k),"expected":expected_map.get(k)})
        detail={"reciprocity_states":dict(states),"same_method_states":dict(same_states),
                "target_states":dict(targets),"self_states":dict(self_states),
                "reciprocal_directed_pairs":len(pairs),"reciprocal_undirected_pairs":len(mutual),
                "rule_states":{k:dict(Counter(v.values())) for k,v in native_rules.items()}}
    else:detail={"graph_withheld":"extraction mismatch"}
    result={"engine":VERSION,"sample_sha256":SAMPLE_SHA,"counts":dict(counts),
            "by_kind":{k:dict(v) for k,v in by_kind.items()},**detail,
            "fixture_attempts":sum(calls.values()),"differences":len(diffs),"live_requests":0}
    for name,value in (("summary.json",result),("differences.json",diffs)):
        (out/name).write_text(json.dumps(value,ensure_ascii=True,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sample",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    run(a.sample,a.output)
