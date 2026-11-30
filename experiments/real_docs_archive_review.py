"""Compare real published documentation HTML archives offline.

No archive executable, install hook, or network request is run. Only regular
HTML members are read, not extracted. Synthetic local responses exercise the
production List scheduler and parser; HTTP/robots/server behavior is not tested.
Depth is a separate projection of the archived HTML-link graph, not live depth.
"""
from __future__ import annotations
import argparse,hashlib,io,json,re,sys,tarfile,time,unicodedata,zipfile
from pathlib import Path
from collections import Counter,defaultdict,deque
from urllib.parse import quote,urljoin,urldefrag,urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response,MAX_DOCUMENT_BYTES
from crawl_runner import run_crawl
from crawler_cli import VERSION
from site_audit import _shortest_paths
from experiments.analytics_bench import peak_rss

MAX_ARCHIVE=40*1024*1024
MAX_MEMBER=16*1024*1024
MAX_TOTAL=256*1024*1024
MAX_PAGES=5000
HTML={"content-type":"text/html; charset=utf-8"}
BLOCK=set("address article blockquote br dd div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table td th tr ul".split())
SKIP=set("head title script style template noscript svg math iframe nav header footer aside".split())
HIDDEN=re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*(?:!important\s*)?(?:;|$)",re.I)
WORDS=re.compile(r"[^\W_]+(?:[’'\-][^\W_]+)*",re.UNICODE)

def sha(b):return hashlib.sha256(b).hexdigest()
def clean(s):return " ".join(s.split())
def write(p,data):
    with p.open("x",encoding="utf-8") as f:json.dump(data,f,ensure_ascii=False,indent=2)

def safe_name(path,prefix):
    path=path.removeprefix("./")
    if not path.startswith(prefix):return None
    name=path[len(prefix):]
    if not name.lower().endswith(".html"):return None
    parts=name.split("/")
    if not name or name.startswith("/") or "\\" in name or any(x in ("",".","..") for x in parts):raise ValueError("unsafe member")
    return name

def read_archive(path,kind):
    if path.stat().st_size>MAX_ARCHIVE:raise ValueError("archive byte limit")
    total=0;docs={}
    def add(name,body):
        nonlocal total
        if name in docs or len(body)>MAX_MEMBER or len(docs)>=MAX_PAGES:raise ValueError("member limit")
        total+=len(body)
        if total>MAX_TOTAL:raise ValueError("expanded archive budget")
        docs[name]=body
    if kind=="python":
        with zipfile.ZipFile(path) as z:
            for member in z.infolist():
                name=safe_name(member.filename,"python-3.14-docs-html/")
                if name is None or member.is_dir():continue
                if member.file_size>MAX_MEMBER:raise ValueError("member limit")
                add(name,z.read(member))
    elif kind in ("postgres","libstdcxx"):
        prefix="usr/share/doc/postgresql-doc-17/html/" if kind=="postgres" else "usr/share/doc/gcc-14-base/libstdc++/"
        raw=path.read_bytes()
        if not raw.startswith(b"!<arch>\n"):raise ValueError("not a deb")
        i=8;found=0
        while i<len(raw):
            h=raw[i:i+60]
            if len(h)!=60 or h[-2:]!=b"`\n":raise ValueError("invalid ar header")
            name=h[:16].decode("ascii").strip().rstrip("/")
            n=int(h[48:58]);i+=60
            if n<0 or i+n>len(raw):raise ValueError("invalid ar size")
            data=raw[i:i+n];i+=n+n%2
            if not name.startswith("data.tar"):continue
            found+=1
            with tarfile.open(fileobj=io.BytesIO(data),mode="r:*") as t:
                for member in t:
                    name=safe_name(member.name,prefix)
                    if name is None or not member.isfile():continue
                    if member.size>MAX_MEMBER:raise ValueError("member limit")
                    with t.extractfile(member) as stream:add(name,stream.read(MAX_MEMBER+1))
        if found!=1:raise ValueError("ambiguous deb archive")
    else:raise ValueError("unknown archive kind")
    if "index.html" not in docs or not docs:raise ValueError("no root index")
    return docs

