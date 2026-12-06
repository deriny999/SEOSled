"""Read the published static CDXJ jump index, not the public query API.

Fixed historical IKEA US category/product strata, no origin requests. The
jump index is public archive metadata; its blocks are candidates, not
observed HTML pages. No broad live crawl, no dependency on paid SQL services.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import time

from crawler_cli import VERSION
from experiments.usgs_products26 import encoded,require
from experiments.commoncrawl_range_control import AGENT

CRAWL="CC-MAIN-2025-43"
BASE=f"https://data.commoncrawl.org/cc-index/collections/{CRAWL}/indexes/"
CLUSTER=BASE+"cluster.idx"
MAX_BYTES=160*1024**2
MAX_SECONDS=180
MAX_LINE=65536
MAX_BLOCK_BYTES=2*1024**2
MAX_SELECTED_BLOCKS=12
PREFIXES={f"{host}/us/en/{kind}/":kind for host in ("com,ikea)","com,ikea,www)") for kind in ("cat","p")}

def write(path,value):
    with path.open("xb") as f:f.write(encoded(value))
def digest_file(path):
    with path.open("rb") as f:
        from hashlib import file_digest
        return file_digest(f,"sha256").hexdigest()

def acquire(out):
    import httpx
    out.mkdir(parents=True,exist_ok=False)
    scope={"url":CLUSTER,"max_bytes":MAX_BYTES,"max_seconds":MAX_SECONDS,
        "requests_allowed":1,"cdx_api_requests":0,"original_origin_requests":0}
    write(out/"scope.json",scope)
    result={"schema":"cc-static-jump-index-v1","scope_sha256":digest_file(out/"scope.json"),
        "attempts":1,"complete":False,"status":None,"bytes":0,"halt":None}
    started=time.monotonic()
    try:
        with httpx.Client(timeout=25,trust_env=False,follow_redirects=False,
                          headers={"User-Agent":AGENT,"Accept-Encoding":"identity"}) as client:
            with client.stream("GET",CLUSTER) as r:
                result["status"]=r.status_code
                require(str(r.url)==CLUSTER and r.status_code==200 and not r.headers.get("retry-after"),"archive index status")
                require(r.headers.get("content-encoding","identity").lower()=="identity","archive index encoding")
                declared=r.headers.get("content-length")
                require(declared is None or declared.isdecimal() and 0<int(declared)<=MAX_BYTES,"declared archive index bound")
                size=0;h=sha256()
                with (out/"cluster.idx").open("xb") as f:
                    for b in r.iter_raw():
                        require(size+len(b)<=MAX_BYTES and time.monotonic()-started<=MAX_SECONDS,"archive index byte/time bound")
                        f.write(b);h.update(b);size+=len(b);result["bytes"]=size
                require(size>0 and (declared is None or size==int(declared)),"archive index complete length")
                result.update(complete=True,sha256=h.hexdigest())
    except Exception as e:result["halt"]=type(e).__name__+": "+str(e)[:180]
    result["seconds"]=round(time.monotonic()-started,3);write(out/"manifest.json",result)
    print(json.dumps(result),flush=True)
    require(result["complete"],"static archive index unavailable")

def row(raw):
    require(0<len(raw)<=MAX_LINE and raw.endswith(b"\n"),"bounded jump-index row")
    values=raw.rstrip(b"\r\n").split(b"\t")
    require(len(values)==5,"jump-index schema")
    key,name,offset,length,number=values
    require(key and b" " in key and re.fullmatch(rb"cdx-\d{5}\.gz",name) is not None and
            all(re.fullmatch(rb"\d+",x) is not None for x in (offset,length,number)),"jump-index fields")
    require(int(length)>0,"positive compressed block length")
    return {"key":key.decode("utf-8",errors="strict"),"filename":name.decode("ascii"),
            "offset":int(offset),"length":int(length),"number":int(number)}

def intersect(prev,next_key,prefix):
    upper=prefix[:-1]+"0"
    return prev["key"]<upper and next_key>=prefix

def spaced(items,limit):
    if len(items)<=limit:return list(items)
    return [items[(len(items)-1)*i//(limit-1)] for i in range(limit)]

def choose(by_prefix):
    result={}
    # Sample at most 3 block addresses per precise host/path prefix.
    for prefix,rows in by_prefix.items():
        for r in spaced(rows,3):
            key=(r["filename"],r["offset"],r["length"])
            if key not in result:result[key]={**r,"prefixes":[]}
            result[key]["prefixes"].append(prefix)
    selected=sorted(result.values(),key=lambda r:r["number"])
    require(len(selected)<=MAX_SELECTED_BLOCKS and all(r["length"]<=MAX_BLOCK_BYTES for r in selected),"selected block budget")
    return selected

def analyze(root,out):
    m=json.loads((root/"manifest.json").read_bytes())
    require(m["schema"]=="cc-static-jump-index-v1" and m["complete"] is True and m["status"]==200 and
            m["attempts"]==1 and m["halt"] is None and m["bytes"]==(root/"cluster.idx").stat().st_size
            and 0<m["bytes"]<=MAX_BYTES and digest_file(root/"cluster.idx")==m["sha256"],"sealed complete index")
    require(digest_file(root/"scope.json")==m["scope_sha256"],"scope identity")
    previous=None;counts=Counter();by_prefix={p:[] for p in PREFIXES}
    with (root/"cluster.idx").open("rb") as f:
        while True:
            raw=f.readline(MAX_LINE+1)
            if not raw:break
            r=row(raw);counts["blocks"]+=1
            if previous:
                require(previous["key"]<=r["key"] and previous["number"]+1==r["number"],"jump-index order")
                for prefix in PREFIXES:
                    if intersect(previous,r["key"],prefix):by_prefix[prefix].append(previous)
            previous=r
    require(counts["blocks"]>0,"nonempty jump index")
    if previous:
        for prefix in PREFIXES:
            if intersect(previous,"\U0010ffff",prefix):by_prefix[prefix].append(previous)
    selected=choose(by_prefix)
    result={"engine":VERSION,"crawl":CRAWL,"cluster_sha256":m["sha256"],
        "total_index_blocks":counts["blocks"],"prefix_block_counts":{p:len(v) for p,v in by_prefix.items()},
        "selected_blocks":selected,"selection_rule":"first/middle/last intersecting index blocks per fixed prefix, at most 12",
        "selected_compressed_bytes":sum(r["length"] for r in selected),
        "observed_html_pages":0,"archive_records_fetched":0,"network_requests":0}
    write(out,result)
    print(json.dumps({k:v for k,v in result.items() if k!="selected_blocks"}|{"selected_blocks":len(selected)}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("acquire","analyze"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path)
    p.add_argument("--archive",action="store_true");a=p.parse_args()
    if a.mode=="acquire":require(a.archive and a.output is None,"explicit static archive metadata download");acquire(a.root)
    else:require(not a.archive and a.output is not None,"offline candidate inventory");analyze(a.root,a.output)
