"""Live-local sitemap and HTML sampling of the expanded synthetic Woo shop.

Only explicit loopback GET routes, no checkout/cart/action requests, no
external requests or production security policy changes.
"""
from __future__ import annotations
import argparse,hashlib,json,re,sys,time
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import sitemap_references,origin
from crawler_cli import VERSION
from experiments.wcxb_review import production,independent,FIELD_NAMES
from experiments.woocommerce_playground_review import BASE,get,store,dump,MAX_BODY

N=1050
EXPECTED={BASE+f"/product/lab-product-{i:04}/" for i in range(1,N+1)}
SITEMAP_INDEX=BASE+"/wp-sitemap.xml"
ALLOWED_MAP=re.compile(r"/wp-sitemap-(?:posts-product|taxonomies-product_cat)-[1-9][0-9]{0,2}\.xml")

def locations(response,url):
    if response.status!=200 or b"<!DOCTYPE" in response.body.upper() or b"\0" in response.body:
        raise ValueError("invalid local sitemap")
    root=ElementTree.fromstring(response.body)
    kind=root.tag.rsplit("}",1)[-1]
    if kind not in {"urlset","sitemapindex"}:raise ValueError("unknown sitemap type")
    child="url" if kind=="urlset" else "sitemap"
    independent=[x.findtext("{*}loc") for x in root if x.tag.rsplit("}",1)[-1]==child]
    native_kind,refs=sitemap_references(response.body,url)
    native=[x.target for x in refs if x.relation=="sitemap_entry"]
    if kind!=native_kind or native!=independent or any(not x or origin(x)!=origin(BASE) for x in native):
        raise ValueError("independent sitemap mismatch")
    return kind,native

def is_lab_category(url):
    if origin(url)!=origin(BASE):return False
    u=urlsplit(url)
    return (not u.query and not u.fragment and bool(re.fullmatch(
        r"/product-category/(?:lab-dept-[0-9]+(?:/lab-cat-[0-9]+-[0-9]+)?|uncategorized)/",u.path)))

def product_sample(products):
    # Stratify by simple/variable type and sequence; do not select from results.
    simple=sorted(p for p in products if int(urlsplit(p).path.rstrip("/").split("-")[-1])%10)
    var=sorted(set(products)-set(simple))
    return [group[i*(len(group)-1)//9] for group in (simple,var) for i in range(10)]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live-local",action="store_true")
    p.add_argument("--inventory-only",action="store_true")
    a=p.parse_args()
    if not a.live_local:p.error("explicit live-local lab acquisition required")
    out=a.output;out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    started=time.monotonic();rows=[];products=[];categories=[];checks=0;map_count=0
    with httpx.Client(follow_redirects=False,trust_env=False,timeout=25) as client:
        robot=get(client,BASE+"/robots.txt")
        store(out,BASE+"/robots.txt",robot,rows,"robots")
        if robot.status!=200 or SITEMAP_INDEX not in robot.body.decode("utf-8"):
            raise ValueError("expected sitemap declaration missing")
        response=get(client,SITEMAP_INDEX)
        store(out,SITEMAP_INDEX,response,rows,"sitemap")
        kind,links=locations(response,SITEMAP_INDEX)
        if kind!="sitemapindex":raise ValueError("expected sitemap index")
        checks+=len(links)
        maps=[u for u in links if ALLOWED_MAP.fullmatch(urlsplit(u).path) and not urlsplit(u).query]
        if not maps or len(maps)>10:raise ValueError("product sitemap inventory")
        for u in maps:
            response=get(client,u);store(out,u,response,rows,"sitemap")
            kind,locs=locations(response,u)
            if kind!="urlset":raise ValueError("expected URL set")
            checks+=len(locs);map_count+=1
            if "/wp-sitemap-posts-product-" in u:products.extend(locs)
            else:categories.extend(locs)
        if len(products)!=N or set(products)!=EXPECTED or len(set(categories))!=len(categories) or any(not is_lab_category(u) for u in categories):
            raise ValueError("unexpected catalogue population: "+str((len(products),len(set(products)),len(categories))))
        inventory={"products":len(products),"categories":len(categories),"maps":map_count,"sitemap_locations_checked":checks,
                   "products_sorted_sha256":hashlib.sha256("\n".join(sorted(products)).encode()).hexdigest()}
        print(json.dumps({"phase":"sitemap",**inventory}),flush=True)
        dump(out/"inventory.json",inventory)
        if not a.inventory_only:
            cat=sorted(categories)
            sample=[BASE+"/shop/",BASE+"/shop/page/2/",BASE+"/shop/?orderby=price",BASE+"/?s=Lab+product+1&post_type=product",
                    *product_sample(products),*cat[::max(1,len(cat)//10)]]
            if len(sample)>45 or len(set(sample))!=len(sample):raise ValueError("sample budget")
            comparison=[];diffs=Counter();statuses=Counter();field_checks=0
            for u in sample:
                r=get(client,u);store(out,u,r,rows,"page");statuses[r.status]+=1
                if r.status!=200 or not r.header("content-type").lower().startswith("text/html"):
                    comparison.append({"url":u,"status":r.status,"location":r.header("location")});continue
                o,native=production(u,r.body,MAX_BODY);ref=independent(u,r.body)
                different=[f for f in FIELD_NAMES if native[f]!=ref[f]]
                field_checks+=len(FIELD_NAMES);diffs.update(different)
                comparison.append({"url":u,"status":r.status,"different":different})
                if len(comparison)%10==0:print("sample",len(comparison),"of",len(sample),flush=True)
            dump(out/"comparison.json",comparison)
            inventory.update(sample=len(sample),statuses=dict(statuses),field_checks=field_checks,differences=dict(diffs))
    dump(out/"manifest.json",{"origin":BASE,"responses":rows,"scope":"live-local expanded WooCommerce lab"})
    summary={"scope":"actual generated local sitemap and bounded public HTML sample, no public origin requests",
             "engine":VERSION,**inventory,"requests":len(rows),"seconds":round(time.monotonic()-started,3)}
    dump(out/"summary.json",summary);print(json.dumps(summary),flush=True)

if __name__=="__main__":main()
