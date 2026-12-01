"""Real Next.js app: sealed source + exact static build assets, isolated JS replay.

Capture only public build files of the authorized loopback storefront. Browser
execution is offline with sandbox enabled; do not fetch arbitrary dependencies,
change SSRF policy, interact with commerce, or infer live search-engine behavior.
"""
from __future__ import annotations
import argparse,hashlib,json,re,socket,sys,time
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit,quote
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response,origin
from crawl_runner import run_crawl
from crawler_cli import VERSION
from experiments.vendure_local_acceptance import manifest_check,CASES
from render_check import _browser_executable,_ASSET_TYPES
from url_resolution import normalize_retrieval_url

BASE="http://127.0.0.1:18766"
MAX_ASSETS=512
MAX_BODY=8*1024*1024
MAX_TOTAL=64*1024*1024
UA="SeoAuditCrawler/1.0-evaluation"
WAIT=1.2
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=True,indent=2),encoding="utf-8")
def require(ok,message):
    if not ok:raise ValueError(message)

def inventory(storefront):
    base=storefront.resolve()
    static=base/".next/static";public=base/"public"
    require(static.is_dir() and public.is_dir() and (base/".next/BUILD_ID").is_file(),"production build required")
    suffix_types={e:t for t,(extensions,_) in _ASSET_TYPES.items() for e in extensions}
    result={}
    for root,prefix in ((static,"/_next/static/"),(public,"/")):
        for p in sorted(root.rglob("*")):
            if p.suffix.lower() not in suffix_types or not p.is_file():continue
            require(not p.is_symlink() and root.resolve() in p.resolve().parents,"unsafe asset file")
            name=p.relative_to(root).as_posix()
            require(re.fullmatch(r"[A-Za-z0-9_./@-]+",name) and ".." not in name.split("/"),"unsafe asset name")
            require(p.stat().st_size<=MAX_BODY,"build asset too large")
            url=BASE+prefix+quote(name,safe="/@._-")
            require(url not in result,"duplicate build asset")
            result[url]=(p,suffix_types[p.suffix.lower()])
    require(0<len(result)<=MAX_ASSETS,"build asset count limit")
    require(sum(p.stat().st_size for p,_ in result.values())<=MAX_TOTAL,"build asset bytes limit")
    return result

def capture(storefront,out):
    import httpx
    files=inventory(storefront);out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    rows=[];total=0;started=time.monotonic()
    with httpx.Client(follow_redirects=False,trust_env=False,timeout=12) as client:
        for url,(file,kind) in files.items():
            require(time.monotonic()-started<=180,"capture time budget")
            client.cookies.clear()
            with client.stream("GET",url,headers={"User-Agent":UA,"Accept-Encoding":"identity"}) as r:
                require(str(r.url)==url and r.status_code==200,"asset HTTP status/identity")
                h={"content-type":r.headers.get_list("content-type")}
                mime=",".join(h["content-type"]).split(";",1)[0].lower().strip()
                require(mime in _ASSET_TYPES[kind][1],"unexpected asset MIME")
                b=bytearray()
                for chunk in r.iter_bytes(chunk_size=65536):
                    require(len(b)+len(chunk)<=MAX_BODY and total+len(b)+len(chunk)<=MAX_TOTAL,"asset capture bytes limit")
                    b.extend(chunk)
                    require(time.monotonic()-started<=180,"capture time budget")
            b=bytes(b);require(sha(b)==sha(file.read_bytes()),"served asset differs from build file")
            name=f"bodies/{len(rows):03d}.body";(out/name).write_bytes(b);total+=len(b)
            rows.append({"url":url,"kind":kind,"headers":h,"status":200,"body":name,"bytes":len(b),"sha256":sha(b)})
    m={"engine":VERSION,"origin":BASE,"build_id":(storefront/".next/BUILD_ID").read_text().strip(),"completed":True,
       "responses":rows,"bytes":total}
    dump(out/"manifest.json",m)
    print(json.dumps({"assets":len(rows),"kinds":dict(Counter(r["kind"] for r in rows)),"bytes":total,
          "manifest_sha256":sha((out/"manifest.json").read_bytes()),"seconds":round(time.monotonic()-started,3)}),flush=True)

