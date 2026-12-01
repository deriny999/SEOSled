"""Bounded real published Apache ECharts application replay.

Acquire selected immutable Git blobs only. Then independently render three
real example routes and run the production SEOSled isolated JS scheduler
against the identical corpus. No live echarts.apache.org requests, no
external scripts, no repository build/install hooks. The HTTP envelope is
an artificial archive replay; absent members are unavailable, not HTTP 404.
"""
from __future__ import annotations
import argparse,hashlib,json,mimetypes,posixpath,re,socket,sys,time
from collections import Counter
from pathlib import Path
from urllib.parse import quote,urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl

REVISION="566f0e7d964f169b9e5fcd508daaf360fe5c188f"
ROOT="https://echarts.apache.org/"
RAW="https://raw.githubusercontent.com/apache/echarts-website/"+REVISION+"/"
ENTRY="examples/en/view.html"
NAMES=("line-simple","bar-simple","pie-simple")
PAGES=tuple(ROOT+ENTRY+"?c="+n for n in NAMES)
ASSETS=(
    ENTRY,"examples/en/index.html","examples/en/editor.html",
    "en/images/favicon.png","en/css/main.css",
    "en/js/vendors/bootstrap@3.3.7/css/bootstrap.min.css",
    "en/js/vendors/pace-js@1.2.4/pace.min.js",
    "en/js/vendors/element-ui@2.15.14/lib/theme-chalk/index.css",
    "examples/css/example-bundle.css",
    "en/js/vendors/jquery@3.7.1/dist/jquery.min.js",
    "en/js/vendors/bootstrap@3.3.7/js/bootstrap.min.js",
    "en/js/common.js","en/js/vendors/vue@2.6.14/vue.min.js",
    "en/js/vendors/element-ui@2.15.14/index.js",
    "examples/js/example-bundle.js",
    "en/js/vendors/echarts/dist/echarts.min.js",
)+tuple("examples/examples/js/"+n+".js" for n in NAMES)
EXTRA_ASSETS=("en/css/font/OpenSans-Regular.ttf", "en/js/vendors/element-ui@2.15.14/lib/theme-chalk/fonts/element-icons.woff", "en/js/vendors/element-ui@2.15.14/lib/theme-chalk/fonts/element-icons.ttf", "en/js/vendors/seedrandom@3.0.5/seedrandom.min.js", "en/js/vendors/acorn@8.7.1/dist/acorn.min.js")
LIMIT=32*1024*1024
TOKEN="SeoAuditCrawler"
def sha(body):return hashlib.sha256(body).hexdigest()
def gitsha(body):return hashlib.sha1(b"blob "+str(len(body)).encode()+b"\0"+body).hexdigest()
def dump(p,v):
    with p.open("x",encoding="utf-8") as f:json.dump(v,f,indent=2,ensure_ascii=False)

def acquire(tree,output,extended=False):
    import requests
    raw=json.loads(tree.read_text(encoding="utf-8"));assert not raw["truncated"]
    inventory={r["path"]:r for r in raw["tree"] if r["type"]=="blob"}
    output.mkdir(parents=True,exist_ok=False)
    files={};total=0
    with requests.Session() as session:
        session.trust_env=False
        for i,path in enumerate(ASSETS+EXTRA_ASSETS if extended else ASSETS):
            record=inventory[path];assert 0<=record["size"]<=8*1024*1024
            with session.get(RAW+quote(path,safe="/@.-_"),stream=True,timeout=(12,25),allow_redirects=False) as response:
                assert response.status_code==200
                body=bytearray()
                for chunk in response.iter_content(65536):
                    body.extend(chunk);assert len(body)<=record["size"]
            body=bytes(body);assert len(body)==record["size"] and gitsha(body)==record["sha"]
            total+=len(body);assert total<=LIMIT
            name=f"{i:03d}.body";(output/name).write_bytes(body)
            content_type=("application/javascript; charset=utf-8" if path.endswith(".js") else
                "text/html; charset=utf-8" if path.endswith(".html") else
                "text/css; charset=utf-8" if path.endswith(".css") else mimetypes.guess_type(path)[0] or "application/octet-stream")
            files[path]={"file":name,"size":len(body),"git_sha1":record["sha"],"sha256":sha(body),"content_type":content_type}
            print(json.dumps({"collected":len(files),"bytes":total},ensure_ascii=True),flush=True)
    # Candidate routes are inventory-derived, not assumed indexable pages.
    candidate=[ROOT+ENTRY+"?c="+Path(p).stem for p in sorted(inventory) if re.fullmatch(r"examples/examples/js/[A-Za-z0-9_-]+\.js",p)]
    dump(output/"manifest.json",{"revision":REVISION,"root":ROOT,"files":files,"bytes":total,"pilot_pages":PAGES,
          "candidate_routes":candidate,"tree_sha256":sha(tree.read_bytes())})
    print(json.dumps({"stage":"acquired","files":len(files),"bytes":total,"candidate_routes":len(candidate)}),flush=True)

class Corpus:
    def __init__(self,path):
        m=json.loads((path/"manifest.json").read_text(encoding="utf-8"));assert m["revision"]==REVISION and set(m["files"]) in (set(ASSETS),set(ASSETS+EXTRA_ASSETS))
        self.files={}
        for name,row in m["files"].items():
            p=(path/row["file"]).resolve();assert p.parent==path.resolve()
            b=p.read_bytes();assert len(b)==row["size"] and sha(b)==row["sha256"] and gitsha(b)==row["git_sha1"]
            self.files[name]=(b,row["content_type"])
    def get(self,url):
        parts=urlsplit(url)
        if parts.scheme!="https" or parts.netloc!="echarts.apache.org":return None
        # All asset query versions replay the same pinned blob, not distinct
        # historical HTTP observations. Only original pilot entry routes.
        path=posixpath.normpath(parts.path).lstrip("/")
        if path.endswith(".html") and url not in PAGES:return None
        return self.files.get(path)

