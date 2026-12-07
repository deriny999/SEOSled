"""Actual local React/Next.js listing interaction matrix and offline parser parity.
The 500 upstream-generated products are sample data, not a live merchant.
No requests to the public sandbox, external images, or any form submission.
"""
from __future__ import annotations
import argparse,json,sys,time,re,os,subprocess,socket
from pathlib import Path
from hashlib import sha256
from collections import Counter
from urllib.parse import urlsplit,urljoin
from contextlib import contextmanager
from dataclasses import asdict

UPSTREAM="db031e8d9f3560b8391e48e5df8321cd9194c692"
BODY_LIMIT=2*1024**2
ASSET_LIMIT=16*1024**2
def require(v,msg):
    if not v:raise ValueError(msg)
def digest(b):return sha256(b).hexdigest()
def write(p,v):
    with p.open("xb") as f:f.write(json.dumps(v,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode())
def git(source,*args):
    return subprocess.check_output(["git","-C",str(source),*args],text=True,encoding="utf-8").strip()
def local_config(name,text):
    if name=="next.config.ts":
        require("// Enable calling" in text,"upstream config anchor")
        return text[:text.index("// Enable calling")].rstrip()+"\n"
    if name=="src/app/layout.tsx":
        old="import { Geist, Geist_Mono } from 'next/font/google';\n"
        require(text.count(old)==1,"font import anchor")
        text=text.replace(old,"")
        i=text.index("const geistSans");j=text.index("export default function RootLayout",i)
        text=text[:i]+text[j:]
        old='className={`${geistSans.variable} ${geistMono.variable} antialiased`}'
        require(text.count(old)==1,"font class anchor")
        return text.replace(old,'className="antialiased"')
    raise ValueError("unreviewed local config")


def prepare(source):
    require(git(source,"rev-parse","HEAD")==UPSTREAM and not git(source,"status","--porcelain"),"fresh pinned upstream checkout")
    for name in ("next.config.ts","src/app/layout.tsx"):
        p=source/name
        p.write_text(local_config(name,p.read_text(encoding="utf-8")),encoding="utf-8",newline="\n")


def upstream_data(source):
    env=os.environ|{"TZ":"UTC","NEXT_TELEMETRY_DISABLED":"1"}
    require(git(source,"rev-parse","HEAD")==UPSTREAM,"upstream identity")
    require(set(git(source,"diff","--name-only").splitlines())=={"next.config.ts","src/app/layout.tsx"},"unexpected upstream edits")
    for name in ("next.config.ts","src/app/layout.tsx"):
        original=subprocess.check_output(["git","-C",str(source),"show","HEAD:"+name]).decode("utf-8").replace("\r\n","\n")
        require((source/name).read_text(encoding="utf-8")==local_config(name,original),"local configuration content mismatch")
    require(not git(source,"diff","--name-only","HEAD","--","src/data/products.ts","src/components/ProductList.tsx","src/components/ProductFilters.tsx","src/components/Pagination.tsx","src/components/ProdcutCard.tsx","package-lock.json"),"listing/data/lock modified")
    code="""import {products,getCategories} from './src/data/products.ts';
const c=new Intl.Collator('en-US');
const names=products.map(p=>({id:p.id,title:p.title})).sort((a,b)=>c.compare(a.title,b.title)).map(x=>x.id);
process.stdout.write(JSON.stringify({products,categories:getCategories(),nameOrder:names}));"""
    raw=subprocess.check_output(["node","--input-type=module","-e",code],cwd=source,env=env,timeout=20)
    data=json.loads(raw)
    require(len(data["products"])==500 and sorted(x["id"] for x in data["products"])==list(range(1,501)) and len(data["categories"])==15,"generated data")
    require(set(data["nameOrder"])==set(range(1,501)),"name ordering population")
    return data

def card_projection(product):
    return {"href":f"/product/{product['id']}","title":product["title"],"vendor":product["vendor"],
            "sku":product["sku"],"category":product["category"],"price":f"${product['price']:.2f}",
            "rating":str(product["rating"]).removesuffix(".0")}


def verify_cards(actual,ids,byid):
    require(actual==[card_projection(byid[i]) for i in ids],"ordered card values")


def plan(data):
    products=data["products"];cats=data["categories"];name_rank={i:n for n,i in enumerate(data["nameOrder"])}
    def expected(category,query,sort):
        q=query.lower()
        out=[p for p in products if (category=="all" or p["category"]==category) and (not q or any(q in s.lower() for s in (p["title"],p["vendor"],p["sku"],*p["tags"])))]
        if sort=="price-asc":out=sorted(out,key=lambda p:p["price"])
        if sort=="price-desc":out=sorted(out,key=lambda p:-p["price"])
        if sort=="rating":out=sorted(out,key=lambda p:-p["rating"])
        if sort=="name":out=sorted(out,key=lambda p:name_rank[p["id"]])
        return out
    cases=[]
    def add(kind,cat="all",q="",sort="default",page=1):
        items=expected(cat,q,sort)
        ids=[p["id"] for p in items[(page-1)*24:page*24]]
        require(1<=page<=max(1,(len(items)+23)//24),"page out of range")
        cases.append({"kind":kind,"category":cat,"query":q,"sort":sort,"page":page,"total":len(items),"ids":ids})
    for sort in ("default","price-asc","price-desc","rating","name"):
        for page in range(1,22):add("all_"+sort,sort=sort,page=page)
    for cat in cats:
        n=len(expected(cat,"","default"))
        for page in range(1,(n+23)//24+1):add("category",cat=cat,page=page)
    first=products[0]
    for q in (first["sku"].upper(),first["vendor"],first["tags"][0],first["title"],"NoResultSEOSledZ947"):
        add("search",q=q)
    add("combined",cat=first["category"],q=first["vendor"],sort="price-desc")
    add("combined_empty",cat=first["category"],q="NoResultSEOSledZ947")
    add("clear",sort="default")
    require(len(cases)<=180,"fixed interaction scope")
    return cases

@contextmanager
def server(source,log):
    # Reserve a new isolated loopback address; the child only binds loopback.
    with socket.socket() as s:s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    node=source/"node_modules/next/dist/bin/next"
    require(node.is_file() and (source/".next/BUILD_ID").is_file(),"production build missing")
    with log.open("xb") as f:
        proc=subprocess.Popen(["node",str(node),"start","-H","127.0.0.1","-p",str(port)],cwd=source,stdout=f,stderr=subprocess.STDOUT,env=os.environ|{"TZ":"UTC","NEXT_TELEMETRY_DISABLED":"1"},creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=="nt" else 0)
        try:
            import httpx
            with httpx.Client(timeout=8,trust_env=False,follow_redirects=False) as client:
                end=time.monotonic()+30
                while time.monotonic()<end:
                    require(proc.poll() is None,"local Next.js process exited")
                    try:
                        resp=client.get(base+"/",headers={"User-Agent":"SeoAuditCrawler/1.0-evaluation"})
                        if resp.status_code==200:break
                    except httpx.TransportError:pass
                    time.sleep(.25)
                else:raise ValueError("local Next.js did not start")
                yield base,client,resp
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)

def capture(source,out):
    from render_check import _browser_session
    from playwright.sync_api import expect
    data=upstream_data(source);cases=plan(data);byid={p["id"]:p for p in data["products"]}
    out.mkdir(parents=True,exist_ok=False);(out/"dom").mkdir()
    write(out/"data.json",data);write(out/"plan.json",cases)
    records=[];assets={};blocked=Counter();errors=[];err=None;local_gets=0;total_bytes=0
    started=time.monotonic()
    try:
        with server(source,out/"server.log") as (base,client,resp):
            url=base+"/";root=resp.content
            require(len(root)<=BODY_LIMIT,"source body limit")
            (out/"source.html").write_bytes(root);local_gets=1
            with _browser_session({"browser_executable":None}) as browser:
                ctx=browser.new_context(locale="en-US",timezone_id="UTC",viewport={"width":1440,"height":900},service_workers="block")
                def route(r):
                    nonlocal local_gets,total_bytes
                    u=r.request.url;p=urlsplit(u)
                    if r.request.method!="GET" or p.scheme!="http" or p.netloc!=urlsplit(base).netloc or (p.path!="/" and not p.path.startswith("/_next/static/") and p.path not in ("/favicon.ico","/favicon-32x32.png","/favicon-16x16.png","/apple-touch-icon.png","/site.webmanifest")) or p.query or p.fragment:
                        blocked[(r.request.resource_type,p.netloc or p.scheme)]+=1;r.abort("blockedbyclient");return
                    if p.path=="/":body=root;headers={"content-type":resp.headers["content-type"]};status=200
                    elif u in assets:body,headers,status=assets[u]
                    else:
                        require(local_gets<80,"local asset count")
                        with client.stream("GET",u) as v:
                            b=bytearray()
                            for chunk in v.iter_bytes(65536):
                                require(len(b)+len(chunk)<=ASSET_LIMIT and total_bytes+len(b)+len(chunk)<=64*1024**2,"local asset bytes")
                                b.extend(chunk)
                            body=bytes(b);headers={"content-type":v.headers.get("content-type","application/octet-stream")};status=v.status_code
                        assets[u]=(body,headers,status);local_gets+=1;total_bytes+=len(body)
                    r.fulfill(status=status,headers=headers,body=body)
                ctx.route("**/*",route);ctx.route_web_socket("**/*",lambda s:s.close())
                page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)[:240]))
                page.goto(url,wait_until="domcontentloaded")
                cards=page.locator("a.product-card")
                search=page.get_by_placeholder("Search products... (title, vendor, SKU)")
                combos=page.locator('[data-slot="select-trigger"]')
                expect(combos).to_have_count(2);expect(cards).to_have_count(24)
                # A real selection and reset prove React handlers are attached.
                labels={"default":"Default","price-asc":"Price: Low","price-desc":"Price: High","rating":"Top Rated","name":"A \u2192 Z"}
                def select(i,label):
                    combos.nth(i).click()
                    page.get_by_role("option",name=label,exact=True).click()
                prev={"category":"all","query":"","sort":"default","page":1}
                for i,case in enumerate(cases):
                    require(time.monotonic()-started<300,"interaction time budget")
                    # Page navigation is by buttons; all states retain the same retrieval URL.
                    if case["category"]!=prev["category"]:select(0,"All Categories" if case["category"]=="all" else case["category"]);prev["page"]=1
                    if case["query"]!=prev["query"]:search.fill(case["query"]);prev["page"]=1
                    if case["sort"]!=prev["sort"]:
                        # Upstream sort retains current page. Reset explicitly when
                        # starting a new all-products sorted sequence.
                        if prev["page"]!=1:
                            page.get_by_role("button",name="1",exact=True).click();prev["page"]=1
                        select(1,labels[case["sort"]])
                    if case["kind"]=="clear":
                        # Exercise the actual Clear filters button in addition
                        # to controlled filter changes.
                        search.fill("NoResultSEOSledZ947")
                        page.get_by_role("button",name="Clear filters",exact=True).click()
                        prev["page"]=1
                    if case["page"]!=prev["page"]:
                        page.get_by_role("button",name=str(case["page"]),exact=True).click()
                    expected=case["ids"]
                    page.wait_for_function("""ids=>Array.from(document.querySelectorAll('a.product-card')).map(e=>Number(e.getAttribute('href').split('/').at(-1))).join(',')===ids.join(',')""",arg=expected,timeout=6000)
                    expect(page.get_by_text(str(case["total"])+" results found",exact=True)).to_be_visible()
                    actual=cards.evaluate_all("""els=>els.map(e=>({href:e.getAttribute('href'),title:e.querySelector('.product-name').textContent,vendor:e.querySelector('.vendor').textContent,sku:e.querySelector('.sku').textContent,category:e.querySelector('.category').textContent,price:e.querySelector('.price').textContent,rating:e.querySelector('.rating').textContent}))""")
                    require(page.url==url and len(actual)==len(expected),"actual listing address/population")
                    verify_cards(actual,expected,byid)
                    if not expected:expect(page.get_by_text("No products found matching your criteria",exact=True)).to_be_visible()
                    raw=page.content().encode()
                    require(len(raw)<=BODY_LIMIT,"serialized DOM bound")
                    name=f"dom/{i:03d}.html";(out/name).write_bytes(raw)
                    records.append({"index":i,"case":case,"body":name,"sha256":digest(raw),"bytes":len(raw),"actual_cards":actual,"address":page.url})
                    prev={k:case[k] for k in ("category","query","sort","page")}
                    if (i+1)%20==0:print(json.dumps({"states":i+1,"planned":len(cases),"kind":case["kind"]}),flush=True)
                require(not errors,"JavaScript page errors")
                ctx.close()
    except Exception as e:err=type(e).__name__+": "+str(e)[:800]
    m={"schema":"agenty-local-listing-interaction-v1","upstream":UPSTREAM,"base":base if "base" in locals() else None,
       "source_sha256":digest(root) if "root" in locals() else None,"data_sha256":digest((out/"data.json").read_bytes()),"plan_sha256":digest((out/"plan.json").read_bytes()),
       "cases":records,"planned":len(cases),"completed":err is None and len(records)==len(cases),"error":err,"browser_errors":errors,
       "local_gets":local_gets,"asset_bytes":total_bytes,"blocked":[{"kind":k[0],"host":k[1],"count":v} for k,v in sorted(blocked.items())],
       "asset_hashes":[{"path":urlsplit(k).path,"status":v[2],"sha256":digest(v[0])} for k,v in sorted(assets.items())],
       "public_origin_requests":0,"seconds":round(time.monotonic()-started,4)}
    write(out/"manifest.json",m)
    print(json.dumps({k:v for k,v in m.items() if k not in ("cases","asset_hashes")}),flush=True)
    require(m["completed"],err)

