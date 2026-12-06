"""Two exact missing React Next.js chunks: bounded diagnostic, not scope expansion.

Only the two observed, hash-named scripts from the sealed webpack mapping.
Original 39-document/19-asset evidence remains untouched.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import re
from unittest.mock import patch

from crawler_cli import VERSION
from experiments import react_docs_union_review as union
from experiments import react_docs_scale as scale
from experiments import react_docs_assets as assets
from experiments import agenty_browser_review as browser
from experiments.react_docs_browser import PROJECT,accepted_comparison
from experiments.usgs_products26 import encoded,require
from experiments.govuk_link_flag_delta import projection
from experiments.react_docs_batch_chain import render_reservations

UNION_SHA="5a12978bbc4d2d48056c1681d98dd5bb601924b5a4459d3024a43c4d0f1d1d66"
WEBPACK=scale.source.BASE+"/_next/static/chunks/webpack-95fc1f1713249e81.js"
WEBPACK_SHA="ea98910c3be7af97c337f2a89a64e162025737cd85fffb76e257270b69219306"
EXTRAS={scale.source.BASE+"/_next/static/chunks/834.fdb5399aa041241a.js":"script",
        scale.source.BASE+"/_next/static/chunks/921.2a9510deb51459cd.js":"script"}
MAX_SECONDS=90
MAX_TOTAL=4*1024**2

def selection(root):
    manifest,corpus,pages=union.population(root)
    require(scale.digest(encoded(manifest))==UNION_SHA,"reviewed union identity")
    records,_,primary=scale.parent(root)
    require(len(primary)==19 and not set(primary)&set(EXTRAS),"old/new asset separation")
    webpack=records[WEBPACK].body
    require(scale.digest(webpack)==WEBPACK_SHA,"webpack mapping identity")
    for url in EXTRAS:
        name=url.rsplit("/",1)[1];chunk,h,_=name.split(".")
        require(re.search(rb"(?:\{|,)"+chunk.encode()+rb':"'+h.encode()+rb'"(?:,|\})',webpack)
                and scale.source.asset_kind(url)=="script","exact webpack chunk identity")
    refs={}
    hashes={}
    folders=[root/"react-docs-browser-final-py314",root/"react-docs-scale-b01-dev29-final-py314",
             *(root/f"react-docs-scale-b{i:02d}-dev29-py314" for i in range(2,5))]
    for folder in folders:
        for path in sorted(folder.glob("browser-*/reference.json")) or [folder/"reference.json"]:
            raw=assets.bounded(path,8*1024**2)
            hashes[path.relative_to(root).as_posix()]=scale.digest(raw)
            for u,row in json.loads(raw).items():
                require(u in pages and u not in refs and row.get("address_verified") is True
                        and row["served"].get(u)==1 and set(row["served"])<={u,*primary}
                        and row["fields"]["react_attached"] is True,"reference attribution")
                refs[u]=row
    require(set(refs)==set(pages),"reference population")
    affected=[];blocked=Counter();events=Counter()
    for u in pages:
        row=refs[u]
        missing={e["url"] for e in row["blocked"] if e["type"]=="script" and e["url"] in EXTRAS}
        blocked.update(missing)
        if missing:affected.append(u)
        events.update(e.split("\n")[0] for e in row["errors"])
    require(blocked=={u:(5 if "/834." in u else 15) for u in EXTRAS} and
            events=={"Loading chunk 921 failed.":91,"Loading chunk 834 failed.":7},
            "reviewed missing-script population")
    plan={"schema":"react-docs-two-chunk-diagnostic-v1","union_sha256":UNION_SHA,
          "parent_source_sha256":scale.SOURCE_SHA,"parent_asset_sha256":scale.ASSET_SHA,
          "parent_runtime_sha256":scale.RUNTIME_SHA,"webpack_sha256":WEBPACK_SHA,
          "reference_hashes":hashes,"affected_pages":affected,"blocked_pages_by_script":dict(sorted(blocked.items())),
          "prior_reference_errors":dict(events),"original_assets":primary}
    return {**records,**corpus},pages,primary,refs,plan

@contextmanager
def scoped(root,values):
    records,pages,primary,refs,plan=values
    original_scope,original_robots=assets.scope,assets.robots
    expected=root.resolve()
    def sealed(path,sha):
        require(path.resolve()==expected and sha==UNION_SHA,"union source binding")
        return records,pages,EXTRAS
    def scope(sha,p,a):
        require(sha==UNION_SHA and p==pages and a==EXTRAS,"exact diagnostic scope")
        return {**original_scope(sha,p,a),**plan,"robots_scope":[*pages,*primary,*EXTRAS]}
    def robots(body,urls):
        require(urls==[*pages,*EXTRAS],"fresh exact robots scope")
        delay=original_robots(body,urls)
        from protego import Protego
        from robots_rfc9309 import RobotsPolicy
        text=body.decode("utf-8-sig",errors="strict")
        a,b=Protego.parse(text),RobotsPolicy.parse(text,assets.TOKEN)
        require(all(a.can_fetch(u,assets.TOKEN) and b.can_fetch(u) for u in primary),"fresh robots denies original assets")
        return delay
    with patch.object(assets.source,"PAGES",pages),patch.multiple(assets,sealed_source=sealed,scope=scope,robots=robots,
            MAX_ASSETS=2,MAX_TOTAL=MAX_TOTAL,MAX_SECONDS=MAX_SECONDS):
        yield

def chunk_body(url,body):
    chunk=url.rsplit("/",1)[1].split(".")[0].encode()
    require(bool(body) and b"\0" not in body and
            re.search(rb'webpackChunk_N_E[^\r\n]{0,120}?\.push\(\[\['+chunk+rb'\]',body[:2048]),
            "unexpected Webpack chunk registration")
    body.decode("utf-8",errors="strict")

def load(root,out,expected_sha,values=None):
    values=selection(root) if values is None else values
    records,pages,primary,refs,plan=values
    with scoped(root,values):
        extra,observed_pages,types=assets.load(root,out,UNION_SHA,expected_sha)
    require(observed_pages==pages and types==EXTRAS,"extension population")
    for url in EXTRAS:chunk_body(url,extra[url].body)
    return {**records,**extra},pages,{**primary,**EXTRAS},refs,plan

def destination(root):
    return root/"react-docs-two-chunk-diagnostic-capture"

def capture(root):
    out=destination(root)
    require(not out.exists(),"diagnostic already attempted")
    values=selection(root)
    with scoped(root,values):
        assets.capture(root,out,UNION_SHA)
    manifest_sha=scale.digest((out/"manifest.json").read_bytes())
    load(root,out,manifest_sha,values)
    print(json.dumps({"manifest_sha256":manifest_sha,"capture":True,"new_assets":2}),flush=True)

def compare_reference(before,after):
    # Actual independent projections compare exact observed arrays, not
    # equality of missing pages. Anchor order/multiplicity is kept.
    return all(before["fields"].get(k)==after["fields"].get(k) for k in
               ("titles","h1","descriptions","meta_robots","canonicals","anchors"))

def replay(root,expected_sha,out):
    records,pages,kinds,prior,plan=load(root,destination(root),expected_sha)
    selected=tuple(plan["affected_pages"])
    require(selected and len(selected)<=20,"fixed impacted scope")
    out.mkdir(parents=True,exist_ok=False)
    total=Counter();states=Counter();blocked=Counter();old_errors=Counter();new_errors=Counter()
    rows=[];unchanged=0;actual_dependencies=0;changed=[]
    for i in range(0,len(selected),3):
        group=selected[i:i+3];part=out/f"browser-{i//3+1:02d}";part.mkdir()
        with patch.multiple(browser,BASE=scale.source.BASE,ROBOTS=scale.source.ROBOTS,
                            UA=scale.source.collector.AGENT,PROJECT=PROJECT):
            ref=browser.reference(records,group,kinds,part)
            snap,ledger=browser.production(records,group,kinds,part)
            rr,stats=browser.compare(records,group,ref,snap)
        n=len(group)
        positive=sum(any(v.strip() for v in r["fields"]["titles"]) and
                     any(v.strip() for v in r["fields"]["h1"]) and bool(r["fields"]["anchors"]) for r in ref.values())
        db,edges,attempts=projection(part/"crawl.sqlite")
        actual_dependencies+=render_reservations(part,db)
        for u,row in ref.items():
            old_errors.update(e.split("\n")[0] for e in prior[u]["errors"])
            new_errors.update(e.split("\n")[0] for e in row["errors"])
            blocked.update(e["type"] for e in row["blocked"])
            if compare_reference(prior[u],row):unchanged+=1
            else:changed.append(u)
        data={"rows":rr,"stats":stats,"ledger":ledger,"accepted":accepted_comparison(stats,n,positive)}
        union.write(part/"comparison.json",data)
        total.update(stats["counts"]);states.update(stats["render_states"]);rows.append(data)
        print(json.dumps({"reviewed":min(i+3,len(selected)),"total":len(selected),"counts":stats["counts"]}),flush=True)
    result={"engine":VERSION,"source_union_sha256":UNION_SHA,"extension_manifest_sha256":expected_sha,
        "old_assets":19,"new_assets":2,"pages":len(selected),"reference_fields_unchanged_pages":unchanged,
        "reference_changed_pages":changed,"prior_reference_errors":dict(old_errors),"new_reference_errors":dict(new_errors),
        "reference_blocked_events":dict(blocked),"comparison":dict(total),"render_states":dict(states),
        "durable_render_reservations":actual_dependencies,"accepted_partial_scope":all(r["accepted"] for r in rows),
        "full_dom_accepted":False,"network_replay":0}
    union.write(out/"summary.json",result)
    print(json.dumps(result),flush=True)
    require(result["accepted_partial_scope"],"extension DOM comparison not accepted")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("prepare","capture","replay"))
    p.add_argument("--parent",type=Path,required=True)
    p.add_argument("--manifest-sha256")
    p.add_argument("--output",type=Path)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if a.mode=="prepare":
        require(not a.live and a.output is None,"offline prepare")
        print(json.dumps(selection(a.parent)[-1]),flush=True)
    elif a.mode=="capture":
        require(a.live and a.output is None,"explicit three-request diagnostic")
        capture(a.parent)
    else:
        require(not a.live and a.output is not None and a.manifest_sha256,"offline replay binding")
        replay(a.parent,a.manifest_sha256,a.output)