PROJECTION="""() => ({
    titles:[...document.querySelectorAll('title')].map(n=>n.textContent.trim()),
    h1:[...document.querySelectorAll('h1')].map(n=>n.textContent.trim().replace(/\s+/g,' ')),
    description:[...document.querySelectorAll('meta[name="description"]')].map(n=>n.content),
    anchors:document.querySelectorAll('a[href]').length,
    app_children:document.querySelector('#ec-example-main')?.childElementCount || 0,
    canvas:document.querySelectorAll('canvas').length,
    svg:document.querySelectorAll('#ec-example-main svg').length
})"""

def reference(corpus,out):
    from render_check import _browser_executable
    from playwright.sync_api import sync_playwright
    rows=[]
    with socket.socket() as dead:
        dead.bind(("127.0.0.1",0))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True,
                proxy={"server":"http://127.0.0.1:"+str(dead.getsockname()[1]),"bypass":"<-loopback>"},
                args=["--disable-background-networking","--disable-component-update","--disable-sync","--disable-quic","--no-pings","--no-first-run"])
            try:
                for url in PAGES:
                    context=browser.new_context(service_workers="block",accept_downloads=False,user_agent=TOKEN)
                    blocked=[];served=[];errors=[]
                    try:
                        def route(r):
                            target=r.request.url
                            item=corpus.get(target) if r.request.method=="GET" else None
                            if item is None:
                                blocked.append({"url":target,"type":r.request.resource_type});r.abort();return
                            b,kind=item;served.append(target);r.fulfill(status=200,headers={"content-type":kind},body=b)
                        context.route("**/*",route);page=context.new_page()
                        page.on("pageerror",lambda e:errors.append(type(e).__name__))
                        page.goto(url,wait_until="domcontentloaded",timeout=20000)
                        page.wait_for_timeout(1200)
                        row={"url":url,"address_verified":page.url==url,"fields":page.evaluate(PROJECTION),
                             "served":len(served),"blocked":blocked,"page_errors":len(errors)}
                    except Exception as e:row={"url":url,"error_type":type(e).__name__,"blocked":blocked}
                    finally:context.close()
                    rows.append(row)
                    print(json.dumps({"stage":"reference","url":url,"fields":row.get("fields"),"blocked":len(blocked),"errors":row.get("page_errors")}),flush=True)
            finally:browser.close()
    dump(out/"reference.json",rows);return rows

def production(corpus,out):
    calls=Counter();missing=Counter()
    def fetch(c,**kw):
        calls[c.kind]+=1
        if c.url==ROOT+"robots.txt" and c.kind=="robots":return Response(404)
        data=corpus.get(c.url)
        if data is None:
            missing[c.kind]+=1
            return Response(None,error="archive_dependency_unavailable")
        body,kind=data
        return Response(200,body,{"content-type":kind})
    profile=Profile(ROOT,product_token=TOKEN,mode="list",entry_urls=PAGES,rendering="javascript",
        render_strategy="full",render_timeout=30,render_wait=1.2,render_max_requests=40,
        request_interval=.01,lease_seconds=90,max_attempts=1,max_discovered=20,
        canonical_targets=False,resources=False,probe_sitemap=False)
    with Crawl(out/"crawl.sqlite",profile) as c:
        result=run_crawl(c,fetch,max_requests=160,deadline=time.monotonic()+180)
        report=c.report();assert c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    dump(out/"snapshot.json",report)
    rows=[]
    for task in report["tasks"]:
        if task["kind"]!="page":continue
        o=task.get("observation") or {};r=o.get("rendering") or {};cap=r.get("capture") or {}
        links=[x for x in report["links"] if x["source"]==task["url"] and x["relation"]=="link"]
        row={"url":task["url"],"state":task["state"],"render_status":r.get("status"),"verified_address":cap.get("reason")=="captured" and cap.get("final_url")==task["url"],
             "titles":o.get("titles"),"h1":o.get("h1"),"description":o.get("descriptions"),"links":len(links),
             "render_diagnostics":r.get("diagnostics"),"render_reason":r.get("reason")}
        rows.append(row);print(json.dumps({"stage":"production",**row},ensure_ascii=True),flush=True)
    return {"rows":rows,"calls":dict(calls),"missing_archive_dependencies":dict(missing),"stop_reason":result.stop_reason}
def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="phase",required=True)
    a=sub.add_parser("acquire");a.add_argument("--tree",type=Path,required=True);a.add_argument("--output",type=Path,required=True);a.add_argument("--extended",action="store_true")
    r=sub.add_parser("replay");r.add_argument("--corpus",type=Path,required=True);r.add_argument("--output",type=Path,required=True)
    v=p.parse_args()
    if v.phase=="acquire":acquire(v.tree,v.output,v.extended);return
    v.output.mkdir(parents=True,exist_ok=False);corpus=Corpus(v.corpus);ref=reference(corpus,v.output);actual=production(corpus,v.output)
    dump(v.output/"result.json",{"engine":VERSION,"revision":REVISION,"scope":"Three real archived app routes; offline isolated JS, bounded dependency corpus, no live HTTP claims","reference":ref,"production":actual})
    print(json.dumps({"stage":"complete","reference_pages":len(ref),"production_pages":len(actual["rows"]),"statuses":dict(Counter(r["render_status"] for r in actual["rows"])),"missing_archive_dependencies":actual["missing_archive_dependencies"]}),flush=True)
if __name__=="__main__":main()