def resolution(base,raw):
    try:
        v=urldefrag(urljoin(base,raw.strip()))[0]
        p=urlsplit(v)
        if p.scheme not in ("http","https") or not p.hostname or p.username is not None:return None
        return v
    except (ValueError,TypeError):return None

def words(response):
    # Match the documented main/article/body source projection, not CSS layout.
    # Independent lxml tree traversal preserves inline adjacency.
    def hidden(node):
        a=node.attrib
        return ("hidden" in a or "inert" in a or a.get("aria-hidden","").strip().lower()=="true" or bool(HIDDEN.search(a.get("style",""))))
    def tree(node):
        if not isinstance(node.tag,str) or node.tag in SKIP or hidden(node):return ""
        parts=[node.text or ""]
        for c in node:
            block=isinstance(c.tag,str) and c.tag in BLOCK and c.tag not in SKIP and not hidden(c)
            if block:parts.append(" ")
            parts.append(tree(c))
            if block:parts.append(" ")
            parts.append(c.tail or "")
        return "".join(parts)
    for source in ("main","article","body"):
        selected=[]
        for n in response.xpath("//"+source):
            x=n.root
            if any(a.tag in SKIP or hidden(a) for a in x.iterancestors() if isinstance(a.tag,str)):continue
            selected.append(tree(x))
        val=" ".join(unicodedata.normalize("NFKC"," ".join(selected)).casefold().split())
        count=sum(1 for _ in WORDS.finditer(val))
        if count:return source,count,sha(val.encode("utf-8"))
    return "none",0,None

def independent(u,body,inventory):
    from experiments.scrapy_public_reference import extraction
    from scrapy.http import HtmlResponse
    response=HtmlResponse(url=u,status=200,body=body,headers=HTML)
    row,d=extraction(response)
    base_tags=response.xpath("//head/base[@href]/@href").getall()
    base=resolution(u,base_tags[0]) if base_tags else u
    base=base or u
    links=Counter(v for raw in response.xpath("//a[@href]/@href").getall() if (v:=resolution(base,raw)) in inventory)
    h2=response.xpath("//h2[not(ancestor::script or ancestor::style or ancestor::template or ancestor::svg or ancestor::math)]")
    images=response.xpath("//img")
    d["h2_count"]=len(h2)
    d["image_count"]=len(images)
    d["image_alt_missing"]=sum("alt" not in x.attrib for x in images)
    src,count,digest=words(response);d.update(content_source=src,word_count=count,text_sha256=digest)
    return d,links

def depth(seed,edges):
    adjacent=defaultdict(set)
    for a,b in edges:adjacent[a].add(b)
    found={seed:0};q=deque([seed])
    while q:
        a=q.popleft()
        for b in adjacent[a]:
            if b not in found:found[b]=found[a]+1;q.append(b)
    return found

