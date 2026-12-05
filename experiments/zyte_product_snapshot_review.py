"""Independent review of the pinned Zyte product-extraction benchmark.

Archived product snapshots, not original HTTP responses or live crawls.
Upstream MIT notice (2021 Zyte); third-party website content remains local.
No origin requests, script execution, context expansion or product-value
accuracy claims. Synthetic UTF-8 HTTP envelopes exercise the real parser.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path,PurePosixPath
import re
import sys
import tarfile
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import origin,MAX_DOCUMENT_BYTES
from crawler_cli import VERSION
from experiments.wcxb_review import production,independent,FIELD_NAMES,digest

REVISION="cba97d7a8d42aeefd4021bc15d482f297faceaa3"
ARCHIVE_SHA="e4452d04827d7db7d019d698221ce7d37e71439c79c0a5f2136b239a12546562"
ARCHIVE_BYTES=14911395
TOTAL_BYTES=83843685
PREFIX="product-extraction-benchmark-"+REVISION
HEADERS={"content-type":"text/html; charset=utf-8"}


def require(ok,message):
    if not ok:raise ValueError(message)


def archive_members(path):
    require(path.stat().st_size==ARCHIVE_BYTES and sha256(path.read_bytes()).hexdigest()==ARCHIVE_SHA,"archive identity")
    bodies={};labels=None;total=0
    with tarfile.open(path,"r:gz") as tar:
        for m in tar:
            name=PurePosixPath(m.name)
            require(not name.is_absolute() and ".." not in name.parts and name.parts[0]==PREFIX,"archive member identity")
            if m.name==PREFIX+"/dataset/ground-truth.json":
                require(m.isfile() and m.size<=1024**2 and labels is None,"label member")
                labels=json.loads(tar.extractfile(m).read())
                continue
            if not m.name.startswith(PREFIX+"/dataset/html/") or m.isdir():continue
            require(m.isfile() and m.size<=MAX_DOCUMENT_BYTES and
                    re.fullmatch(r"[a-f0-9]{64}\.html\.gz",name.name) is not None and len(name.parts)==4,"HTML member")
            key=name.name[:-8]
            require(key not in bodies,"duplicate member")
            data=tar.extractfile(m).read(m.size+1)
            require(len(data)==m.size,"compressed member size")
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as z:
                body=z.read(MAX_DOCUMENT_BYTES+1)
            require(len(body)<=MAX_DOCUMENT_BYTES,"document size")
            body.decode("utf-8",errors="strict")
            total+=len(body)
            require(total<=TOTAL_BYTES,"expanded corpus budget")
            bodies[key]=body
    require(isinstance(labels,dict) and set(labels)==set(bodies) and len(bodies)==140 and total==TOTAL_BYTES,
            "archive population")
    for key in sorted(bodies):
        u=labels[key]["url"]
        require(isinstance(u,str) and len(u)<=8192 and origin(u) is not None,"snapshot URL")
        yield key,u,bodies[key]


def compare_page(key,url,body):
    # Import optional independent extractor only for research execution,
    # not when the application's minimal test environment imports us.
    from experiments.govuk_markup_replay import independent_markup,stored_markup
    obs,left=production(url,body,MAX_DOCUMENT_BYTES)
    require(left is not None,"parser outcome "+obs.reason)
    right=independent(url,body)
    fields={};differences=[]
    for k in FIELD_NAMES:
        a,b=left[k],right[k]
        state="unavailable" if a is None or b is None else "match" if a==b else "different"
        fields[k]={"state":state,"native":digest(a),"reference":digest(b)}
        if state=="different":
            entry={"field":k,"native_count":len(a) if isinstance(a,(list,dict)) else a,
                   "reference_count":len(b) if isinstance(b,(list,dict)) else b}
            if k=="text_sha256":entry.pop("native_count");entry.pop("reference_count")
            differences.append(entry)
    a,b=stored_markup(obs.data)
    c,d=independent_markup(url,body,HEADERS)
    for k,x,y in (("json_ld",a,c),("hreflang_raw",b,d)):
        state="match" if x==y else "different"
        # Convert tuple-keyed alternate counters to comparable JSON lists.
        if k=="hreflang_raw":
            x,y=sorted((l,h,n) for (l,h),n in x.items()),sorted((l,h,n) for (l,h),n in y.items())
        fields[k]={"state":state,"native":digest(x),"reference":digest(y)}
        if state=="different":
            differences.append({"field":k,"native_count":len(x),"reference_count":len(y)})
    anchors=[r for r in obs.references if r.relation=="link"]
    types={t for s in a for t in s["types"]}
    return {"id":key,"body_sha256":sha256(body).hexdigest(),"bytes":len(body),
            "fields":fields,"differences":differences,
            "counts":{"anchor_occurrences":len(anchors),"same_origin_occurrences":sum(origin(r.target)==origin(url) for r in anchors),
                      "json_ld_scripts":len(a),"invalid_json_ld_scripts":sum(not s["valid_json"] for s in a),
                      "product_type_positive":int("Product" in types or "https://schema.org/Product" in types),
                      "offer_type_positive":int("Offer" in types or "AggregateOffer" in types or "https://schema.org/Offer" in types),
                      "hreflang_occurrences":sum(b.values()) if isinstance(b,Counter) else 0,
                      "canonical_positive":int(bool(left["html_canonical_raw"])),
                      "generic_robots_positive":int(bool(left["meta_robots"])),
                      "multiple_h1":int(len(left["h1"])>1)}}


def run(archive,out):
    out.mkdir(parents=True,exist_ok=False)
    rows=[];hosts=set();urls=set();counts=Counter();fields={k:Counter() for k in (*FIELD_NAMES,"json_ld","hreflang_raw")}
    for key,u,body in archive_members(archive):
        row=compare_page(key,u,body)
        rows.append(row);hosts.add(urlsplit(u).hostname);urls.add(u)
        counts.update(row["counts"])
        counts["query_urls"]+=bool(urlsplit(u).query)
        counts["fragment_urls"]+=bool(urlsplit(u).fragment)
        for k,v in row["fields"].items():fields[k][v["state"]]+=1
        if len(rows)%20==0:print("compared",len(rows),"different",sum(bool(r["differences"]) for r in rows),flush=True)
    result={"engine":VERSION,"revision":REVISION,"archive_sha256":ARCHIVE_SHA,
            "snapshots":len(rows),"unique_original_urls":len(urls),"hosts":len(hosts),
            "source_bytes":sum(r["bytes"] for r in rows),
            "field_states":{k:dict(v) for k,v in fields.items()},
            "counts":dict(counts),"different_pages":sum(bool(r["differences"]) for r in rows),
            "different_fields":sum(len(r["differences"]) for r in rows),"live_requests":0}
    for name,value in (("summary.json",result),("pages.json",rows)):
        (out/name).write_text(json.dumps(value,indent=2,ensure_ascii=True),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    run(a.archive,a.output)
