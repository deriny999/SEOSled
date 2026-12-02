"""Bounded actual local HTTP Spider + independent same-response comparison.

Only explicit catalogue URLs on the isolated synthetic WooCommerce lab
are admitted. Never change HttpTransport SSRF policy or send a request
to checkout/account/admin/actions or an external origin. The adapter
records a scope exclusion separately from actual HTTP. A limited crawl
must not be interpreted as a complete catalogue crawl.
"""
from __future__ import annotations
import argparse,hashlib,json,re,sys,time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit,urljoin,urldefrag
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from crawler import Crawl,Profile,Response,origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from crawl_status import progress_from_db
from experiments.woocommerce_playground_review import BASE,UA,get,store,dump,MAX_BODY
from experiments.woocommerce_scale_inventory import EXPECTED,locations
from experiments.wcxb_review import independent,FIELD_NAMES,digest
from experiments.specsqa_durable_review import projection
from url_resolution import normalize_retrieval_url

SEED=BASE+"/shop/"
MAP=re.compile(r"/wp-sitemap-(?:posts-(?:post|page|product)|taxonomies-(?:category|post_tag|product_cat|product_tag)|users)-[1-9][0-9]{0,2}\.xml")
CATEGORY=re.compile(r"/product-category/lab-dept-(?:[1-9]|10)(?:/lab-cat-(?:[1-9]|10)-[1-3])?/(?:page/[1-9][0-9]?/)?")
SHOP=re.compile(r"/shop/(?:page/[1-9][0-9]?/)?")
SORTS={"","orderby=price","orderby=price-desc","orderby=popularity","orderby=rating","orderby=date","orderby=menu_order"}
MAX_TOTAL=128*1024*1024
MAX_REQUESTS=220

def admitted(kind,url):
    if not isinstance(url,str) or origin(url)!=origin(BASE) or len(url)>4096:return False
    if any(c.isspace() or ord(c)<32 for c in url) or "\\" in url:return False
    u=urlsplit(url)
    if u.fragment or u.netloc!="127.0.0.1:19400":return False
    if kind=="robots":return u.path=="/robots.txt" and not u.query
    if kind=="sitemap":return not u.query and (u.path=="/wp-sitemap.xml" or bool(MAP.fullmatch(u.path)))
    if kind!="page":return False
    if url in EXPECTED:return True
    if u.path=="/":return u.query in ("","s=Lab+product+1&post_type=product")
    return (SHOP.fullmatch(u.path) is not None or CATEGORY.fullmatch(u.path) is not None) and u.query in SORTS

def http_root_key(target):
    """Independent HTTP empty-path representation (retain other spelling)."""
    u=urlsplit(target)
    if u.scheme in ("http","https") and u.netloc and not u.path:
        # HTTP sends "/" for an empty request path. Preserve a possible
        # explicit query delimiter, rather than using urlunsplit().
        head=f"{u.scheme}://{u.netloc}"
        if target.startswith(head):
            return head+"/"+target[len(head):]
    return target


