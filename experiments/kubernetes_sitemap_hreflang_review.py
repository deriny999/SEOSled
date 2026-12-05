"""Compare actual published XML alternates and sitemap-only graph evidence.

No HTML fetches or synthetic page statuses. Unobserved targets stay unknown
even when two sitemap declarations point to one another.
"""
from __future__ import annotations

import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from crawler import Claim,Response,inspect_response
from crawler_cli import VERSION
from audit import audit_report
from findings import collect
from experiments.kubernetes_sitemap_hreflang import (
    BASE,ROBOTS,INDEX,CHILDREN,AGENT,reference,load_records,digest,require,dump,
)


def verified(root,continuation):
    a=(root/"manifest.json").read_bytes()
    b=(continuation/"manifest.json").read_bytes()
    left,right=json.loads(a),json.loads(b)
    require(left["agent"]==right["agent"]==AGENT and
            left["attempts"]==[ROBOTS,INDEX,CHILDREN[0]] and
            left["complete"] is False and left["halt"]=="ValueError: unsupported XML URL shape" and
            right["attempts"]==[ROBOTS,CHILDREN[1]] and right["complete"] is True and
            right["halt"] is None and right["prior_manifest_sha256"]==digest(a),
            "capture lineage")
    x,y=load_records(root,left),load_records(continuation,right)
    require(x[ROBOTS][0]==y[ROBOTS][0],"robots identity changed")
    locs,_=reference(x[INDEX][0],"sitemapindex")
    require(set(CHILDREN)<=set(locs) and len(locs)==len(set(locs)),"child scope")
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    rt=x[ROBOTS][0].decode("utf-8-sig",errors="strict")
    p=Protego.parse(rt);native=RobotsPolicy.parse(rt,"SeoAuditCrawler")
    require(INDEX in list(p.sitemaps) and all(p.can_fetch(u,"SeoAuditCrawler") and native.can_fetch(u)
                for u in (INDEX,*CHILDREN)),"robots evidence")
    return {u:x[u] if u in x else y[u] for u in (INDEX,*CHILDREN)}, {
        "initial_manifest_sha256":digest(a),"continuation_manifest_sha256":digest(b),
        "actual_requests":len(left["attempts"])+len(right["attempts"]),
        "captured_bytes":left["bytes"]+right["bytes"]}


def expected_graph(url,refs):
    # Each tuple retains the emitting map, raw language and actual
    # target. All captured annotations use valid literal HTTPS URLs.
    items=refs[url]
    groups=defaultdict(lambda:defaultdict(list))
    for sitemap,lang,href in items:groups[lang.strip().lower()][href].append(sitemap)
    self_langs=sorted(l for l,targets in groups.items() if url in targets)
    duplicates=[{"language":l,"target":t,"count":len(s),"sources":["sitemap"]*len(s)}
                for l,targets in sorted(groups.items()) for t,s in sorted(targets.items()) if len(s)>1]
    conflicts=[{"language":l,"targets":sorted(targets)} for l,targets in sorted(groups.items()) if len(targets)>1]
    rows=[]
    for sitemap,lang,href in items:
        backs=[] if href==url else [(m,l.strip().lower()) for m,l,t in refs.get(href,[]) if t==url]
        combined="self" if href==url else "observed" if backs else "unavailable"
        same="self" if href==url else "observed" if backs else "not_observed" if href in refs else "unavailable"
        rows.append((sitemap,lang,href,lang.strip().lower(),href,combined,same,
                     "unobserved",None,None,tuple(sorted(backs))))
    return {"self_reference":"present" if self_langs else "unavailable",
            "self_reference_languages":self_langs,
            "self_reference_by_method":{"html":"unavailable","http_link":"unavailable",
                                        "sitemap":"present" if self_langs else "not_observed"},
            "duplicates":duplicates,"conflicts":conflicts,
            "annotations":Counter(rows)}


def actual_graph(row):
    return {k:row[k] for k in ("self_reference","self_reference_languages",
            "self_reference_by_method","duplicates","conflicts")} | {
        "annotations":Counter((r["sitemap"],r["hreflang"],r["href"],r["language"],r["target"],
            r["reciprocity"],r["same_method_reciprocity"],
            r["target_observation"]["state"],r["target_observation"]["http_status"],
            r["target_observation"]["non_200"],
            tuple(sorted((b["sitemap"],b["language"]) for b in r["reciprocity_evidence"])))
            for r in row["annotations"])}


