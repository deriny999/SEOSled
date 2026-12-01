"""Offline 297-route matrix of immutable, published ECharts examples.

Explicitly report archive gaps, independently observed app readiness, and
root-URL DOM agreement. Never fetch the live website or execute an upstream
build. Each browser has the existing offline/dead-proxy isolation.
"""
from __future__ import annotations
import argparse, hashlib, json, mimetypes, re, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.echarts_archive_pilot import Corpus,ROOT,ENTRY,REVISION,sha,gitsha,dump
from experiments.echarts_typed_replay import fix_font_envelope
from experiments.wcxb_text_browser_review import PROJECT,projection
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION

TREE_SHA="3d13cb61a02887d46a6609fb708908081011c37a2c46622afaad8a630a067349"
WAIT=.75
MAX_TOTAL=48*1024*1024
BATCH=75
META="""() => {
 const clean=s=>s.trim().replace(/\s+/g,' ');
 const active=n=>!n.closest('template,svg,math');
 const nodes=s=>Array.from(document.querySelectorAll(s)).filter(active);
 const values=(s,attr)=>nodes(s).map(n=>n.getAttribute(attr)||'');
 return {titles:nodes('title').map(n=>clean(n.textContent)),
   descriptions:values('meta[name="description" i]','content').map(clean),
   h1:nodes('h1').map(n=>clean(n.textContent)),
   h2_count:nodes('h2').length,
   meta_robots:values('meta[name="robots" i][content]','content').map(clean),
   canonical:nodes('head link[rel~="canonical" i][href]').map(n=>n.getAttribute('href')),
   anchors:Array.from(document.querySelectorAll('a[href]')).map(n=>n.getAttribute('href')),
   image_count:document.querySelectorAll('img').length,
   alt_missing:document.querySelectorAll('img:not([alt])').length};
}"""

class MatrixCorpus:
    def __init__(self,base):
        self.base=base
        initial=Corpus(base/"corpus-extended")
        fix_font_envelope(initial)
        self.files=dict(initial.files)
        raw=(base/"tree.json").read_bytes();assert sha(raw)==TREE_SHA
        tree=json.loads(raw);assert not tree["truncated"]
        self.inventory={x["path"]:x for x in tree["tree"] if x["type"]=="blob"}
        names=sorted(p for p in self.inventory if re.fullmatch(r"examples/examples/js/[A-Za-z0-9_-]+\.js",p))
        assert len(names)==297
        literal=json.loads((base/"literal-assets.json").read_text(encoding="utf-8"))
        assert len(literal)==47 and len(set(literal))==47
        for name in sorted(set(names)|set(literal)):
            record=self.inventory[name]
            path=(base/"sparse-source"/name).resolve()
            assert (base/"sparse-source").resolve() in path.parents and path.is_file()
            assert 0<=record["size"]<=4*1024*1024
            body=path.read_bytes();assert len(body)==record["size"] and gitsha(body)==record["sha"]
            mime=("application/javascript; charset=utf-8" if name.endswith(".js") else
                "application/json" if name.endswith(".json") else mimetypes.guess_type(name)[0] or "application/octet-stream")
            self.files[name]=(body,mime)
        self.routes=tuple(ROOT+ENTRY+"?c="+Path(p).stem for p in names)
        self.route_set=set(self.routes)
        self.bytes=sum(len(x[0]) for x in self.files.values());assert self.bytes<=MAX_TOTAL
        # Verify even the initial pilot assets against the pinned inventory.
        for path,(body,mime) in self.files.items():
            r=self.inventory[path];assert gitsha(body)==r["sha"] and len(body)==r["size"]
    def get(self,url):
        p=urlsplit(url)
        if p.scheme!="https" or p.netloc!="echarts.apache.org" or p.fragment:return None
        path=p.path.lstrip("/")
        if path.endswith(".html") and url not in self.route_set:return None
        return self.files.get(path)
    def manifest(self):
        return {"revision":REVISION,"tree_sha256":TREE_SHA,"routes":list(self.routes),"bytes":self.bytes,
            "files":{p:{"bytes":len(b),"sha256":sha(b),"mime":m} for p,(b,m) in sorted(self.files.items())}}

