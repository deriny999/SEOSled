"""Frozen React.dev route census and bounded scale comparison.

The pinned repository census is not a live site census. Each batch is an
explicit fixed HTML collection; only existing sealed assets may be replayed.
No automatic subsequent acquisition, new assets or policy relaxation.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from unittest.mock import patch

from experiments import react_docs_pilot as source
from experiments import react_docs_runtime_assets as runtime
from experiments.usgs_products26 import encoded, require, acceptance

TREE_SHA = "f2f1ee22879ad73a702eab1369580929df0e36571ba8db9cc3ba8d01fb91126e"
REVISION = "db4c455c987537e4f28a0ac10aa79f81e7756f05"
BUILD = "QB91tXhi7tnBAyXhwPxil"
SOURCE_SHA = "5c20fb0874eb938777ce7f4e747855238716ed6b94c65e87d1bb5fb791973a70"
ASSET_SHA = "43cdb1894b38d97d413f9057145305bd15fc038e2c39c1951b73f8290eb42542"
RUNTIME_SHA = "7ced5d46b71b729b335e631aaea390e47978e4d1f31baeb5a4ee53c18fa0f0ec"
REFERENCE_SHA = "322edc8b7fcb9a5f485fd2feb661b3041b2ee740760371779f4037cbf7cea418"
EXPECTED = {"blog":25,"learn":51,"reference/dev-tools":2,
    "reference/eslint-plugin-react-hooks":18,"reference/react":49,
    "reference/react-compiler":10,"reference/react-dom":42,
    "reference/rsc":5,"reference/rules":4}
BATCH_SIZE=9
MAX_TOTAL=18*1024**2
MAX_SECONDS=180

def digest(b):
    return sha256(b).hexdigest()

def read_tree(path):
    raw=Path(path).read_bytes()
    require(len(raw)<=2*1024**2 and digest(raw)==TREE_SHA,"pinned tree receipt")
    tree=json.loads(raw)
    require(tree["sha"]==REVISION and tree["truncated"] is False,"tree identity")
    return tree

def census(tree):
    all_md=[r for r in tree["tree"] if r["type"]=="blob" and
            r["path"].startswith("src/content/") and r["path"].endswith(".md")]
    require(len(all_md)==227,"Markdown population")
    rows=[]
    for r in all_md:
        path=r["path"].removeprefix("src/content/")
        if path.startswith("errors/") or path=="learn/rsc-sandbox-test.md":
            continue
        require(re.fullmatch(r"[A-Za-z0-9_./-]+\.md",path) and
                all(s not in ("",".","..") for s in path.split("/")) and
                re.fullmatch(r"[0-9a-f]{40}",r["sha"]),"source path/blob")
        parts=path[:-3].split("/")
        if parts[-1]=="index":parts.pop()
        u=source.BASE+"/"+"/".join(parts)
        group="/".join(parts[:2]) if parts and parts[0]=="reference" else parts[0] if parts else "home"
        rows.append({"path":r["path"],"blob":r["sha"],"url":u,"group":group})
    require(len(rows)==223 and len({r["url"] for r in rows})==223,"unique route census")
    chosen=[r for r in rows if r["group"] in EXPECTED]
    require(Counter(r["group"] for r in chosen)==EXPECTED,"strata census")
    return chosen

def plan(tree):
    chosen=census(tree)
    pilots=set(source.PAGES)
    require(pilots <= {r["url"] for r in chosen},"pilot inclusion")
    buckets=defaultdict(list)
    for r in chosen:
        if r["url"] not in pilots:buckets[r["group"]].append(r)
    for group in buckets:
        buckets[group].sort(key=lambda r:digest(("react-p2-v1:"+r["url"]).encode()))
    order=[]
    while any(buckets.values()):
        for group in sorted(buckets):
            if buckets[group]:order.append(buckets[group].pop(0))
    require(len(order)==203 and len({r["url"] for r in order})==203,"new route population")
    batches=[order[i:i+BATCH_SIZE] for i in range(0,len(order),BATCH_SIZE)]
    return {"schema":"react-docs-scale-v1","tree_sha256":TREE_SHA,"revision":REVISION,
            "build":BUILD,"source_sha256":SOURCE_SHA,"primary_sha256":ASSET_SHA,
            "runtime_sha256":RUNTIME_SHA,"reference_sha256":REFERENCE_SHA,
            "population":206,"pilot_pages":list(source.PAGES),"strata":EXPECTED,
            "batch_size":BATCH_SIZE,"batches":batches,"max_total":MAX_TOTAL,
            "max_seconds":MAX_SECONDS,"minimum_interval":5,"max_body":source.collector.MAX_BODY,
            "live_eligibility":"not_verified"}

def get_plan(tree_path, plan_path):
    p=plan(read_tree(tree_path))
    raw=Path(plan_path).read_bytes()
    require(raw==encoded(p),"fixed plan receipt")
    return p,digest(raw)

def parent(root):
    root=Path(root)
    return runtime.load(root/"react-docs-source-capture-dev28",
        root/"react-docs-assets-capture-dev28",
        root/"react-docs-browser-review-py314"/"reference.json",
        root/"react-docs-runtime-assets-dev28",SOURCE_SHA,ASSET_SHA,REFERENCE_SHA,RUNTIME_SHA)

def batch_pages(p,index):
    require(type(index) is int and 1<=index<=len(p["batches"]),"batch index")
    return tuple(r["url"] for r in p["batches"][index-1])

def identity(corpus,pages,assets):
    from lxml import html
    with patch.object(source,"PAGES",pages):
        inv=source.dependency_inventory(corpus)
    for u in pages:
        d=html.fromstring(corpus[u].body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
        nodes=d.xpath('//script[@id="__NEXT_DATA__"]/text()')
        require(len(nodes)==1,"Next data presence")
        x=json.loads(nodes[0])
        require(x["buildId"]==BUILD and x["page"]=="/[[...markdownPath]]"
                and x["query"]["markdownPath"]==u.removeprefix(source.BASE+"/").split("/")
                and x.get("isFallback") is False,"Next build/route attribution")
        declared={row["url"]:row["resource_type"] for row in inv["pages"][u]["declarations"] if row["eligible"]}
        require(bool(declared) and all(assets.get(k)==v for k,v in declared.items()),"unsealed declared dependency")
    return inv

def capture_destination(parent_root,index):
    return Path(parent_root).resolve()/"react-docs-scale-capture-dev28"/f"batch-{index:02d}"

def capture(tree_path,plan_path,index,parent_root,out):
    p,ph=get_plan(tree_path,plan_path)
    pages=batch_pages(p,index)
    out=Path(out)
    require(out.resolve()==capture_destination(parent_root,index),"canonical batch destination")
    require(not out.exists(),"batch already attempted")
    require(index==1,"collection paused pending renderer correction and reviewed continuation")
    _capture_fixed_batch(tree_path,plan_path,index,parent_root,out)

def _capture_fixed_batch(tree_path,plan_path,index,parent_root,out,*,lineage=None):
    """Internal collector for a separately reviewed, fixed scope."""
    p,ph=get_plan(tree_path,plan_path)
    pages=batch_pages(p,index)
    out=Path(out)
    require(not out.exists(),"batch already attempted")
    records,old,assets=parent(parent_root)
    require(tuple(old)==source.PAGES and len(assets)==19,"parent evidence")
    original_policy=source.collector.policy
    def policy(status,body,headers):
        delay=original_policy(status,body,headers)
        from protego import Protego
        from robots_rfc9309 import RobotsPolicy
        t=body.decode("utf-8-sig")
        require(re.search(r"(?im)^\s*user-agent\s*:",t) and
                not re.search(r"(?im)^\s*request-rate\s*:",t),"robots syntax")
        a,b=Protego.parse(t),RobotsPolicy.parse(t,source.collector.TOKEN)
        require(all(a.can_fetch(u,source.collector.TOKEN) and b.can_fetch(u) for u in assets),"asset robots scope")
        return delay
    original_atomic=source.collector.atomic
    checked=set()
    def atomic(path,value):
        binding={"plan_sha256":ph,"batch":index}
        if lineage is not None:
            binding["continuation"]=lineage
        original_atomic(path,dict(value,**binding))
        # Check each observed successful HTML body exactly once before any
        # subsequent live request. The original ledger remains a halt receipt.
        for row in value.get("responses",[]):
            u=row["url"]
            if u in pages and u not in checked and row["status"]==200:
                checked.add(u)
                from crawler import Response
                body=(out/row["body"]).read_bytes()
                headers={k:", ".join(v) for k,v in row["headers"].items()}
                require(len(body)==row["bytes"] and digest(body)==row["sha256"],"captured body receipt")
                identity({u:Response(200,body,headers)},(u,),assets)
    with patch.multiple(source,PAGES=pages,MAX_TOTAL=MAX_TOTAL,MAX_SECONDS=MAX_SECONDS), \
            patch.multiple(source.collector,policy=policy,atomic=atomic):
        source.capture(out)
    load(tree_path,plan_path,index,parent_root,out)

def load(tree_path,plan_path,index,parent_root,root):
    p,ph=get_plan(tree_path,plan_path)
    pages=batch_pages(p,index)
    old_records,_,assets=parent(parent_root)
    with patch.multiple(source,PAGES=pages,MAX_TOTAL=MAX_TOTAL,MAX_SECONDS=MAX_SECONDS):
        manifest,corpus=source.load(root)
    require(manifest["plan_sha256"]==ph and manifest["batch"]==index,"batch plan binding")
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    rt=corpus[source.ROBOTS].body.decode("utf-8-sig")
    a,b=Protego.parse(rt),RobotsPolicy.parse(rt,source.collector.TOKEN)
    require(all(a.can_fetch(u,source.collector.TOKEN) and b.can_fetch(u) for u in assets),"asset robots receipt")
    inv=identity(corpus,pages,assets)
    return manifest,corpus,pages,{**old_records,**corpus},assets,inv

def replay_source(tree_path,plan_path,index,parent_root,root,out):
    from experiments import govuk_p2_pilot as pilot
    m,corpus,pages,records,assets,inv=load(tree_path,plan_path,index,parent_root,root)
    with patch.multiple(pilot,SEED=source.BASE+"/",ROBOTS=source.ROBOTS,URLS=pages,
                        load=lambda ignored:(m,corpus,set())):
        pilot.replay(root,out)
    sm=json.loads((out/"summary.json").read_bytes())
    acceptance(sm,len(pages),digest((root/"manifest.json").read_bytes()))
    (out/"dependency-inventory.json").write_bytes(encoded(inv))

def replay_dom(tree_path,plan_path,index,parent_root,root,out):
    from experiments import agenty_browser_review as browser
    from experiments.react_docs_browser import PROJECT,accepted_comparison
    m,corpus,pages,records,assets,inv=load(tree_path,plan_path,index,parent_root,root)
    sm=json.loads((out/"summary.json").read_bytes())
    acceptance(sm,len(pages),digest((root/"manifest.json").read_bytes()))
    require((out/"dependency-inventory.json").read_bytes()==encoded(inv),"source dependency receipt")
    require(not (out/"batch-review.json").exists() and not list(out.glob("browser-*")),"browser review already attempted")
    rows=[];ledger=[];totals=Counter();states=Counter()
    for start in range(0,len(pages),3):
        group=pages[start:start+3]
        folder=out/f"browser-{start//3+1:02d}";folder.mkdir()
        with patch.multiple(browser,BASE=source.BASE,ROBOTS=source.ROBOTS,
                            UA=source.collector.AGENT,PROJECT=PROJECT):
            reference=browser.reference(records,group,assets,folder)
            snapshot,run=browser.production(records,group,assets,folder)
            rr,comparison=browser.compare(records,group,reference,snapshot)
        positive=sum(any(v.strip() for v in r["fields"]["titles"]) and
                     any(v.strip() for v in r["fields"]["h1"]) and
                     bool(r["fields"]["anchors"]) for r in reference.values())
        ok=accepted_comparison(comparison,len(group),positive)
        ledger.append({"pages":len(group),"accepted_partial_scope":ok,"nonempty_reference":positive,
                       "comparison":comparison,"fixture_ledger":run})
        totals.update(comparison["counts"]);states.update(comparison["render_states"])
        rows.extend(rr)
        (folder/"comparison.json").write_bytes(encoded(ledger[-1]))
    result={"batch":index,"pages":len(pages),"build":BUILD,
        "source_metadata_matches":len(pages)*7,"source_field_matches":len(pages)*8,
        "source_internal_links":sm["links"]["native"],"browser_counts":dict(totals),
        "render_states":dict(states),"accepted_groups":sum(x["accepted_partial_scope"] for x in ledger),
        "groups":len(ledger),"accepted_partial_scope":all(x["accepted_partial_scope"] for x in ledger),
        "rows":rows,"group_receipts":ledger,"network_replay":0,
        "full_dom_accepted":False,"representative_gate_closed":False}
    (out/"batch-review.json").write_bytes(encoded(result))
    print(json.dumps({k:v for k,v in result.items() if k not in ("rows","group_receipts")}),flush=True)
    require(result["accepted_partial_scope"],"batch DOM comparison not accepted; receipts preserved")

def replay(tree_path,plan_path,index,parent_root,root,out):
    replay_source(tree_path,plan_path,index,parent_root,root,out)
    replay_dom(tree_path,plan_path,index,parent_root,root,out)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("prepare","capture","replay"))
    ap.add_argument("--tree",type=Path,required=True)
    ap.add_argument("--plan",type=Path,required=True)
    ap.add_argument("--parent",type=Path)
    ap.add_argument("--batch",type=int)
    ap.add_argument("--root",type=Path)
    ap.add_argument("--output",type=Path)
    ap.add_argument("--live",action="store_true")
    args=ap.parse_args()
    if args.mode=="prepare":
        require(not args.live,"offline prepare")
        p=plan(read_tree(args.tree))
        with args.plan.open("xb") as f:f.write(encoded(p))
        print(json.dumps({"population":p["population"],"new":203,"batches":len(p["batches"]),
                          "first_batch":p["batches"][0],"plan_sha256":digest(encoded(p))}),flush=True)
    else:
        require(args.parent and args.batch and args.root,"batch inputs")
        if args.mode=="capture":
            require(args.live and not args.output,"explicit --live")
            capture(args.tree,args.plan,args.batch,args.parent,args.root)
        else:
            require(not args.live and args.output,"offline --output")
            replay(args.tree,args.plan,args.batch,args.parent,args.root,args.output)

if __name__=="__main__":
    main()
