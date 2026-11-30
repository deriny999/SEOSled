"""Opt-in independent full public catalog discovery and immutable replay.

Fixed scraping sandbox, no client sites. Scrapy discovers HTML links on the
catalog origin, retains byte-verified responses. SEOSled then independently
discovers and audits those exact responses offline. No extra live requests
during replay. A missing corpus response is an incomplete comparison, not 404.
"""
from __future__ import annotations
import argparse,hashlib,json,os,re,sys,time
from pathlib import Path
from collections import Counter,defaultdict,deque
from urllib.parse import urlsplit,urljoin,urldefrag
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

SEED="https://books.toscrape.com/"
ROBOTS=SEED+"robots.txt"
AGENT="SeoAuditCrawler/1.0-evaluation"
TOKEN="SeoAuditCrawler"
MAX_PAGES=1500
MAX_BODY=2*1024*1024
MAX_CORPUS=256*1024*1024
INTERVAL=1.25

def sha(b):return hashlib.sha256(b).hexdigest()

def write_json(path,obj):
    tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(path)

def link(base,value):
    try:
        url=urldefrag(urljoin(base,value.strip()))[0]
        p=urlsplit(url)
        if p.scheme!="https" or p.netloc.lower()!="books.toscrape.com" or p.query or not p.path:return None
        if p.path in ("/","/index.html") or re.fullmatch(r"/catalogue/(?:[a-zA-Z0-9_\-]+/)*[a-zA-Z0-9_\-]+\.html",p.path):
            return url
    except (ValueError,AttributeError):pass
    return None

def bfs(seed,pairs):
    adjacency=defaultdict(set)
    for a,b in pairs:adjacency[a].add(b)
    queue=deque([seed]);depth={seed:0}
    while queue:
        a=queue.popleft()
        for b in adjacency[a]:
            if b not in depth:
                depth[b]=depth[a]+1;queue.append(b)
    return depth

