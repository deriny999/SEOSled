"""Reviewed, sequential one-batch continuation of the frozen React.dev scope.

No automatic network loop. Explicit live capture of one approved next batch;
every preceding batch must have independently verified cross-version evidence.
Never retry an attempted batch or count partial rendering as complete.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path
import json

from crawler_cli import VERSION
from experiments import react_docs_scale as scale
from experiments import react_docs_continuation as first
from experiments.govuk_link_flag_delta import projection,readonly
from experiments.usgs_products26 import encoded,require

ANCHOR_MANIFEST="c4620657f3abe8a7ed5fe7fe6c387a274ef5588adc0038295953106641f27beb"
ANCHOR_RECEIPTS={"py314":"4da9bc59afd5d36bfc931bf5931224253a81dab09b24972e59d9cbb46d749e3e",
                 "py311":"8a9c10cd7502a19280db878bb87eec2af8a4d51697fd2f66a76c08aca3598bad"}
ACCEPTED_ENGINE=first.ACCEPTED_ENGINE
VERSIONS=("py314","py311")

def paths(root):
    return root/"react-docs-tree-db4c455.json",root/"react-docs-scale-plan-dev28.json"

def destination(root,index):
    return root.resolve()/"react-docs-scale-continuation-dev29"/f"batch-{index:02d}"

def review_dir(root,index,version):
    require(version in VERSIONS,"review interpreter label")
    return root/f"react-docs-scale-b{index:02d}-dev29-{version}"

def pair_path(root,index):
    return root/"react-docs-scale-continuation-dev29"/f"batch-{index:02d}-pair.json"

def receipt_for(root,index,version,lineage,*,expected_sha=None):
    out=review_dir(root,index,version)
    tree,plan=paths(root)
    src=destination(root,index)
    receipt=first.read(out/"continuation-acceptance.json",expected_sha)
    evidence=first.verify_batch(root,tree,plan,src,out,index=index)
    require(receipt=={"engine":ACCEPTED_ENGINE,"lineage":lineage,**evidence,
                      "accepted_partial_scope":True,"network_replay":0},"saved acceptance identity")
    return receipt,first.digest(out/"continuation-acceptance.json")

def render_reservations(part,tasks):
    expected=Counter((row["url"],q["url"],q["kind"],q["status"],q["error"],bool(q["reused"]))
        for row in tasks if row["kind"]=="page" for q in row["observation"]["rendering"]["requests"])
    with closing(readonly(part/"crawl.sqlite")) as db:
        rows=db.execute("""SELECT t.url,r.url,r.kind,r.http_status,r.error,r.reused_from,r.finished
            FROM render_request r JOIN task t ON t.id=r.task_id""").fetchall()
        require(all(r[6] is not None for r in rows),"unfinished render reservation")
        actual=Counter((r[0],r[1],r[2],r[3],r[4] or "",r[5] is not None) for r in rows)
    require(actual==expected,"durable render-request projection")
    return len(rows)

def nontrace(tasks):
    return [{**t,"observation":{k:v for k,v in t["observation"].items()
            if k not in ("rendering","fetch_evidence")}} for t in tasks]

def pair_evidence(root,index,lineage,*,anchor=False):
    """Recompute both accepted reviews and reconcile their durable data."""
    src=destination(root,index)
    m=first.read(src/"manifest.json",ANCHOR_MANIFEST if anchor else None)
    require(m["continuation"]==lineage,"capture lineage")
    receipts={};hashes={};reviews=[]
    for version in VERSIONS:
        receipts[version],hashes[version]=receipt_for(root,index,version,lineage,
            expected_sha=ANCHOR_RECEIPTS[version] if anchor else None)
        reviews.append(review_dir(root,index,version))
    a,b=reviews
    for name in ("summary.json","direct.json","stored.json","dependency-inventory.json"):
        require((a/name).read_bytes()==(b/name).read_bytes(),"cross-version source receipt")
    require(projection(a/"crawl.sqlite")==projection(b/"crawl.sqlite"),"cross-version source projection")
    n=len(lineage["pages"]);edge_count=0;reservation_counts={v:0 for v in VERSIONS};trace=Counter();locator_reviews=[]
    for i in range(0,n,3):
        part=f"browser-{i//3+1:02d}"
        left,right=[projection(folder/part/"crawl.sqlite") for folder in reviews]
        if not (left[1:]==right[1:] and nontrace(left[0])==nontrace(right[0])):
            require(index==11 and part=="browser-01",
                    "cross-version DOM observation/edge/attempt projection")
            from experiments.react_docs_locator_review import review
            locator_reviews.append(review(root,index,part,left,right))
        edge_count+=len(left[1])
        for version,folder,db in zip(VERSIONS,reviews,(left,right)):
            reservation_counts[version]+=render_reservations(folder/part,db[0])
        for t,u in zip(left[0],right[0]):
            if t["kind"]=="page":
                for field in ("rendering","fetch_evidence"):
                    trace[field]+=t["observation"].get(field)!=u["observation"].get(field)
    for version in VERSIONS:
        require(receipts[version]["durable_dom"]["edges"]==edge_count and
                receipts[version]["durable_dom"]["dependency_attempts"]==reservation_counts[version],
                "render count identity")
    require(receipts["py314"]["browser_counts"]==receipts["py311"]["browser_counts"]
            and receipts["py314"]["render_states"]==receipts["py311"]["render_states"],
            "cross-version compared states")
    result={"schema":"react-docs-paired-review-v1","engine":VERSION,"batch":index,
            "manifest_sha256":first.digest(src/"manifest.json"),"receipt_sha256":hashes,
            "source_summary_sha256":receipts["py314"]["source_summary_sha256"],
            "pages":list(lineage["pages"]),"source_internal_links":receipts["py314"]["source_internal_links"],
            "browser_counts":receipts["py314"]["browser_counts"],"render_states":receipts["py314"]["render_states"],
            "durable_dom_edges":edge_count,"render_reservations":reservation_counts,
            "trace_differences":dict(trace),"accepted_partial_scope":True,"network_replay":0}
    if locator_reviews:result["locator_adjudications"]=locator_reviews
    return result

def next_lineage(root,index):
    require(VERSION==ACCEPTED_ENGINE,"reviewed engine")
    tree,plan=paths(root)
    p,ph=scale.get_plan(tree,plan)
    require(type(index) is int and 3<=index<=len(p["batches"]),"continuation index")
    anchor_lineage=first.prior(root,tree,plan)
    anchor=pair_evidence(root,2,anchor_lineage,anchor=True)
    chain=[{"batch":2,"manifest_sha256":anchor["manifest_sha256"],
            "pair_sha256":scale.digest(encoded(anchor))}]
    prior=set(p["pilot_pages"])|set(scale.batch_pages(p,1))|set(anchor["pages"])
    def build(i):
        pages=scale.batch_pages(p,i)
        require(len(pages)==len(set(pages)) and pages and not set(pages)&prior,"nonoverlapping scope")
        return {"schema":"react-docs-chain-dev29-v1","engine":ACCEPTED_ENGINE,
                "accepted_main":first.ACCEPTED_MAIN,"plan_sha256":ph,
                "first_manifest_sha256":first.FIRST_SHA,"accepted_prior":list(chain),
                "batch":i,"pages":list(pages),"sealed_assets":19,"minimum_interval":5,
                "max_requests":len(pages)+1,"max_seconds":scale.MAX_SECONDS,"max_total":scale.MAX_TOTAL}
    for i in range(3,index):
        lineage=build(i)
        receipt=pair_path(root,i)
        require(receipt.is_file(),"previous batch lacks paired acceptance")
        pair=pair_evidence(root,i,lineage)
        require(receipt.read_bytes()==encoded(pair),"prior paired receipt identity")
        chain.append({"batch":i,"manifest_sha256":pair["manifest_sha256"],"pair_sha256":first.digest(receipt)})
        prior.update(pair["pages"])
    return build(index)

def capture(root,index):
    out=destination(root,index)
    require(not out.exists(),"batch already attempted")
    lineage=next_lineage(root,index)
    tree,plan=paths(root)
    p,_=scale.get_plan(tree,plan)
    require(not any(destination(root,i).exists() for i in range(index+1,len(p["batches"])+1)),
            "later batch already attempted")
    scale._capture_fixed_batch(tree,plan,index,root,out,lineage=lineage)
    require(first.read(out/"manifest.json")["continuation"]==lineage,"capture binding")
    require(next_lineage(root,index)==lineage,"prior evidence changed")

def replay(root,index,version,phase):
    require(phase in ("all","source","browser"),"review phase")
    lineage=next_lineage(root,index)
    tree,plan=paths(root);src=destination(root,index);out=review_dir(root,index,version)
    require(first.read(src/"manifest.json")["continuation"]==lineage,"capture binding")
    if phase=="source":
        scale.replay_source(tree,plan,index,root,src,out)
        require(next_lineage(root,index)==lineage,"prior evidence changed")
        return
    if phase=="all":scale.replay(tree,plan,index,root,src,out)
    else:scale.replay_dom(tree,plan,index,root,src,out)
    evidence=first.verify_batch(root,tree,plan,src,out,index=index)
    require(next_lineage(root,index)==lineage,"prior evidence changed")
    receipt={"engine":VERSION,"lineage":lineage,**evidence,"accepted_partial_scope":True,"network_replay":0}
    with (out/"continuation-acceptance.json").open("xb") as f:f.write(encoded(receipt))
    print(json.dumps(receipt),flush=True)

def seal(root,index):
    lineage=next_lineage(root,index)
    pair=pair_evidence(root,index,lineage)
    with pair_path(root,index).open("xb") as f:f.write(encoded(pair))
    print(json.dumps(pair),flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("prepare","capture","replay","source-review","browser-review","seal"))
    ap.add_argument("--parent",type=Path,required=True)
    ap.add_argument("--batch",type=int,required=True)
    ap.add_argument("--version",choices=VERSIONS)
    ap.add_argument("--live",action="store_true")
    a=ap.parse_args();root=a.parent;index=a.batch
    if a.mode=="prepare":
        require(not a.live and a.version is None,"offline prepare")
        print(json.dumps(next_lineage(root,index)),flush=True)
    elif a.mode=="capture":
        require(a.live and a.version is None,"explicit live one-batch capture")
        capture(root,index)
    elif a.mode=="seal":
        require(not a.live and a.version is None,"offline seal")
        seal(root,index)
    else:
        require(not a.live and a.version is not None,"offline interpreter review")
        import sys
        require(a.version==f"py{sys.version_info.major}{sys.version_info.minor}","actual interpreter identity")
        replay(root,index,a.version,{"replay":"all","source-review":"source","browser-review":"browser"}[a.mode])