def review(root,out):
    from crawler import Claim,Response,inspect_response,Profile,origin
    from crawler_cli import VERSION
    from scrapy.http import HtmlResponse
    from experiments.scrapy_public_reference import extraction
    from experiments.same_response_review import review as compare
    raw=(root/"manifest.json").read_bytes();m=json.loads(raw);data=json.loads((root/"data.json").read_bytes());cases=json.loads((root/"plan.json").read_bytes())
    require(m["completed"] and m["upstream"]==UPSTREAM and not m["browser_errors"] and m["public_origin_requests"]==0 and m["error"] is None,"capture admission")
    require(digest((root/"data.json").read_bytes())==m["data_sha256"] and digest((root/"plan.json").read_bytes())==m["plan_sha256"] and plan(data)==cases,"input identity")
    require(len(cases)==len(m["cases"])==m["planned"],"fixed population")
    url=m["base"]+"/";p=urlsplit(url);require(p.scheme=="http" and p.hostname=="127.0.0.1","local observed origin")
    profile=asdict(Profile(url,mode="list",entry_urls=(url,)))
    pattern=re.compile(re.escape(m["base"])+r"/product/([1-9][0-9]*)")
    def ids(links):return [int(v.group(1)) for u in links if (v:=pattern.fullmatch(u))]
    projections=[];totals=Counter();seen=Counter();kind_counts=Counter()
    def parse(body,expected,label):
        r=Response(200,body,{"content-type":"text/html; charset=utf-8"},header_lines={"content-type":("text/html; charset=utf-8",)})
        obs=inspect_response(Claim(1,"page",url,1,"local-interaction"),r)
        require(obs.state=="done" and obs.reason=="html","native HTML")
        row,fields=extraction(HtmlResponse(url=url,status=200,body=body,headers=dict(r.header_lines)))
        row.update(state="observed",independent_fields=fields)
        task={"url":url,"kind":"page","state":obs.state,"reason":obs.reason,"http_status":200,"observation":obs.data}
        edges=[{"source":url,"source_kind":"page","relation":e.relation,"target":e.target,"raw":e.raw,"in_scope":origin(e.target)==origin(url)} for e in obs.references]
        verdict=compare({"profile":profile,"rendering":"static_html","tasks":[task],"links":edges},{"rows":[row]},(url,))
        require(not verdict["all_value_differences"],"metadata parity "+label)
        native=[e["target"] for e in edges if e["relation"]=="link" and e["in_scope"]]
        ref=[u for u in fields["links"] if origin(u)==origin(url)]
        require(Counter(native)==Counter(ref),"internal link multiset "+label)
        require(ids(native)==ids(ref)==expected,"product link order "+label)
        return {"label":label,"fields":verdict["all_value_counts"],"link_occurrences":len(native),"products":expected,"body_sha256":digest(body)}
    initial=(root/"source.html").read_bytes();require(digest(initial)==m["source_sha256"],"source hash")
    source=parse(initial,cases[0]["ids"],"source")
    byid={x["id"]:x for x in data["products"]}
    require(len(byid)==500 and set(byid)==set(range(1,501)),"exact product reference population")
    for i,(r,c) in enumerate(zip(m["cases"],cases)):
        require(r["index"]==i and r["case"]==c and r["address"]==url,"case identity")
        path=(root/r["body"]).resolve();require(path.parent==(root/"dom").resolve(),"body path")
        body=path.read_bytes();require(len(body)==r["bytes"]<=BODY_LIMIT and digest(body)==r["sha256"],"DOM hash")
        verify_cards(r["actual_cards"],c["ids"],byid)
        row=parse(body,c["ids"],str(i));projections.append(row);kind_counts[c["kind"]]+=1
        totals.update(states=1,product_occurrences=len(c["ids"]),internal_link_occurrences=row["link_occurrences"],empty_states=not c["ids"])
        if c["kind"].startswith("all_"):seen.update({(c["kind"],id):1 for id in c["ids"]})
    require(len(seen)==2500 and all(n==1 for n in seen.values()),"all 500 IDs exactly once in each sort")
    result={"engine":VERSION,"upstream":UPSTREAM,"manifest_sha256":digest(raw),"states":len(cases),"distinct_retrieval_urls":1,"source":source,"totals":dict(totals),"kinds":dict(kind_counts),"sort_product_witnesses":len(seen),"projection_sha256":digest(json.dumps(projections,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()),"accepted_interaction_scope":True,"live_merchant":False,"network_replay":0}
    write(out,result);print(json.dumps(result),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("prepare","capture","review"));p.add_argument("--source",type=Path);p.add_argument("--root",type=Path);p.add_argument("--output",type=Path);a=p.parse_args()
    if a.mode=="prepare":prepare(a.source.resolve())
    elif a.mode=="capture":capture(a.source.resolve(),a.root.resolve())
    else:review(a.root.resolve(),a.output.resolve())
