"""Independent live-local WooCommerce pilot, followed by sealed SEO replay.

Use only the isolated synthetic Playground shop on loopback:19400.
All origin acquisition is bounded GET to explicit public lab routes and
browser-requested static assets. Browser contexts stay offline/sandboxed;
unknown dependencies, checkout, POST, cross-origin and private endpoints
are never fetched. No change to production SSRF/network policy.
"""
from __future__ import annotations
import argparse,hashlib,json,re,sys,time
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Claim,Crawl,Profile,Response,inspect_response,origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from render_check import _browser_session,_ASSET_TYPES
from experiments.wcxb_review import independent,production,FIELD_NAMES,digest
from experiments.vendure_browser_review import PROJECT,norm_text,canon_obs,canon_ref
from url_resolution import normalize_retrieval_url
BASE="http://127.0.0.1:19400"
UA="SeoAuditCrawler/1.0-evaluation"
ROUTES=("/", "/shop/", "/shop/page/2/", "/shop/?orderby=price",
        "/?s=Lab+product+1&post_type=product",
        *tuple("/product-category/lab-dept-"+str(i)+"/" for i in range(1,4)),
        *tuple(f"/product-category/lab-dept-{i}/lab-cat-{i}-{j}/" for i in range(1,4) for j in range(1,3)),
        *tuple(f"/product/lab-product-{i:04}/" for i in range(1,31)))
JS_PATHS=("/shop/","/product/lab-product-0001/","/product/lab-product-0005/")
SCALE_JS_PATHS=("/shop/","/product/lab-product-0001/","/product/lab-product-0010/","/product/lab-product-1050/")
STATIC_PREFIX=("/wp-content/plugins/woocommerce/","/wp-content/themes/storefront/","/wp-includes/")
# These are the exact three synthetic WooCommerce-generated placeholders,
# not a general uploads-directory authorization.
PLACEHOLDERS=frozenset("/wp-content/uploads/woocommerce-placeholder"+suffix+".webp"
                       for suffix in ("","-300x300","-768x768"))
MAX_BODY=4*1024*1024
MAX_ASSETS=100
MAX_TOTAL=64*1024*1024
WAIT=1.2

def sha(b):return hashlib.sha256(b).hexdigest()
def dump(p,v):
    with p.open("x",encoding="utf-8") as f:json.dump(v,f,ensure_ascii=True,indent=2)

def safe_static(url,kind):
    if kind not in _ASSET_TYPES or len(url)>4096 or origin(url)!=origin(BASE):
        return False
    u=urlsplit(url)
    if kind=="image" and u.path in PLACEHOLDERS and not u.query and not u.fragment:
        return True
    if (u.fragment or not u.path.startswith(STATIC_PREFIX) or not re.fullmatch(r"/[A-Za-z0-9_./@-]+",u.path)
            or any(x in (".","..") for x in u.path.split("/"))
            or not any(u.path.lower().endswith(x) for x in _ASSET_TYPES[kind][0])):
        return False
    return not u.query or bool(re.fullmatch(r"ver=[A-Za-z0-9._-]{1,100}",u.query))

def get(client,url):
    if origin(url)!=origin(BASE):raise ValueError("off-lab request")
    client.cookies.clear()
    with client.stream("GET",url,headers={"User-Agent":UA,"Accept-Encoding":"identity"}) as r:
        headers={k:r.headers.get(k,"") for k in ("content-type","location","x-robots-tag","link","content-security-policy","x-content-type-options") if r.headers.get(k)}
        body=bytearray()
        for chunk in r.iter_bytes(chunk_size=65536):
            if len(body)+len(chunk)>MAX_BODY:raise ValueError("response limit")
            body.extend(chunk)
        if str(r.url)!=url:raise ValueError("response identity")
        return Response(r.status_code,bytes(body),headers)

