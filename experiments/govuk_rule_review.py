"""Independent offline SEO-rule and graph checks on saved GOV.UK List evidence.

Combine only observed page tasks and page edges from verified read-only
replay databases. No synthetic HTTP outcomes, network, or full-site claims.
The expected values use captured HTTP status, Scrapy/lxml projections and
the documented selected-rule semantics, not production findings evidence.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audit import audit_report
from findings import collect
from crawler import origin
from crawler_cli import VERSION
from experiments.compare_external import key
from experiments.govuk_p2_batch import candidates,digest,response,SEED,MAX_BODY
from experiments.govuk_markup_replay import readonly,independent_markup
from experiments.scrapy_public_reference import extraction
from experiments.wcxb_review import independent as content_reference

PASS,FAIL,UNKNOWN,NA,NOT_RUN="PASS","FAIL","UNKNOWN","NOT_APPLICABLE","NOT_RUN"
AGENTS=("*","googlebot","bingbot","yandex","yandexbot")
SEARCH_AGENTS=AGENTS[1:]+("googlebot-news",)


def saved_rows(path):
    if not path.is_file():
        return [],[]
    with closing(readonly(path)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("saved database integrity")
        tasks=[]
        for r in db.execute("SELECT kind,url,state,attempts,http_status,reason,observation FROM task WHERE kind='page' ORDER BY url"):
            d=dict(r)
            d["observation"]=json.loads(d["observation"] or "{}")
            tasks.append(d)
        links=[]
        for r in db.execute("""SELECT t.url AS source,t.kind AS source_kind,e.relation,
          e.raw,e.target,e.in_scope,e.context,l.value AS container
          FROM edge e JOIN task t ON t.id=e.source_id
          LEFT JOIN link_container l ON l.id=e.container_id
          WHERE t.kind='page' ORDER BY t.url,e.position"""):
            d=dict(r)
            container=d.pop("container")
            d["in_scope"]=bool(d["in_scope"])
            d["context"]=json.loads(d["context"] or "null")
            if container is not None:
                d["context"]={**(d["context"] or {}),"container":container}
            links.append(d)
        return tasks,links


_ASSET_HINT=re.compile(r"<[^<>\r\n]+>;[ \t]*rel=(?:preload|modulepreload);[ \t]*as=(?:style|script);[ \t]*nopush",re.I)


def canonical_oracle_header_scope(lines):
    # This corpus has only these reviewed non-SEO hints, or no Link header.
    # Do not infer valid canonical rules from the independent comparator's
    # permissive parsing of arbitrary other Link syntax.
    return all(all(_ASSET_HINT.fullmatch(part.strip()) for part in re.split(r",(?=[ \t]*<)",line))
               for line in lines)


def reference_robots(doc,header_lines,is_html):
    # Withhold complex scoped/parameterized header syntax from this
    # limited independent oracle instead of inferring a false PASS.
    if any(":" in line for line in header_lines):
        return None
    def restricted(values):
        return any(set(re.split(r"[\s,]+",v.casefold()))&{"noindex","none"} for v in values)
    generic=restricted(header_lines)
    scoped={}
    if is_html:
        for node in doc.xpath("//meta[@name and @content and not(ancestor::template or ancestor::svg or ancestor::math or ancestor::noscript)]"):
            name=node.attrib["name"].strip().lower()
            value=node.attrib["content"]
            if name=="robots":
                generic=generic or restricted([value])
            elif name in SEARCH_AGENTS:
                scoped[name]=scoped.get(name,False) or restricted([value])
    return {a:True if generic or scoped.get(a,False) else False if is_html else None
            for a in ("*",*SEARCH_AGENTS)}


def canonical_cycle_reference(url,refs):
    """Independent per-start traversal: only actually observed canonical sets."""
    seen=set()
    current=url
    while True:
        r=refs.get(current)
        if r is None or not r["html"] or r["canonical"] is None:
            return UNKNOWN
        targets=r["canonical"]
        if len(targets)>1:
            return UNKNOWN
        if not targets or targets=={current}:
            return PASS
        if current in seen:
            return FAIL
        seen.add(current)
        current=next(iter(targets))


def canonical_target_reference(target,refs):
    dest=refs.get(target)
    if dest is None:
        return UNKNOWN
    if dest["status"]>=400 or dest["status"] in (301,302,303,307,308):
        return FAIL
    robots=dest["robots"]
    if robots is None:
        return UNKNOWN
    if robots["*"] is True or any(robots[a] is True for a in AGENTS[1:]):
        return FAIL
    if dest["html"] and dest["status"]==200 and all(robots[a] is False for a in AGENTS):
        return PASS
    return UNKNOWN


def run(root,base_review,error_review,manifest,checksum,out,through_batch):
    from scrapy.http import HtmlResponse

    if through_batch<1:
        raise ValueError("positive batch bound required")
    selected={r["url"]:r["group"] for r in candidates(manifest,checksum)}
    out.mkdir(parents=True,exist_ok=False)
    pages={}
    links=[]
    refs={}
    omitted=Counter()
    with closing(readonly(root/"capture.sqlite")) as db:
        if dict(db.execute("SELECT k,v FROM meta")).get("candidates_sha256")!=checksum:
            raise ValueError("ledger identity")
        batches=db.execute("SELECT id,state FROM batches WHERE id<=? ORDER BY id",(through_batch,)).fetchall()
        if [b["id"] for b in batches]!=list(range(1,through_batch+1)) or any(b["state"]!="done" for b in batches):
            raise ValueError("batch scope")
        for b in batches:
            n=b["id"]
            group_pages={}
            for p in (base_review/f"crawl-{n}.sqlite",error_review/f"errors-{n}.sqlite"):
                ts,es=saved_rows(p)
                links.extend(es)
                for t in ts:
                    if t["url"] in group_pages or t["url"] in pages:
                        raise ValueError("duplicate saved page")
                    group_pages[t["url"]]=t
            expected=set()
            for r in db.execute("SELECT * FROM captures WHERE batch_id=? ORDER BY rowid",(n,)):
                u=r["url"]
                if selected.get(u)!=r["grp"]:
                    raise ValueError("capture scope")
                if r["state"]=="blocked":
                    omitted["robots_blocked"]+=1
                    continue
                body=r["body"]
                if r["state"]!="observed" or body is None or len(body)>MAX_BODY or digest(body)!=r["hash"]:
                    raise ValueError("capture checksum or state")
                rr=response(r["status"],json.loads(r["headers"]),body)
                is_html=rr.status==200 and rr.headers.get("content-type","").split(";",1)[0].strip().lower()=="text/html"
                if not is_html and rr.status not in (404,410):
                    omitted["other_http_response"]+=1
                    continue
                expected.add(u)
                if u not in group_pages:
                    raise ValueError("missing saved page")
                saved=group_pages[u]
                if saved["http_status"]!=rr.status or saved["state"]!="done" or saved["reason"]!=("html" if is_html else "http_response"):
                    raise ValueError("saved page classification")
                hr=HtmlResponse(url=u,status=rr.status,body=body,headers=dict(rr.header_lines))
                _,ref=extraction(hr)
                fields={"status":rr.status,"html":is_html,"robots":reference_robots(hr,ref["x_robots_tag"],is_html)}
                if is_html:
                    fields.update(meta=ref,links=Counter(key(v) for v in ref["links"] if origin(v)==origin(SEED)))
                    mime=rr.headers.get("content-type","").lower().replace(" ","")
                    try:
                        if "charset=utf-8" not in mime:
                            raise UnicodeError("UTF-8 not declared")
                        body.decode("utf-8",errors="strict")
                    except UnicodeError:
                        fields["content"]=None
                        fields["scripts"]=None
                    else:
                        fields["content"]=content_reference(u,body)
                        fields["scripts"],_=independent_markup(u,body,dict(rr.header_lines))
                    fields["canonical"]=None
                    hc,lc=ref["html_canonicals"],ref["http_canonicals"]
                    if (hc is not None and lc==[] and canonical_oracle_header_scope(rr.header_lines.get("link",()))
                            and not ref["canonical_outside_head"] and all(key(v) is not None for v in hc)):
                        fields["canonical"]=set(key(v) for v in hc+lc)
                refs[u]=fields
            if set(group_pages)!=expected:
                raise ValueError("unexpected saved population")
            pages.update(group_pages)
    report={"profile":{"seed":SEED,"mode":"list","rendering":"static","resources":False},
            "complete":False,"ready_for_analysis":False,
            "coverage":{"limited":True,"scope_mode":"list","reasons":["stratified_observed_sample"]},
            "tasks":list(pages.values()),"links":links,"sitemap_gaps":[]}
    audit=audit_report(report,profile="standard")
    found=collect(report,audit)
    page_rules={(x["rule_id"],x["url"],x["target"],x["discriminator"]):x
                for x in found.values() if x["rule_id"] in {"index.noindex"} or x["discriminator"] is None}
    canonical_rows=defaultdict(set)
    for row in found.values():
        if row["rule_id"]=="canonical.target":
            canonical_rows[row["url"]].add(row["target"])
    counts=Counter()
    states=defaultdict(Counter)
    diffs=[]
    def check(rule,u,expect,target=None,agent=None):
        row=page_rules.get((rule,u,target,agent))
        got=row["status"] if row else None
        counts[rule+(":match" if got==expect else ":different")]+=1
        states[rule][expect]+=1
        if got!=expect:
            diffs.append({"rule":rule,"url":u,"target":target,"agent":agent,"expected":expect,"actual":got})
    html={u:r for u,r in refs.items() if r["html"]}
    # Duplicate title oracle is restricted to single-title documents;
    # if any HTML has multiple titles, do not infer legacy title identity.
    titles_available=all(len(r["meta"]["titles"])<=1 for r in html.values())
    text_available=all(r["content"] is not None for r in html.values())
    dup_fields={"dup.title":defaultdict(list),"dup.description":defaultdict(list),"dup.text":defaultdict(list)}
    for u,r in html.items():
        for rule,field in (("dup.title","titles"),("dup.description","descriptions")):
            values=r["meta"][field]
            if len(values)==1 and values[0].strip():
                dup_fields[rule][" ".join(values[0].split())].append(u)
        c=r["content"]
        if c is not None and c["word_count"]>=20 and c["text_sha256"]:
            dup_fields["dup.text"][c["text_sha256"]].append(u)
    duplicate={rule:{u for members in buckets.values() if len(members)>1 for u in members}
               for rule,buckets in dup_fields.items()}
    for u,r in refs.items():
        ok=r["html"]
        check("http.page",u,PASS if ok else FAIL)
        check("http.network",u,PASS)
        check("robots.blocked",u,PASS)
        check("render.incomplete",u,NOT_RUN)
        check("http.redirect_chain",u,PASS if ok else NA)
        if not ok:
            check("http.soft404_candidate",u,PASS)
        if r["robots"] is not None:
            for a in AGENTS:
                val=r["robots"][a]
                check("index.noindex",u,NA if a!="*" and r["robots"]["*"] is True else FAIL if val is True else PASS if val is False else UNKNOWN,agent=a)
        else:
            omitted["complex_header_robots_oracle"]+=1
        for field,n in (("titles","title"),("descriptions","description"),("h1","h1")):
            vals=r["meta"][field] if ok else []
            check("meta."+n+".missing",u,(PASS if vals else FAIL) if ok else NA)
            check("meta."+n+".empty",u,(FAIL if any(not x.strip() for x in vals) else PASS) if ok and vals else NA)
            check("meta."+n+".multiple",u,(FAIL if len(vals)>1 else PASS) if ok and vals else NA)
        if not ok:
            for rule in ("canonical.missing","canonical.invalid","canonical.conflict","canonical.cycle","image.alt","markup.jsonld","dup.title","dup.description","dup.text","graph.orphan"):
                check(rule,u,NA)
            continue
        if r["canonical"] is not None:
            c=r["canonical"]
            check("canonical.missing",u,FAIL if not c else PASS)
            check("canonical.invalid",u,PASS)
            check("canonical.conflict",u,FAIL if len(c)>1 else PASS)
            check("canonical.cycle",u,canonical_cycle_reference(u,refs))
            for target in c:
                check("canonical.target",u,canonical_target_reference(target,refs),target=target)
            actual_targets=canonical_rows[u]
            for target in actual_targets-c:
                diffs.append({"rule":"canonical.target_population","url":u,"target":target,
                              "expected":"absent","actual":"present"})
        else:
            omitted["complex_canonical_oracle"]+=1
        for rule in duplicate:
            if rule=="dup.title" and not titles_available or rule=="dup.text" and not text_available:
                continue
            check(rule,u,FAIL if u in duplicate[rule] else UNKNOWN)
        if r["content"] is not None:
            c=r["content"]
            check("image.alt",u,NA if not c["image_count"] else FAIL if c["image_alt_missing"] else PASS)
        if r["scripts"] is not None:
            check("markup.jsonld",u,FAIL if any(not s["valid_json"] for s in r["scripts"]) else PASS if r["scripts"] else NA)
        check("graph.orphan",u,UNKNOWN)
    # Evaluate observed and unobserved link targets across all batches.
    native_pairs={(x["url"],x["target"]) for x in found.values() if x["rule_id"]=="link.target"}
    expected_pairs={(u,v) for u,r in html.items() for v in r["links"]}
    for u,v in expected_pairs:
        target=refs.get(v)
        status=None if target is None else target["status"]
        check("link.target",u,UNKNOWN if status is None else PASS if status==200 else FAIL,target=v)
        check("link.network",u,UNKNOWN if status is None else PASS,target=v)
    for u,v in native_pairs-expected_pairs:
        diffs.append({"rule":"link.target_population","url":u,"target":v,"expected":"absent","actual":"present"})
    # Independently derive observed inbound/outbound occurrence counts.
    inbound=defaultdict(Counter)
    for u,r in html.items():
        for v,n in r["links"].items():
            inbound[v][u]+=n
    site={r["url"]:r for r in audit["site"]["pages"]}
    if set(site)!=set(refs) or audit["site"]["graph_status"]!="partial":
        raise ValueError("site graph population or coverage")
    graph=Counter()
    for u in refs:
        a=inbound[u]
        b=html[u]["links"] if u in html else Counter()
        for f,expected in (("inlinks",sum(a.values())),("unique_inlink_sources",len(a)),
                           ("outlinks",sum(b.values())),("unique_outlinks",len(b)),("depth",None)):
            actual=site[u][f]
            graph[f+(":match" if actual==expected else ":different")]+=1
            if actual!=expected:
                diffs.append({"rule":"graph."+f,"url":u,"expected":expected,"actual":actual})
    result={"engine":VERSION,"through_batch":through_batch,"page_tasks":len(pages),"html":len(html),
            "http_errors":len(pages)-len(html),"graph_status":audit["site"]["graph_status"],
            "rule_checks":dict(counts),"expected_states":{k:dict(v) for k,v in states.items()},
            "checked_rule_count":len(states),"link_pairs":len(expected_pairs),"graph_checks":dict(graph),
            "duplicate_pages":{k:len(v) for k,v in duplicate.items()},"omitted":dict(omitted),
            "differences":len(diffs),"network_requests":0}
    (out/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    (out/"differences.json").write_text(json.dumps(diffs,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--base-review",type=Path,required=True)
    p.add_argument("--error-review",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--through-batch",type=int,required=True)
    a=p.parse_args()
    run(a.root,a.base_review,a.error_review,a.candidates,a.sha256,a.output,a.through_batch)
