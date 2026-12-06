"""Retrieve exactly the two reviewed public CDXJ archive index blocks.

This is static archive metadata, not a crawl of the indexed merchant.
No further block discovery, no original-site request, no CDX API.
"""
from __future__ import annotations
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit,parse_qsl
import zlib

from crawler_cli import VERSION
from experiments import commoncrawl_ikea_index as idx
from experiments.usgs_products26 import encoded,require

PLAN_SHA="e3dd6e2930b3ba2571add8e066f43094e38098e43ceB34264bd947af9a24a776".lower()
MAX_RAW=16*1024**2
MAX_RECORD_BYTES=2*1024**2
ALLOWED_QUERY={"filters","filter","page","sort","sortby","pagenumber","pagesize","sortorder"}
MERCHANT_HOSTS={"www.ikea.com","ikea.com"}

def digest(b):return sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))

def plan(path):
    raw=path.read_bytes();require(digest(raw)==PLAN_SHA,"exact reviewed block plan")
    p=json.loads(raw)
    require(p["crawl"]==idx.CRAWL and p["observed_html_pages"]==0 and len(p["selected_blocks"])==2,
            "fixed index block scope")
    return p

def inflate(raw):
    require(0<len(raw)<=idx.MAX_BLOCK_BYTES,"compressed block bound")
    z=zlib.decompressobj(16+zlib.MAX_WBITS);value=z.decompress(raw,MAX_RAW+1)
    require(len(value)<=MAX_RAW and z.eof and not z.unconsumed_tail and not z.unused_data,"single bounded index block")
    return value

def parse_block(raw,block):
    rows=inflate(raw).splitlines()
    require(1<=len(rows)<=3000,"index block row bound")
    out=[];prev=None
    for line in rows:
        parts=line.split(b" ",2)
        require(len(parts)==3,"CDXJ line")
        key,ts=parts[0].decode("utf-8"),parts[1].decode("ascii")
        require(re.fullmatch(r"\d{14}",ts) is not None,"CDXJ timestamp")
        sort=key+" "+ts
        require(prev is None or prev<=sort,"CDXJ order")
        prev=sort
        v=json.loads(parts[2]);require(isinstance(v,dict),"CDXJ metadata")
        out.append((key,ts,v))
    require(out[0][0]+" "+out[0][1]==block["key"],"jump index first key")
    return out

def capture(path,out):
    import httpx
    p=plan(path);out.mkdir(parents=True,exist_ok=False)
    blocks=p["selected_blocks"]
    scope={"plan_sha256":PLAN_SHA,"blocks":blocks,"archive_index_origin":idx.BASE,
        "requests_allowed":2,"original_origin_requests":0,"cdx_api_requests":0}
    write(out/"scope.json",scope)
    m={"schema":"cc-ikea-index-blocks-v1","scope_sha256":digest((out/"scope.json").read_bytes()),
        "attempts":[],"responses":[],"complete":False,"halt":None}
    start=time.monotonic()
    try:
        with httpx.Client(timeout=20,trust_env=False,follow_redirects=False,
                    headers={"User-Agent":idx.AGENT,"Accept-Encoding":"identity"}) as client:
            for i,b in enumerate(blocks):
                if i:time.sleep(1)
                url=idx.BASE+b["filename"];a=b["offset"];n=b["length"];end=a+n-1
                m["attempts"].append({"block":b["number"],"range":f"bytes={a}-{end}"})
                with client.stream("GET",url,headers={"Range":f"bytes={a}-{end}"}) as r:
                    h={k:r.headers[k] for k in ("content-range","content-encoding","content-length","retry-after") if k in r.headers}
                    rr={"block":b["number"],"status":r.status_code,"headers":h};m["responses"].append(rr)
                    prefix=f"bytes {a}-{end}/";value=h.get("content-range","")
                    require(str(r.url)==url and r.status_code==206 and value.startswith(prefix)
                        and value[len(prefix):].isdigit() and int(value[len(prefix):])>end and
                        h.get("content-encoding","identity")=="identity" and not h.get("retry-after"),"exact index block response")
                    raw=bytearray()
                    for chunk in r.iter_raw():
                        require(len(raw)+len(chunk)<=n and time.monotonic()-start<=60,"index block budget")
                        raw.extend(chunk)
                    require(len(raw)==n,"exact compressed index length")
                    raw=bytes(raw);dest=f"block-{b['number']}.gz"
                    with (out/dest).open("xb") as f:f.write(raw)
                    rr.update(file=dest,bytes=n,sha256=digest(raw))
                    rr["rows"]=len(parse_block(raw,b))
        m["complete"]=True
    except Exception as e:m["halt"]=type(e).__name__+": "+str(e)[:180]
    m["seconds"]=round(time.monotonic()-start,3);write(out/"manifest.json",m)
    print(json.dumps(m),flush=True);require(m["complete"],"index block capture incomplete")