def collect(root):
    import certifi
    os.environ.setdefault("SSL_CERT_FILE",certifi.where())
    import scrapy
    from scrapy.crawler import CrawlerProcess
    from protego import Protego
    from experiments.scrapy_public_reference import extraction,vals
    root.mkdir(parents=True,exist_ok=False)
    (root/"bodies").mkdir()
    class Catalog(scrapy.Spider):
        name="large_public_catalog"
        def __init__(self,**kw):
            super().__init__(**kw)
            self.queue=deque();self.seen={SEED};self.rows=[];self.raw=[];self.total=0;self.halt=None
            self.policy=None;self.started=time.monotonic();self.current=None;self.done=False
            self.excluded=set();self.skipped=[]
        def status(self,state="collecting"):
            write_json(root/"status.json",{"stage":state,"http_responses":len(self.raw),
                "pages_seen":len(self.seen),"queued":len(self.queue),"blocked":len(self.skipped),
                "excluded_links":len(self.excluded),"body_bytes":self.total,"halt":self.halt})
        def request(self,u,callback):
            assert u==ROBOTS or (link(SEED,u)==u and self.policy.can_fetch(u,TOKEN))
            self.current=u
            return scrapy.Request(u,callback=callback,errback=self.failed,dont_filter=True,
                meta={"handle_httpstatus_all":True,"dont_redirect":True,"dont_retry":True})
        async def start(self):
            self.status()
            yield self.request(ROBOTS,self.robots)
        def retain(self,r,kind):
            if r.url!=self.current or len(r.body)>MAX_BODY:
                raise ValueError("response address or size mismatch")
            if self.total+len(r.body)>MAX_CORPUS:
                raise ValueError("corpus byte budget")
            self.total+=len(r.body)
            name=f"bodies/{len(self.raw):04d}.body"
            (root/name).write_bytes(r.body)
            record={"url":r.url,"kind":kind,"http_status":r.status,"headers":{h:vals(r,h) for h in ("content-type","location","link","x-robots-tag","refresh") if vals(r,h)},
                    "body":name,"bytes":len(r.body),"sha256":sha(r.body)}
            self.raw.append(record)
            with (root/"responses.jsonl").open("a",encoding="utf-8") as f:f.write(json.dumps(record,ensure_ascii=False)+"\n")
        def robots(self,r):
            self.retain(r,"robots")
            if r.status==200:
                text=r.body.decode("utf-8-sig",errors="replace")
                if "html" in r.headers.get("Content-Type",b"").decode("latin-1").lower() or text.lstrip().lower().startswith(("<html","<!doctype html")):
                    self.halt="robots_not_text";return
                # This bounded catalog experiment has no sitemap collector.
                if re.search(r"(?im)^\s*sitemap\s*:",text):
                    self.halt="robots_sitemap_requires_explicit_scope";return
                self.policy=Protego.parse(text)
            elif r.status in (404,410):self.policy=Protego.parse("")
            else:self.halt="robots_unavailable";return
            self.queue.append(SEED)
            yield from self.next_page()
        def next_page(self):
            while self.queue:
                if time.monotonic()-self.started>3600:self.halt="time_budget";return
                if len(self.raw)-1>=MAX_PAGES:self.halt="page_budget";return
                u=self.queue.popleft()
                if not self.policy.can_fetch(u,TOKEN):
                    self.skipped.append(u);self.rows.append({"address":u,"state":"robots","statuscode":None,"content":""})
                    continue
                yield self.request(u,self.page);return
            self.done=True
        def page(self,r):
            self.retain(r,"page")
            row,details=extraction(r);row.update(state="observed",independent_fields=details)
            self.rows.append(row)
            if r.status in (429,503):self.halt="rate_or_outage";return
            if r.status!=200:self.halt="unexpected_http_status";return
            if details["links"] is None:self.halt="non_html";return
            images=r.xpath("//img[not(ancestor::template or ancestor::svg)]")
            details["h2_count"]=len(r.xpath("//h2[not(ancestor::template or ancestor::svg)]"))
            details["image_count"]=len(images)
            details["image_alt_missing"]=sum("alt" not in image.attrib for image in images)
            for raw in details["links"]:
                u=link(r.url,raw)
                if u is None:
                    try:
                        if urlsplit(raw).hostname=="books.toscrape.com":self.excluded.add(raw)
                    except ValueError:pass
                    continue
                if u not in self.seen:
                    if len(self.seen)>=MAX_PAGES:self.halt="discovery_budget";return
                    self.seen.add(u);self.queue.append(u)
            if len(self.raw)%25==0:self.status()
            yield from self.next_page()
        def failed(self,failure):
            self.halt="transport_"+failure.type.__name__
        def closed(self,reason):
            result={"engine":scrapy.__version__,"seed":SEED,"user_agent":AGENT,"robots_agent":TOKEN,
                    "scope":"same-origin catalog HTML; no query, no assets, no redirects",
                    "completed":self.done and not self.halt and not self.excluded,
                    "halt":self.halt,"finish_reason":reason,"seconds":round(time.monotonic()-self.started,3),
                    "rows":self.rows,"raw":self.raw,"excluded_same_origin_links":sorted(self.excluded),
                    "body_bytes":self.total}
            write_json(root/"independent.json",result);self.status("collected" if result["completed"] else "incomplete")
            print(json.dumps({"stage":"collected","complete":result["completed"],"pages":len(self.rows),"responses":len(self.raw),
                              "bytes":self.total,"halt":self.halt,"seconds":result["seconds"],"excluded":len(self.excluded)}),flush=True)
    settings={"USER_AGENT":AGENT,"ROBOTSTXT_OBEY":False,"CONCURRENT_REQUESTS":1,"CONCURRENT_REQUESTS_PER_DOMAIN":1,
        "DOWNLOAD_DELAY":INTERVAL,"DOWNLOAD_DELAY_JITTER":0,"DOWNLOAD_TIMEOUT":12,"DOWNLOAD_MAXSIZE":MAX_BODY,
        "DOWNLOAD_VERIFY_CERTIFICATES":True,"REDIRECT_ENABLED":False,"METAREFRESH_ENABLED":False,"RETRY_ENABLED":False,
        "COOKIES_ENABLED":False,"HTTPPROXY_ENABLED":False,"TELNETCONSOLE_ENABLED":False,"HTTPCACHE_ENABLED":False,
        "CLOSESPIDER_TIMEOUT":3630,"MEMUSAGE_ENABLED":False,"LOG_LEVEL":"WARNING","LOGSTATS_INTERVAL":0,"FEEDS":{}}
    p=CrawlerProcess(settings);p.crawl(Catalog);p.start()
    result=json.loads((root/"independent.json").read_text(encoding="utf-8"))
    if not result["completed"]:raise SystemExit(2)