def run(root,continuation,out):
    docs,lineage=verified(root,continuation)
    refs=defaultdict(list);memberships=defaultdict(Counter);tasks=[];edges=[]
    counts=Counter();maps=[];diffs=[]
    for u,(body,headers) in docs.items():
        kind="sitemapindex" if u==INDEX else "urlset"
        locs,alts=reference(body,kind)
        hs={k:tuple(v) for k,v in headers.items()}
        obs=inspect_response(Claim(len(tasks)+1,"sitemap",u,1,"kubernetes-xml"),Response(
            200,body,{k:", ".join(v) for k,v in hs.items()},header_lines=hs))
        require(obs.state=="done" and obs.reason==kind,"native sitemap parser state")
        expected=Counter((v,v) for v in locs)
        actual=Counter((r.raw,r.target) for r in obs.references if r.relation=="sitemap_entry")
        expected_alt=Counter((p,l,h,h) for p,l,h in alts)
        actual_alt=Counter((r.context["page"],r.context["lang"],r.raw,r.target)
                           for r in obs.references if r.relation=="sitemap_alternate")
        counts["location_occurrences"]+=len(locs)
        counts["alternate_occurrences"]+=len(alts)
        counts["xml_field_checks"]+=2
        if expected!=actual:diffs.append({"map":u,"field":"location_occurrences",
            "missing":sum((expected-actual).values()),"extra":sum((actual-expected).values())})
        if expected_alt!=actual_alt:diffs.append({"map":u,"field":"alternate_occurrences",
            "missing":sum((expected_alt-actual_alt).values()),"extra":sum((actual_alt-expected_alt).values())})
        if kind=="urlset":
            for v in locs:memberships[v][u]+=1
            for page,lang,href in alts:refs[page].append((u,lang,href))
        maps.append({"url":u,"kind":kind,"bytes":len(body),"sha256":digest(body),
                    "locations":len(locs),"unique_locations":len(set(locs)),
                    "alternates":len(alts),"native_locations":sum(actual.values()),
                    "native_alternates":sum(actual_alt.values())})
        tasks.append({"kind":"sitemap","url":u,"state":obs.state,"reason":obs.reason,
                      "http_status":200,"observation":obs.data})
        for r in obs.references:
            edges.append({"source":u,"source_kind":"sitemap","relation":r.relation,
                          "raw":r.raw,"target":r.target,"in_scope":True,"context":r.context})
    detail={}
    if not diffs:
        report={"profile":{"seed":BASE+"/","mode":"list","rendering":"static","resources":False},
                "complete":False,"ready_for_analysis":False,
                "coverage":{"limited":True,"scope_mode":"list","reasons":["two_published_language_maps_only"]},
                "tasks":tasks,"links":edges,"sitemap_gaps":[INDEX]}
        audit=audit_report(report,profile="standard")
        by={r["url"]:r for r in audit["markup"]["hreflang"]["pages"]}
        require(set(by)==set(refs),"sitemap annotation population")
        states=Counter();same=Counter();self_states=Counter();pairs=set()
        for u in sorted(refs):
            want=expected_graph(u,refs);got=actual_graph(by[u])
            for k in want:
                counts["graph_checks"]+=1
                if want[k]!=got[k]:diffs.append({"url":u,"field":"graph."+k})
            self_states[want["self_reference_by_method"]["sitemap"]]+=1
            counts["duplicate_groups"]+=len(want["duplicates"])
            counts["conflict_groups"]+=len(want["conflicts"])
            for key,n in want["annotations"].items():
                states[key[5]]+=n;same[key[6]]+=n
                if key[5]=="observed":pairs.add(tuple(sorted((u,key[4]))))
        # Sitemap membership must not manufacture HTML page tasks or
        # claim any of the listed pages have been fetched.
        entries={r["url"]:r for r in audit["site"]["sitemaps"]["entries"]}
        found={r["url"]:r["status"] for r in collect(report,audit).values() if r["rule_id"]=="sitemap.target"}
        require(set(entries)==set(memberships)==set(found),"sitemap membership population")
        for u,m in memberships.items():
            row=entries[u]
            wanted=(sorted(m),sum(m.values()),None,"unknown","UNKNOWN")
            actual=(row["sitemaps"],row["occurrences"],row["http_status"],
                    row["indexability"]["status"],found[u])
            counts["membership_checks"]+=5
            if actual!=wanted:diffs.append({"url":u,"field":"membership"})
        counts["unique_listed_pages"]=len(memberships)
        counts["annotated_pages"]=len(refs)
        detail={"graph_status":audit["site"]["graph_status"],"sitemap_self_states":dict(self_states),
                "reciprocity_states":dict(states),"same_method_states":dict(same),
                "reciprocal_undirected_pairs":len(pairs),
                "sitemap_target_states":dict(Counter(found.values())),
                "languages":sorted({l.strip().lower() for v in refs.values() for _,l,_ in v})}
    result={"engine":VERSION,**lineage,"maps":maps,"counts":dict(counts),**detail,
            "observed_html_pages":0,"differences":len(diffs),"live_requests":0}
    out.mkdir(parents=True,exist_ok=False)
    dump(out/"summary.json",result);dump(out/"differences.json",diffs)
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","continuation","output"):p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    run(a.root,a.continuation,a.output)
