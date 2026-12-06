"""Strict archived IKEA response acquisition and read-only replay.

Pinned CDXJ metadata, exact compressed ranges from the public Common Crawl
archive. No requests to IKEA, no live discovery, redirects or retries.
Preserve every attempted range and separate archive HTTP from origin HTTP.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import time
import zlib

from crawler_cli import VERSION
from experiments import commoncrawl_range_control as control
from experiments import commoncrawl_ikea_blocks as blocks
from experiments.usgs_products26 import encoded,require

INVENTORY_SHA="50cf22e5f02e635d113c1ee2c0263daf0a2503cb4585a9fd5ecd4c87e56af140"
MAX_UNCOMPRESSED=4*1024**2
MAX_BODY=2*1024**2
MAX_RECORD=2*1024**2
PILOT_SIZE=12
MIN_INTERVAL=1.0
MAX_CAPTURE_SECONDS=120
def digest(b):return sha256(b).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))

def inventory(root):
    raw=(root/"commoncrawl-ikea-2025-43-candidates.json").read_bytes()
    require(digest(raw)==INVENTORY_SHA,"pinned candidate inventory")
    p=json.loads(raw);rows=p["candidates"]
    require(p["crawl"]==blocks.idx.CRAWL and p["observed_html_pages"]==0
        and len(rows)==len({x["url"] for x in rows})==724,"candidate inventory")
    for x in rows:
        require(blocks.candidate({"url":x["url"],"status":"200","mime-detected":"text/html",
            "filename":x["filename"],"offset":x["offset"],"length":x["length"],
            "digest":x["payload_digest"]},x["timestamp"])==x,"candidate identity")
    return rows

def strata(row):
    return row["kind"]+("_query" if row["query_names"] else "_plain")

def select_pilot(rows):
    groups=defaultdict(list)
    for r in rows:groups[strata(r)].append(r)
    result=[]
    for key,n in (("category_plain",3),("category_query",3),("product_plain",6)):
        group=sorted(groups[key],key=lambda r:r["url"])
        require(len(group)>=n,"pilot stratum")
        result.extend(group[(len(group)-1)*i//(n-1)] for i in range(n))
    require(len(result)==len({x["url"] for x in result})==PILOT_SIZE,"pilot identity")
    return result

def plan(root):
    require(VERSION=="0.6.0-dev.29","reviewed engine")
    rows=select_pilot(inventory(root))
    return {"schema":"ikea-warc-pilot-v1","engine":VERSION,"inventory_sha256":INVENTORY_SHA,
            "candidates":rows,"max_requests":len(rows),"max_bytes":sum(x["length"] for x in rows),
            "minimum_interval":MIN_INTERVAL,"max_seconds":MAX_CAPTURE_SECONDS,
            "origin_requests":0,"cdx_api_requests":0}

def parse_member(raw,candidate):
    require(len(raw)==candidate["length"] and 0<len(raw)<=MAX_RECORD,"exact compressed member length")
    z=zlib.decompressobj(16+zlib.MAX_WBITS);data=z.decompress(raw,MAX_UNCOMPRESSED+1)
    require(len(data)<=MAX_UNCOMPRESSED and z.eof and not z.unconsumed_tail and not z.unused_data,
            "complete single bounded gzip member")
    first,wh,remaining=control.headers(data)
    require(first in ("WARC/1.0","WARC/1.1") and control.one(wh,"warc-type")=="response","WARC response type")
    require(control.one(wh,"warc-target-uri")==candidate["url"],"WARC target identity")
    stamp=datetime.strptime(candidate["timestamp"],"%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    archived=datetime.fromisoformat(control.one(wh,"warc-date").replace("Z","+00:00"))
    require(archived==stamp,"WARC date identity")
    require(control.one(wh,"content-type").lower()=="application/http; msgtype=response" and
            "warc-truncated" not in wh,"complete archived response")
    n=control.one(wh,"content-length")
    require(n.isascii() and n.isdecimal() and 0<int(n)<=MAX_UNCOMPRESSED,"WARC content length")
    size=int(n);block=remaining[:size]
    require(len(block)==size and remaining[size:]==b"\r\n\r\n","WARC block framing")
    require(control.one(wh,"warc-block-digest").upper()=="SHA1:"+control.sha1_b32(block),"WARC block digest")
    status,hh,body=control.headers(block)
    require(re.fullmatch(r"HTTP/1\.[01] 200(?: .*)?",status) is not None,"indexed/captured HTTP status")
    require(control.one(hh,"content-type").split(";",1)[0].strip().lower()=="text/html","archived HTML MIME")
    require(hh.get("content-encoding",["identity"])==["identity"] and "transfer-encoding" not in hh,"unsupported HTTP coding")
    if "content-length" in hh:
        n=control.one(hh,"content-length")
        require(n.isdecimal() and int(n)==len(body),"archived content length")
    payload=control.sha1_b32(body)
    require(control.one(wh,"warc-payload-digest").upper()=="SHA1:"+payload and
            payload==candidate["payload_digest"],"WARC/CDXJ payload digest")
    require(0<len(body)<=MAX_BODY,"HTML body budget")
    return {k:tuple(hh[k]) for k in control.SELECTED_HEADERS if k in hh},body,control.one(wh,"warc-date")

def range_identity(status,h,candidate):
    a,n=candidate["offset"],candidate["length"];end=a+n-1
    prefix=f"bytes {a}-{end}/";v=h.get("content-range","")
    require(status==206 and v.startswith(prefix) and v[len(prefix):].isdigit() and int(v[len(prefix):])>end,
            "exact archive range response")
    require(h.get("content-encoding","identity").lower()=="identity" and not h.get("retry-after"),"archive response encoding/rate")
    require(h.get("content-length",str(n))==str(n),"compressed response length")

def capture(root,out):
    _capture_plan(plan(root),out)

def _capture_plan(p,out):
    import httpx
    require(p["max_requests"]==len(p["candidates"]) and p["max_bytes"]==sum(x["length"] for x in p["candidates"])
            and 0<len(p["candidates"])<=250 and 0<p["max_bytes"]<=32*1024**2
            and MIN_INTERVAL<=p["minimum_interval"]<=10 and 0<p["max_seconds"]<=900
            and p["origin_requests"]==p["cdx_api_requests"]==0,"bounded archive scope")
    out.mkdir(parents=True,exist_ok=False);(out/"records").mkdir()
    write(out/"plan.json",p)
    m={"schema":p["schema"].replace("-v1","-receipt-v1"),"plan_sha256":digest((out/"plan.json").read_bytes()),
        "attempts":[],"responses":[],"complete":False,"halt":None,"origin_requests":0}
    start=time.monotonic();total=0
    try:
        with httpx.Client(timeout=15,follow_redirects=False,trust_env=False,
                    headers={"User-Agent":control.AGENT,"Accept-Encoding":"identity"}) as client:
            for i,c in enumerate(p["candidates"]):
                if i:time.sleep(p['minimum_interval'])
                require(time.monotonic()-start<=p["max_seconds"],"capture time cap")
                a,n=c["offset"],c["length"];u="https://data.commoncrawl.org/"+c["filename"]
                m["attempts"].append({"index":i,"candidate":c})
                with client.stream("GET",u,headers={"Range":f"bytes={a}-{a+n-1}"}) as r:
                    h={k:r.headers[k] for k in ("content-range","content-encoding","content-length","retry-after") if k in r.headers}
                    row={"index":i,"archive_status":r.status_code,"headers":h};m["responses"].append(row)
                    require(str(r.url)==u,"archive address")
                    range_identity(r.status_code,h,c)
                    raw=bytearray()
                    for chunk in r.iter_raw():
                        require(len(raw)+len(chunk)<=n and time.monotonic()-start<=p["max_seconds"],"archive body cap")
                        raw.extend(chunk)
                    require(len(raw)==n and total+len(raw)<=p["max_bytes"],"archive size")
                    raw=bytes(raw);total+=len(raw);name=f"records/{i:03d}.warc.gz"
                    with (out/name).open("xb") as f:f.write(raw)
                    row.update(file=name,bytes=len(raw),sha256=digest(raw))
                    try:
                        hh,body,stamp=parse_member(raw,c)
                        row.update(outcome="verified_html",body_sha256=digest(body),body_bytes=len(body),
                                   origin_http_status=200,archived_date=stamp)
                    except (ValueError,UnicodeError,zlib.error) as exc:
                        row.update(outcome="record_unavailable",reason=str(exc)[:160])
                print(json.dumps({"attempted":i+1,"planned":len(p["candidates"]),"outcome":row.get("outcome")}),flush=True)
        m["complete"]=True
    except Exception as e:m["halt"]=type(e).__name__+": "+str(e)[:180]
    m["bytes"]=total;m["seconds"]=round(time.monotonic()-start,3);write(out/"manifest.json",m)
    print(json.dumps({"complete":m["complete"],"halt":m["halt"],"attempts":len(m["attempts"]),
        "outcomes":dict(Counter(r.get("outcome","unresolved") for r in m["responses"])),
        "bytes":total,"manifest_sha256":digest((out/"manifest.json").read_bytes())}),flush=True)
    require(m["complete"],"archive acquisition incomplete")

def load(root,out):
    return _load_plan(plan(root),out)

def _load_plan(expected,out):
    from crawler import Response
    p=read(out/"plan.json");m=read(out/"manifest.json")
    require(p==expected and m["plan_sha256"]==digest((out/"plan.json").read_bytes())
            and m["schema"]==p["schema"].replace("-v1","-receipt-v1"),"sealed plan identity")
    require(m["complete"] and m["halt"] is None and len(m["attempts"])==len(m["responses"])==len(p["candidates"])
        and m["origin_requests"]==0,"complete archive scope")
    docs={};outcomes=Counter();total=0
    for i,c in enumerate(p["candidates"]):
        a,r=m["attempts"][i],m["responses"][i]
        require(a=={"index":i,"candidate":c} and r["index"]==i and r["file"]==f"records/{i:03d}.warc.gz","archive ledger identity")
        path=out/r["file"];require(not path.is_symlink() and path.is_file() and path.resolve().parent==(out/"records").resolve()
                and path.stat().st_size==c["length"],"sealed member path")
        raw=path.read_bytes();require(len(raw)==r["bytes"]==c["length"] and digest(raw)==r["sha256"],"member hash")
        range_identity(r["archive_status"],r["headers"],c);total+=len(raw)
        try:
            h,body,stamp=parse_member(raw,c)
        except (ValueError,UnicodeError,zlib.error) as exc:
            require(r["outcome"]=="record_unavailable" and r["reason"]==str(exc)[:160],"unavailable record evidence")
            outcomes[r["reason"]]+=1;continue
        require(r["outcome"]=="verified_html" and r["body_sha256"]==digest(body)
                and r["body_bytes"]==len(body) and r["origin_http_status"]==200 and r["archived_date"]==stamp,"origin HTTP receipt")
        docs[c["url"]]=Response(200,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)
        outcomes["verified_html"]+=1
    require(total==m["bytes"],"compressed bytes reconciliation")
    return p,m,docs,outcomes

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("mode",choices=("prepare","capture","inspect"))
    ap.add_argument("--root",type=Path,required=True);ap.add_argument("--output",type=Path);ap.add_argument("--archive",action="store_true")
    a=ap.parse_args()
    if a.mode=="prepare":print(json.dumps(plan(a.root)),flush=True)
    elif a.mode=="capture":require(a.archive and a.output is not None,"explicit bounded archive capture");capture(a.root,a.output)
    else:
        require(not a.archive and a.output is not None,"offline inspect")
        p,m,docs,outcomes=load(a.root,a.output)
        print(json.dumps({"pages":len(docs),"outcomes":dict(outcomes),"headers":dict(Counter(r.header("content-type") for r in docs.values())),"body_bytes":sum(len(r.body) for r in docs.values())}),flush=True)
