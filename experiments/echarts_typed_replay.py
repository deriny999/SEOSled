"""Reproduce the ECharts pilot with explicit typed script approvals.

The archive's font MIME envelope is deliberately reconstructed, not a claim
about origin response headers. No new live requests. Frame readiness is
measured independently and never counted as parent-page SEO metadata.
"""
import argparse,json,sys,time
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.echarts_archive_pilot import Corpus,PAGES,NAMES,ROOT,REVISION,PROJECTION,dump
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from render_check import _browser_session

APPROVED=tuple(ROOT+"examples/examples/js/"+name+".js?_v_1788231916228" for name in NAMES)
FONT_MIME={".ttf":"font/ttf",".woff":"font/woff",".woff2":"font/woff2",".otf":"font/otf"}

def fix_font_envelope(corpus):
    for path,(body,mime) in list(corpus.files.items()):
        ext=Path(path).suffix.lower()
        if ext in FONT_MIME:
            corpus.files[path]=(body,FONT_MIME[ext])

def independent(corpus,out):
    rows=[]
    with _browser_session({}) as browser:
        for url in PAGES:
            ctx=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent="SeoAuditCrawler")
            denied=[];served=[];errors=[]
            def route(r):
                request=r.request
                item=corpus.get(request.url) if request.method=="GET" else None
                if item is None:
                    denied.append({"url":request.url,"type":request.resource_type})
                    r.abort();return
                b,mime=item
                served.append({"url":request.url,"type":request.resource_type})
                r.fulfill(status=200,headers={"content-type":mime},body=b)
            try:
                ctx.route_web_socket("**/*",lambda ws:ws.close())
                ctx.route("**/*",route);page=ctx.new_page()
                page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                page.goto(url,wait_until="domcontentloaded",timeout=20000)
                # Same bounded fixed dwell for all three routes. Inspect inline
                # child frames separately, never concatenate their contents.
                page.wait_for_timeout(3000)
                frames=[]
                for f in page.frames:
                    if f==page.main_frame or f.url!="about:srcdoc":continue
                    frames.append(f.evaluate("""() => ({canvas:document.querySelectorAll('canvas').length,
                        instances:document.querySelectorAll('[_echarts_instance_]').length,
                        renderNodes:document.querySelectorAll('[data-zr-dom-id]').length})"""))
                row={"url":url,"verified":page.url==url,"fields":page.evaluate(PROJECTION),
                     "frame_evidence":frames,"ready":any(f["instances"]>0 and f["renderNodes"]>0 for f in frames),
                     "blocked":denied,"served":served,"errors":errors}
                rows.append(row)
                print(json.dumps({"stage":"independent","url":url,"ready":row["ready"],"frames":frames,"blocked":len(denied),"errors":len(errors)},ensure_ascii=True),flush=True)
            finally:ctx.close()
    dump(out/"reference.json",rows)
    return rows

def run_mode(corpus,out,approved):
    out.mkdir()
    calls=Counter();missing=Counter()
    def fetch(c,**kw):
        calls[c.kind]+=1
        if c.kind=="robots" and c.url==ROOT+"robots.txt":return Response(404)
        item=corpus.get(c.url)
        if item is None:
            missing[c.kind]+=1;return Response(None,error="archive_dependency_unavailable")
        b,mime=item;return Response(200,b,{"content-type":mime})
    p=Profile(ROOT,product_token="SeoAuditCrawler",mode="list",entry_urls=PAGES,rendering="javascript",
        render_strategy="full",render_wait=3,render_timeout=50,render_max_requests=40,
        request_interval=.01,lease_seconds=120,max_attempts=1,max_discovered=20,canonical_targets=False,
        render_script_data_urls=APPROVED if approved else ())
    start=time.monotonic()
    with Crawl(out/"crawl.sqlite",p) as crawl:
        result=run_crawl(crawl,fetch,max_requests=160,deadline=time.monotonic()+240)
        report=crawl.report()
        assert crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    dump(out/"snapshot.json",report)
    rows=[]
    for t in report["tasks"]:
        if t["kind"]!="page":continue
        d=t["observation"];r=d.get("rendering",{});cap=r.get("capture",{})
        row={"url":t["url"],"verified":cap.get("reason")=="captured" and cap.get("final_url")==t["url"],
             "status":r.get("status"),"titles":d.get("titles"),"description":d.get("descriptions"),"h1":d.get("h1"),
             "anchors":sum(x["source"]==t["url"] and x["relation"]=="link" for x in report["links"]),
             "rendered_bytes":r.get("rendered_bytes"),"passes":r.get("replay_passes"),
             "approved_fetched":[x["url"] for x in r.get("discoveries",[]) if x.get("approval_type")=="script_data" and x["status"]=="fetched"],
             "denied":r.get("denied"),"blocked":r.get("blocked_resources"),"errors":r.get("errors")}
        rows.append(row)
        print(json.dumps({"stage":"approved" if approved else "default","url":t["url"],"status":row["status"],"verified":row["verified"],"approved_fetched":len(row["approved_fetched"]),"bytes":row["rendered_bytes"],"errors":len(row["errors"] or []),"blocked":len(row["blocked"] or []),"passes":row["passes"]}),flush=True)
    return {"rows":rows,"seconds":round(time.monotonic()-start,3),"calls":dict(calls),"missing":dict(missing),"stop_reason":result.stop_reason}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--corpus",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=False)
    corpus=Corpus(a.corpus);fix_font_envelope(corpus)
    reference=independent(corpus,a.output)
    before=run_mode(corpus,a.output/"default",False)
    after=run_mode(corpus,a.output/"typed",True)
    refs={r["url"]:r for r in reference}
    matches={}
    for label,run in (("default",before),("typed",after)):
        matches[label]=sum(all(r[key]==refs[r["url"]]["fields"][key] for key in ("titles","description","h1","anchors")) for r in run["rows"])
    summary={"engine":VERSION,"revision":REVISION,"scope":"same archived application bytes, reconstructed font MIME envelope, no live requests; independent child-frame readiness separate from production parent DOM",
             "reference":reference,"default":before,"typed":after,"parent_field_matches":matches}
    dump(a.output/"result.json",summary)
    print(json.dumps({"stage":"done","ready":sum(r["ready"] for r in reference),"parent_field_matches":matches,
        "default_status":dict(Counter(r["status"] for r in before["rows"])),"typed_status":dict(Counter(r["status"] for r in after["rows"]))},ensure_ascii=True),flush=True)

if __name__=="__main__":main()
