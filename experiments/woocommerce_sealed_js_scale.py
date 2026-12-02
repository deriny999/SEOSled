"""Stratified WooCommerce browser comparison on previously captured HTTP bytes.

Offline isolated reference and native replay of the same sealed inputs.
Only two exact fallback-font assets may be acquired from the authorized
loopback lab; no arbitrary network, actions or runtime policy changes.
"""
from __future__ import annotations
import argparse,hashlib,json,sys,time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl,Profile,Response,origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from render_check import _ASSET_TYPES
from experiments.woocommerce_playground_review import BASE,UA,safe_static,get,store,dump,MAX_BODY
from experiments.vendure_browser_review import reference,norm_text,canon_obs,canon_ref
from url_resolution import normalize_retrieval_url
from experiments.woocommerce_live_spider_review import admitted

SOURCE_SHA="6a2fd03fe2fed5f292c0796252acef4852d35cd55fb8a31fef232eb0b92a1f56"
ASSET_SHA="a26b08519ac18323669f2980537efa51f8d7b99a55411691977347106b5e1bb7"
FONTS=tuple(BASE+"/wp-content/themes/storefront/assets/fonts/fa-solid-900."+suffix for suffix in ("woff","ttf"))

def sha(b):return hashlib.sha256(b).hexdigest()

def load(root,expected,kind):
    raw=(root/"manifest.json").read_bytes()
    if len(raw)>1024**2 or sha(raw)!=expected:raise ValueError("manifest identity")
    m=json.loads(raw)
    if m["origin"]!=BASE or len(m["responses"])>120:raise ValueError("manifest scope")
    rows={};total=0
    for r in m["responses"]:
        if r["kind"]!=kind:continue
        u=r["url"]
        if origin(u)!=origin(BASE) or u in rows or r["status"]!=200:raise ValueError("response identity")
        path=root/"bodies"/r["body"]
        if (path.is_symlink() or path.resolve().parent!=(root/"bodies").resolve()
                or path.stat().st_size>MAX_BODY):raise ValueError("body path")
        b=path.read_bytes();total+=len(b)
        if len(b)!=r["bytes"] or sha(b)!=r["sha256"] or total>64*1024**2:raise ValueError("body identity/budget")
        rows[u]=Response(200,b,r["headers"])
    return rows

