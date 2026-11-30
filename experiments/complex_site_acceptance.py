"""Large deterministic rich-content site: production crawl vs independent parser.

No external network. The fixture includes a multi-level catalog, multilingual
content, query variants, redirect cycles, sitemap-only pages, scoped directives,
and known deliberately broken SEO conditions. Results distinguish agreement
between parsers from assertion against the generator's explicit rule oracle.
"""
from __future__ import annotations
import argparse,gzip,hashlib,json,math,re,sys,time,unicodedata
from collections import Counter,defaultdict,deque
from dataclasses import dataclass
from pathlib import Path
from html import escape
from urllib.parse import urlsplit
from xml.sax.saxutils import escape as xml_escape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from crawler_cli import VERSION
from audit import audit_report
from findings import iter_results
from experiments.analytics_bench import peak_rss

SEED="https://complex-fixture.test/"
TOKEN="SeoAuditCrawler"
HTML={"content-type":"text/html; charset=utf-8"}
LOCALES=("en","ru","de","fr")
TEXT={
 "en":("Precision engineering","Materials and dimensions","The product specification explains the installation sequence, measured dimensions, expected lifetime and compatible replacement parts. Technical tables describe the configuration options, operating environment and maintenance schedule. The buyer can compare the published characteristics before choosing a suitable model."),
 "ru":("Инженерные решения","Материалы и размеры","Описание товара содержит параметры монтажа, технические размеры и условия эксплуатации. В таблице приведены совместимые детали, варианты комплектации, правила обслуживания и рекомендации по подбору. Покупатель может сопоставить характеристики, уточнить состав поставки и проверить соответствие своей задаче."),
 "de":("Technische Lösungen","Materialien und Abmessungen","Die Produktbeschreibung erläutert die Montage, Abmessungen und Betriebsbedingungen. Tabellen zeigen verfügbare Komponenten, Eigenschaften und Wartungsintervalle. Vor der Auswahl eines Modells lassen sich die technischen Angaben mit den Anforderungen vergleichen."),
 "fr":("Solutions techniques","Matériaux et dimensions","La fiche présente les caractéristiques techniques, les dimensions et les conditions d'installation. Les tableaux décrivent les composants compatibles, les possibilités de configuration et les opérations de maintenance. Le lecteur peut comparer les propriétés avant de choisir le modèle approprié."),
}
REDIRECT={301,302,303,307,308}

def url(path):return SEED+path.lstrip("/")
def anchor(target,label="Details"):return '<a href="'+escape(target,quote=True)+'">'+escape(label)+'</a>'
def html(body,head="",lang="en"):
    return ('<!doctype html><html lang="'+lang+'"><head><meta charset="utf-8">'+head+'</head><body>'+body+'</body></html>').encode("utf-8")
def truth(v):return "FAIL" if v else "PASS"
def meta_oracle(prefix,values):
    return {f"meta.{prefix}.missing":truth(not values),f"meta.{prefix}.empty":truth(any(not x.strip() for x in values)) if values else "NOT_APPLICABLE",
        f"meta.{prefix}.multiple":truth(len(values)>1) if values else "NOT_APPLICABLE"}

