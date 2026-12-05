"""Offline regression controls for the cross-pass priority engine candidate."""
from __future__ import annotations
import argparse,hashlib,json
from pathlib import Path
import sys
from collections import Counter
import sqlite3

# Invoke from the exact selected engine checkout.
sys.path.insert(0,str(Path.cwd()))
from crawler_cli import VERSION
from experiments.usgs_products26 import encoded,require
from experiments import echarts_large_matrix as charts
from experiments import vendure_browser_review as vendure
from experiments import agenty_browser_review as agenty

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):return json.loads(path.read_bytes())
def write(path,value):
    with path.open("xb") as f:f.write(encoded(value))
def rank(url):return hashlib.sha256(("priority-regression-v1:"+url).encode()).hexdigest()
def sqlite_check(path):
    from contextlib import closing
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not db.execute("PRAGMA foreign_key_check").fetchall(),"SQLite integrity")

def echarts(root,out):
    base=root/"acceptance-1.0-echarts"
    c=charts.MatrixCorpus(base)
    refpath=base/"matrix-reference"/"reference.json"
    oldpath=base/"matrix-dev9"/"result.json"
    require(load(refpath.parent/"manifest.json")==c.manifest(),"sealed ECharts manifest")
    ref,old=load(refpath),load(oldpath)
    require(old["processed"]==297 and {r["url"] for r in old["rows"]}==c.route_set,"historical population")
    groups={k:sorted((r["url"] for r in old["rows"] if r["status"]==k),key=rank) for k in ("complete","partial")}
    # Include prior frame discrepancies in the partial group, and a
    # deterministic representative complete group. No post-result selection.
    differences=sorted((r["url"] for r in old["rows"] if r["frame_counts_match"] is False),key=rank)
    partial=list(dict.fromkeys([*differences,*groups["partial"]]))[:6]
    routes=tuple(groups["complete"][:6]+partial)
    require(len(routes)==len(set(routes))==12,"ECharts subset")
    write(out/"selection.json",{"routes":routes,"reference_sha256":sha(refpath),"historical_sha256":sha(oldpath)})
    charts.production(c,ref,out,routes=routes,typed_svg=True)
    for p in out.glob("batch-*/crawl.sqlite"):sqlite_check(p)
    result=load(out/"result.json")
    require(result["processed"]==result["verified"]==result["compared"]==12,"ECharts observed coverage")
    return {k:v for k,v in result.items() if k not in ("rows","batches")}

def commerce(root,out):
    # The exact prior sealed source/asset inputs and independent reference
    # from the real local Vendure pilot, and the public Agenty sandbox pilot.
    v=root/"acceptance-1.0-vendure"
    docs=vendure.documents(v/"capture-pilot-1","pilot")
    assets,kinds=vendure.load_assets(v/"capture-build-assets-dev13","2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be")
    refpath=v/"browser-pilot-dev13"/"reference.json"
    ref=load(refpath)
    require(set(ref)==set(docs) and len(docs)==10,"Vendure reference population")
    folder=out/"vendure";folder.mkdir()
    report,timing=vendure.production(docs,assets,folder)
    rows,summary=vendure.compare(docs,ref,report)
    write(folder/"comparison.json",{"rows":rows,"summary":summary,"reference_sha256":sha(refpath)})
    sqlite_check(folder/"crawl.sqlite")
    require(summary["native_verified"]==10 and summary["field_counts"]=={k+":match":10 for k in agenty.FIELDS},"Vendure parity")
    records,pages,kinds=agenty.load(root/"agenty-js-pilot-dev28")
    refpath=root/"agenty-js-review-dev28"/"reference.json"
    ref=load(refpath)
    require(set(ref)==set(pages) and len(pages)==4,"Agenty reference population")
    folder=out/"agenty";folder.mkdir()
    report,ledger=agenty.production(records,pages,kinds,folder)
    rows,stats=agenty.compare(records,pages,ref,report)
    write(folder/"comparison.json",{"rows":rows,"summary":stats,"ledger":ledger,"reference_sha256":sha(refpath)})
    sqlite_check(folder/"crawl.sqlite")
    require(stats["counts"]["native_verified"]==4 and all(stats["counts"].get(k+":match")==4 for k in agenty.FIELDS),"Agenty parity")
    return {"vendure":summary,"agenty":stats}

def react(root,out):
    from unittest.mock import patch
    from experiments import react_docs_scale as scale
    from experiments.react_docs_browser import PROJECT,accepted_comparison
    original=root/"react-docs-scale-b01-py314"
    manifest,corpus,pages,records,assets,_=scale.load(
        root/"react-docs-tree-db4c455.json",root/"react-docs-scale-plan-dev28.json",1,
        root,root/"react-docs-scale-capture-dev28"/"batch-01")
    require(sha(original/"batch-review.json")=="071233b7b0e8bb2832827f4125932f409c652c79edbe5b9cd5baff9328391389",
            "baseline batch identity")
    counts=Counter();states=Counter();receipts=[];attempts=0
    for start in range(0,len(pages),3):
        group=pages[start:start+3];tag=f"browser-{start//3+1:02d}"
        folder=out/tag;folder.mkdir()
        refpath=original/tag/"reference.json";ref=load(refpath)
        refhash=sha(refpath)
        require(set(ref)==set(group),"reference population")
        with patch.multiple(agenty,BASE=scale.source.BASE,ROBOTS=scale.source.ROBOTS,
                            UA=scale.source.collector.AGENT,PROJECT=PROJECT):
            report,ledger=agenty.production(records,group,assets,folder)
            rows,stats=agenty.compare(records,group,ref,report)
        require(sha(refpath)==refhash,"baseline reference changed")
        sqlite_check(folder/"crawl.sqlite")
        positive=sum(any(v.strip() for v in x["fields"]["titles"]) and
                     any(v.strip() for v in x["fields"]["h1"]) and bool(x["fields"]["anchors"]) for x in ref.values())
        for t in report["tasks"]:
            if t["kind"]!="page":continue
            info=t["observation"]["rendering"]
            require(len(info["requests"])<=40 and info["replay_passes"]<=6,"render cap")
            discoveries=info["discoveries"];denied=info["denied"]
            require(all(x["status"] in ("fetched","blocked") for x in discoveries) and
                Counter((x["url"],x["type"],x["reason"]) for x in discoveries if x["status"]=="blocked")==
                Counter((x["url"],x["type"],x["reason"]) for x in denied),"terminal dependency evidence")
            attempts+=len(info["requests"])
        data={"rows":rows,"comparison":stats,"ledger":ledger,"reference_sha256":refhash,
              "accepted":accepted_comparison(stats,len(group),positive)}
        write(folder/"comparison.json",data)
        receipts.append(data);counts.update(stats["counts"]);states.update(stats["render_states"])
        print(json.dumps({"group":tag,"accepted":data["accepted"],"counts":stats["counts"]}),flush=True)
    require(all(x["accepted"] for x in receipts),"React parity")
    return {"pages":len(pages),"counts":dict(counts),"render_states":dict(states),"dependency_attempts":attempts,
            "reference_hashes":[x["reference_sha256"] for x in receipts]}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("case",choices=("echarts","commerce","react"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    result={"engine":VERSION,"case":a.case,"network_requests":0,"metrics":{"echarts":echarts,"commerce":commerce,"react":react}[a.case](a.root,a.output)}
    write(a.output/"regression.json",result);print(json.dumps(result),flush=True)