def classify(v):
    url=v.get("url")
    if not isinstance(url,str) or len(url)>2048 or any(ord(c)<32 or ord(c)==127 for c in url):return None
    try:
        p=urlsplit(url)
        if p.scheme!="https" or p.netloc not in MERCHANT_HOSTS or p.fragment or not p.path.endswith("/"):
            return None
        match=re.fullmatch(r"/us/en/(cat|p)/[A-Za-z0-9_-]+/",p.path)
        if not match:return None
        names=[k.lower() for k,val in parse_qsl(p.query,keep_blank_values=True,max_num_fields=12,strict_parsing=True)] if p.query else []
        return match[1],names
    except ValueError:return None

def candidate(v,ts):
    info=classify(v)
    if info is None:return None
    kind,names=info
    if names and not set(names)<=ALLOWED_QUERY:return None
    if str(v.get("status"))!="200" or v.get("mime-detected",v.get("mime"))!="text/html" or v.get("truncated"):
        return None
    f=v.get("filename","")
    if not isinstance(f,str) or re.fullmatch(r"crawl-data/"+idx.CRAWL+r"/segments/\d+\.\d+/warc/CC-MAIN-\d{14}-\d{14}-\d{5}\.warc\.gz",f) is None:
        return None
    try:a,n=int(v["offset"]),int(v["length"])
    except (KeyError,TypeError,ValueError):return None
    if a<0 or not 0<n<=MAX_RECORD_BYTES or not isinstance(v.get("digest"),str) or re.fullmatch(r"[A-Z2-7]{32}",v["digest"]) is None:return None
    return {"url":v["url"],"timestamp":ts,"kind":"category" if kind=="cat" else "product",
        "query_names":names,"status":200,"filename":f,"offset":a,"length":n,"payload_digest":v["digest"]}

def analyze(path,root,out):
    p=plan(path);m=read(root/"manifest.json")
    require(m["complete"] and m["halt"] is None and len(m["responses"])==len(m["attempts"])==2,
            "complete fixed metadata receipt")
    require(digest((root/"scope.json").read_bytes())==m["scope_sha256"] and
        read(root/"scope.json")=={"plan_sha256":PLAN_SHA,"blocks":p["selected_blocks"],
            "archive_index_origin":idx.BASE,"requests_allowed":2,"original_origin_requests":0,"cdx_api_requests":0},"scope receipt")
    counts=Counter();keys=Counter();choices={}
    for b,r in zip(p["selected_blocks"],m["responses"]):
        require(r["block"]==b["number"] and r["status"]==206 and r["file"]==f"block-{b['number']}.gz","block identity")
        raw=(root/r["file"]).read_bytes()
        require(len(raw)==r["bytes"]==b["length"] and digest(raw)==r["sha256"],"block hash")
        rows=parse_block(raw,b);require(len(rows)==r["rows"],"block row denominator")
        counts["all_index_rows"]+=len(rows)
        for k,ts,v in rows:
            info=classify(v)
            if info is None:continue
            kind,names=info
            counts["merchant_rows"]+=1;counts[kind+"_rows"]+=1
            counts["query_rows"]+=bool(names);keys.update(names)
            c=candidate(v,ts)
            if c is None:
                counts["excluded_rows"]+=1;continue
            counts["eligible_index_rows"]+=1
            url=c["url"];old=choices.get(url)
            if old is None or (c["timestamp"],c["filename"],c["offset"])>(old["timestamp"],old["filename"],old["offset"]):
                choices[url]=c
    candidates=sorted(choices.values(),key=lambda r:r["url"])
    kinds=Counter((r["kind"]+("_query" if r["query_names"] else "_plain")) for r in candidates)
    result={"engine":VERSION,"crawl":idx.CRAWL,"plan_sha256":PLAN_SHA,"manifest_sha256":digest((root/"manifest.json").read_bytes()),
        "counts":dict(counts),"query_key_counts":dict(keys),"unique_candidate_counts":dict(kinds),
        "candidates":candidates,"observed_html_pages":0,"archive_response_records_fetched":0,"network_requests":0}
    write(out,result);print(json.dumps({k:v for k,v in result.items() if k!="candidates"}|{"unique_candidates":len(candidates)}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("capture","analyze"))
    p.add_argument("--plan",type=Path,required=True);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path)
    p.add_argument("--archive",action="store_true");a=p.parse_args()
    if a.mode=="capture":require(a.archive and a.output is None,"explicit static index ranges");capture(a.plan,a.root)
    else:require(not a.archive and a.output is not None,"offline index inventory");analyze(a.plan,a.root,a.output)
