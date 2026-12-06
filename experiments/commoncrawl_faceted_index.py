"""Bounded static archive index inventory for actual faceted retail routes.

Reuse the existing sealed October 2025 jump index. Retrieve only its selected
compressed CDXJ blocks. No original-origin requests or public CDX API queries.
This is candidate metadata until a WARC response is verified separately.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from crawler_cli import VERSION
from experiments import commoncrawl_ikea_index as idx
from experiments import commoncrawl_ikea_blocks as blocks
from experiments.usgs_products26 import encoded,require

CLUSTER_SHA="805b489ab8c7c92f864f0050419b0fbf10bfcd026c85e8f89430fdf34ae83b58"
PREFIXES=tuple(f"com,{host}{www})/{route}/" for host,routes in (("homedepot",("b","p")),("rei",("c",))) for www in ("",",www") for route in routes)
MAX_BLOCKS=10
MAX_BYTES=4*1024**2
MAX_SECONDS=90
def digest(b):return sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))

def prepare(root):
    path=root/"commoncrawl-2025-43-jump-index"/"cluster.idx"
    require(path.stat().st_size==123968419 and idx.digest_file(path)==CLUSTER_SHA,"pinned static jump index")
    by=defaultdict(list);previous=None;n=0
    with path.open("rb") as f:
        while True:
            raw=f.readline(idx.MAX_LINE+1)
            if not raw:break
            r=idx.row(raw);n+=1
            if previous:
                require(previous["key"]<=r["key"] and previous["number"]+1==r["number"],"jump index order")
                for prefix in PREFIXES:
                    if idx.intersect(previous,r["key"],prefix):by[prefix].append(previous)
            previous=r
    require(n==1033638,"pinned block count")
    chosen={}
    for prefix in PREFIXES:
        for r in idx.spaced(by[prefix],3):
            k=r["number"]
            if k not in chosen:chosen[k]={**r,"prefixes":[]}
            chosen[k]["prefixes"].append(prefix)
    rows=sorted(chosen.values(),key=lambda r:r["number"])
    require(len(rows)==MAX_BLOCKS and sum(r["length"] for r in rows)<=MAX_BYTES and
            all(r["length"]<=idx.MAX_BLOCK_BYTES for r in rows),"fixed bounded metadata selection")
    return {"schema":"faceted-retail-index-plan-v1","engine":VERSION,"crawl":idx.CRAWL,
        "cluster_sha256":CLUSTER_SHA,"prefix_counts":{k:len(by[k]) for k in PREFIXES},
        "selected_blocks":rows,"max_requests":len(rows),"max_bytes":sum(r["length"] for r in rows),
        "minimum_interval":1,"max_seconds":MAX_SECONDS,"origin_requests":0,"cdx_api_requests":0}

def range_ok(r,url,a,n):
    end=a+n-1;h=r.headers;prefix=f"bytes {a}-{end}/";v=h.get("content-range","")
    require(str(r.url)==url and r.status_code==206 and v.startswith(prefix)
        and v[len(prefix):].isdigit() and int(v[len(prefix):])>end
        and h.get("content-encoding","identity").lower()=="identity" and not h.get("retry-after")
        and h.get("content-length",str(n))==str(n),"exact archive block range")

def capture(root,out):
    import httpx
    p=prepare(root);out.mkdir(parents=True,exist_ok=False);write(out/"plan.json",p)
    receipt={"schema":"faceted-retail-index-receipt-v1","plan_sha256":digest((out/"plan.json").read_bytes()),
        "attempts":[],"responses":[],"complete":False,"halt":None,"origin_requests":0,"cdx_api_requests":0}
    start=time.monotonic();total=0
    try:
        with httpx.Client(timeout=15,follow_redirects=False,trust_env=False,
                headers={"User-Agent":idx.AGENT,"Accept-Encoding":"identity"}) as client:
            for i,b in enumerate(p["selected_blocks"]):
                if i:time.sleep(p["minimum_interval"])
                require(time.monotonic()-start<=MAX_SECONDS,"index collection deadline")
                a,n=b["offset"],b["length"];u=idx.BASE+b["filename"]
                receipt["attempts"].append({"number":b["number"],"offset":a,"length":n})
                with client.stream("GET",u,headers={"Range":f"bytes={a}-{a+n-1}"}) as r:
                    row={"number":b["number"],"status":r.status_code,
                        "headers":{k:r.headers[k] for k in ("content-range","content-encoding","content-length","retry-after") if k in r.headers}}
                    receipt["responses"].append(row)
                    range_ok(r,u,a,n)
                    body=bytearray()
                    for chunk in r.iter_raw():
                        require(len(body)+len(chunk)<=n and time.monotonic()-start<=MAX_SECONDS,"block byte/time cap")
                        body.extend(chunk)
                    require(len(body)==n and total+n<=p["max_bytes"],"exact block length")
                    raw=bytes(body);filename=f"block-{b['number']}.gz"
                    with (out/filename).open("xb") as f:f.write(raw)
                    row.update(file=filename,sha256=digest(raw),bytes=n,rows=len(blocks.parse_block(raw,b)))
                    total+=n
        receipt["complete"]=True
    except Exception as e:receipt["halt"]=type(e).__name__+": "+str(e)[:160]
    receipt["bytes"]=total;receipt["seconds"]=round(time.monotonic()-start,3)
    write(out/"manifest.json",receipt)
    print(json.dumps({"complete":receipt["complete"],"attempts":len(receipt["attempts"]),"bytes":total,"halt":receipt["halt"]}),flush=True)
    require(receipt["complete"],"bounded archive inventory incomplete")

def shape(url):
    if not isinstance(url,str) or len(url)>2048 or any(ord(c)<32 or ord(c)==127 for c in url):return None
    try:p=urlsplit(url)
    except ValueError:return None
    if p.scheme!="https" or p.query or "?" in url or p.fragment or "#" in url:return None
    path=p.path
    if p.netloc in ("homedepot.com","www.homedepot.com"):
        if "ncni-5" in path.lower():return None
        if re.fullmatch(r"/p/[A-Za-z0-9_-]+/\d{8,12}/?",path):return "home_depot_product"
        m=re.fullmatch(r"/b/(?:[A-Za-z0-9_-]+/)+N-([A-Za-z0-9]+)",path,re.I)
        if m:
            codes=re.split("z",m[1].lower())
            if len(codes)>=2 and all(codes):return "home_depot_multi_facet" if len(codes)>=3 else "home_depot_one_facet_code"
            if len(codes)==1:return "home_depot_category_code"
    if p.netloc in ("rei.com","www.rei.com"):
        m=re.fullmatch(r"/c/[A-Za-z0-9-]+(?:/f/[A-Za-z0-9-]+)+/?",path)
        if m:return "rei_facet"
        if re.fullmatch(r"/c/[A-Za-z0-9-]+/?",path):return "rei_category"
    return None

def candidate(v,ts):
    url=v.get("url");kind=shape(url)
    if kind is None or str(v.get("status"))!="200" or v.get("mime-detected",v.get("mime"))!="text/html" or v.get("truncated"):return None
    f=v.get("filename","")
    if not isinstance(f,str) or re.fullmatch(r"crawl-data/"+idx.CRAWL+r"/segments/\d+\.\d+/warc/CC-MAIN-\d{14}-\d{14}-\d{5}\.warc\.gz",f) is None:return None
    try:a,n=int(v["offset"]),int(v["length"]);datetime.strptime(ts,"%Y%m%d%H%M%S")
    except (KeyError,ValueError,TypeError):return None
    checksum=v.get("digest")
    if a<0 or not 0<n<=2*1024**2 or not isinstance(checksum,str) or re.fullmatch(r"[A-Z2-7]{32}",checksum) is None:return None
    return {"url":url,"timestamp":ts,"kind":kind,"query_names":[],"status":200,
        "filename":f,"offset":a,"length":n,"payload_digest":checksum}

def inventory(root,source,out):
    p=prepare(root);m=read(source/"manifest.json")
    require(read(source/"plan.json")==p and m["plan_sha256"]==digest((source/"plan.json").read_bytes()) and
        m["complete"] and m["halt"] is None and len(m["attempts"])==len(m["responses"])==MAX_BLOCKS,"sealed index collection")
    counts=Counter();statuses=Counter();choices={};bytes_seen=0
    for b,a,r in zip(p["selected_blocks"],m["attempts"],m["responses"]):
        require(a=={"number":b["number"],"offset":b["offset"],"length":b["length"]} and
                r["number"]==b["number"] and r["status"]==206 and r["file"]==f"block-{b['number']}.gz","block identity")
        raw=(source/r["file"]).read_bytes();require(len(raw)==r["bytes"]==b["length"] and digest(raw)==r["sha256"],"sealed compressed block")
        bytes_seen+=len(raw);rows=blocks.parse_block(raw,b);require(len(rows)==r["rows"],"block denominator")
        for _,ts,v in rows:
            counts["index_rows"]+=1;k=shape(v.get("url"))
            if k is None:continue
            counts[k]+=1;statuses[k+":"+str(v.get("status"))]+=1
            c=candidate(v,ts)
            if c is None:continue
            old=choices.get(c["url"])
            if old is None or (c["timestamp"],c["filename"],c["offset"])>(old["timestamp"],old["filename"],old["offset"]):choices[c["url"]]=c
    require(bytes_seen==m["bytes"]==p["max_bytes"],"archive byte reconciliation")
    candidates=sorted(choices.values(),key=lambda r:r["url"])
    result={"engine":VERSION,"crawl":idx.CRAWL,"plan_sha256":m["plan_sha256"],
        "capture_sha256":digest((source/"manifest.json").read_bytes()),"counts":dict(counts),"index_statuses":dict(statuses),
        "candidate_kinds":dict(Counter(r["kind"] for r in candidates)),"candidate_origins":dict(Counter(urlsplit(r["url"]).netloc for r in candidates)),
        "candidates":candidates,"verified_html":0,"origin_requests":0,"network_requests":0}
    write(out,result);print(json.dumps({k:v for k,v in result.items() if k!="candidates"}|{"candidates":len(candidates)}),flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("mode",choices=("capture","inventory"))
    ap.add_argument("--root",type=Path,required=True);ap.add_argument("--source",type=Path,required=True);ap.add_argument("--output",type=Path);ap.add_argument("--archive",action="store_true");a=ap.parse_args()
    if a.mode=="capture":require(a.archive and a.output is None,"explicit static archive ranges");capture(a.root,a.source)
    else:require(not a.archive and a.output is not None,"offline inventory");inventory(a.root,a.source,a.output)
