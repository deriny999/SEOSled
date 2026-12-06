"""Fixed Common Crawl range-control retrieval. Not a merchant crawl.

Published example coordinates from https://commoncrawl.org/cdxj-index.
Exactly one GET to the public archive, no indexing queries, redirects, retry,
or original-origin access. Keep the recorded compressed member unchanged.
"""
from __future__ import annotations
import argparse
import base64
from hashlib import sha1,sha256
import json
from pathlib import Path
import re
import time
import zlib

from crawler_cli import VERSION
from experiments.usgs_products26 import encoded,require

FILENAME="crawl-data/CC-MAIN-2025-43/segments/1759648664410.92/warc/CC-MAIN-20251016175923-20251016205923-00549.warc.gz"
URL="https://data.commoncrawl.org/"+FILENAME
OFFSET=160581106
LENGTH=12695
TARGET="https://commoncrawl.org/get-started"
DATE="2025-10-16T19:21:09Z"
PAYLOAD_SHA1="ZWUFCT57EAYE6Z2QRZ3UF4PQA5TG3BEP"
BLOCK_SHA1="ILRDEM32Q3UCWOSNH2B7A5TALEM5UBYA"
MAX_RECORD=4*1024**2
AGENT="SeoAuditCrawler/1.0-evaluation (+https://github.com/deriny999/SEOSled)"
SELECTED_HEADERS=("content-type","link","x-robots-tag","location","refresh","content-encoding","content-length","transfer-encoding")

def digest(b):return sha256(b).hexdigest()
def sha1_b32(b):return base64.b32encode(sha1(b).digest()).decode("ascii")
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))
def read(p):return json.loads(p.read_bytes())

def range_identity(status,headers,body_size):
    expected=f"bytes {OFFSET}-{OFFSET+LENGTH-1}/"
    content_range=headers.get("content-range","")
    require(status==206 and content_range.startswith(expected) and
            content_range[len(expected):].isdigit() and int(content_range[len(expected):])>OFFSET+LENGTH-1,
            "exact archived byte range")
    require(headers.get("content-encoding","identity").lower()=="identity" and body_size==LENGTH,
            "archive range body size/encoding")
    require(not headers.get("retry-after"),"archive rate limit")

def capture(out):
    import httpx
    out.mkdir(parents=True,exist_ok=False)
    scope={"url":URL,"range":f"bytes={OFFSET}-{OFFSET+LENGTH-1}","maximum_bytes":LENGTH,
        "timeout_seconds":20,"network_requests_allowed":1,"original_origin_requests_allowed":0}
    write(out/"scope.json",scope)
    result={"schema":"cc-fixed-control-v1","scope_sha256":digest((out/"scope.json").read_bytes()),
        "attempts":1,"response":None,"complete":False,"halt":None}
    started=time.monotonic()
    try:
        with httpx.Client(timeout=20,trust_env=False,follow_redirects=False,
                headers={"User-Agent":AGENT,"Range":scope["range"],"Accept-Encoding":"identity"}) as client:
            with client.stream("GET",URL) as r:
                require(str(r.url)==URL,"archive response address")
                headers={k:r.headers[k] for k in ("content-range","content-encoding","content-length","content-type","retry-after") if k in r.headers}
                result["response"]={"status":r.status_code,"headers":headers}
                range_identity(r.status_code,headers,LENGTH)
                b=bytearray()
                for chunk in r.iter_raw():
                    require(len(b)+len(chunk)<=LENGTH and time.monotonic()-started<=25,"bounded archive range")
                    b.extend(chunk)
                raw=bytes(b)
                range_identity(r.status_code,headers,len(raw))
                with (out/"record.warc.gz").open("xb") as f:f.write(raw)
                result.update(complete=True,sha256=digest(raw),bytes=len(raw))
    except Exception as e:
        result["halt"]=type(e).__name__+": "+str(e)[:180]
    result["seconds"]=round(time.monotonic()-started,3)
    write(out/"manifest.json",result)
    print(json.dumps(result),flush=True)
    require(result["complete"],"archive control not retrieved")

def headers(raw):
    head,sep,body=raw.partition(b"\r\n\r\n")
    require(sep and 0<len(head)<=65536,"bounded header block")
    lines=head.split(b"\r\n");first=lines.pop(0).decode("ascii")
    values={}
    for line in lines:
        name,sep,value=line.partition(b":")
        require(sep and re.fullmatch(rb"[!#$%&'*+.^_\x60|~0-9A-Za-z-]+",name) is not None,
                "strict header syntax")
        k=name.decode("ascii").lower();v=value.strip().decode("iso-8859-1")
        require(not any(ord(c)<32 and c!="\t" or ord(c)==127 for c in v),"header controls")
        values.setdefault(k,[]).append(v)
    return first,values,body

def one(h,k):
    v=h.get(k,[])
    require(len(v)==1,f"one {k}")
    return v[0]

def inflate(raw):
    require(0<len(raw)<=LENGTH,"compressed member bound")
    stream=zlib.decompressobj(16+zlib.MAX_WBITS)
    result=stream.decompress(raw,MAX_RECORD+1)
    require(len(result)<=MAX_RECORD and stream.eof and not stream.unconsumed_tail and not stream.unused_data,
            "single complete bounded gzip member")
    return result