def independent_targets(url,body,*,http_root=True):
    """Reference target multiset for ordinary HTML anchors in this lab."""
    from scrapy.http import HtmlResponse
    r=HtmlResponse(url=url,body=body,encoding="utf-8")
    base=r.xpath("//base[@href]/@href").get()
    effective=urljoin(url,base.strip()) if base is not None else url
    targets=[]
    for raw in r.xpath("//a[@href]/@href").getall():
        if any(ord(c)<32 or ord(c)==127 for c in raw):continue
        target=urldefrag(urljoin(effective,raw.strip()))[0]
        if origin(target)==origin(BASE):
            targets.append(http_root_key(target) if http_root else target)
    return Counter(targets)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live-local",action="store_true")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--pages",type=int,default=128,choices=(64,128,192))
    a=p.parse_args()
    if not a.live_local:p.error("explicit local synthetic lab required")
    out=a.output;out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    started=time.monotonic()
    rows=[];scope_excluded=[];refs={};maps={};calls=Counter();bytes_seen=0
    halted=None;actual_urls=set();statuses=Counter()
    profile=Profile(SEED,product_token="SeoAuditCrawler",request_interval=.1,
                    lease_seconds=60,max_attempts=1,max_discovered=10000,
                    max_pages=a.pages,resources=False,canonical_targets=False,
                    probe_sitemap=False,page_first=False)
    with httpx.Client(follow_redirects=False,trust_env=False,timeout=20) as client:
        def fetch(claim,**kw):
            nonlocal halted,bytes_seen
            calls[claim.kind]+=1
            if not admitted(claim.kind,claim.url):
                scope_excluded.append({"kind":claim.kind,"url":claim.url})
                return Response(None,error="lab_scope_excluded",retryable=False)
            if halted:raise AssertionError("request after halt")
            if len(rows)>=MAX_REQUESTS:raise AssertionError("actual request budget")
            if claim.url in actual_urls:raise AssertionError("duplicate fixture request")
            actual_urls.add(claim.url)
            try:
                response=get(client,claim.url)
            except (httpx.HTTPError,ValueError) as exc:
                halted="local_acquisition_error:"+type(exc).__name__
                return Response(None,error=halted,retryable=False)
            bytes_seen+=len(response.body)
            if bytes_seen>MAX_TOTAL:raise ValueError("total capture byte budget")
            store(out,claim.url,response,rows,claim.kind)
            statuses[(claim.kind,response.status)]+=1
            if response.status in (429,503) or response.status>=500:halted="local_http_"+str(response.status)
            if claim.kind=="sitemap" and response.status==200:
                maps[claim.url]=locations(response,claim.url)
            if (claim.kind=="page" and response.status==200
                    and response.header("content-type").lower().startswith("text/html")):
                value=independent(claim.url,response.body)
                refs[claim.url]={"fields":{k:digest(value[k]) for k in FIELD_NAMES},
                                 "targets":independent_targets(claim.url,response.body)}
                if len(refs)%16==0:print(json.dumps({"phase":"live_spider","html":len(refs),"http":len(rows),
                                                     "excluded":len(scope_excluded)}),flush=True)
            return response
        def stop():return "paused" if halted else None
        with Crawl(out/"crawl.sqlite",profile) as c:
            result=run_crawl(c,fetch,max_requests=MAX_REQUESTS,deadline=time.monotonic()+650,stop_requested=stop)
            progress=progress_from_db(c.db)
            report=c.report()
            integrity=c.db.execute("PRAGMA quick_check").fetchone()[0]
            fk=len(c.db.execute("PRAGMA foreign_key_check").fetchall())
            discovered={u for u, in c.db.execute("SELECT DISTINCT target FROM edge WHERE relation='sitemap_entry'")}
            queued={u for u, in c.db.execute("SELECT url FROM task WHERE kind='page' UNION SELECT url FROM deferred_task WHERE kind='page'")}
            native_links=Counter();field_counts=Counter();differences=[]
            for t in c.db.execute("SELECT id,url,observation FROM task WHERE kind='page' AND reason='html' AND state='done'"):
                url=t["url"]
                if url not in refs:raise ValueError("missing independent HTML receipt")
                edges=[dict(e) for e in c.db.execute("SELECT relation,raw,target,in_scope FROM edge WHERE source_id=? ORDER BY position",(t["id"],))]
                value=projection({"observation":json.loads(t["observation"])},edges)
                for k in FIELD_NAMES:
                    equal=digest(value[k])==refs[url]["fields"][k]
                    field_counts["same" if equal else "different"]+=1
                    if not equal:differences.append({"url":url,"field":k})
                left=Counter(e["target"] for e in edges if e["relation"]=="link" and e["in_scope"])
                right=refs[url]["targets"]
                native_links["pages"]+=1
                native_links["occurrences"]+=sum(left.values())
                native_links["reference_occurrences"]+=sum(right.values())
                native_links["same_pages" if left==right else "different_pages"]+=1
                if left!=right:
                    differences.append({"url":url,"field":"resolved_same_origin_targets","native_only":sum((left-right).values()),"reference_only":sum((right-left).values())})
    if integrity!="ok" or fk or progress["counts"]["leased"] or len(refs)!=native_links["pages"]:
        raise ValueError("incomplete stored comparison")
    dump(out/"manifest.json",{"origin":BASE,"responses":rows,"scope":"actual local synthetic lab Spider"})
    dump(out/"scope-excluded.json",scope_excluded)
    dump(out/"differences.json",differences)
    summary={"scope":"actual local bounded HTTP Spider via strict fixture adapter, no production private-IP policy change",
             "engine":VERSION,"page_budget":a.pages,"request_budget":MAX_REQUESTS,
             "fixture_invocations":sum(calls.values()),"actual_http_responses":len(rows),
             "scope_excluded":len(scope_excluded),"statuses":[{"kind":k,"status":s,"count":n} for (k,s),n in sorted(statuses.items())],
             "actual_html":len(refs),"actual_product_pages":len(set(refs)&EXPECTED),
             "sitemap_maps":len(maps),"sitemap_location_checks":sum(len(v[1]) for v in maps.values()),
             "product_sitemap_targets":len(EXPECTED&discovered),"product_queue_or_deferred":len(EXPECTED&queued),
             "field_checks":dict(field_counts),"resolved_same_origin_links":dict(native_links),
             "coverage":report["coverage"],"counts":progress["counts"],"complete":report["complete"],
             "stop":result.stop_reason,"halted":halted,"quick_check":integrity,"fk_errors":fk,
             "captured_bytes":bytes_seen,"seconds":round(time.monotonic()-started,3)}
    dump(out/"summary.json",summary)
    print(json.dumps(summary),flush=True)

if __name__=="__main__":main()