def load_assets(root,expected):
    raw=(root/"manifest.json").read_bytes();require(sha(raw)==expected,"asset manifest hash mismatch")
    m=json.loads(raw);require(m["completed"] and m["origin"]==BASE and 0<len(m["responses"])<=MAX_ASSETS,"unexpected asset manifest")
    assets={};kinds={};total=0
    for r in m["responses"]:
        u=urlsplit(r["url"]);require(origin(r["url"])==origin(BASE) and not u.query and not u.fragment and r["url"] not in assets,"asset identity")
        p=(root/r["body"]).resolve();require(p.parent==(root/"bodies").resolve() and p.stat().st_size<=MAX_BODY,"asset path or size")
        b=p.read_bytes();require(len(b)==r["bytes"] and sha(b)==r["sha256"] and r["status"]==200,"asset hash/status")
        h={k:tuple(v) for k,v in r["headers"].items()};kind=r["kind"]
        require(kind in _ASSET_TYPES and ",".join(h["content-type"]).split(";",1)[0].lower().strip() in _ASSET_TYPES[kind][1],"asset MIME")
        assets[r["url"]]=Response(200,b,{k:", ".join(v) for k,v in h.items()},header_lines=h)
        kinds[r["url"]]=kind;total+=len(b)
        require(total<=MAX_TOTAL,"asset bytes limit")
    require(total==m["bytes"],"asset total")
    return assets,kinds