def store(out,url,response,rows,kind):
    name=f"{len(rows):04}.body"
    with (out/"bodies"/name).open("xb") as f:f.write(response.body)
    rows.append({"url":url,"kind":kind,"status":response.status,"headers":dict(response.headers),
                 "body":name,"bytes":len(response.body),"sha256":sha(response.body)})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live-local",action="store_true")
    p.add_argument("--scale-js",action="store_true",help="four fixed expanded-store JS routes")
    a=p.parse_args()
    if not a.live_local:p.error("explicit live-local lab acquisition required")
    routes=SCALE_JS_PATHS if a.scale_js else ROUTES
    js_paths=SCALE_JS_PATHS if a.scale_js else JS_PATHS
    out=a.output
    out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    docs={};assets={};kinds={};rows=[];comparisons=[];counts=Counter()
    started=time.monotonic()
    with httpx.Client(follow_redirects=False,trust_env=False,timeout=20) as client:
        robot=get(client,BASE+"/robots.txt")
        store(out,BASE+"/robots.txt",robot,rows,"robots")
        for path in routes:
            url=BASE+path
            response=get(client,url)
            store(out,url,response,rows,"page")
            docs[url]=response
            if response.status==200 and response.header("content-type").lower().startswith("text/html"):
                o,native=production(url,response.body,MAX_BODY)
                ref=independent(url,response.body)
                diffs=[f for f in FIELD_NAMES if native[f]!=ref[f]]
                comparisons.append({"url":url,"status":response.status,"fields":len(FIELD_NAMES),"differences":diffs,
                                    "sha256":sha(response.body)})
                counts["checks"]+=len(FIELD_NAMES);counts["different"]+=len(diffs)
            else:comparisons.append({"url":url,"status":response.status,"fields":0,"location":response.header("location")})
            if len(docs)%10==0:print("local source captured",len(docs),flush=True)
        dump(out/"source-comparison.json",comparisons)
        print(json.dumps({"phase":"source","routes":len(docs),"status":dict(Counter(r.status for r in docs.values())),
                          "checks":dict(counts)}),flush=True)
        selected={BASE+p:docs[BASE+p] for p in js_paths}
        if any(r.status!=200 for r in selected.values()):raise ValueError("JS route not served")
        reference={};total=0
        with _browser_session({}) as browser:
            for url,doc in selected.items():
                context=browser.new_context(offline=True,java_script_enabled=True,service_workers="block",
                                            accept_downloads=False,user_agent=UA)
                blocked=[];errors=[];served_doc=False
                try:
                    context.route_web_socket("**/*",lambda ws:ws.close())
                    page=context.new_page()
                    def intercept(rt):
                        nonlocal served_doc,total
                        req=rt.request;target=req.url;kind=req.resource_type
                        if req.method=="GET" and req.is_navigation_request() and req.frame==page.main_frame and target==url and not served_doc:
                            v=doc;served_doc=True
                        elif req.method=="GET" and not req.is_navigation_request() and safe_static(target,kind):
                            if target not in assets:
                                if len(assets)>=MAX_ASSETS:raise ValueError("asset count budget")
                                v=get(client,target)
                                if (v.status!=200 or v.header("content-type").split(";",1)[0].strip().lower() not in _ASSET_TYPES[kind][1]):
                                    blocked.append({"url":target,"type":kind,"reason":"local_status_or_mime"})
                                    rt.abort();return
                                total+=len(v.body)
                                if total>MAX_TOTAL:raise ValueError("asset byte budget")
                                assets[target]=v;kinds[target]=kind
                                store(out,target,v,rows,"asset")
                            if kinds[target]!=kind:rt.abort();return
                            v=assets[target]
                        else:
                            blocked.append({"url":target[:4096],"type":kind,"reason":"outside_allowlist"})
                            rt.abort("blockedbyclient");return
                        rt.fulfill(status=v.status,headers=dict(v.headers),body=v.body)
                    context.route("**/*",intercept)
                    page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                    page.goto(url,wait_until="domcontentloaded",timeout=60000)
                    page.wait_for_timeout(int(WAIT*1000))
                    if page.url!=url or not served_doc:raise ValueError("reference address")
                    fields=page.evaluate(PROJECT)
                    witness=page.evaluate("""()=>({
                         jquery:typeof window.jQuery==='function',
                         variation_form:!!document.querySelector('form.variations_form'),
                         variation_plugin:!!window.jQuery && typeof window.jQuery.fn.wc_variation_form==='function',
                         variation_data:!!document.querySelector('form.variations_form[data-product_variations]')})""")
                    reference[url]={"fields":fields,"witness":witness,"blocked":blocked,"errors":errors}
                    print(json.dumps({"phase":"reference","processed":len(reference),"witness":witness,"blocked":len(blocked),"errors":len(errors)}),flush=True)
                finally:context.close()
    dump(out/"manifest.json",{"origin":BASE,"responses":rows,"asset_bytes":total,"scope":"authorized local synthetic WooCommerce shop"})
    dump(out/"reference.json",reference)
    calls=Counter();missing=Counter()
    def fetch(c,**kw):
        if origin(c.url)!=origin(BASE):raise AssertionError("unexpected off-lab replay")
        calls[c.kind]+=1
        if c.kind=="robots" and c.url==BASE+"/robots.txt":return robot
        if c.kind=="page" and c.url in selected:return selected[c.url]
        if c.kind=="render_asset" and c.url in assets:return assets[c.url]
        if c.kind=="render_asset":
            missing[c.kind]+=1
            return Response(None,error="dependency_unavailable",retryable=False)
        raise AssertionError("unapproved replay task")
    fetch.user_agent=UA
    with Crawl(out/"crawl.sqlite",Profile(BASE,product_token="SeoAuditCrawler",mode="list",entry_urls=tuple(selected),
                 rendering="javascript",render_strategy="full",render_timeout=45,render_wait=WAIT,
                 render_max_requests=70,request_interval=0,lease_seconds=75,max_attempts=1,
                 max_discovered=len(selected)+20,canonical_targets=False,resources=False,probe_sitemap=False)) as c:
        result=run_crawl(c,fetch,max_requests=len(selected)*72+10,deadline=time.monotonic()+300)
        report=c.report()
        integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
        fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
    dump(out/"snapshot.json",report)
    fields=Counter();states=Counter();details=[]
    for task in report["tasks"]:
        if task["kind"]!="page":continue
        url=task["url"];d=task["observation"];info=d.get("rendering",{});cap=info.get("capture",{})
        states[info.get("status","missing")]+=1
        valid=cap.get("reason")=="captured" and cap.get("final_url")==url and info.get("status") in ("complete","partial")
        row={"url":url,"verified":valid,"status":info.get("status"),"differences":[]}
        if valid:
            ref=reference[url]["fields"]
            left={k:norm_text(d.get(k)) for k in ("titles","h1","descriptions","meta_robots")}
            right={k:norm_text(ref.get(k)) for k in left}
            left["canonicals"]=canon_obs(d);right["canonicals"]=canon_ref(ref["canonicals"])
            left["links"]=Counter(e["target"] for e in report["links"] if e["source"]==url and e["relation"]=="link" and e["in_scope"])
            right["links"]=Counter(normalize_retrieval_url(t) for t in ref["anchors"] if origin(t)==origin(BASE))
            for key in left:
                same=left[key]==right[key]
                fields["same" if same else "different"]+=1
                if not same:row["differences"].append(key)
        details.append(row)
    summary={"scope":"Real local WordPress/WooCommerce HTTP acquisition and independent isolated Chromium + SEOSled sealed replay; synthetic product data",
             "engine":VERSION,"routes":len(docs),"source_statuses":dict(Counter(r.status for r in docs.values())),
             "source_fields":dict(counts),"assets":len(assets),"asset_bytes":total,"js_routes":len(selected),
             "js_verified":sum(r["verified"] for r in details),"js_fields":dict(fields),"render_statuses":dict(states),
             "witnesses":{u:r["witness"] for u,r in reference.items()},"reference_blocked":sum(len(r["blocked"]) for r in reference.values()),
             "reference_errors":sum(len(r["errors"]) for r in reference.values()),"replay_attempts":result.network_attempts,
             "replay_missing":dict(missing),"stop":result.stop_reason,"quick_check":integrity,"fk_errors":fk,
             "seconds":round(time.monotonic()-started,3),"details":details}
    dump(out/"summary.json",summary)
    print(json.dumps(summary),flush=True)

if __name__=="__main__":main()
