"""Controlled cache A/B on real ECharts archive bytes.

The public freshness envelope is synthetic: the original archive does not
contain real HTTP Cache-Control. Use actual HttpTransport and per-lane caches
with a MockTransport and synthetic DNS; no network is contacted. Compare
request counts and captured fields; concurrent activity invalidates speed
ranking. No cache policy changes.
"""
import argparse,json,sys,time,threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.echarts_large_matrix import MatrixCorpus,native_fields,WAIT
from experiments.echarts_archive_pilot import ROOT,REVISION,dump,sha
from crawler import Crawl,Profile
from concurrent_runner import run_concurrent
from http_transport import HttpTransport
from test_http_transport import Resolver,BodyStream
import httpx

def run(corpus,refs,urls,out,reuse):
    out.mkdir()
    scripts=set();data=set()
    for u in urls:
        for req in refs[u]["served"]:
            if req["type"] not in {"xhr","fetch"}:continue
            path=urlsplit(req["url"]).path;item=corpus.get(req["url"])
            if item is None:continue
            if path.endswith((".js",".mjs")):scripts.add(req["url"])
            elif path.endswith(".json"):data.add(req["url"])
    profile=Profile(ROOT,product_token="SeoAuditCrawler",mode="list",entry_urls=urls,rendering="javascript",
        render_strategy="full",render_wait=WAIT,render_timeout=35,render_max_requests=40,
        render_script_data_urls=tuple(sorted(scripts)),render_data_urls=tuple(sorted(data)),concurrency=2,
        request_interval=.005,lease_seconds=90,max_attempts=1,max_discovered=len(urls)+20,
        canonical_targets=False,resources=False,probe_sitemap=False)
    calls=Counter();missing=Counter();lock=threading.Lock()
    def handler(request):
        assert request.method=="GET" and request.headers["host"]=="echarts.apache.org"
        url=ROOT.rstrip("/")+request.url.raw_path.decode("ascii")
        with lock:calls[url]+=1
        if url==ROOT+"robots.txt":
            return httpx.Response(404,stream=BodyStream(b""))
        item=corpus.get(url)
        if item is None:
            with lock:missing[url]+=1
            raise AssertionError("unexpected missing archived dependency")
        b,mime=item;headers={"content-type":mime,"content-length":str(len(b))}
        if not urlsplit(url).path.endswith(".html"):
            headers["cache-control"]="public, max-age=30"
        else:headers["cache-control"]="no-store"
        return httpx.Response(200,headers=headers,stream=BodyStream(b))
    @contextmanager
    def factory():
        with HttpTransport(ROOT,user_agent="SeoAuditCrawler",resolver=Resolver(),
                transport=httpx.MockTransport(handler),max_asset_bytes=8*1024*1024,
                reuse_responses=reuse) as fetch:
            yield fetch
    start=time.monotonic()
    with Crawl(out/"crawl.sqlite",profile) as c:
        result=run_concurrent(c,factory,max_requests=1+len(urls)*41,deadline=time.monotonic()+240)
        report=c.report();assert c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    assert not result.stop_reason and not missing
    dump(out/"snapshot.json",report)
    assert set(urls)=={x["url"] for x in report["tasks"] if x["kind"]=="page"}
    records={}
    for t in report["tasks"]:
        if t["kind"]!="page":continue
        r=t["observation"]["rendering"];cap=r["capture"]
        assert r["status"]=="complete" and cap["reason"]=="captured" and cap["final_url"]==t["url"]
        fields=native_fields(report,t)
        records[t["url"]]={"fields":fields,"frames":cap["inline_frames"],"status":r["status"]}
        assert all(v==refs[t["url"]]["fields"][k] for k,v in fields.items())
    req=report["render_requests"]
    reused=[x for x in req if x["reused_from"] is not None]
    assert all(x["kind"]=="render_asset" for x in reused)
    assert result.network_attempts==sum(calls.values()),(result.network_attempts,sum(calls.values()))
    s={"reuse":reuse,"pages":len(records),"network_attempts":result.network_attempts,"mock_requests":sum(calls.values()),
       "render_requests":len(req),"reused_render_assets":len(reused),"reused_body_bytes":sum(x["body_bytes"] or 0 for x in reused),
       "render_data_requests":sum(x["kind"]=="render_data" for x in req),
       "seconds":round(time.monotonic()-start,3),"records":records}
    print(json.dumps({k:v for k,v in s.items() if k!="records"}),flush=True)
    return s

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--base",type=Path,required=True);p.add_argument("--reference",type=Path,required=True);p.add_argument("--baseline",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    c=MatrixCorpus(a.base)
    assert json.loads((a.reference.parent/"manifest.json").read_text(encoding="utf-8"))==c.manifest()
    ref={r["url"]:r for r in json.loads(a.reference.read_text(encoding="utf-8"))["rows"]}
    prior=json.loads(a.baseline.read_text(encoding="utf-8"));assert prior["processed"]==297 and prior["revision"]==REVISION
    clean=sorted(x["url"] for x in prior["rows"] if x["status"]=="complete" and x["reference_clean"] and not x["differences"])
    assert len(clean)==254
    urls=tuple(clean[i*len(clean)//20] for i in range(20))
    a.output.mkdir(parents=True,exist_ok=False)
    before=run(c,ref,urls,a.output/"off",False)
    after=run(c,ref,urls,a.output/"on",True)
    assert before["records"]==after["records"]
    assert before["render_requests"]==after["render_requests"]
    assert before["render_data_requests"]==after["render_data_requests"]
    assert after["reused_render_assets"]>0
    assert before["network_attempts"]-after["network_attempts"]==after["reused_render_assets"]
    result={"scope":"Controlled public max-age=30 archive envelope; actual lane-local transport cache, no live network; timing descriptive",
        "revision":REVISION,"baseline_sha256":sha(a.baseline.read_bytes()),"urls":urls,
        "off":{k:v for k,v in before.items() if k!="records"},"on":{k:v for k,v in after.items() if k!="records"},
        "exact_capture_projection_agreement":True}
    dump(a.output/"result.json",result)
    print(json.dumps(result,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