class Fixture:
    def __init__(self,n,blocked=True):
        self.n=n;self.groups=math.ceil(n/50)
        self.products={self.product(i):i for i in range(n)}
        self.hubs={url(l+"/"):l for l in LOCALES}
        self.categories={self.category(g,p):(g,p) for g in range(self.groups) for p in range(math.ceil(min(50,n-g*50)/10))}
        self.orphans={url(f"knowledge/archive/{i}/"):i for i in range(24)}
        self.aliases={url(f"legacy/{i}/"):i for i in range(12)}
        self.blocked={url(f"private/preview/{i}/") for i in range(8)} if blocked else set()
        self.maps={url("sitemap-index.xml"),url("sitemap-catalog.xml.gz"),url("sitemap-editorial.xml")}
        self.expected_pages={SEED,*self.hubs,*self.categories,*self.products,*self.orphans,*self.aliases,*self.blocked}
        self.expected_orphans=set(self.orphans)
    def category(self,g,p=0):
        path=f"{LOCALES[g%4]}/catalog/section-{g:03d}/"
        return url(path+(f"?page={p+1}" if p else ""))
    def product(self,i):
        g=i//50;path=f"{LOCALES[g%4]}/catalog/section-{g:03d}/product-{i:05d}/"
        # Distinct query ordering and encoding must survive normalization.
        if i%53==7:path+="?color=red&size=m"
        if i%53==8:path+="?size=m&color=red"
        return url(path)
    def map_body(self,items):
        return ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+
            "".join("<url><loc>"+xml_escape(x)+"</loc></url>" for x in items)+"</urlset>").encode()
    def get(self,u):
        if u==url("robots.txt"):
            return Response(200,("User-agent: *\nDisallow: /private/\nAllow: /private/public/\nSitemap: "+url("sitemap-index.xml")+"\n").encode(),{"content-type":"text/plain"}),{}
        if u==url("sitemap-index.xml"):
            b=('<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+
               "".join("<sitemap><loc>"+x+"</loc></sitemap>" for x in sorted(self.maps-{u}))+"</sitemapindex>").encode()
            return Response(200,b,{"content-type":"application/xml"}),{}
        if u==url("sitemap-catalog.xml.gz"):
            b=self.map_body(sorted({SEED,*self.hubs,*self.categories,*self.products}))
            return Response(200,gzip.compress(b,mtime=0),{"content-type":"application/gzip"}),{}
        if u==url("sitemap-editorial.xml"):
            return Response(200,self.map_body(sorted(self.orphans)),{"content-type":"application/xml"}),{}
        if u in self.blocked:raise AssertionError("robots-forbidden fixture URL fetched")
        if u in self.aliases:
            i=self.aliases[u]
            # Explicit redirect cycle and three-hop chain.
            dest=url(f"legacy/{(i+1)%2}/") if i<2 else url(f"legacy/{i+1}/") if i<5 else self.product(i)
            return Response(302 if i%2 else 301,headers={"location":dest}),{"redirect":dest}
        if u==SEED:
            body=("<header><h1>Multilingual technical library</h1></header><main>"+''.join(anchor(x,"Catalog "+l) for x,l in self.hubs.items())+
                "".join(anchor(x,"Legacy page") for x in sorted(self.aliases))+"".join(anchor(x,"Private preview") for x in sorted(self.blocked))+"</main>")
            return Response(200,html(body,"<title>Technical library</title>"),HTML),{}
        if u in self.hubs:
            l=self.hubs[u]
            body="<main><h1>"+TEXT[l][0]+"</h1>"+''.join(anchor(self.category(g),f"Section {g}") for g in range(self.groups) if LOCALES[g%4]==l)+"</main>"
            return Response(200,html(body,f"<title>{escape(TEXT[l][0])}</title>",l),HTML),{}
        if u in self.categories:
            g,p=self.categories[u];l=LOCALES[g%4]
            start=g*50+p*10;end=min(g*50+50,start+10,self.n)
            body="<nav>"+anchor(url(l+"/"),"Home")+"</nav><main><h1>"+TEXT[l][0]+f" {g}</h1><section>"+''.join(anchor(self.product(i),f"Product {i}") for i in range(start,end))+"</section><nav>"+''.join(anchor(self.category(g,j),str(j+1)) for j in range(math.ceil(min(50,self.n-g*50)/10)))+"</nav></main>"
            return Response(200,html(body,f"<title>Catalog {g} - {p}</title>",l),HTML),{}
        if u in self.orphans:
            return Response(200,html("<main><h1>Archived reference</h1><p>Independent sitemap entry with no incoming HTML link.</p></main>",f"<title>Archive {self.orphans[u]}</title>"),HTML),{"graph.orphan":"UNKNOWN" if self.blocked else "FAIL"}
        if u not in self.products:raise ValueError("unknown fixture address "+u)
        i=self.products[u];l=LOCALES[(i//50)%4]
        if i%97==0:return Response(404,b"Not found",{"content-type":"text/plain"}),{"http.page":"FAIL"}
        if i%131==0:return Response(410,b"Gone",{"content-type":"text/plain"}),{"http.page":"FAIL"}
        if i%127==0:
            dest=self.product((i+1)%self.n)
            return Response(301,headers={"location":dest}),{"redirect":dest}
        heading,section,para=TEXT[l]
        title=f"{heading} — {i:05d} & details"
        titles=[] if i%29==0 else [""] if i%31==0 else [title,title+" / variant"] if i%37==0 else [title]
        descriptions=[] if i%17==0 else [""] if i%41==0 else [f"{section}, configuration {i}.",f"Alternate text {i}."] if i%43==0 else [f"{section}, configuration {i} & specifications."]
        h1=[] if i%47==0 else [""] if i%59==0 else [title,title+" / additional"] if i%61==0 else [title]
        canonical=[] if i%19==0 else [u,self.product((i+1)%self.n)] if i%23==0 else [self.product((i-1)%self.n)] if i%11==0 else [u]
        noindex=i%71==0;scoped=i%73==0;header_noindex=i%79==0
        json_bad=i%67==0
        missing_alt=i%13==0
        head="".join("<title>"+escape(x)+"</title>" for x in titles)
        head+="".join('<meta name="description" content="'+escape(x,quote=True)+'">' for x in descriptions)
        head+="".join('<link rel="canonical" href="'+escape(x,quote=True)+'">' for x in canonical)
        if noindex:head+='<meta name="robots" content="noindex, follow">'
        if scoped:head+='<meta name="googlebot" content="noindex">'
        headers=dict(HTML)
        if header_noindex:headers["x-robots-tag"]="noindex"
        if i%83==0:headers["link"]='<'+self.product((i+2)%self.n)+'>; rel="canonical"'
        j='{"broken":' if json_bad else json.dumps({"@context":"https://schema.org","@type":"Product","name":title,"sku":str(i),"offers":{"@type":"Offer","price":i%100+10,"priceCurrency":"EUR"}},ensure_ascii=False).replace("<","\\u003c")
        head+='<script type="application/ld+json">'+j+'</script><meta property="og:title" content="'+escape(title,quote=True)+'"><link rel="alternate" hreflang="'+l+'" href="'+escape(u,quote=True)+'">'
        if i%89==0:head+='<link rel="alternate" hreflang="'+l+'" href="'+escape(self.product((i+1)%self.n),quote=True)+'">'
        # Long multilingual material, nested sections, FAQ, tables, responsive
        # media, navigation, hidden template content and inline scripts.
        sections=[]
        for k in range(6+(i%4)):
            sections.append(f"<section><h2>{escape(section)} {k+1}</h2><p>{escape(para)} <strong>{i}-{k}</strong> {escape(para)}</p><ul><li>{escape(section)} {i%997}</li><li>{escape(heading)} {k}</li></ul><table><tbody><tr><th>SKU</th><td>{i}-{k}</td></tr><tr><th>Dimensions</th><td>{10+i%31} × {20+k}</td></tr></tbody></table></section>")
        image='<img src="/media/product.jpg" width="800" height="600"'+('' if missing_alt else ' alt="'+escape(title,quote=True)+'"')+'><img src="/media/icon.png" alt="" width="24" height="24">'
        links=anchor(self.category(i//50,(i%50)//10),"Category")+anchor(self.product((i+7)%self.n),"Related")+anchor(self.product((i+7)%self.n),"Related again")
        body="<header>"+anchor(url(l+"/"),"Home")+"</header><main><article>"+"".join("<h1>"+escape(x)+"</h1>" for x in h1)+image+"".join(sections)+"<section>"+links+"</section><template><h1>Not active</h1><p>Template content</p></template><div hidden>Hidden fixture words</div></article></main><footer>Documentation</footer>"
        oracle={}
        oracle.update(meta_oracle("title",titles));oracle.update(meta_oracle("description",descriptions));oracle.update(meta_oracle("h1",h1))
        oracle.update({"http.page":"PASS","index.noindex":truth(noindex or header_noindex),"canonical.missing":truth(not canonical and "link" not in headers),
                       "canonical.invalid":"PASS","canonical.conflict":truth(len(set(canonical+([self.product((i+2)%self.n)] if "link" in headers else [])))>1),
                       "image.alt":truth(missing_alt),"markup.jsonld":truth(json_bad),"markup.hreflang.conflict":truth(i%89==0)})
        for agent in ("googlebot","bingbot","yandex","yandexbot"):
            oracle["index.noindex@"+agent]="NOT_APPLICABLE" if noindex or header_noindex else truth(scoped and agent=="googlebot")
        return Response(200,html(body,head,l),headers),oracle

def independent(fixture):
    # Genuine independent lxml HTML/XML and Protego parsing; no SEOSled
    # resolver/parser calls in this traversal or extraction.
    from scrapy.http import HtmlResponse
    from experiments.scrapy_public_reference import extraction
    from protego import Protego
    from lxml import etree
    robot,_=fixture.get(url("robots.txt"));policy=Protego.parse(robot.body.decode())
    queue=deque([("page",SEED),("sitemap",url("sitemap-index.xml"))]);seen=set(queue)
    rows=[];edges=Counter();membership=set();redirects={};oracle={};body_bytes=0;maps=set()
    def enqueue(kind,target):
        if not target or not target.startswith(SEED):return
        k=(kind,target)
        if k not in seen:seen.add(k);queue.append(k)
    while queue:
        kind,u=queue.popleft()
        if not policy.can_fetch(u,TOKEN):
            if kind=="page":rows.append({"address":u,"state":"robots","statuscode":None,"content":""})
            continue
        response,expected=fixture.get(u);oracle[u]=expected;body_bytes+=len(response.body)
        if kind=="sitemap":
            maps.add(u);body=gzip.decompress(response.body) if response.body.startswith(b"\x1f\x8b") else response.body
            tree=etree.fromstring(body,parser=etree.XMLParser(resolve_entities=False,no_network=True))
            index=etree.QName(tree).localname=="sitemapindex"
            for v in tree.xpath("./*/*[local-name()='loc']/text()"):
                enqueue("sitemap" if index else "page",v)
                if not index:membership.add(v)
            continue
        r=HtmlResponse(url=u,status=response.status,body=response.body,headers=response.headers)
        row,details=extraction(r);row.update(state="observed",independent_fields=details);rows.append(row)
        if response.status in REDIRECT:
            dest=row.get("redirecturl")
            if dest:redirects[u]=dest;enqueue("page",dest)
        elif response.status==200 and details["links"] is not None:
            # Independently extract visible-template content for this fixture.
            # General CSS/HTML5 visibility is deliberately not claimed.
            excluded={"head","title","script","style","template","noscript","svg","math","iframe","nav","header","footer","aside"}
            # For the generated markup, block boxes and table cells separate
            # text, while adjacent inline anchors do not create whitespace.
            # Verified against independent Chromium innerText on five cases.
            blocks={"main","article","section","div","p","h1","h2","ul","li","table","tbody","tr","th","td","br"}
            def pieces(node):
                tag=node.tag if isinstance(node.tag,str) else ""
                if tag in excluded or "hidden" in node.attrib:return ""
                values=[node.text or ""]
                for child in node:
                    block=child.tag in blocks
                    if block:values.append(" ")
                    values.append(pieces(child))
                    if block:values.append(" ")
                    values.append(child.tail or "")
                return "".join(values)
            content_words=0
            for source in ("main","article","body"):
                text=unicodedata.normalize("NFKC"," ".join(pieces(x.root) for x in r.xpath("//"+source))).casefold()
                content_words=len(re.findall(r"[^\W_]+(?:[?'\-][^\W_]+)*",text,re.UNICODE))
                if content_words:break
            images=r.xpath("//img[not(ancestor::template or ancestor::svg)]")
            details["h2_count"]=len(r.xpath("//h2[not(ancestor::template or ancestor::svg)]"))
            details["image_count"]=len(images)
            details["image_alt_missing"]=sum("alt" not in x.attrib for x in images)
            details["content_words"]=content_words
            for target in details["links"]:
                if target.startswith(SEED):edges[(u,target)]+=1;enqueue("page",target)
            for target in (details["html_canonicals"] or [])+(details["http_canonicals"] or []):enqueue("page",target)
    return rows,edges,membership,redirects,oracle,maps,body_bytes

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--products",type=int,default=10000);p.add_argument("--output",type=Path,required=True);p.add_argument("--no-blocked-links",action="store_true")
    a=p.parse_args()
    if not 200<=a.products<=20000:p.error("fixture bounds 200..20000")
    a.output.mkdir(parents=True,exist_ok=False)
    fixture=Fixture(a.products,blocked=not a.no_blocked_links)
    start=time.monotonic();rows,ext_edges,members,redirects,oracle,maps,bytes_=independent(fixture)
    independent_seconds=time.monotonic()-start
    print(json.dumps({"stage":"independent","pages":len(rows),"links":sum(ext_edges.values()),"bytes":bytes_,"seconds":round(independent_seconds,3)}),flush=True)
    assert {r["address"] for r in rows}==fixture.expected_pages
    profile=Profile(SEED,product_token=TOKEN,mode="spider",request_interval=0,lease_seconds=90,max_attempts=1,
        max_discovered=len(fixture.expected_pages)+20,resources=False,probe_sitemap=False,canonical_targets=True)
    calls=Counter();start=time.monotonic()
    def fetch(c,**kw):
        calls[c.url]+=1
        return fixture.get(c.url)[0]
    with Crawl(Path(":memory:"),profile) as crawl:
        result=run_crawl(crawl,fetch,max_requests=len(fixture.expected_pages)+20,deadline=time.monotonic()+900)
        report=crawl.report()
        assert crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    report.update(crawler_version=VERSION,rendering="static_html")
    local={r["url"]:r for r in report["tasks"] if r["kind"]=="page"}
    print(json.dumps({"stage":"production_crawl","pages":len(local),"complete":report["complete"],"attempts":result.network_attempts,"seconds":round(time.monotonic()-start,3),"stop_reason":result.stop_reason}),flush=True)
    from experiments.same_response_review import review
    from experiments.large_public_catalog import bfs
    compare=review(report,{"rows":rows},list(sorted(fixture.expected_pages)))
    native_edges=Counter((e["source"],e["target"]) for e in report["links"] if e["source_kind"]=="page" and e["relation"]=="link" and e["in_scope"])
    native_redirects={(e["source"],e["target"]) for e in report["links"] if e["relation"]=="redirect" and e["source_kind"]=="page"}
    native_members={e["target"] for e in report["links"] if e["relation"]=="sitemap_entry" and e["source"] in maps and e["target"] in fixture.expected_pages}
    depth=bfs(SEED,set(ext_edges)|set(redirects.items()))
    t=time.monotonic();audit=audit_report(report,profile="deep")
    depth_diff=[x["url"] for x in audit["site"]["pages"] if x["depth"]!=depth.get(x["url"])]
    orphans=set(audit["site"]["sitemaps"]["unreachable_listed_candidates"] or [])
    content_counts=Counter();content_diffs=[]
    for row in rows:
        d=row.get("independent_fields") or {}
        if "content_words" not in d:continue
        c=local.get(row["address"],{}).get("observation",{}).get("content",{})
        for key,value in (("h2_count",c.get("h2",{}).get("count")),("image_count",c.get("images",{}).get("count")),("image_alt_missing",c.get("images",{}).get("alt_missing")),("content_words",c.get("text",{}).get("word_count"))):
            state="match" if value==d[key] else "different";content_counts[key+":"+state]+=1
            if state=="different" and len(content_diffs)<50:content_diffs.append({"url":row["address"],"field":key,"actual":value,"expected":d[key]})
    # Independent chain walk over the separately parsed Location edges.
    statuses={r["address"]:r.get("statuscode") for r in rows}
    def chain(u):
        order=[];seen=set()
        while True:
            if u in seen:return {"outcome":"loop","loop_at":u,"chain":order,"final_url":None,"final_http_status":None}
            code=statuses.get(u)
            if code is None:return {"outcome":"unobserved","chain":order,"final_url":None,"final_http_status":None}
            seen.add(u);order.append((u,code))
            if code not in REDIRECT:return {"outcome":"final_http","chain":order,"final_url":u,"final_http_status":code}
            u=redirects[u]
    chain_counts=Counter();chain_diffs=[]
    seen_chains=set()
    for g in audit["links"]["redirects"]:
        u=g["target"]
        if u in seen_chains:continue
        seen_chains.add(u);r=g["redirect"];expected=chain(u)
        actual={k:r.get(k) for k in expected if k!="chain"}
        actual["chain"]=[(x["url"],x["http_status"]) for x in r["chain"]]
        state="match" if actual==expected else "different";chain_counts[expected["outcome"]+":"+state]+=1
        if state=="different":chain_diffs.append({"url":u,"actual":actual,"expected":expected})
    rule_counts=Counter();rule_diffs=[];checked=set()
    for row in iter_results(report,audit):
        rid=row["rule_id"];u=row["url"]
        if rid=="index.noindex" and row["discriminator"]!="*":rid+="@"+row["discriminator"]
        expected=oracle.get(u,{}).get(rid)
        if expected is None:continue
        checked.add((u,rid));state="match" if expected==row["status"] else "different";rule_counts[rid+":"+state]+=1
        if state=="different" and len(rule_diffs)<100:rule_diffs.append({"url":u,"rule":rid,"expected":expected,"actual":row["status"]})
    expected_checks={(u,k) for u,v in oracle.items() for k in v if k!="redirect"}
    summary={"engine":VERSION,"fixture":"deterministic complex HTML; no network; actual SQLite in-memory crawl","products":a.products,"blocked_fixture_pages":len(fixture.blocked),"graph_status":audit["site"]["graph_status"],"requested_pages":len(fixture.expected_pages),"independent_pages":len(rows),"production_pages":len(local),"actual_http_attempts":result.network_attempts,"html_pages":report["html_pages"],"complete":report["complete"],"coverage":report["coverage"],"body_bytes":bytes_,"independent_seconds":round(independent_seconds,3),"analysis_seconds":round(time.monotonic()-t,3),
        "peak_rss":peak_rss(),"field_counts":compare["field_counts"],"all_value_counts":compare["all_value_counts"],"all_value_differences":compare["all_value_differences"][:100],"robots_agreement":compare["robots_agreement"],"independent_link_occurrences":sum(ext_edges.values()),"production_link_occurrences":sum(native_edges.values()),
        "different_link_pairs":sum(ext_edges[k]!=native_edges[k] for k in set(ext_edges)|set(native_edges)),"redirect_pairs_agree":native_redirects==set(redirects.items()),"redirect_pairs":len(redirects),"sitemap_urls_agree":native_members==members,"sitemap_members":len(members),"max_depth":max(depth.values()),"depth_differences":len(depth_diff),"depth_examples":depth_diff[:30],
        "orphan_candidates":len(orphans),"expected_orphans":len(fixture.expected_orphans),"orphans_match":orphans==fixture.expected_orphans,"url_population_agree":set(local)==fixture.expected_pages,
        "content_counts":dict(content_counts),"content_differences":content_diffs,"redirect_chain_counts":dict(chain_counts),"redirect_chain_differences":chain_diffs,"rule_checks":len(checked),"expected_rule_checks":len(expected_checks),"missing_rule_checks":len(expected_checks-checked),"rule_counts":dict(rule_counts),"rule_mismatch_count":sum(v for k,v in rule_counts.items() if k.endswith(":different")),"rule_mismatches":rule_diffs,"stop_reason":result.stop_reason}
    (a.output/"result.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=True),flush=True)

if __name__=="__main__":main()
