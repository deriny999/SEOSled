"""Independent browser observation vs isolated SEOSled on complex JS templates.

All network requests are intercepted and fulfilled from a deterministic fixture.
The browser has a dead proxy and no live-site access. The independent reference
uses Chromium with fresh contexts and direct DOM extraction, not a second engine
or a claim of Google rendering. Full and adaptive results remain distinct.
"""
from __future__ import annotations
import argparse,json,socket,sys,time
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from html import escape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from render_check import _browser_executable
from url_resolution import normalize_retrieval_url

SEED="https://js-complex-fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}
JS={"content-type":"application/javascript; charset=utf-8"}
JSON={"content-type":"application/json"}
TOKEN="SeoAuditCrawler"
NAMES=("static","delayed_inline","same_origin_script","approved_json","blocked_dependency")
WAIT=.2

HYDRATE="""function hydrate(value) {
  const main=document.querySelector('main');
  const n=Number(main.dataset.page), dest=Number(main.dataset.next);
  document.title='Hydrated '+n+' '+value;
  document.querySelector('meta[name=description]').content='Dynamic specification '+n+' '+value;
  document.querySelector('h1').textContent='Dynamic heading '+n+' '+value;
  document.querySelector('link[rel=canonical]').href='/p/'+dest+'/';
  document.querySelector('meta[name=robots]').content=n%2===0?'noindex,follow':'index,follow';
  document.querySelector('a[data-remove]').remove();
  const section=document.createElement('section');
  section.innerHTML='<h2>Hydrated technical specifications</h2><table><tbody><tr><th>Configuration</th><td>'+value+'</td></tr></tbody></table><p>Additional content received by the application.</p><a href="/p/'+dest+'/">Dynamic detail</a>';
  main.append(section);
}"""

class Fixture:
    def __init__(self,n):
        self.n=n;self.pages=[SEED+f"p/{i}/" for i in range(n)]
        self.data_urls=tuple(SEED+f"data/{i}.json" for i in range(n) if i%5==3)
        self.responses={SEED+"robots.txt":Response(404),
                        SEED+"scripts/app.js":Response(200,(HYDRATE+"\nhydrate('script');").encode(),JS)}
        for i,url in enumerate(self.pages):
            kind=i%5;dest=(i+7)%n;source_next=(i+1)%n
            title=f"Source technical catalog {i}"
            head=f'<title>{title}</title><meta name="description" content="Source description {i}"><meta name="robots" content="index,follow"><link rel="canonical" href="/p/{i}/">'
            text=("Technical documentation includes configuration, installation, measurements, replacement components and recommended servicing procedures. "
                  "The description is organized into nested sections with specifications and comparison tables for the selected product.")
            sections="".join(f'<section><h2>Specification {i}-{k}</h2><p>{escape(text)} <strong>{i}-{k}</strong></p><table><tbody><tr><th>SKU</th><td>{i}-{k}</td></tr></tbody></table></section>' for k in range(5))
            body=f'<main data-page="{i}" data-next="{dest}"><h1>Source heading {i}</h1>{sections}<a data-remove href="/p/{source_next}/">Source detail</a><a href="/p/{i}/">Self</a></main>'
            if kind==1:body+="<script>"+HYDRATE+";setTimeout(()=>hydrate('inline'),30)</script>"
            elif kind==2:body+='<script src="/scripts/app.js"></script>'
            elif kind==3:
                data=SEED+f"data/{i}.json";self.responses[data]=Response(200,json.dumps({"value":"json"}).encode(),JSON)
                body+="<script>"+HYDRATE+";fetch('/data/"+str(i)+".json').then(r=>r.json()).then(x=>hydrate(x.value)).catch(()=>{});</script>"
            elif kind==4:
                body+='<script src="https://blocked-js-fixture.test/unapproved.js"></script><script>'+HYDRATE+";hydrate('limited');</script>"
            self.responses[url]=Response(200,('<!doctype html><html><head>'+head+'</head><body>'+body+'</body></html>').encode(),HTML)
    def expected(self,i,strategy):
        return "source_only" if strategy=="adaptive" and i%5==0 else "partial" if i%5==4 else "complete"

def write(path,data):
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8");tmp.replace(path)

def reference(fixture,out):
    from playwright.sync_api import sync_playwright
    values={};blocked=Counter()
    start=time.monotonic()
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as dead:
        dead.bind(("127.0.0.1",0));proxy="http://127.0.0.1:"+str(dead.getsockname()[1])
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True,
                proxy={"server":proxy,"bypass":"<-loopback>"},args=["--disable-background-networking","--disable-component-update","--disable-quic","--disable-sync","--no-pings","--no-first-run"])
            try:
                for i,url in enumerate(fixture.pages):
                    context=browser.new_context(service_workers="block",accept_downloads=False,user_agent=TOKEN)
                    try:
                        def route(r):
                            target=r.request.url
                            response=fixture.responses.get(target) if r.request.method=="GET" else None
                            permitted=target==url or target==SEED+"scripts/app.js" or target in fixture.data_urls
                            if response is None or not permitted:
                                blocked[url]+=1;r.abort();return
                            r.fulfill(status=response.status,headers=dict(response.headers),body=response.body)
                        context.route("**/*",route)
                        page=context.new_page();page.goto(url,wait_until="load",timeout=10000)
                        page.wait_for_timeout(int(WAIT*1000))
                        assert page.url==url
                        fields=page.evaluate("""() => {
                          const txt=s=>Array.from(document.querySelectorAll(s),x=>x.textContent.trim().replace(/\s+/g,' '));
                          const attr=(s,a)=>Array.from(document.querySelectorAll(s),x=>x.getAttribute(a)||'');
                          return {titles:txt('title'),descriptions:attr('meta[name=description]','content'),h1:txt('h1'),
                                  canonical:Array.from(document.querySelectorAll('link[rel=canonical]'),x=>x.href),
                                  meta_robots:attr('meta[name=robots]','content'),h2_count:document.querySelectorAll('h2').length,
                                  links:Array.from(document.querySelectorAll('a[href]'),x=>x.href)};
                        }""")
                        values[url]={"fields":fields,"blocked":blocked[url]}
                    finally:context.close()
                    if (i+1)%20==0:print(json.dumps({"stage":"reference","pages":i+1}),flush=True)
            finally:browser.close()
    result={"seconds":round(time.monotonic()-start,3),"pages":values,"blocked_pages":sum(bool(v["blocked"]) for v in values.values())}
    write(out/"reference.json",result)
    return result

