"""Read-only final React acceptance matrix by the nine frozen route strata.

Reconcile existing static and rendered receipts and actual saved population.
No live capture, browser rerun, production changes, or whole-site claim.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
from experiments import react_docs_expanded_review as expanded
from experiments import react_docs_batch_chain as chain
from experiments import react_docs_scale as scale
from experiments import usgs_content_review as content
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require
from experiments.vendure_dev29_text_review import field_state

FILES=("summary.json","rule-review.json","content-review.json","hreflang-review.json",
       "union/manifest.json","source-review/direct.json","source-review/stored.json","source-review/summary.json")
BASIC=("titles","h1","descriptions","meta_robots","canonicals","anchors")

def scope(census,pages,expected,*,complete):
    """Preserve distinct expected route identities, including missing strata."""
    by={r["url"]:r["group"] for r in census}
    require(len(by)==len(census) and Counter(by.values())==expected,"fixed census identity")
    require(len(set(pages))==len(pages) and set(pages)<=set(by),"observed route identity")
    require(not complete or set(pages)==set(by),"complete frozen route population")
    return by

def review(root,through,static314,static311,render,seal311):
    root=Path(root).resolve()
    tree,plan=chain.paths(root)
    fixed,plan_sha=scale.get_plan(tree,plan)
    expected=tuple(fixed["pilot_pages"])+tuple(u for i in range(1,through+1) for u in scale.batch_pages(fixed,i))
    manifest,corpus,pages=expanded.population(root,through)
    require(tuple(pages)==expected,"fixed observed prefix")
    n=len(pages)
    by=scope(scale.census(scale.read_tree(tree)),pages,fixed["strata"],complete=through==23)
    hashes={}
    for name in FILES:
        a,b=(p.joinpath(name).read_bytes() for p in (static314,static311))
        require(a==b,"cross-version static receipt: "+name)
        hashes[name]=expanded.digest(a)
    require((static314/"union/manifest.json").read_bytes()==encoded(manifest),"source union identity")
    left=projection(static314/"source-review/crawl.sqlite")
    right=projection(static311/"source-review/crawl.sqlite")
    require(left==right,"cross-version static durable projection")
    tasks,edges,attempts=left
    require(len(tasks)==len(attempts)==n+1,"source durable population")
    page_tasks={t["url"]:t for t in tasks if t["kind"]=="page"}
    require(set(page_tasks)==set(pages) and all(t["state"]=="done" and t["reason"]=="html"
            and t["http_status"]==200 for t in page_tasks.values()),"source observed HTML population")
    s=expanded.read(static314/"summary.json");q=expanded.read(static314/"rule-review.json")
    require(s["pages"]==q["pages"]==n and s["metadata_matches"]==7*n
            and s["first_status_matches"]==8*n and s["content"]["differences"]==0
            and s["hreflang_differences"]==0 and not q["differences"] and not q["omitted"]
            and q["checked_rule_count"]==27 and sum(q["graph_checks"].values())==5*n,
            "static comparison denominators")
    require(all(k.endswith(":match") for k in q["rule_checks"]) and
            all(k.endswith(":match") for k in q["graph_checks"]),"rule/graph comparison states")
    require(s["union_sha256"]==hashes["union/manifest.json"],"source summary identity")
    raw=(render/"summary.json").read_bytes()
    require(raw==seal311.read_bytes(),"cross-version rendered receipt")
    t=expanded.read(render/"summary.json")
    require(t["pages"]==n and t["through_batch"]==through and t["accepted_content_scope"]
            and not t["differences"] and not t["full_dom_claim"] and t["network_requests"]==0,
            "rendered acceptance")
    require(t["counts"]=={**{"basic_"+k+":match":n for k in BASIC},
                          **{k+":match":n for k in expanded.FIELDS}},"rendered comparison denominators")
    raw_plan=(render/"plan.json").read_bytes()
    require(expanded.digest(raw_plan)==t["plan_sha256"],"rendered plan identity")
    bp=expanded.read(render/"plan.json")
    require(bp["pages"]==n and bp["through_batch"]==through
            and bp["union_sha256"]==s["union_sha256"] and bp["assets"]==19,"rendered plan scope")
    bins={k:Counter(planned=v) for k,v in sorted(fixed["strata"].items())}
    addr={expanded.digest(u.encode("utf-8")):u for u in pages}
    seen=set()
    rows=expanded.read(static314/"content-review.json")
    require(rows["summary"]==s["content"],"content summary identity")
    for row in rows["pages"]:
        u=addr.get(row["url_sha256"])
        require(u is not None and u not in seen and row["body_sha256"]==expanded.digest(corpus[u].body),
                "content row identity")
        require(row["checks"]=={k:"match" for k in (*content.CONTENT_FIELDS,*content.MARKUP_FIELDS)},
                "content row acceptance")
        seen.add(u);z=bins[by[u]];v=row["content"]
        z.update(observed=1,metadata_matches=7,first_status_matches=8,content_markup_matches=9,
                 source_words=v["word_count"],source_h2=v["h2_count"],source_images=v["image_count"],
                 source_missing_alt=v["image_alt_missing"],hreflang=row["html_hreflang_occurrences"])
    require(seen==set(pages),"source content population")
    for e in edges:
        if e[0]=="page" and e[3]=="link" and e[6]:
            bins[by[e[1]]]["internal_link_occurrences"]+=1
    seen=set()
    require(len(bp["groups"])==len(t["receipts"]),"rendered group receipt population")
    for i,(group,witness) in enumerate(zip(bp["groups"],t["receipts"]),1):
        p=render/f"group-{i:02d}"/"comparison.json"
        require(witness=={"group":i,"sha256":expanded.digest(p.read_bytes())},"rendered group receipt identity")
        result=expanded.read(p)
        require(not result["differences"] and result["network_requests"]==0,"rendered group acceptance")
        require([r["url"] for r in result["rows"]]==group["pages"],"rendered group page order")
        for row in result["rows"]:
            u=row["url"];v=row["content"];got=row["native"]
            require(u in page_tasks and u not in seen,"rendered row identity")
            require(row["basic"]=={k:True for k in BASIC} and
                    all(field_state(k,v[k],got[k])=="match" for k in expanded.FIELDS),"rendered row acceptance")
            seen.add(u);z=bins[by[u]]
            z.update(rendered_pages=1,basic_dom_matches=6,rendered_content_matches=6,
                     rendered_words=v["words"],rendered_h2=v["h2_count"],rendered_images=v["image_count"],
                     rendered_missing_alt=v["image_alt_missing"],reference_error_pages=bool(row["errors"]),
                     reference_error_events=len(row["errors"]))
    require(seen==set(pages),"rendered content population")
    totals=Counter()
    for z in bins.values():totals.update(z)
    require(totals["planned"]==fixed["population"] and totals["observed"]==totals["rendered_pages"]==n
            and totals["internal_link_occurrences"]==s["internal_links"]
            and totals["source_words"]==s["content"]["totals"]["words"]
            and totals["rendered_words"]==t["totals"]["words"]
            and totals["reference_error_pages"]==t["totals"]["reference_error_pages"]
            and totals["reference_error_events"]==t["totals"]["reference_error_events"],"stratified totals")
    return {"schema":"react-docs-stratified-acceptance-v1","engine":s["engine"],"through":through,
            "frozen_plan_sha256":plan_sha,"source_union_sha256":s["union_sha256"],"observed":n,
            "planned":fixed["population"],"complete_frozen_scope":n==fixed["population"],
            "strata":{k:dict(z)|{"unobserved":z["planned"]-z["observed"]} for k,z in bins.items()},
            "totals":dict(totals),"static_receipt_sha256":hashes,"rendered_receipt_sha256":expanded.digest(raw),
            "rule_checks":sum(q["rule_checks"].values()),"graph_checks":sum(q["graph_checks"].values()),
            "durable":s["durable"],"static_projection_equal":True,"network_requests":0,"browser_runs":0,
            "full_site_claim":False,"full_dom_claim":False}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--through",type=int,required=True)
    p.add_argument("--static314",type=Path,required=True);p.add_argument("--static311",type=Path,required=True)
    p.add_argument("--render",type=Path,required=True);p.add_argument("--seal311",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    result=review(a.root,a.through,a.static314,a.static311,a.render,a.seal311)
    expanded.write(a.output,result)
    import json
    print(json.dumps(result|{"receipt_sha256":expanded.digest(a.output.read_bytes())}),flush=True)