def select_pilot(rows):
    groups=defaultdict(list)
    for r in rows:
        path=urlsplit(r["url"]).path
        parts=path.strip("/").split("/")
        locale=parts[0]
        kind="home" if len(parts)==1 else "missing" if path.endswith("/product/nonexistent-seosled-fixture") else parts[1]
        if kind in {"home","product","collection","search","missing"}:groups[(locale,kind)].append(r)
    selected=[]
    for lang in ("en","de"):
        for kind in ("home","product","collection","search","missing"):
            group=sorted(groups[(lang,kind)],key=lambda r:r["url"])
            require(group,"pilot stratum missing")
            selected.append(group[len(group)//2])
    require(len({r["url"] for r in selected})==10,"pilot URL uniqueness")
    return selected

def select_scale(rows):
    groups=defaultdict(list)
    for row in rows:groups[(row["locale"],row["kind"])].append(row)
    require(set(groups)=={(lang,kind) for lang in ("en","de") for kind in CASES["scale"]["strata"]},
            "scale locale/stratum mismatch")
    selected={}
    for key,group in sorted(groups.items()):
        group=sorted(group,key=lambda r:r["url"])
        if key[1]=="product":
            require(len(group)==1054,"unexpected product stratum")
            group=[group[i*(len(group)-1)//16] for i in range(17)]
        selected[key]=group
    # Round robin: the first batch covers every route/locale stratum.
    result=[group[i] for i in range(max(map(len,selected.values())))
            for group in selected.values() if i<len(group)]
    require(len(result)==len({r["url"] for r in result})==200,"scale sample size/identity")
    require(Counter(r["locale"] for r in result)=={"en":100,"de":100},"locale balance")
    return result

def export_sample(corpus,out):
    verified=manifest_check(corpus.resolve(),"scale")
    raw=(corpus/"manifest.json").read_bytes()
    source=json.loads(raw);rows=select_scale(source["responses"])
    out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    (out/"source-manifest.json").write_bytes(raw)
    total=0
    for r in rows:
        b=(corpus/r["body"]).read_bytes()
        require(sha(b)==r["sha256"] and len(b)==r["bytes"],"selected source body changed")
        p=out/r["body"];require(p.parent==(out/"bodies") and not p.exists(),"sample body path")
        p.write_bytes(b);total+=len(b)
    sample={"source_manifest_sha256":verified["manifest_sha256"],"sample":len(rows),"bytes":total,"responses":rows}
    dump(out/"sample-manifest.json",sample)
    print(json.dumps({"sample":len(rows),"bytes":total,"strata":dict(Counter(r["kind"] for r in rows)),
          "sample_manifest_sha256":sha((out/"sample-manifest.json").read_bytes())}),flush=True)

def load_scale_sample(root,expected,batch):
    raw=(root/"source-manifest.json").read_bytes()
    require(sha(raw)==CASES["scale"]["sha"],"original manifest identity")
    m=json.loads(raw);expected_rows=select_scale(m["responses"])
    sample=(root/"sample-manifest.json").read_bytes()
    require(sha(sample)==expected,"sample manifest identity")
    subset=json.loads(sample)
    require(subset["source_manifest_sha256"]==CASES["scale"]["sha"] and subset["responses"]==expected_rows
            and subset["sample"]==200,"sample identity")
    total=0
    for r in expected_rows:
        p=(root/r["body"]).resolve()
        require(p.parent==(root/"bodies").resolve() and p.stat().st_size==r["bytes"] and r["bytes"]<=2*1024*1024,"sample body path/size")
        require(sha(p.read_bytes())==r["sha256"],"sample body hash")
        total+=r["bytes"]
    require(total==subset["bytes"],"sample bytes")
    require(type(batch) is int and 0<=batch<10,"batch index must be 0..9")
    return expected_rows[batch*20:(batch+1)*20]

def documents(root,case="pilot",sample_sha=None,batch=None):
    if case=="pilot":
        manifest_check(root.resolve(),"pilot")
        m=json.loads((root/"manifest.json").read_bytes())
        chosen=select_pilot(m["responses"])
    else:
        chosen=load_scale_sample(root,sample_sha,batch)
    result={}
    for r in chosen:
        b=(root/r["body"]).read_bytes()
        h={k:tuple(v) for k,v in r["headers"].items()}
        result[r["url"]]=Response(r["status"],b,{k:", ".join(v) for k,v in h.items()},header_lines=h)
    return result

PROJECT=r"""() => {
 const clean=s=>s.trim().replace(/\s+/g,' ');
 const texts=s=>[...document.querySelectorAll(s)].filter(n=>!n.closest('svg,template')).map(n=>clean(n.textContent));
 const metas=n=>[...document.querySelectorAll('meta[name]')].filter(x=>x.name.toLowerCase()===n).map(x=>x.content);
 const canon=[...document.querySelectorAll('link[rel]')].filter(n=>n.rel.toLowerCase().split(/\s+/).includes('canonical')).map(n=>[n.href,n.closest('head')?'head':'body']);
 // Observe a React client attachment as a positive hydration witness;
 // absence is not proof the application cannot hydrate.
 const nodes=[...document.querySelectorAll('main,header,button,a,input,div')].slice(0,300);
 const attached=nodes.some(n=>Object.keys(n).some(k=>k.startsWith('__reactFiber$')||k.startsWith('__reactProps$')));
 return {titles:texts('title'),h1:texts('h1'),descriptions:metas('description'),meta_robots:metas('robots'),
         canonicals:canon,anchors:[...document.querySelectorAll('a[href],area[href]')].filter(n=>!n.closest('svg,template')).map(n=>n.href),
         react_attached:attached};
}"""

def reference(docs,assets,kinds,out):
    from playwright.sync_api import sync_playwright
    result={};started=time.monotonic()
    with socket.socket() as dead:
        dead.bind(("127.0.0.1",0))
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True,
               proxy={"server":"http://127.0.0.1:"+str(dead.getsockname()[1]),"bypass":"<-loopback>"},
               args=["--disable-background-networking","--disable-component-update","--disable-sync","--disable-quic","--no-pings","--no-first-run","--host-resolver-rules=MAP * ~NOTFOUND","--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
            try:
                for url,document in docs.items():
                    context=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent=UA)
                    blocked=[];errors=[];served=[];row={}
                    try:
                        context.route_web_socket("**/*",lambda ws:ws.close())
                        page=context.new_page()
                        def route(rt):
                            q=rt.request;t=q.url
                            if q.method=="GET" and q.is_navigation_request() and q.frame==page.main_frame and t==url and not served:
                                v=document
                            elif q.method=="GET" and not q.is_navigation_request() and t in assets and q.resource_type==kinds[t]:
                                v=assets[t]
                            else:
                                blocked.append({"type":q.resource_type,"url":t[:4096]});rt.abort("blockedbyclient");return
                            served.append(t);rt.fulfill(status=v.status,headers=dict(v.headers),body=v.body)
                        context.route("**/*",route)
                        page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                        page.goto(url,wait_until="domcontentloaded",timeout=20000)
                        page.wait_for_timeout(int(WAIT*1000))
                        require(page.url==url and served.count(url)==1,"reference address not verified")
                        projection=page.evaluate(PROJECT)
                        row={"address_verified":True,"fields":projection,"blocked":blocked,"errors":errors,"served":len(served)}
                    except Exception as e:
                        row={"address_verified":False,"error":type(e).__name__,"blocked":blocked,"errors":errors}
                    finally:context.close()
                    result[url]=row
                    print(json.dumps({"stage":"reference","processed":len(result),"sample":len(docs),"react":row.get("fields",{}).get("react_attached"),"blocked":len(blocked),"errors":len(errors)}),flush=True)
            finally:browser.close()
    dump(out/"reference.json",result)
    return result,round(time.monotonic()-started,3)

def production(docs,assets,out):
    calls=Counter();missing=Counter();started=time.monotonic()
    def fetch(c,**kw):
        require(origin(c.url)==origin(BASE),"unexpected off-origin request")
        calls[c.kind]+=1
        if c.kind=="robots" and c.url==BASE+"/robots.txt":return Response(404)
        if c.kind=="page" and c.url in docs:return docs[c.url]
        if c.kind=="render_asset" and c.url in assets:return assets[c.url]
        if c.kind=="render_asset":
            missing[c.kind]+=1
            return Response(None,error="dependency_unavailable",failure_stage="local_dependency",retryable=False)
        raise AssertionError("unapproved fixture task")
    fetch.user_agent=UA
    profile=Profile(BASE,product_token="SeoAuditCrawler",mode="list",entry_urls=tuple(docs),
        rendering="javascript",render_strategy="full",render_timeout=45,render_wait=WAIT,
        render_max_requests=40,request_interval=0,lease_seconds=75,max_attempts=1,
        max_discovered=len(docs)+10,canonical_targets=False,resources=False,probe_sitemap=False)
    with Crawl(out/"crawl.sqlite",profile) as c:
        result=run_crawl(c,fetch,max_requests=len(docs)*42+10,deadline=time.monotonic()+900)
        report=c.report()
        require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok","SQLite integrity")
        require(not c.db.execute("PRAGMA foreign_key_check").fetchall(),"SQLite FK integrity")
    dump(out/"snapshot.json",report)
    require(result.stop_reason is None and calls["page"]==len(docs),"incomplete native invocation")
    return report,{"seconds":round(time.monotonic()-started,3),"attempts":result.network_attempts,
                   "calls":dict(calls),"unavailable_local_dependencies":dict(missing)}

def norm_url(url):
    return normalize_retrieval_url(url)
def links(items):
    return Counter(norm_url(t) for t in items if origin(t)==origin(BASE))
def canon_obs(d):
    return [(norm_url(v["target"]),v["placement"]) for v in d.get("canonical_evidence",[])
            if v.get("source")=="html" and v.get("target")]
def canon_ref(v):
    return [(norm_url(t),p) for t,p in v]
def norm_text(values):
    return [" ".join(v.split()) for v in values] if isinstance(values,list) else None

def compare(docs,ref,report):
    rows=[];fields=Counter();render=Counter();denied=Counter();blocked=Counter();source_placement=Counter();dom_placement=Counter()
    tasks={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    native_links=defaultdict(list)
    for e in report["links"]:
        if e["relation"]=="link" and e["source_kind"]=="page" and e["in_scope"]:
            native_links[e["source"]].append(e["target"])
    require(set(tasks)==set(docs),"native page set mismatch")
    for u in docs:
        obs=tasks[u]["observation"];info=obs.get("rendering",{});capture=info.get("capture",{})
        state=info.get("status","missing");render[state]+=1
        denied.update(e.get("reason","unknown") for e in info.get("denied",[]) or [])
        blocked.update(e.get("type","unknown") for e in info.get("blocked_resources",[]) or [])
        rr=ref[u];rf=rr.get("fields")
        valid=state in ("complete","partial") and capture.get("reason")=="captured" and capture.get("final_url")==u
        row={"url":u,"native_status":state,"reference_address_verified":rr["address_verified"],
             "native_address_verified":valid,"reference_react":rf.get("react_attached") if rf else None,
             "reference_blocked":len(rr["blocked"]),"reference_errors":len(rr["errors"])}
        if valid:
            source=canon_obs(info.get("initial",{}));dom=canon_obs(obs)
            for k,v in ((source_placement,source),(dom_placement,dom)):
                if not v:k["absent"]+=1
                for p in set(p for _,p in v):k[p]+=1
            row.update(source_canonicals=source,dom_canonicals=dom)
        if valid and rf and rr["address_verified"]:
            a={f:norm_text(obs.get(f)) for f in ("titles","h1","descriptions","meta_robots")}
            b={f:norm_text(rf.get(f)) for f in a}
            a["canonicals"]=canon_obs(obs);b["canonicals"]=canon_ref(rf["canonicals"])
            a["links"]=links(native_links[u]);b["links"]=links(rf["anchors"])
            matches={f:("unavailable" if a[f] is None or b[f] is None else "match" if a[f]==b[f] else "different") for f in a}
            fields.update(f+":"+v for f,v in matches.items())
            row["field_states"]=matches
        else:
            fields.update(f+":unavailable" for f in ("titles","h1","descriptions","meta_robots","canonicals","links"))
        rows.append(row)
    return rows,{"sample":len(docs),"render_status":dict(render),"reference_verified":sum(r["reference_address_verified"] for r in rows),
                 "native_verified":sum(r["native_address_verified"] for r in rows),"reference_react_witnesses":sum(r["reference_react"] is True for r in rows),
                 "reference_blocked_pages":sum(bool(r["reference_blocked"]) for r in rows),"reference_error_pages":sum(bool(r["reference_errors"]) for r in rows),
                 "field_counts":dict(fields),"source_canonical_placement":dict(source_placement),"dom_canonical_placement":dict(dom_placement),
                 "native_denied_reasons":dict(denied),"native_blocked_types":dict(blocked)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("capture","export-sample","review"))
    p.add_argument("--storefront",type=Path);p.add_argument("--assets",type=Path)
    p.add_argument("--asset-sha256");p.add_argument("--corpus",type=Path)
    p.add_argument("--case",choices=("pilot","scale"),default="pilot");p.add_argument("--sample-sha256");p.add_argument("--batch",type=int)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--live-local",action="store_true")
    a=p.parse_args()
    if a.mode=="capture":
        if not a.live_local or a.storefront is None:p.error("capture requires --live-local and --storefront")
        capture(a.storefront,a.output);return
    if a.mode=="export-sample":
        if a.corpus is None:p.error("export-sample requires sealed full corpus")
        export_sample(a.corpus,a.output);return
    if a.assets is None or a.corpus is None or not a.asset_sha256:p.error("review requires verified assets and corpus")
    if a.case=="scale" and (not a.sample_sha256 or a.batch is None):p.error("scale requires sample hash and batch")
    docs=documents(a.corpus,a.case,a.sample_sha256,a.batch);assets,kinds=load_assets(a.assets,a.asset_sha256)
    a.output.mkdir(parents=True,exist_ok=False)
    ref,elapsed=reference(docs,assets,kinds,a.output)
    report,timing=production(docs,assets,a.output)
    rows,summary=compare(docs,ref,report)
    summary.update(engine=VERSION,scope="actual Next.js JavaScript; isolated offline same saved documents and bounded static assets; partial observations not completeness",
                   asset_manifest_sha256=a.asset_sha256,case=a.case,batch=a.batch,sample_manifest_sha256=a.sample_sha256,
                   reference_seconds=elapsed,production=timing)
    dump(a.output/"rows.json",rows);dump(a.output/"summary.json",summary)
    print(json.dumps(summary,ensure_ascii=True),flush=True)
    print("summary_sha256",sha((a.output/"summary.json").read_bytes()),flush=True)
if __name__=="__main__":main()