def select(docs):
    listing=[];cats=[];simple=[];variable=[]
    for u in sorted(docs):
        p=urlsplit(u).path
        if p.startswith("/product/lab-product-"):
            i=int(p.rstrip("/").split("-")[-1]);(variable if i%10==0 else simple).append(u)
        elif p.startswith("/product-category/"):cats.append(u)
        else:listing.append(u)
    if len(listing)!=4 or len(cats)!=10 or len(simple)!=10 or len(variable)!=10:
        raise ValueError("unexpected route strata")
    def spread(rows,n):return [rows[i*(len(rows)-1)//(n-1)] for i in range(n)]
    chosen=[*listing,*spread(cats,6),*spread(simple,5),*spread(variable,5)]
    if len(set(chosen))!=20:raise ValueError("sample uniqueness")
    return {u:docs[u] for u in chosen}

def asset_kind(u,r):
    mime=r.header("content-type").split(";",1)[0].lower().strip()
    roles=[k for k,(_,mimes) in _ASSET_TYPES.items() if mime in mimes and safe_static(u,k)]
    if len(roles)!=1:raise ValueError("asset type/scope mismatch")
    return roles[0]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--assets",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live-local-fonts",action="store_true")
    a=p.parse_args()
    source=load(a.source,SOURCE_SHA,"page")
    if len(source)!=34 or any(not admitted("page",u) for u in source):
        raise ValueError("source catalogue identity")
    docs=select(source)
    robots=load(a.source,SOURCE_SHA,"robots")
    if set(robots)!={BASE+"/robots.txt"}:raise ValueError("robots identity")
    assets=load(a.assets,ASSET_SHA,"asset")
    if len(assets)!=34:raise ValueError("asset inventory")
    kinds={u:asset_kind(u,r) for u,r in assets.items()}
    out=a.output;out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    extra=[]
    if a.live_local_fonts:
        with httpx.Client(follow_redirects=False,trust_env=False,timeout=15) as client:
            for u in FONTS:
                if u in assets or not safe_static(u,"font"):raise ValueError("font acquisition scope")
                r=get(client,u)
                store(out,u,r,extra,"asset")
                if r.status==200:
                    if asset_kind(u,r)!="font":raise ValueError("font type")
                    assets[u]=r;kinds[u]="font"
    dump(out/"extra-assets.json",extra)
    t=time.monotonic()
    ref,reference_seconds=reference(docs,assets,kinds,out)
    print(json.dumps({"phase":"reference_done","verified":sum(r["address_verified"] for r in ref.values()),
                      "seconds":reference_seconds}),flush=True)
    calls=Counter();missing=Counter();page_calls=Counter()
    def fetch(c,**kw):
        if origin(c.url)!=origin(BASE):raise AssertionError("replay off-lab request")
        calls[c.kind]+=1
        if c.kind=="robots" and c.url in robots:return robots[c.url]
        if c.kind=="page" and c.url in docs:
            page_calls[c.url]+=1;return docs[c.url]
        if c.kind=="render_asset" and c.url in assets:return assets[c.url]
        if c.kind=="render_asset":
            missing[c.url]+=1
            return Response(None,error="dependency_unavailable",retryable=False)
        raise AssertionError("unapproved sealed replay task")
    fetch.user_agent=UA
    with Crawl(out/"crawl.sqlite",Profile(BASE,product_token="SeoAuditCrawler",mode="list",entry_urls=tuple(docs),
                 rendering="javascript",render_strategy="full",render_timeout=45,render_wait=1.2,
                 render_max_requests=70,request_interval=0,lease_seconds=75,max_attempts=1,
                 max_discovered=len(docs)+20,canonical_targets=False,resources=False,probe_sitemap=False)) as c:
        def progress(row):
            done=row["by_kind"].get("page",{}).get("done",0)
            if done and done%5==0 and done not in progress.seen:
                progress.seen.add(done);print(json.dumps({"phase":"native","done":done}),flush=True)
        progress.seen=set()
        result=run_crawl(c,fetch,max_requests=len(docs)*72+10,deadline=time.monotonic()+420,on_progress=progress)
        report=c.report()
        integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
        fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
    dump(out/"snapshot.json",report)
    if page_calls!=Counter(docs.keys()) or integrity!="ok" or fk or report["counts"]["leased"]:
        raise ValueError("native replay incomplete")
    fields=Counter();states=Counter();details=[]
    for task in report["tasks"]:
        if task["kind"]!="page":continue
        url=task["url"];d=task["observation"];info=d.get("rendering",{});cap=info.get("capture",{})
        states[info.get("status","missing")]+=1
        valid=(cap.get("reason")=="captured" and cap.get("final_url")==url and info.get("status") in ("complete","partial"))
        row={"url":url,"native_verified":valid,"reference_verified":ref[url]["address_verified"],"differences":[]}
        if valid and row["reference_verified"]:
            r=ref[url]["fields"]
            left={k:norm_text(d.get(k)) for k in ("titles","h1","descriptions","meta_robots")}
            right={k:norm_text(r.get(k)) for k in left}
            left["canonicals"]=canon_obs(d);right["canonicals"]=canon_ref(r["canonicals"])
            left["links"]=Counter(e["target"] for e in report["links"] if e["source"]==url and e["relation"]=="link" and e["in_scope"])
            right["links"]=Counter(normalize_retrieval_url(x) for x in r["anchors"] if origin(x)==origin(BASE))
            for k in left:
                equal=left[k]==right[k]
                fields["same" if equal else "different"]+=1
                if not equal:row["differences"].append(k)
        else:fields["unavailable"]+=6
        details.append(row)
    summary={"scope":"20 stratified actual local sealed source pages; independent offline Chromium and production isolated replay",
             "engine":VERSION,"source_manifest_sha256":SOURCE_SHA,"asset_manifest_sha256":ASSET_SHA,
             "pages":len(docs),"assets":len(assets),"extra_font_responses":len(extra),
             "extra_font_statuses":dict(Counter(r["status"] for r in extra)),
             "reference_verified":sum(r["reference_verified"] for r in details),
             "native_verified":sum(r["native_verified"] for r in details),"field_checks":dict(fields),
             "render_statuses":dict(states),"reference_blocked":sum(len(r["blocked"]) for r in ref.values()),
             "reference_errors":sum(len(r["errors"]) for r in ref.values()),"replay_missing":dict(missing),
             "replay_attempts":result.network_attempts,"stop":result.stop_reason,"quick_check":integrity,
             "fk_errors":fk,"seconds":round(time.monotonic()-t,3),"details":details}
    dump(out/"summary.json",summary);print(json.dumps({k:v for k,v in summary.items() if k!="details"}),flush=True)

if __name__=="__main__":main()
