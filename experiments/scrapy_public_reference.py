"""Independent, bounded public test-site collector using Scrapy and lxml.

No imports from SEOSled. Explicit robots acquisition + Protego enforcement,
then a fixed, sequential list of public HTTPS URLs. No redirects, assets,
external requests, auth, cookies or retries. Raw HTTP observation bodies
(decompressed by Scrapy) are retained for same-response parser comparison.
"""
from __future__ import annotations
import argparse,hashlib,json,re,sys,time
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from collections import Counter
import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import IgnoreRequest
from protego import Protego
from requests.utils import parse_header_links
from lxml import etree

SEED="https://crawler-test.com/"
ROBOTS=SEED+"robots.txt"
USER_AGENT="SeoAuditCrawler/1.0-evaluation"
TOKEN="SeoAuditCrawler"
SAMPLE=Path(__file__).with_name("public_static_sample.txt")
LIMIT=2*1024*1024
HEADERS=("content-type","location","link","x-robots-tag","refresh")
REDIRECTS={301,302,303,307,308}

def sha(b):return hashlib.sha256(b).hexdigest()

def clean(value):return " ".join(value.split())

def resolve(base,href):
    if not isinstance(href,str) or not href.strip():return ""
    try:
        # Python 3.11 urljoin/urldefrag drops an explicitly empty query
        # when resolving a fragment. Preserve URI syntax independently of
        # the production resolver, as verified with Chromium anchors.
        reference=href.strip().split("#",1)[0]
        base=base.split("#",1)[0]
        if not reference:
            out=base
        elif reference.endswith("?") and reference.count("?")==1:
            # Explicit empty query overrides even a nonempty base query.
            out=urljoin(base.split("?",1)[0],reference[:-1]).split("?",1)[0]+"?"
        else:
            out=urljoin(base,reference).split("#",1)[0]
        p=urlsplit(out)
        if p.scheme not in ("https","http") or not p.hostname or p.username is not None:return None
        if p.path=="":
            # Avoid urlunsplit/geturl dropping a terminal '?' on older Python.
            path,sep,query=out.partition("?")
            out=path+"/"+sep+query
        return out
    except ValueError:return None

def resolve_hyperlink(base,href):
    # The caller selects elements with an explicit href attribute. Empty
    # references (including ordinary spaces) resolve against the effective
    # base, as independently confirmed in Chromium. Missing href is not
    # selected. Keep blank canonical and redirect Location handling unchanged.
    if isinstance(href,str) and not href.strip():
        if any(ord(c)<32 or ord(c)==127 for c in href):
            return None
        return resolve(base,base)
    return resolve(base,href)


def vals(response,header):
    return [v.decode("latin-1") for v in response.headers.getlist(header)]

def extraction(response):
    content=(vals(response,"content-type") or [""])[0]
    row={"address":response.url,"statuscode":response.status,"content":content,
         "redirecturl":None,"xrobotstag1":(vals(response,"x-robots-tag") or [""])[0]}
    details={"titles":None,"descriptions":None,"h1":None,"html_canonicals":None,
             "http_canonicals":None,"meta_robots":None,"x_robots_tag":vals(response,"x-robots-tag"),
             "links":None,"canonical_outside_head":None}
    if response.status in REDIRECTS:
        row["redirecturl"]=resolve(response.url,(vals(response,"location") or [""])[0])
    if response.status!=200 or content.split(";",1)[0].strip().lower() not in ("text/html","application/xhtml+xml"):
        return row,details
    # Parsel/lxml HTML extraction: independent tree and HTTP charset handling.
    doc=response.selector
    def strings(xpath):return [clean("".join(x.root.itertext())) for x in doc.xpath(xpath)]
    def meta(name):
        path="//meta[translate(normalize-space(@name),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='"+name+"']"
        return [x.attrib.get("content","") for x in doc.xpath(path)]
    titles=strings("//title[not(ancestor::template or ancestor::svg)]")
    descriptions=meta("description")
    h1=strings("//h1[not(ancestor::template or ancestor::svg)]")
    robots=meta("robots")
    bases=doc.xpath("//head/base[@href]/@href").getall()
    base=resolve(response.url,bases[0]) if bases else response.url
    base=base or response.url
    canon=[];outside=[]
    for link in doc.xpath("//link[@rel]"):
        if "canonical" not in link.attrib.get("rel","").lower().split():continue
        value=resolve(base,link.attrib.get("href",""))
        (canon if link.xpath("ancestor::head") else outside).append(value)
    http=[]
    for line in vals(response,"link"):
        # This fixture uses simple Link fields. Complex/malformed contexts
        # are deliberately withheld rather than inferred from a loose parser.
        if "anchor=" in line.lower() or not re.match(r"^\s*<[^>]*>\s*;",line):
            http=None;break
        for link in parse_header_links(line):
            rel=link.get("rel","").strip('"').lower().split()
            if "canonical" in rel:http.append(resolve(response.url,link.get("url")))
    hrefs=[]
    for item in doc.xpath("//a[@href and not(ancestor::template or ancestor::svg)]/@href | //area[@href and not(ancestor::template)]/@href").getall():
        value=resolve_hyperlink(base,item)
        if value:hrefs.append(value)
    details.update(titles=titles,descriptions=descriptions,h1=h1,html_canonicals=canon,
                   http_canonicals=http,meta_robots=robots,links=hrefs,canonical_outside_head=outside)
    row.update(title1=titles[0] if titles else "",metadescription1=descriptions[0] if descriptions else "",
               h11=h1[0] if h1 else "",metarobots1=robots[0] if robots else "",
               canonicallinkelement1=None if outside else canon[0] if canon else "",
               httpcanonical1=None if http is None else http[0] if http else "")
    return row,details

