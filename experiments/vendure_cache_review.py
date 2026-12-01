"""Measure the existing HTTP cache against actual recorded Vendure assets.

Capture only cache-policy headers from the known public local build inventory
and verify the complete response bodies against the sealed asset hashes.
Then benchmark the real transport cache with MockTransport and synthetic DNS
under a neutral fixture host, using the recorded render-asset sequence.
No live transport timing, browser cache change or permission expansion.
"""
from __future__ import annotations
import argparse
from collections import Counter
from dataclasses import replace
import hashlib,json,sys,time
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim
from crawler_cli import VERSION
from experiments.vendure_browser_review import BASE,load_assets,require,dump
from http_transport import HttpTransport
from test_http_transport import BodyStream,Resolver
import httpx

ASSET_SHA="2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be"
MOCK_ORIGIN="https://vendure-cache-fixture.test"
def sha(data):return hashlib.sha256(data).hexdigest()
def headers(root,out):
    assets,_=load_assets(root,ASSET_SHA)
    require(len(assets)==59,"unexpected asset count")
    result={};started=time.monotonic();total=0
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=10) as client:
        for url,r in assets.items():
            require(time.monotonic()-started<=90,"header capture budget")
            client.cookies.clear()
            with client.stream("GET",url,headers={"Accept-Encoding":"identity","User-Agent":"SeoAuditCrawler/1.0-evaluation"}) as response:
                require(str(response.url)==url and response.status_code==200,"asset response identity")
                b=bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    require(len(b)+len(chunk)<=len(r.body),"asset body budget")
                    b.extend(chunk)
                require(bytes(b)==r.body,"asset content changed since capture")
                h={k:response.headers[k] for k in ("cache-control","age","vary") if k in response.headers}
                if "set-cookie" in response.headers:h["set-cookie"]="fixture-cookie-present"
                h["content-type"]=r.header("content-type")
            total+=len(b)
            result[url]={"sha256":sha(r.body),"bytes":len(r.body),"headers":h}
    data={"asset_manifest_sha256":ASSET_SHA,"scope":"verified current local GET cache-policy headers, no cookie values retained","assets":result}
    out.mkdir(parents=True,exist_ok=False)
    dump(out/"headers.json",data)
    print(json.dumps({"assets":len(result),"bytes":total,"headers_sha256":sha((out/"headers.json").read_bytes()),
          "cache_control_counts":dict(Counter(r["headers"].get("cache-control","absent") for r in result.values())),
          "vary_counts":dict(Counter(r["headers"].get("vary","absent") for r in result.values())),
          "set_cookie_count":sum("set-cookie" in r["headers"] for r in result.values())}),flush=True)

def run_case(assets,header_rows,events,reuse):
    by_url={}
    for u,r in assets.items():
        p=urlsplit(u)
        require(not p.query and not p.fragment,"unexpected captured asset identity")
        by_url[p.path]=(u,r)
    wire=Counter();reuse_count=0;wire_bytes=0;observations=[]
    def handler(req):
        nonlocal wire_bytes
        require(req.method=="GET" and req.headers["host"]=="vendure-cache-fixture.test","unexpected mock request")
        path=req.url.raw_path.decode("ascii")
        require(path in by_url,"unknown mock asset")
        u,r=by_url[path]
        wire[u]+=1;wire_bytes+=len(r.body)
        return httpx.Response(200,headers={**header_rows[u]["headers"],"content-length":str(len(r.body))},
                              stream=BodyStream(r.body))
    start=time.perf_counter()
    with HttpTransport(MOCK_ORIGIN+"/",user_agent="SeoAuditCrawler/1.0-evaluation",resolver=Resolver(),
                       transport=httpx.MockTransport(handler),reuse_responses=reuse,max_asset_bytes=8*1024*1024) as fetch:
        for e in events:
            u=e["url"];expected=assets[u]
            c=Claim(e["task_id"],"render_asset",MOCK_ORIGIN+urlsplit(u).path,e["attempt"],"fixture")
            r=fetch(c,deadline_seconds=5)
            require(r.status==200 and not r.error and r.body==expected.body,"cached response changed")
            require(r.header("content-type")==expected.header("content-type"),"cached MIME changed")
            require(not r.reused_from or r.reused_from==c.url,"wrong reuse identity")
            reuse_count+=int(r.reused_from is not None)
            observations.append((u,r.status,sha(r.body),r.header("content-type")))
    require(sum(wire.values())+reuse_count==len(events),"mock request accounting")
    return {"reuse":reuse,"observations":len(events),"mock_requests":sum(wire.values()),
            "reused_observations":reuse_count,"mock_response_bytes":wire_bytes,
            "distinct_requested_assets":len(wire),"seconds":round(time.perf_counter()-start,6),
            "projection_sha256":sha(json.dumps(observations,separators=(",",":")).encode())}

def benchmark(root,header_file,expected_header_sha,snapshot,out):
    assets,_=load_assets(root,ASSET_SHA)
    raw=header_file.read_bytes();require(sha(raw)==expected_header_sha,"header evidence digest mismatch")
    m=json.loads(raw);require(m["asset_manifest_sha256"]==ASSET_SHA,"header asset identity")
    rows=m["assets"];require(set(rows)==set(assets),"header coverage")
    for u,r in rows.items():
        require(r["sha256"]==sha(assets[u].body) and r["bytes"]==len(assets[u].body),"header body identity")
        require(set(r["headers"])<={"cache-control","age","vary","set-cookie","content-type"},"unexpected header key")
    report=json.loads(snapshot.read_text(encoding="utf-8"))
    events=sorted(report["render_requests"],key=lambda r:r["id"])
    require(len(events)==250 and len({r["task_id"] for r in events})==10,"unexpected pilot asset sequence")
    require(all(r["kind"]=="render_asset" and r["url"] in assets and r["http_status"]==200 and not r["error"]
                and r["finished"] is not None and r["body_bytes"]==len(assets[r["url"]].body) for r in events),"unexpected request evidence")
    off=run_case(assets,rows,events,False);on=run_case(assets,rows,events,True)
    require(off["projection_sha256"]==on["projection_sha256"],"cache changed response projection")
    require(off["mock_requests"]-on["mock_requests"]==on["reused_observations"],"cache accounting mismatch")
    result={"engine":VERSION,"scope":"accelerated recorded asset-order mock transport; authentic verified cache-policy headers; no original request timing or full browser timing claim",
            "asset_manifest_sha256":ASSET_SHA,"headers_sha256":expected_header_sha,"snapshot_sha256":sha(snapshot.read_bytes()),
            "off":off,"on":on}
    out.mkdir(parents=True,exist_ok=False);dump(out/"summary.json",result)
    print(json.dumps(result,ensure_ascii=True),flush=True);print("summary_sha256",sha((out/"summary.json").read_bytes()),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("headers","benchmark"))
    p.add_argument("--assets",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live-local",action="store_true");p.add_argument("--headers",type=Path)
    p.add_argument("--header-sha256");p.add_argument("--snapshot",type=Path);a=p.parse_args()
    if a.mode=="headers":
        if not a.live_local:p.error("explicit --live-local required")
        headers(a.assets,a.output)
    else:
        if not all((a.headers,a.header_sha256,a.snapshot)):p.error("verified headers and pilot snapshot required")
        benchmark(a.assets,a.headers,a.header_sha256,a.snapshot,a.output)
if __name__=="__main__":main()