def parse(raw):
    require(len(raw)==LENGTH,"fixed compressed range length")
    first,wh,remaining=headers(inflate(raw))
    require(first in ("WARC/1.0","WARC/1.1") and one(wh,"warc-type")=="response"
            and one(wh,"warc-target-uri")==TARGET and one(wh,"warc-date")==DATE
            and one(wh,"content-type").lower()=="application/http; msgtype=response"
            and "warc-truncated" not in wh,"fixed response identity")
    n=one(wh,"content-length")
    require(n.isascii() and n.isdecimal() and int(n)>0,"WARC block length")
    size=int(n);block=remaining[:size]
    require(len(block)==size and remaining[size:]==b"\r\n\r\n","WARC block framing")
    require(one(wh,"warc-block-digest").lower()=="sha1:"+BLOCK_SHA1.lower()
            and sha1_b32(block)==BLOCK_SHA1,"published block digest")
    status,hh,body=headers(block)
    require(re.fullmatch(r"HTTP/1\.[01] 200(?: .*)?",status) is not None,"captured HTTP status")
    require(one(hh,"content-type").split(";",1)[0].strip().lower()=="text/html","captured HTML type")
    require(hh.get("content-encoding",["identity"])==["identity"] and "transfer-encoding" not in hh,
            "unsupported archived HTTP encoding")
    if "content-length" in hh:
        value=one(hh,"content-length")
        require(value.isdecimal() and int(value)==len(body),"archived HTTP body length")
    require(one(wh,"warc-payload-digest").lower()=="sha1:"+PAYLOAD_SHA1.lower()
            and sha1_b32(body)==PAYLOAD_SHA1,"published payload digest")
    require(0<len(body)<=2*1024**2,"HTML body bound")
    return {k:tuple(hh[k]) for k in SELECTED_HEADERS if k in hh},body

def review(root,out):
    from scrapy.http import HtmlResponse
    from crawler import Claim,Response,inspect_response,origin
    from experiments.scrapy_public_reference import extraction
    from experiments.same_response_review import review as independent
    from experiments.compare_external import key
    from collections import Counter
    m=read(root/"manifest.json")
    scope=read(root/"scope.json")
    require(scope=={"url":URL,"range":f"bytes={OFFSET}-{OFFSET+LENGTH-1}","maximum_bytes":LENGTH,
        "timeout_seconds":20,"network_requests_allowed":1,"original_origin_requests_allowed":0}
        and digest((root/"scope.json").read_bytes())==m["scope_sha256"],"fixed capture scope")
    require(m["complete"] is True and m["attempts"]==1 and m["halt"] is None and m["bytes"]==LENGTH,
            "complete range receipt")
    raw=(root/"record.warc.gz").read_bytes()
    require(digest(raw)==m["sha256"],"compressed range hash")
    range_identity(m["response"]["status"],m["response"]["headers"],len(raw))
    h,body=parse(raw)
    r=Response(200,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)
    obs=inspect_response(Claim(1,"page",TARGET,1,"archive-control"),r)
    require(obs.state=="done" and obs.reason=="html","native HTML observation")
    row,details=extraction(HtmlResponse(url=TARGET,status=200,body=body,headers=h))
    row.update(state="observed",independent_fields=details)
    links=[{"source":TARGET,"source_kind":"page","relation":e.relation,"target":e.target,
        "raw":e.raw,"in_scope":origin(e.target)==origin(TARGET)} for e in obs.references]
    report={"profile":{"seed":TARGET,"mode":"list","rendering":"static"},"rendering":"static_html",
        "tasks":[{"url":TARGET,"kind":"page","state":obs.state,"reason":obs.reason,
                  "http_status":200,"observation":obs.data}],"links":links}
    compared=independent(report,{"rows":[row]},[TARGET])
    require(compared["all_value_counts"]=={k+":match":1 for k in
        ("titles","descriptions","h1","meta_robots","x_robots_tag","html_canonicals","http_canonicals")}
        and not compared["all_value_differences"],"archive metadata parity")
    left=Counter(key(e["target"]) for e in links if e["relation"]=="link" and e["in_scope"])
    right=Counter(key(u) for u in details["links"] if origin(u)==origin(TARGET))
    require(left==right,"archive internal link multiset")
    result={"engine":VERSION,"scope":"single published archived response control",
        "record_sha256":digest(raw),"body_sha256":digest(body),"body_bytes":len(body),
        "archived_http_status":200,"metadata_families":7,"internal_links":sum(left.values()),
        "archived_date":DATE,"network_requests":0,"original_site_requests":0,
        "not_live_http":True,"not_merchant_population":True}
    write(out,result);print(json.dumps(result),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("capture","review"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path)
    p.add_argument("--archive",action="store_true");a=p.parse_args()
    if a.mode=="capture":
        require(a.archive and a.output is None,"explicit fixed archive retrieval");capture(a.root)
    else:require(not a.archive and a.output is not None,"offline review");review(a.root,a.output)