class PublicFixture(scrapy.Spider):
    name="independent_public_fixture"
    def __init__(self,urls,output,**kw):
        super().__init__(**kw)
        self.urls=list(urls);self.output=output;self.index=0;self.rows=[];self.raw=[]
        self.policy=None;self.halt=None;self.started=time.monotonic();self.completed=False

    def request(self,url,callback):
        assert url==ROBOTS or (url in self.urls and self.policy is not None and self.policy.can_fetch(url,TOKEN))
        return scrapy.Request(url,callback=callback,errback=self.failed,dont_filter=True,
                              meta={"handle_httpstatus_all":True,"dont_redirect":True,"dont_retry":True})

    async def start(self):
        yield self.request(ROBOTS,self.parse_robots)

    def retain(self,response,kind):
        expected=ROBOTS if kind=="robots" else self.urls[self.index-1]
        if response.url!=expected or len(response.body)>LIMIT:raise ValueError("wrong address or body budget")
        name=f"{len(self.raw):02d}.body"
        (self.output/name).write_bytes(response.body)
        row={"kind":kind,"url":expected,"http_status":response.status,
             "headers":{h:vals(response,h) for h in HEADERS if vals(response,h)},
             "body":name,"sha256":sha(response.body),"bytes":len(response.body)}
        self.raw.append(row);return row

    def parse_robots(self,response):
        self.retain(response,"robots")
        if response.status==200:
            mime=(vals(response,"content-type") or [""])[0].lower()
            if "html" in mime or response.body.lstrip().lower().startswith((b"<!doctype html",b"<html")):
                self.halt="robots_not_text";return
            self.policy=Protego.parse(response.body.decode("utf-8-sig",errors="replace"))
        elif response.status in (404,410):
            self.policy=Protego.parse("")
        else:
            self.halt="robots_unavailable";return
        yield from self.next_page()

    def next_page(self):
        while self.index<len(self.urls):
            if time.monotonic()-self.started>180:
                self.halt="time_budget";return
            url=self.urls[self.index];self.index+=1
            if not self.policy.can_fetch(url,TOKEN):
                self.rows.append({"address":url,"state":"robots","statuscode":None,"content":""})
                continue
            yield self.request(url,self.parse_page)
            return
        self.completed=True

    def parse_page(self,response):
        self.retain(response,"page")
        row,fields=extraction(response)
        row["state"]="observed";row["independent_fields"]=fields
        self.rows.append(row)
        if response.status in (429,503):
            self.halt="rate_or_outage";return
        yield from self.next_page()

    def failed(self,failure):
        self.halt="transport_"+failure.type.__name__
        print("Transport failure:",repr(failure.value),flush=True)

    def closed(self,reason):
        result={"version":scrapy.__version__,"parser":"Parsel/lxml","lxml":etree.LXML_VERSION,
                "user_agent":USER_AGENT,"robots_agent":TOKEN,"robots_policy":"explicit Protego, fail closed",
                "seconds":round(time.monotonic()-self.started,3),"sample_sha256":sha(SAMPLE.read_bytes()),
                "finish_reason":reason,"completed":self.completed and not self.halt,
                "halt":self.halt,"rows":self.rows,"raw":self.raw,
                "network_responses":len(self.raw),"status_counts":dict(Counter(str(x.get("statuscode")) for x in self.rows))}
        (self.output/"independent.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
        print(json.dumps({k:v for k,v in result.items() if k not in ("raw","rows")},ensure_ascii=True),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live",action="store_true",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    urls=[s.strip() for s in SAMPLE.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    assert len(urls)==len(set(urls))==24 and all(u.startswith(SEED) and urlsplit(u).hostname=="crawler-test.com" for u in urls)
    a.output.mkdir(parents=True,exist_ok=False)
    settings={
        "USER_AGENT":USER_AGENT,"ROBOTSTXT_OBEY":False, # explicit fail-closed Protego gate above
        "CONCURRENT_REQUESTS":1,"CONCURRENT_REQUESTS_PER_DOMAIN":1,"DOWNLOAD_DELAY":1.25,
        "DOWNLOAD_DELAY_JITTER":0,"DOWNLOAD_TIMEOUT":12,"DOWNLOAD_MAXSIZE":LIMIT,
        "DOWNLOAD_VERIFY_CERTIFICATES":True,"REDIRECT_ENABLED":False,"METAREFRESH_ENABLED":False,
        "RETRY_ENABLED":False,"COOKIES_ENABLED":False,"HTTPPROXY_ENABLED":False,
        "TELNETCONSOLE_ENABLED":False,"HTTPCACHE_ENABLED":False,"CLOSESPIDER_TIMEOUT":195,
        "LOG_LEVEL":"WARNING","LOGSTATS_INTERVAL":0,"FEEDS":{},
    }
    process=CrawlerProcess(settings)
    process.crawl(PublicFixture,urls=urls,output=a.output)
    process.start()
    result=json.loads((a.output/"independent.json").read_text(encoding="utf-8"))
    if not result["completed"]:raise SystemExit(2)
if __name__=="__main__":main()
