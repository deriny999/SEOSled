"""Cumulative React.dev source and rendered-content acceptance.

Preserve the pinned original 39-page union and every accepted next-batch
receipt. No capture/network mode. Reuse the original 19 typed assets and
the actual accepted native browser snapshots, not a second native crawl.
Fresh independent Chromium reference adds text and media projections.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from crawler_cli import VERSION
from experiments import react_docs_union_review as union
from experiments import react_docs_batch_chain as chain
from experiments import react_docs_scale as scale
from experiments import react_docs_browser as react
from experiments import agenty_browser_review as browser
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

ORIGINAL_UNION_SHA="5a12978bbc4d2d48056c1681d98dd5bb601924b5a4459d3024a43c4d0f1d1d66"
VERSIONS=("py314","py311")
FIELDS=("source","words","sha256","h2_count","image_count","image_alt_missing")

def digest(raw):return sha256(raw).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,value):
    with p.open("xb") as f:f.write(encoded(value))

def population(root,through):
    require(VERSION=="0.6.0-dev.29" and type(through) is int and 4<=through<=23,"reviewed continuation scope")
    old,corpus,pages=union.population(root)
    require(digest(encoded(old))==ORIGINAL_UNION_SHA,"original union identity")
    pages=list(pages);parts=list(old["parts"])
    tree,plan=chain.paths(root)
    # Verify each paired receipt including the final planned batch; no
    # fictitious 24th acquisition is needed to verify batch 23.
    lineage=chain.next_lineage(root,through)
    last=chain.pair_evidence(root,through,lineage)
    receipt=chain.pair_path(root,through).read_bytes()
    require(receipt==encoded(last),"last paired receipt identity")
    after={**lineage,"accepted_prior":[*lineage["accepted_prior"],{
        "batch":through,"manifest_sha256":last["manifest_sha256"],"pair_sha256":digest(receipt)}]}
    accepted={r["batch"]:r for r in after["accepted_prior"]}
    for i in range(5,through+1):
        source=chain.destination(root,i)
        raw=(source/"manifest.json").read_bytes()
        require(digest(raw)==accepted[i]["manifest_sha256"],"new capture identity")
        m,docs,selected,_,_,_=scale.load(tree,plan,i,root,source)
        require(digest(chain.pair_path(root,i).read_bytes())==accepted[i]["pair_sha256"],"new pair identity")
        require(docs[scale.source.ROBOTS].body==corpus[scale.source.ROBOTS].body
                and not set(selected)&set(pages),"same robots and disjoint page population")
        corpus.update(docs);pages.extend(selected)
        parts.append({"batch":i,"manifest_sha256":digest(raw),"pages":list(selected)})
    require(len(pages)==len(set(pages))==3+sum(len(x["pages"]) for x in parts[1:])
            and set(corpus)=={scale.source.ROBOTS,*pages},"complete observed union")
    manifest={"schema":"react-docs-expanded-union-v1","engine":VERSION,
        "original_union_sha256":ORIGINAL_UNION_SHA,"through_batch":through,
        "source_plan_sha256":after["plan_sha256"],"parts":parts,"accepted_prior":after["accepted_prior"],
        "body_sha256":{u:digest(r.body) for u,r in corpus.items()},"network_collection":False}
    return manifest,corpus,tuple(pages)

def static_review(root,through,out):
    from experiments import commoncrawl_ikea_rule_review as rules
    manifest,corpus,pages=population(root,through)
    with patch.object(union,"population",return_value=(manifest,corpus,pages)):
        union.run(root,out)
    # Independent 27-rule / 5-graph-parameter review of the actual union,
    # not an aggregate of separate per-batch graphs.
    rules.run({u:corpus[u] for u in pages},out/"source-review",out/"rule-review.json")

def browser_folders(root,through):
    folders=[root/"react-docs-browser-final-py314",root/"react-docs-scale-b01-dev29-final-py314"]
    folders.extend(chain.review_dir(root,i,"py314") for i in range(2,through+1))
    parts=[]
    for folder in folders:
        parts.extend(sorted(folder.glob("browser-*")) or [folder])
    return parts

def browser_inputs(root,through):
    manifest,corpus,pages=population(root,through)
    records,_,assets=scale.parent(root)
    require(len(assets)==19,"original asset identity")
    result=[];seen=set()
    for part in browser_folders(root,through):
        reference=read(part/"reference.json");snapshot=read(part/"snapshot.json")
        tasks,edges,attempts=projection(part/"crawl.sqlite")
        page_tasks={r["url"]:r for r in tasks if r["kind"]=="page"}
        group=tuple(reference)
        require(group and len(group)<=3 and not seen.intersection(group) and set(group)==set(page_tasks)
                and all(u in pages for u in group),"accepted browser partition")
        require(all(row["address_verified"] and row["fields"]["react_attached"] and row["served"].get(u)==1
                    and set(row["served"])<={u,*assets} for u,row in reference.items()),"reference identity")
        saved={r["url"]:r for r in snapshot["tasks"] if r["kind"]=="page"}
        require(all(saved[u]["observation"]==page_tasks[u]["observation"] for u in group),"durable snapshot observation")
        require(all(t["observation"]["rendering"]["status"]=="partial" for t in page_tasks.values()),"partial browser scope")
        seen.update(group)
        result.append({"folder":part.relative_to(root).as_posix(),"pages":list(group),
            "reference_sha256":digest((part/"reference.json").read_bytes()),
            "snapshot_sha256":digest((part/"snapshot.json").read_bytes()),
            "reservations":chain.render_reservations(part,tasks)})
    require(seen==set(pages),"accepted browser population")
    plan={"schema":"react-docs-expanded-content-v1","engine":VERSION,"through_batch":through,
          "union_sha256":digest(encoded(manifest)),"pages":len(pages),"groups":result,"assets":19,
          "network_requests":0,"native_rerendered":False}
    return plan,{**records,**corpus},assets

def extended_project():
    from experiments.wcxb_text_browser_review import PROJECT
    return """() => ({
      ...("""+react.PROJECT+""")(),
      text_pieces: ("""+PROJECT+""")(),
      h2_count: [...document.querySelectorAll("h2")].filter(n=>!n.closest("script,style,template,svg,math")).length,
      image_count: document.querySelectorAll("img").length,
      image_alt_missing: [...document.querySelectorAll("img")].filter(n=>!n.hasAttribute("alt")).length
    })"""

def independent_values(fields):
    from experiments.vendure_dev29_text_review import reference_values
    return reference_values(fields)

def native_values(observation):
    from experiments.vendure_dev29_text_review import native_values as extract
    return extract(observation)

def compare_group(root,group,folder,reference):
    from experiments.vendure_dev29_text_review import field_state
    prior=root/group["folder"]
    require(digest((prior/"reference.json").read_bytes())==group["reference_sha256"]
        and digest((prior/"snapshot.json").read_bytes())==group["snapshot_sha256"],"prior browser receipt")
    old=read(prior/"reference.json")
    tasks,_,_=projection(prior/"crawl.sqlite")
    native={r["url"]:r["observation"] for r in tasks if r["kind"]=="page"}
    require(set(old)==set(reference)==set(native)==set(group["pages"]),"reference/native population")
    counts=Counter();totals=Counter();differences=[];rows=[]
    for u in group["pages"]:
        row=reference[u];f=row["fields"];prev=old[u]
        require(row["address_verified"] and f["react_attached"] and row["served"].get(u)==1,"fresh reference witness")
        # Do not ignore a changed basic SEO family when comparing content
        # against the earlier native run.
        basic={k:f[k]==prev["fields"][k] for k in ("titles","h1","descriptions","meta_robots","canonicals","anchors")}
        for k,ok in basic.items():
            counts["basic_"+k+(":"+"match" if ok else ":different")]+=1
            if not ok:differences.append({"url":u,"field":"fresh_reference_"+k})
        want=independent_values(f);got=native_values(native[u])
        require(want["words"]>0 and want["sha256"] is not None,"positive documentation text")
        for k in FIELDS:
            state=field_state(k,want[k],got[k]);counts[k+":"+state]+=1
            if state!="match":differences.append({"url":u,"field":k,"reference":want[k],"native":got[k]})
        totals.update(words=want["words"],h2=want["h2_count"],images=want["image_count"],missing_alt=want["image_alt_missing"])
        totals["reference_error_pages"]+=bool(row["errors"])
        totals["reference_error_events"]+=len(row["errors"])
        totals["reference_blocked_pages"]+=bool(row["blocked"])
        rows.append({"url":u,"content":want,"native":got,"basic":basic,"errors":row["errors"]})
    return {"group":group,"counts":dict(counts),"totals":dict(totals),"differences":differences,"rows":rows,
            "reference_sha256":digest((folder/"reference.json").read_bytes()),"network_requests":0}

def content_reference(root,through,out,*,previous=None,previous_receipt=None):
    plan,records,assets=browser_inputs(root,through)
    require((previous is None)==(previous_receipt is None),"complete prior content binding")
    inherited=0
    if previous is not None:
        old=read(previous/"plan.json")
        prior_through=old["through_batch"]
        require(type(prior_through) is int and prior_through<through and
                old["groups"]==plan["groups"][:len(old["groups"])],"prior content prefix")
        prior=content_evidence(root,prior_through,previous)
        require(prior["accepted_content_scope"] and read(previous/"summary.json")==prior
                and previous_receipt.read_bytes()==(previous/"summary.json").read_bytes(),
                "paired prior content acceptance")
        inherited=len(old["groups"])
    out.mkdir(parents=True,exist_ok=False);write(out/"plan.json",plan)
    if inherited:
        write(out/"extension.json",{"prior_summary_sha256":digest((previous/"summary.json").read_bytes()),
            "prior_second_receipt_sha256":digest(previous_receipt.read_bytes()),"inherited_groups":inherited,
            "fresh_groups":len(plan["groups"])-inherited,"network_requests":0})
    for i,g in enumerate(plan["groups"]):
        folder=out/f"group-{i+1:02d}";folder.mkdir()
        if i<inherited:
            source=previous/f"group-{i+1:02d}"
            for name in ("reference.json","comparison.json"):
                with (folder/name).open("xb") as f:f.write((source/name).read_bytes())
            reference=read(folder/"reference.json")
            receipt=compare_group(root,g,folder,reference)
            require(receipt==read(folder/"comparison.json"),"inherited content evidence")
        else:
            with patch.multiple(browser,BASE=scale.source.BASE,ROBOTS=scale.source.ROBOTS,
                    UA=scale.source.collector.AGENT,PROJECT=extended_project()):
                reference=browser.reference(records,tuple(g["pages"]),assets,folder)
            receipt=compare_group(root,g,folder,reference)
            write(folder/"comparison.json",receipt)
        print(json.dumps({"group":i+1,"groups":len(plan["groups"]),"pages":sum(len(x["pages"]) for x in plan["groups"][:i+1]),
                          "counts":receipt["counts"],"differences":len(receipt["differences"])}),flush=True)
    content_seal(root,through,out,out/"summary.json")

def content_evidence(root,through,out):
    plan,_,assets=browser_inputs(root,through)
    require(read(out/"plan.json")==plan,"immutable content plan")
    counts=Counter();totals=Counter();differences=[];receipts=[]
    for i,g in enumerate(plan["groups"]):
        folder=out/f"group-{i+1:02d}";ref=read(folder/"reference.json")
        require(all(set(x["served"])<={u,*assets} for u,x in ref.items()),"sealed reference policy")
        s=compare_group(root,g,folder,ref)
        require(s==read(folder/"comparison.json"),"recomputed content receipt")
        counts.update(s["counts"]);totals.update(s["totals"]);differences.extend(s["differences"])
        receipts.append({"group":i+1,"sha256":digest((folder/"comparison.json").read_bytes())})
    n=plan["pages"]
    require(sum(v for k,v in counts.items() if not k.startswith("basic_"))==6*n and
            sum(v for k,v in counts.items() if k.startswith("basic_"))==6*n,"comparison denominators")
    result={"engine":VERSION,"through_batch":through,"pages":n,"plan_sha256":digest((out/"plan.json").read_bytes()),
        "counts":dict(counts),"totals":dict(totals),"differences":differences,"receipts":receipts,
        "accepted_content_scope":not differences,"full_dom_claim":False,"network_requests":0}
    return result

def content_seal(root,through,out,dest):
    result=content_evidence(root,through,out)
    write(dest,result);print(json.dumps({k:v for k,v in result.items() if k!="receipts"}),flush=True)
    require(result["accepted_content_scope"],"rendered-content difference requires arbitration")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("static","reference","seal"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--through",type=int,required=True)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--receipt",type=Path)
    p.add_argument("--previous",type=Path);p.add_argument("--previous-receipt",type=Path)
    a=p.parse_args()
    if a.mode=="static":static_review(a.root,a.through,a.output)
    elif a.mode=="reference":content_reference(a.root,a.through,a.output,previous=a.previous,previous_receipt=a.previous_receipt)
    else:require(a.receipt is not None,"fresh receipt");content_seal(a.root,a.through,a.output,a.receipt)