def replay(root,out):
    from crawler import Crawl,Profile,Response
    from crawler_cli import VERSION
    from crawl_runner import run_crawl
    from audit import audit_report
    from experiments.same_response_review import review
    raw=json.loads((root/"independent.json").read_text(encoding="utf-8"))
    assert raw["completed"] and raw["seed"]==SEED
    out.mkdir(parents=True,exist_ok=False)
    corpus={}
    for r in raw["raw"]:
        p=(root/r["body"]).resolve()
        assert root.resolve() in p.parents
        body=p.read_bytes();assert len(body)==r["bytes"] and sha(body)==r["sha256"]
        assert r["url"] not in corpus
        headers={k:tuple(v) for k,v in r["headers"].items()}
        corpus[r["url"]]=Response(r["http_status"],body,{k:", ".join(v) for k,v in headers.items()},header_lines=headers)
    calls=[];start=time.monotonic()
    def fetch(c,**kw):
        if c.url not in corpus:raise ValueError("unobserved discovered URL: "+c.url)
        calls.append(c.url);return corpus[c.url]
    profile=Profile(SEED,product_token=TOKEN,mode="spider",request_interval=0,lease_seconds=90,max_attempts=1,
                    max_discovered=MAX_PAGES+10,resources=False,probe_sitemap=False,canonical_targets=False)
    with Crawl(out/"crawl.sqlite",profile) as crawl:
        result=run_crawl(crawl,fetch,max_requests=MAX_PAGES+10,deadline=time.monotonic()+600)
        report=crawl.report()
        assert crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    report.update(crawler_version=VERSION,rendering="static_html")
    write_json(out/"snapshot.json",report)
    urls=[r["address"] for r in raw["rows"]]
    independent=set(urls)
    observed={t["url"] for t in report["tasks"] if t["kind"]=="page"}
    ext_edges=Counter()
    for r in raw["rows"]:
        for target in (r.get("independent_fields") or {}).get("links") or []:
            if target in independent:ext_edges[(r["address"],target)]+=1
    native_edges=Counter((e["source"],e["target"]) for e in report["links"] if e["source_kind"]=="page" and e["relation"]=="link" and e["in_scope"] and e["target"] in independent)
    comparison=review(report,raw,urls)
    depths=bfs(SEED,ext_edges)
    audit=audit_report(report,profile="deep")
    depth_diff=[{"url":r["url"],"seosled":r["depth"],"independent":depths.get(r["url"])} for r in audit["site"]["pages"] if r["url"] in independent and r["depth"]!=depths.get(r["url"])]
    local={r["url"]:r for r in report["tasks"] if r["kind"]=="page"}
    content_counts=Counter();content_diffs=[]
    for row in raw["rows"]:
        independent_fields=row.get("independent_fields") or {}
        obs=local.get(row["address"],{}).get("observation") or {}
        if independent_fields.get("links") is None or not isinstance(obs.get("content"),dict):continue
        c=obs["content"]
        for field,a in (("h2_count",c.get("h2",{}).get("count")),("image_count",c.get("images",{}).get("count")),("image_alt_missing",c.get("images",{}).get("alt_missing"))):
            b=independent_fields.get(field)
            state="unavailable" if a is None or b is None else "match" if a==b else "different"
            content_counts[field+":"+state]+=1
            if state=="different":content_diffs.append({"url":row["address"],"field":field,"seosled":a,"independent":b})
    comparison.update(engine=VERSION,independent_engine="Scrapy "+raw["engine"],
        collection_seconds=raw["seconds"],offline_seconds=round(time.monotonic()-start,3),
        corpus_bytes=raw["body_bytes"],offline_responses=len(calls),corpus_population=len(independent),
        production_population=len(observed),only_seosled_urls=sorted(observed-independent),
        only_independent_urls=sorted(independent-observed),complete=report["complete"],stop_reason=result.stop_reason,
        depth_compared=len(observed&independent),depth_differences=depth_diff,
        independent_max_depth=max(depths.values()),independent_link_occurrences=sum(ext_edges.values()),
        production_link_occurrences=sum(native_edges.values()),
        differing_link_multiplicity_pairs=sum(ext_edges[k]!=native_edges[k] for k in set(ext_edges)|set(native_edges)),
        content_counts=dict(content_counts),content_differences=content_diffs,
        corpus_manifest_sha256=sha((root/"independent.json").read_bytes()))
    write_json(out/"comparison.json",comparison)
    print(json.dumps({k:v for k,v in comparison.items() if k not in ("rows","content_differences","depth_differences")},ensure_ascii=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("collect","replay"));p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path);p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if a.mode=="collect":
        if not a.live:p.error("collection needs explicit --live")
        collect(a.root.resolve())
    else:
        if a.output is None:p.error("replay needs --output")
        replay(a.root.resolve(),a.output.resolve())
if __name__=="__main__":main()