def reference(corpus,out):
    from render_check import _browser_session
    def lane(index,urls):
        rows=[]
        with (out/f"reference-{index}.jsonl").open("x",encoding="utf-8") as log:
            with _browser_session({}) as browser:
                for url in urls:
                    ctx=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent="SeoAuditCrawler")
                    blocked=[];served=[];errors=[]
                    def route(r):
                        req=r.request;item=corpus.get(req.url) if req.method=="GET" else None
                        if item is None or (req.is_navigation_request() and req.url!=url):
                            blocked.append({"url":req.url[:4096],"type":req.resource_type,"method":req.method})
                            r.abort();return
                        b,mime=item;served.append({"url":req.url,"type":req.resource_type})
                        r.fulfill(status=200,headers={"content-type":mime},body=b)
                    try:
                        ctx.route_web_socket("**/*",lambda ws:ws.close())
                        ctx.route("**/*",route);page=ctx.new_page()
                        page.on("pageerror",lambda e:errors.append(str(e)[:200]))
                        page.goto(url,wait_until="domcontentloaded",timeout=12000)
                        page.wait_for_timeout(WAIT*1000)
                        root=page.evaluate(META)
                        root["anchors"]=dict(Counter(root["anchors"]))
                        root["text"]=projection(page.evaluate(PROJECT))
                        frames=[]
                        candidates=[f for f in page.frames if f!=page.main_frame and f.url=="about:srcdoc"]
                        for f in candidates[:8]:
                            frames.append({"canvas_count":f.locator("canvas").count(),"svg_count":f.locator("svg").count(),
                               "instances":f.locator("[_echarts_instance_]").count(),"render_nodes":f.locator("[data-zr-dom-id]").count()})
                        row={"url":url,"verified":page.url==url,"fields":root,"frames":frames,
                             "ready":any(x["instances"] and x["render_nodes"] for x in frames),
                             "blocked":blocked,"served":served,"errors":errors,
                             "frames_truncated":len(candidates)>8}
                    except Exception as exc:
                        row={"url":url,"verified":False,"ready":False,"exception":type(exc).__name__,
                             "blocked":blocked,"served":served,"errors":errors}
                    finally:ctx.close()
                    rows.append(row);log.write(json.dumps(row,ensure_ascii=True)+"\n");log.flush()
                    if len(rows)%20==0 or len(rows)==len(urls):
                        print(json.dumps({"stage":"reference","lane":index,"done":len(rows),"total":len(urls),
                            "ready":sum(r["ready"] for r in rows),"errors":sum("exception" in r for r in rows)}),flush=True)
        return rows
    start=time.monotonic()
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks=[pool.submit(lane,i,corpus.routes[i::2]) for i in range(2)]
        rows=sorted([r for task in tasks for r in task.result()],key=lambda r:r["url"])
    assert {r["url"] for r in rows}==corpus.route_set
    result={"revision":REVISION,"wait":WAIT,"rows":rows,"seconds":round(time.monotonic()-start,3),
            "ready":sum(r["ready"] for r in rows),"verified":sum(r["verified"] for r in rows),
            "blocked_pages":sum(bool(r["blocked"]) for r in rows),"error_pages":sum(bool(r["errors"]) or "exception" in r for r in rows)}
    dump(out/"reference.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
    return result

def native_fields(report,t):
    o=t["observation"];c=o.get("content") or {};text=c.get("text") or {};r=o.get("rendering") or {}
    return {"titles":o.get("titles"),"descriptions":o.get("descriptions"),"h1":o.get("h1"),
        "h2_count":(c.get("h2") or {}).get("count"),"meta_robots":o.get("meta_robots"),
        "canonical":[x["raw"] for x in o.get("canonical_evidence",[]) if x.get("source")=="html" and x.get("applicable")],
        "anchors":dict(Counter(x["raw"] for x in report["links"] if x["source"]==t["url"] and x["relation"]=="link")),
        "image_count":(c.get("images") or {}).get("count"),"alt_missing":(c.get("images") or {}).get("alt_missing"),
        "text":{"source":text.get("source"),"words":text.get("word_count"),"sha256":text.get("fingerprint_sha256")}}

def production(corpus,reference_result,out,*,routes=None,typed_svg=False):
    from concurrent_runner import run_concurrent
    ref={r["url"]:r for r in reference_result["rows"]}
    all_rows=[];batch_rows=[];start=time.monotonic()
    routes=tuple(routes) if routes is not None else corpus.routes
    assert routes and len(set(routes))==len(routes) and set(routes)<=corpus.route_set
    for i in range(0,len(routes),BATCH):
        urls=routes[i:i+BATCH];batch=out/f"batch-{i//BATCH+1}";batch.mkdir()
        # Explicit approvals derived from this immutable public archive's
        # observed GET dependencies. No learned approval for absent blobs,
        # non-JSON data, arbitrary hosts or state-changing requests.
        scripts=set();data=set();svgs=set()
        for u in urls:
            for req in ref[u]["served"]:
                if req["type"] not in {"xhr","fetch"}:continue
                url=req["url"];p=urlsplit(url);item=corpus.get(url)
                if item is None or len(url)>4096 or p.fragment:continue
                mime=item[1].split(";",1)[0]
                if p.path.endswith((".js",".mjs")) and mime=="application/javascript":scripts.add(url)
                elif p.path.endswith(".json") and mime=="application/json":data.add(url)
                elif typed_svg and p.path.endswith(".svg") and mime=="image/svg+xml":svgs.add(url)
        script_urls=tuple(sorted(scripts)[:100]);data_urls=tuple(sorted(data)[:100]);svg_urls=tuple(sorted(svgs)[:100])
        prof=Profile(ROOT,product_token="SeoAuditCrawler",mode="list",entry_urls=urls,rendering="javascript",
            render_strategy="full",render_wait=WAIT,render_timeout=35,render_max_requests=40,
            render_script_data_urls=script_urls,render_data_urls=data_urls,render_svg_data_urls=svg_urls,concurrency=2,request_interval=.005,
            lease_seconds=90,max_attempts=1,max_discovered=len(urls)+20,canonical_targets=False,resources=False,probe_sitemap=False)
        calls=Counter();missing=Counter()
        @contextmanager
        def factory():
            def fetch(c,**kw):
                calls[c.kind]+=1
                if c.kind=="robots" and c.url==ROOT+"robots.txt":return Response(404)
                value=corpus.get(c.url)
                if value is None:
                    missing[c.kind]+=1
                    return (Response(None,error="dependency_unavailable",retryable=False,failure_stage="local_dependency")
                            if typed_svg else Response(None,error="archive_dependency_unavailable"))
                b,m=value;return Response(200,b,{"content-type":m})
            yield fetch
        tick=[0];begin=time.monotonic()
        def progress(p):
            n=p["terminal_tasks"]
            if n-tick[0]>=10:
                tick[0]=n;print(json.dumps({"stage":"production","batch":i//BATCH+1,"terminal":n,"attempts":p["network_attempts"]}),flush=True)
        with Crawl(batch/"crawl.sqlite",prof) as c:
            result=run_concurrent(c,factory,max_requests=1+len(urls)*41,deadline=time.monotonic()+330,on_progress=progress)
            report=c.report();assert c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        dump(batch/"snapshot.json",report)
        for t in report["tasks"]:
            if t["kind"]!="page":continue
            o=t.get("observation") or {};r=o.get("rendering") or {};cap=r.get("capture") or {};a=ref[t["url"]]
            verified=cap.get("reason")=="captured" and cap.get("final_url")==t["url"]
            frames=cap.get("inline_frames") or {}
            frame_items=frames.get("items") or []
            observed_frames=all(x.get("status")=="observed" and not x.get("truncated") for x in frame_items) and not frames.get("truncated") and len(frame_items)==frames.get("observed")
            native_counts=[(x["canvas_count"],x["svg_count"]) for x in frame_items] if observed_frames else None
            independent_counts=[(x["canvas_count"],x["svg_count"]) for x in a.get("frames",[])] if a["verified"] and not a.get("frames_truncated") else None
            comparable=verified and a["verified"]
            native=native_fields(report,t) if comparable else {}
            difference=[f for f,v in native.items() if v!=a["fields"].get(f)]
            row={"url":t["url"],"state":t["state"],"status":r.get("status"),"verified":verified,
                "reference_verified":a["verified"],"reference_ready":a["ready"],
                "reference_clean":a["verified"] and a["ready"] and not a["blocked"] and not a["errors"],
                "compared":comparable,"differences":difference,
                "field_count":len(native),"frame_counts_match":native_counts==independent_counts if comparable and native_counts is not None and independent_counts is not None else None,
                "inline_canvas":sum(x[0] for x in native_counts) if native_counts is not None else None,
                "inline_svg":sum(x[1] for x in native_counts) if native_counts is not None else None,
                "blocked":len(r.get("blocked_resources") or []),"denied":len(r.get("denied") or []),"errors":len(r.get("errors") or []),
                "script_data_fetched":sum(x.get("approval_type")=="script_data" and x["status"]=="fetched" for x in r.get("discoveries",[])),
                "svg_data_fetched":sum(x.get("approval_type")=="svg_data" and x["status"]=="fetched" for x in r.get("discoveries",[])),
                "rendered_bytes":r.get("rendered_bytes")}
            all_rows.append(row)
        stat={"batch":i//BATCH+1,"pages":len(urls),"seconds":round(time.monotonic()-begin,3),
              "stop_reason":result.stop_reason,"attempts":result.network_attempts,"calls":dict(calls),"missing":dict(missing),
              "script_approvals":len(script_urls),"json_approvals":len(data_urls),"svg_approvals":len(svg_urls),
              "approvals_truncated":len(scripts)>100 or len(data)>100 or len(svgs)>100}
        batch_rows.append(stat);dump(batch/"summary.json",stat)
        print(json.dumps({"stage":"batch_done",**stat}),flush=True)
        if result.stop_reason:break
    states=Counter(r["status"] or "not_run" for r in all_rows)
    diffs=Counter(f for r in all_rows for f in r["differences"])
    both_clean=[r for r in all_rows if r["reference_clean"] and r["status"]=="complete" and r["verified"]]
    result={"engine":VERSION,"revision":REVISION,"routes":len(routes),"corpus_routes":len(corpus.routes),"typed_svg":typed_svg,"processed":len(all_rows),
        "verified":sum(r["verified"] for r in all_rows),"compared":sum(r["compared"] for r in all_rows),
        "states":dict(states),"different_pages":sum(bool(r["differences"]) for r in all_rows),"field_differences":dict(diffs),
        "both_clean":len(both_clean),"both_clean_field_matches":sum(not r["differences"] for r in both_clean),
        "frame_count_comparable":sum(r["frame_counts_match"] is not None for r in all_rows),
        "frame_count_matches":sum(r["frame_counts_match"] is True for r in all_rows),
        "reference_ready_with_production_canvas_or_svg":sum(r["reference_ready"] and bool((r["inline_canvas"] or 0)+(r["inline_svg"] or 0)) for r in all_rows),
        "seconds":round(time.monotonic()-start,3),"batches":batch_rows,"rows":all_rows}
    dump(out/"result.json",result);print(json.dumps({k:v for k,v in result.items() if k!="rows"},ensure_ascii=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("phase",choices=("reference","production"));p.add_argument("--base",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--reference",type=Path);p.add_argument("--typed-svg",action="store_true");p.add_argument("--retry-frame-differences",type=Path);a=p.parse_args()
    c=MatrixCorpus(a.base);a.output.mkdir(parents=True,exist_ok=False);dump(a.output/"manifest.json",c.manifest())
    print(json.dumps({"stage":"manifest","routes":len(c.routes),"files":len(c.files),"bytes":c.bytes}),flush=True)
    if a.phase=="reference":reference(c,a.output)
    else:
        if a.reference is None:p.error("--reference required")
        assert json.loads((a.reference.parent/"manifest.json").read_text(encoding="utf-8"))==c.manifest()
        routes=None
        if a.retry_frame_differences is not None:
            baseline=json.loads(a.retry_frame_differences.read_text(encoding="utf-8"))
            assert baseline["revision"]==REVISION and baseline["processed"]==len(c.routes)
            assert {r["url"] for r in baseline["rows"]}==c.route_set
            routes=tuple(r["url"] for r in baseline["rows"] if r.get("frame_counts_match") is False)
            dump(a.output/"selection.json",{"baseline_sha256":sha(a.retry_frame_differences.read_bytes()),"routes":list(routes)})
        production(c,json.loads(a.reference.read_text(encoding="utf-8")),a.output,routes=routes,typed_svg=a.typed_svg)

if __name__=="__main__":main()
