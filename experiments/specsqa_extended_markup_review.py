"""Extended current-engine comparison of the complete SpecsQA retrieval sample.

Original saved Selenium DOMs, not original HTTP responses. Reuse the pinned
independent twelve-field receipts and immutable earlier durable List database,
then independently compare JSON-LD, hreflang and a bounded resolved-link
oracle. Do not execute saved scripts or request URLs.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import origin
from crawler_cli import VERSION
from experiments.specsqa_dom_review import verify_archive,load_manifest,LIMIT,ARCHIVE_SHA,MANIFEST_SHA
from experiments.wcxb_review import production,FIELD_NAMES,digest
from experiments.wcxb_hreflang_review import simple_target,ACTIVE


def require(ok,message):
    if not ok:raise ValueError(message)


def occurrence_digest(rows):
    return digest(sorted((a,b,n) for (a,b),n in Counter(rows).items()))


def independent_extra(url,body):
    from lxml import html
    from experiments.govuk_markup_replay import script_projection
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    scripts=[]
    for s in doc.xpath("//script["+ACTIVE+"]"):
        if s.get("type","").split(";",1)[0].strip().lower()=="application/ld+json":
            scripts.append(script_projection(s.text or ""))
    langs=Counter((s.get("hreflang"),s.get("href","")) for s in doc.xpath("//link[@hreflang and "+ACTIVE+"]")
                  if "alternate" in s.get("rel","").lower().split())
    bases=doc.xpath("//base[@href and "+ACTIVE+"]/@href")
    base=simple_target(url,bases[0]) if bases else url
    raw=Counter(doc.xpath("//a[@href]/@href"))
    supported={}
    if base is not None:
        for r in raw:
            t=simple_target(base,r)
            if t is not None and origin(t)==origin(url):
                supported[r]=t
    resolved=Counter({(r,t):raw[r] for r,t in supported.items()})
    return scripts,langs,raw,supported,resolved


def measure(job):
    row,url,body,prior,old=job
    from experiments.govuk_markup_replay import stored_markup
    require(len(body)==row["size"] and sha256(body).hexdigest()==row["sha256"],"body identity")
    o,native=production(url,body,LIMIT)
    require(native is not None and o.reason=="html","parser outcome")
    differences=[];counts=Counter()
    for k in FIELD_NAMES:
        counts["prior_field_checks"]+=1
        if digest(native[k])!=prior["fields"][k]["reference_sha256"]:differences.append(k)
    scripts,langs,raw,supported,expected=independent_extra(url,body)
    a,b=stored_markup(o.data)
    for k,x,y in (("json_ld",a,scripts),("hreflang_raw",b,langs),("raw_anchor_multiplicity",native["raw_anchor_occurrences"],dict(raw))):
        counts[k+"_checks"]+=1
        if x!=y:differences.append(k)
    refs=[r for r in o.references if r.relation=="link"]
    actual=Counter((r.raw,r.target) for r in refs if r.raw in supported)
    counts["simple_same_origin_link_checks"]+=sum(expected.values())
    counts["simple_link_pages"]+=bool(expected)
    if actual!=expected:
        differences.append("simple_resolved_links")
    counts["simple_same_origin_link_missing"]+=sum((expected-actual).values())
    counts["simple_same_origin_link_extra"]+=sum((actual-expected).values())
    counts["all_anchor_occurrences"]+=len(refs)
    counts["same_origin_occurrences"]+=sum(origin(r.target)==origin(url) for r in refs)
    counts["other_raw_occurrences"]+=sum(raw.values())-sum(expected.values())
    counts["json_ld_scripts"]+=len(scripts)
    counts["invalid_json_ld_scripts"]+=sum(not s["valid_json"] for s in scripts)
    counts["json_ld_positive_pages"]+=bool(scripts)
    counts["hreflang_occurrences"]+=sum(langs.values())
    counts["hreflang_positive_pages"]+=bool(langs)
    types={t for s in scripts for t in s["types"]}
    counts["product_type_pages"]+=bool(types&{"Product","https://schema.org/Product","http://schema.org/Product"})
    counts["offer_type_pages"]+=bool(types&{"Offer","AggregateOffer","https://schema.org/Offer"})
    counts["prior_saved_link_projection_checks"]+=1
    if occurrence_digest((r.raw,r.target) for r in refs)!=old:
        differences.append("prior_saved_link_projection")
    return {"member":row["member"],"body_sha256":row["sha256"],"category":row["category"],"layout":row["layout"],
            "counts":dict(counts),"differences":differences}


def run(root,out,workers):
    from experiments.specsqa_scale_review import selected_captures,load_receipts
    verify_archive(root/"specsqa-pinned.tar.xz")
    selected=selected_captures(load_manifest(root/"specsqa-pinned-manifest.json"))
    prior=load_receipts(root/"specsqa-dev22-dom-full"/"pages.jsonl")
    require(len(selected)==2030,"retrieval population")
    stage=root/"specsqa-dev22-durable-full"/"bodies"
    dbpath=root/"specsqa-dev22-durable-full"/"crawl.sqlite"
    out.mkdir(parents=True,exist_ok=False)
    counts=Counter();diffs=Counter();rows=[];groups=defaultdict(Counter)
    with closing(sqlite3.connect(dbpath.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not db.execute("PRAGMA foreign_key_check").fetchone(),"prior SQLite integrity")
        tasks={r["url"]:r["id"] for r in db.execute("SELECT id,url,state,reason,http_status FROM task WHERE kind='page'")
                if r["state"]=="done" and r["reason"]=="html" and r["http_status"]==200}
        require(set(tasks)==set(selected),"prior saved task population")
        require(db.execute("SELECT count(*) FROM task WHERE kind='page'").fetchone()[0]==2030,"extra prior task")
        with ProcessPoolExecutor(max_workers=workers) as pool:
            pending=set()
            def harvest():
                done,_=wait(pending,return_when=FIRST_COMPLETED)
                for f in done:
                    pending.remove(f)
                    r=f.result()
                    rows.append(r);counts.update(r["counts"]);diffs.update(r["differences"])
                    groups[r["category"]].update(r["counts"])
                    if len(rows)%100==0:
                        print("compared",len(rows),"of",len(selected),"differences",sum(diffs.values()),flush=True)
            for url,row in selected.items():
                p=stage/(row["sha256"]+".html")
                require(not p.is_symlink() and p.stat().st_size==row["size"],"stage identity")
                body=p.read_bytes()
                ref=prior[row["member"]]
                require(ref["sha256"]==row["sha256"] and ref["size"]==row["size"],"prior reference identity")
                old=occurrence_digest((r[0],r[1]) for r in db.execute("SELECT raw,target FROM edge WHERE source_id=? AND relation='link'",(tasks[url],)))
                pending.add(pool.submit(measure,(row,url,body,ref,old)))
                while len(pending)>=workers*2:harvest()
            while pending:harvest()
    require(len(rows)==len(selected) and len({r["member"] for r in rows})==2030,"comparison population")
    rows.sort(key=lambda r:r["member"])
    result={"engine":VERSION,"archive_sha256":ARCHIVE_SHA,"manifest_sha256":MANIFEST_SHA,
            "snapshots":len(rows),"categories":len(groups),"counts":dict(counts),
            "differences":dict(diffs),"different_pages":sum(bool(r["differences"]) for r in rows),
            "by_category":{k:dict(v) for k,v in sorted(groups.items())},"live_requests":0}
    for name,value in (("summary.json",result),("pages.json",rows)):
        (out/name).write_text(json.dumps(value,ensure_ascii=True,indent=2,sort_keys=True),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="by_category"}),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--workers",type=int,choices=(1,2,3,4),default=4)
    a=p.parse_args()
    run(a.root,a.output,a.workers)
