"""WCXB diverse real HTML corpus: independent lxml vs SEOSled static parser.

Read only data members of a verified archive; no upstream code or archived
scripts executed. Archived snapshots are not HTTP observations or a site graph.
Duplicate URL observations remain separate. Raw text and URLs stay local.
"""
from __future__ import annotations
import argparse,gzip,hashlib,json,re,sys,time,zipfile
from pathlib import Path
from collections import Counter,defaultdict
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Response,inspect_response,MAX_DOCUMENT_BYTES,DOCUMENT_LIMITS,origin
from crawler_cli import VERSION
from experiments.real_docs_archive_review import clean,words
from experiments.analytics_bench import peak_rss

ARCHIVE_SHA="eedb0ea21f0d024b212a972ba9441a8edbe49a71114c51a1c2e03427355ca06d"
HTML={"content-type":"text/html; charset=utf-8"}
KINDS={"article","service","product","collection","forum","listing","documentation"}
MAX_BYTES=8*1024*1024
MAX_TOTAL=1024*1024*1024
FIELD_NAMES=("titles","descriptions","h1","meta_robots","html_canonical_raw","h2_count","image_count","image_alt_missing","word_count","content_source","text_sha256","raw_anchor_occurrences")

def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()

def sha_file(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

def items(path):
    if path.stat().st_size>512*1024*1024 or sha_file(path)!=ARCHIVE_SHA:
        raise ValueError("unexpected corpus archive")
    total=0
    with zipfile.ZipFile(path) as z:
        entries=[x for x in z.infolist() if re.fullmatch(r"web-content-extraction-benchmark-[a-f0-9]{40}/(?:dev|test)/html/[^/]+\.html\.gz",x.filename)]
        if len(entries)!=2008:raise ValueError("unexpected HTML inventory")
        seen=set()
        for item in sorted(entries,key=lambda x:x.filename):
            if item.filename in seen or item.file_size>MAX_BYTES:raise ValueError("ambiguous/large member")
            seen.add(item.filename)
            annotation=item.filename.replace("/html/","/ground-truth/").removesuffix(".html.gz")+".json"
            if z.getinfo(annotation).file_size>MAX_BYTES:raise ValueError("annotation too large")
            meta=json.loads(z.read(annotation))
            kind=meta.get("_internal",{}).get("page_type",{}).get("primary")
            if kind not in KINDS:raise ValueError("unknown annotation type")
            with z.open(item) as f:
                with gzip.GzipFile(fileobj=f) as stream:body=stream.read(MAX_BYTES+1)
            total+=len(body)
            if total>MAX_TOTAL:raise ValueError("corpus expansion limit")
            split=item.filename.split("/")[1]
            yield split,item.filename,kind,meta,body

def independent(u,body):
    from scrapy.http import HtmlResponse
    r=HtmlResponse(url=u,status=200,body=body,headers=HTML,encoding="utf-8")
    active="not(ancestor::template or ancestor::svg or ancestor::math)"
    def named(name,require_content=False):
        path="//meta["+active+" and translate(normalize-space(@name),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='"+name+"'"+(" and @content" if require_content else "")+"]"
        return [clean(x.attrib.get("content","")) for x in r.xpath(path)]
    def heading(node):
        def text(n):
            if not isinstance(n.tag,str) or n.tag in ("script","style","template"):return ""
            if n.tag=="br":return " "
            if n.tag=="img":return " "+n.attrib.get("alt","")+" "
            return (n.text or "")+"".join(text(c)+(c.tail or "") for c in n)
        return clean(text(node.root))
    titles=[clean("".join(x.root.itertext())) for x in r.xpath("//title["+active+"]")]
    canonical=[x.attrib["href"] for x in r.xpath("//head//link[@href and @rel and "+active+"]") if "canonical" in x.attrib["rel"].lower().split()]
    src,count,fp=words(r)
    images=r.xpath("//img")
    raw=Counter(r.xpath("//a[@href]/@href").getall())
    return {"titles":titles,"descriptions":named("description"),"h1":[heading(x) for x in r.xpath("//h1["+active+"]")],
            "meta_robots":named("robots",True),"html_canonical_raw":canonical,
            "h2_count":len(r.xpath("//h2[not(ancestor::script or ancestor::style or ancestor::template or ancestor::svg or ancestor::math)]")),
            "image_count":len(images),"image_alt_missing":sum("alt" not in x.attrib for x in images),
            "word_count":count,"content_source":src,"text_sha256":fp,"raw_anchor_occurrences":dict(raw)}

def production(u,body,limit):
    o=inspect_response(Claim(1,"page",u,1,"wcxb"),Response(200,body,HTML),max_document_bytes=limit)
    if o.state!="done" or o.reason!="html":return o,None
    d=o.data;c=d["content"]
    value={k:[clean(x) for x in d[k]] for k in ("titles","descriptions","h1","meta_robots")}
    value.update(html_canonical_raw=[x["raw"] for x in d["canonical_evidence"] if x["source"]=="html" and x["applicable"]],
        h2_count=c["h2"]["count"],image_count=c["images"]["count"],image_alt_missing=c["images"]["alt_missing"],
        word_count=c["text"]["word_count"],content_source=c["text"]["source"],text_sha256=c["text"]["fingerprint_sha256"],
        raw_anchor_occurrences=dict(Counter(x.raw for x in o.references if x.relation=="link")))
    return o,value

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--archive",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--limit-mib",type=int,choices=(2,4,8),default=8);p.add_argument("--split",choices=("all","dev","test"),default="all")
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    from lxml import etree
    import scrapy
    limit=a.limit_mib*1024*1024
    counts=Counter();by_kind=defaultdict(Counter);field_counts=defaultdict(Counter);diffs=Counter();urls=set();hosts=set();started=time.monotonic()
    parsed_urls=set();oversize_default=0;total=0
    records=a.output/"pages.jsonl"
    with records.open("x",encoding="utf-8") as log:
        for split,name,kind,m,b in items(a.archive):
            if a.split!="all" and a.split!=split:continue
            counts["members"]+=1;by_kind[kind]["members"]+=1;total+=len(b)
            oversized=len(b)>MAX_DOCUMENT_BYTES
            oversize_default+=oversized
            row={"member":name,"split":split,"kind":kind,"bytes":len(b),"sha256":hashlib.sha256(b).hexdigest(),"over_default":oversized}
            u=m.get("url")
            try:valid=isinstance(u,str) and origin(u) is not None and len(u)<=8192 and not any(ord(x)<32 for x in u)
            except ValueError:valid=False
            if not valid:
                counts["invalid_or_missing_url"]+=1;by_kind[kind]["invalid_or_missing_url"]+=1;row["state"]="no_url"
            elif len(b)>limit:
                counts["size_limited"]+=1;by_kind[kind]["size_limited"]+=1;row["state"]="size_limited";urls.add(u)
            else:
                urls.add(u);hosts.add(urlsplit(u).hostname)
                try:
                    o,left=production(u,b,limit)
                    if left is None:raise ValueError("parser outcome: "+o.reason)
                    right=independent(u,b)
                    counts["compared"]+=1;by_kind[kind]["compared"]+=1;parsed_urls.add(u)
                    row["state"]="compared";row["fields"]={}
                    different=[]
                    for f in FIELD_NAMES:
                        l,r=left[f],right[f]
                        # Two no-text fingerprints are not a meaningful text match.
                        state="unavailable" if l is None or r is None else "match" if l==r else "different"
                        field_counts[f][state]+=1;by_kind[kind][f+":"+state]+=1
                        row["fields"][f]={"state":state,"seosled_sha256":digest(l),"independent_sha256":digest(r)}
                        if state=="different":
                            different.append(f);diffs[f]+=1
                            if f in ("h2_count","image_count","image_alt_missing","word_count","content_source"):
                                row["fields"][f].update(seosled=l,independent=r)
                            elif isinstance(l,(list,dict)) and isinstance(r,(list,dict)):
                                row["fields"][f].update(seosled_count=len(l),independent_count=len(r))
                    if different:counts["pages_with_difference"]+=1;by_kind[kind]["pages_with_difference"]+=1
                    row["different"]=different
                    row["anchor_occurrences"]={"seosled":sum(left["raw_anchor_occurrences"].values()),"independent":sum(right["raw_anchor_occurrences"].values())}
                    # Ground truth main-content annotation has a different semantic
                    # contract; record sizes only, never call exact equality required.
                    text=m.get("ground_truth",{}).get("main_content")
                    if isinstance(text,str):row["annotated_whitespace_tokens"]=len(text.split())
                except Exception as exc:
                    counts["errors"]+=1;by_kind[kind]["errors"]+=1;row.update(state="error",error_type=type(exc).__name__)
            log.write(json.dumps(row,ensure_ascii=False)+"\n")
            if counts["members"]%100==0:
                log.flush();print(json.dumps({"members":counts["members"],"compared":counts["compared"],"errors":counts["errors"],"different_pages":counts["pages_with_difference"]}),flush=True)
    result={"scope":"same archived UTF-8 HTML bytes, independent static lxml tree; HTTP status, whole-site graph and JS execution not tested",
            "engine":VERSION,"scrapy":scrapy.__version__,"lxml":list(etree.LXML_VERSION),"archive_sha256":ARCHIVE_SHA,"split":a.split,
            "limit_mib":a.limit_mib,"counts":dict(counts),"unique_urls":len(urls),"unique_compared_urls":len(parsed_urls),"hosts":len(hosts),
            "oversize_default":oversize_default,"expanded_bytes":total,"fields":{k:dict(v) for k,v in field_counts.items()},
            "by_kind":{k:dict(v) for k,v in by_kind.items()},"elapsed":round(time.monotonic()-started,3),"peak_rss_bytes":peak_rss(),
            "note":"Differences require adjudication. All records use hashed field values; raw archived content remains local. Repeated URL snapshots are not unique pages."}
    (a.output/"result.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="by_kind"},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