def production(fixture,strategy,out):
    out.mkdir(exist_ok=False)
    profile=Profile(SEED,product_token=TOKEN,mode="list",entry_urls=tuple(fixture.pages),
        rendering="javascript",render_strategy=strategy,render_data_urls=fixture.data_urls,
        request_interval=.01,lease_seconds=90,render_timeout=30,render_wait=WAIT,render_max_requests=6,
        resources=False,probe_sitemap=False,canonical_targets=False,max_discovered=fixture.n+20)
    calls=Counter();last=0
    def fetch(c,**kw):
        calls[c.url]+=1
        if c.url not in fixture.responses:raise AssertionError("unapproved request: "+c.url)
        return fixture.responses[c.url]
    def progress(data):
        nonlocal last
        n=data["terminal_tasks"]
        if n-last>=20:print(json.dumps({"stage":strategy,"terminal":n,"attempts":data["network_attempts"]}),flush=True);last=n
    start=time.monotonic()
    with Crawl(out/"crawl.sqlite",profile) as crawl:
        result=run_crawl(crawl,fetch,max_requests=fixture.n*5+20,deadline=time.monotonic()+1800,on_progress=progress)
        report=crawl.report()
        assert crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    report.update(crawler_version=VERSION,rendering="isolated_javascript")
    write(out/"snapshot.json",report)
    return report,{"seconds":round(time.monotonic()-start,3),"attempts":result.network_attempts,
                   "stop_reason":result.stop_reason,"calls":sum(calls.values())}

def compare_fixture(fixture,ref,report,strategy):
    pages={r["url"]:r for r in report["tasks"] if r["kind"]=="page"}
    edges=defaultdict(list)
    for e in report["links"]:
        if e["relation"]=="link" and e["source_kind"]=="page" and e["in_scope"]:
            edges[e["source"]].append(e["target"])
    counts=Counter();diff=[];status=Counter();address=Counter();scope=Counter()
    for i,url in enumerate(fixture.pages):
        task=pages.get(url,{})
        obs=task.get("observation") or {};info=obs.get("rendering") or {}
        expected=fixture.expected(i,strategy);actual=info.get("status")
        status[actual or "missing"]+=1
        if expected==actual:counts["expected_status:match"]+=1
        else:counts["expected_status:different"]+=1;diff.append({"url":url,"field":"status","expected":expected,"actual":actual})
        if actual not in ("complete","partial"):
            counts["dom:not_run_or_unavailable"]+=1
            continue
        capture=info.get("capture") or {}
        verified=capture.get("reason")=="captured" and capture.get("final_url")==url
        address["verified" if verified else "unverified"]+=1
        if not verified:continue
        data=ref["pages"][url]["fields"]
        fields=("titles","descriptions","h1","canonical","meta_robots")
        for f in fields:
            a=obs.get(f);b=data.get(f)
            if f=="canonical":b=list(dict.fromkeys(normalize_retrieval_url(u) for u in b))
            state="match" if a==b else "different";counts[f+":"+state]+=1
            if state=="different":diff.append({"url":url,"field":f,"seosled":a,"reference":b})
        a=obs.get("content",{}).get("h2",{}).get("count");b=data["h2_count"]
        state="match" if a==b else "different";counts["h2_count:"+state]+=1
        if state=="different":diff.append({"url":url,"field":"h2_count","seosled":a,"reference":b})
        a=Counter(edges[url]);b=Counter(normalize_retrieval_url(v) for v in data["links"] if v.startswith(SEED))
        state="match" if a==b else "different";counts["link_occurrences:"+state]+=1
        if state=="different":diff.append({"url":url,"field":"link_occurrences","seosled":dict(a),"reference":dict(b)})
    return {"pages":len(pages),"status_counts":dict(status),"address_counts":dict(address),
            "counts":dict(counts),"differences":diff,"expected_scope":"partial remains partial; source_only excluded from DOM comparisons"}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--pages",type=int,default=200);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    if not 10<=a.pages<=500 or a.pages%5:p.error("10..500 pages, divisible by 5")
    a.output.mkdir(parents=True,exist_ok=False);f=Fixture(a.pages)
    ref=reference(f,a.output);print(json.dumps({"stage":"reference_done","seconds":ref["seconds"],"pages":len(ref["pages"]),"blocked":ref["blocked_pages"]}),flush=True)
    results={}
    for strategy in ("full","adaptive"):
        report,timing=production(f,strategy,a.output/strategy)
        compared=compare_fixture(f,ref,report,strategy)
        results[strategy]={**timing,**compared}
        print(json.dumps({"stage":strategy+"_done",**{k:v for k,v in results[strategy].items() if k!="differences"}},ensure_ascii=True),flush=True)
    summary={"version":VERSION,"fixture_pages":a.pages,"reference_seconds":ref["seconds"],"reference_blocked_pages":ref["blocked_pages"],"runs":results}
    write(a.output/"result.json",summary)
if __name__=="__main__":main()