def run(path,kind,out):
    out.mkdir(parents=True,exist_ok=False)
    docs=read_archive(path,kind)
    seed="https://"+kind+"-archive.test/"
    urls={seed+quote(k,safe="/-._~"):v for k,v in docs.items()}
    assert len(urls)==len(docs)
    root=seed+"index.html"
    over={u for u,b in urls.items() if len(b)>MAX_DOCUMENT_BYTES}
    start=time.monotonic();fields={};edges=Counter()
    for u,b in sorted(urls.items()):
        if u in over:continue
        d,links=independent(u,b,urls)
        fields[u]=d
        edges.update({(u,v):n for v,n in links.items()})
    independent_seconds=time.monotonic()-start
    print(json.dumps({"stage":"independent","archive":kind,"members":len(urls),"comparable":len(fields),"oversized":len(over),"links":sum(edges.values()),"seconds":round(independent_seconds,3)}),flush=True)
    profile=Profile(root,product_token="SeoAuditCrawler",mode="list",entry_urls=tuple(sorted(urls)),rendering="static",
        resources=False,canonical_targets=False,probe_sitemap=False,request_interval=0,lease_seconds=90,max_attempts=1,max_discovered=len(urls)+20)
    calls=Counter();begin=time.monotonic()
    def fetch(c,**kw):
        calls[c.url]+=1
        if c.kind=="robots" and c.url==seed+"robots.txt":return Response(404)
        if c.kind!="page" or c.url not in urls:raise AssertionError("non-archive task: "+c.url)
        return Response(200,urls[c.url],HTML)
    with Crawl(Path(":memory:"),profile) as c:
        result=run_crawl(c,fetch,max_requests=len(urls)+20,deadline=time.monotonic()+900)
        report=c.report()
        assert c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    elapsed=time.monotonic()-begin
    assert not result.stop_reason
    local={r["url"]:r for r in report["tasks"] if r["kind"]=="page"}
    assert set(local)==set(urls)
    assert {u for u,r in local.items() if r["reason"]=="document_size_limit"}==over
    assert all(n==1 for n in calls.values())
    own_edges=Counter((e["source"],e["target"]) for e in report["links"] if e["source_kind"]=="page" and e["relation"]=="link" and e["target"] in urls)
    counts=Counter();diffs=[]
    def compare(u,f,a,b):
        state="unavailable" if a is None or b is None else "match" if a==b else "different"
        counts[f+":"+state]+=1
        if state=="different":diffs.append({"url":u,"field":f,"seosled":a,"independent":b})
    for u,d in fields.items():
        r=local[u];assert r["reason"]=="html" and r["state"]=="done"
        o=r["observation"];c=o.get("content") or {}
        for f in ("titles","descriptions","h1","meta_robots"):
            a=o.get(f);b=d.get(f)
            compare(u,f,[clean(x) for x in a] if isinstance(a,list) else None,[clean(x) for x in b] if isinstance(b,list) else None)
        a=[v["target"] for v in o.get("canonical_evidence",[]) if v.get("source")=="html" and v.get("applicable") is True]
        compare(u,"html_canonicals",a,d.get("html_canonicals"))
        for f,a in (("h2_count",c.get("h2",{}).get("count")),("image_count",c.get("images",{}).get("count")),("image_alt_missing",c.get("images",{}).get("alt_missing")),("word_count",c.get("text",{}).get("word_count")),("content_source",c.get("text",{}).get("source")),("text_sha256",c.get("text",{}).get("fingerprint_sha256"))):
            compare(u,f,a,d.get(f))
    native=defaultdict(set)
    for a,b in own_edges:native[a].add(b)
    left=_shortest_paths(root,native);right=depth(root,edges)
    depth_diff=[{"url":u,"seosled":left.get(u),"independent":right.get(u)} for u in sorted(set(left)|set(right)) if left.get(u)!=right.get(u)]
    link_diff=[{"source":a,"target":b,"seosled":own_edges[a,b],"independent":edges[a,b]} for a,b in sorted(set(edges)|set(own_edges)) if own_edges[a,b]!=edges[a,b]]
    summary={"engine":VERSION,"archive":kind,"archive_sha256":sha(path.read_bytes()),"scope":"real shipped HTML, artificial archive response envelope, offline List and archived graph projection only",
             "html_members":len(urls),"html_observed":len(fields),"source_bytes":sum(map(len,urls.values())),"size_limited":{u:len(urls[u]) for u in sorted(over)},
             "independent_seconds":round(independent_seconds,3),"production_seconds":round(elapsed,3),"process_peak_rss":peak_rss(),"offline_tasks":len(calls),
             "fields":dict(counts),"field_mismatches":len(diffs),"field_difference_examples":diffs[:40],
             "independent_internal_occurrences":sum(edges.values()),"production_internal_occurrences":sum(own_edges.values()),"link_mismatches":len(link_diff),
             "link_difference_examples":link_diff[:40],"archived_root_reachable":len(right),"max_depth":max(right.values()),"depth_mismatches":len(depth_diff),"depth_difference_examples":depth_diff[:30],
             "http_and_robots_not_compared":True,"live_depth_not_claimed":True}
    write(out/"differences.json",{"fields":diffs,"links":link_diff,"depth":depth_diff})
    write(out/"result.json",summary)
    print(json.dumps({k:v for k,v in summary.items() if not k.endswith("_examples")},ensure_ascii=True),flush=True)
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--archive",type=Path,required=True);p.add_argument("--kind",choices=("python","postgres","libstdcxx"),required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    run(a.archive.resolve(),a.kind,a.output.resolve())
if __name__=="__main__":main()
