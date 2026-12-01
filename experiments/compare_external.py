"""Offline comparison of static SEOSled observations and an independent Spider CSV.

Only compare a declared bounded URL sample. Missing fields and observations are
not matches, and differences are review candidates, not confirmed engine bugs.
The caller must verify equivalent HTML-mode collection settings before use.
"""
from __future__ import annotations
from collections import Counter,defaultdict
import argparse,csv,hashlib,json,re,sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import origin,REDIRECTS
from seo_evidence import has_final_http,has_complete_html
from url_resolution import normalize_retrieval_url

MAX_SAMPLE=5000
MAX_INPUT_BYTES=128*1024*1024
MAX_STRATA=100
MAX_STRATUM_LENGTH=120
FIELDS=("http_status","title_first","description_first","h1_first","html_canonical_first",
        "http_canonical_first","meta_robots_first","x_robots_first","redirect_target")


def key(value):
    if not isinstance(value,str) or not value or len(value)>8192 or any(ord(c)<32 or ord(c)==127 for c in value):
        return None
    try:
        parts=urlsplit(value)
        if parts.username is not None or origin(value) is None:return None
        return normalize_retrieval_url(value)
    except (ValueError,UnicodeError):return None


def sample_file(path):
    if path.stat().st_size>MAX_INPUT_BYTES:raise ValueError("sample too large")
    rows=[line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    urls=[key(x) for x in rows]
    if not 1<=len(urls)<=MAX_SAMPLE or None in urls or len(set(urls))!=len(urls):
        raise ValueError(f"sample must contain 1..{MAX_SAMPLE} unique absolute URLs")
    if len({origin(u) for u in urls})!=1:raise ValueError("sample must use one origin")
    return urls


def header(value):
    return re.sub(r"[^a-z0-9]","",value.strip().lower())


def csv_rows(path,required=(),alternatives=(),*,max_bytes=MAX_INPUT_BYTES):
    if path.stat().st_size>max_bytes:raise ValueError("CSV exceeds local input budget")
    with path.open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.reader(stream)
        names=[header(x) for x in next(reader,[])]
        if not names or len(set(names))!=len(names) or not all(names):
            raise ValueError("empty or ambiguous CSV headers")
        if not set(required)<=set(names) or any(not (set(group)&set(names)) for group in alternatives):
            raise ValueError("required CSV columns missing")
        for cells in reader:
            if len(cells)!=len(names):raise ValueError("malformed CSV row")
            yield dict(zip(names,cells))


def validate_strata(strata, urls):
    if set(strata)!=set(urls):
        raise ValueError("strata must cover exactly the declared sample")
    labels=set(strata.values())
    if (len(labels)>MAX_STRATA or any(not isinstance(x,str) or not x.strip()
            or x!=x.strip() or len(x)>MAX_STRATUM_LENGTH
            or any(ord(c)<32 or ord(c)==127 for c in x) for x in labels)):
        raise ValueError("invalid or too many strata")
    return strata


def strata_file(path, urls):
    strata={}
    for row in csv_rows(path,("address","stratum")):
        url=key(row["address"])
        if url is None or url in strata:
            raise ValueError("invalid or duplicate stratum URL")
        if len(strata)>=MAX_SAMPLE:
            raise ValueError("too many stratum rows")
        strata[url]=row["stratum"]
    return validate_strata(strata,urls)


def index_unique(rows,address):
    result={};duplicates=set()
    for row in rows:
        url=key(row.get(address))
        if url is None:continue
        if url in result:duplicates.add(url)
        else:result[url]=row
    for url in duplicates:result.pop(url,None)
    return result,duplicates


def status(value):
    if isinstance(value,str) and value.isascii() and value.isdecimal():value=int(value)
    return value if type(value) is int and 100<=value<=599 else None


def text(value):
    return " ".join(value.split()) if isinstance(value,str) else None


def first(values):
    if not isinstance(values,list) or not all(isinstance(v,str) for v in values):return None
    return text(values[0]) if values else ""


def target(value):
    if not isinstance(value,str):return None
    return key(value.strip()) if value.strip() else ""


def canonical(data,kind):
    evidence=data.get("canonical_evidence")
    if not isinstance(evidence,list) or any(not isinstance(x,dict) for x in evidence):return None
    if kind=="http_link" and data.get("canonical_header_warnings")!=[]:return None
    matches=[x for x in evidence if x.get("source")==kind]
    # Inapplicable or malformed declarations need manual comparison. The
    # external crawler may intentionally extract them under other semantics.
    if any(x.get("applicable") is not True or x.get("issues")!=[] for x in matches):return None
    return target(matches[0].get("target")) if matches else ""


def compare(report,external,urls,link_rows=None,*,strata=None):
    profile=report.get("profile") or {}
    if profile.get("rendering")!="static" or report.get("rendering","static_html")!="static_html":
        raise ValueError("only explicit static/source HTML snapshots are accepted")
    scope=set(urls)
    if strata is not None:validate_strata(strata,urls)
    local,local_dup=index_unique((r for r in report["tasks"] if r.get("kind")=="page"),"url")
    remote,remote_dup=index_unique(external,"address")
    redirects=defaultdict(set);edges=set()
    for edge in report.get("links",[]):
        a,b=key(edge.get("source")),key(edge.get("target"))
        if a not in scope:continue
        if b is not None and edge.get("relation")=="redirect":redirects[a].add(b)
        if b in scope and edge.get("relation")=="link" and edge.get("source_kind","page")=="page" and edge.get("in_scope") is True:edges.add((a,b))
    counts={f:Counter({"match":0,"different":0,"unavailable":0,"not_applicable":0}) for f in FIELDS}
    rows=[];comparable_html=set()
    def field(name,left,right,applicable=True):
        state="not_applicable" if applicable is False else "unavailable" if applicable is None or left is None or right is None else "match" if left==right else "different"
        counts[name][state]+=1
        return {"state":state,"seosled":left,"external":right}
    for url in urls:
        a,b=local.get(url),remote.get(url)
        row={"url":url,"population":"shared" if a is not None and b is not None else "ambiguous" if url in local_dup or url in remote_dup else "only_seosled" if a is not None else "only_external" if b is not None else "neither"}
        if row["population"]!="shared":rows.append(row);continue
        l=status(a.get("http_status")) if has_final_http(a) else None
        r=status(b.get("statuscode"))
        values={"http_status":field("http_status",l,r)}
        is_html=(l==r==200 and has_complete_html(a) and isinstance(a.get("observation"),dict)
                 and "rendering" not in a["observation"] and b.get("content","").split(";",1)[0].strip().lower() in {"text/html","application/xhtml+xml"})
        if is_html:comparable_html.add(url)
        data=a.get("observation") if is_html else {}
        html_applicable=None if l is None or r is None else l==r==200
        robots=data.get("robots_evidence")
        meta=robots.get("meta") if isinstance(robots,dict) else None
        generic_only=isinstance(meta,dict) and set(meta)<={"*"}
        raw_values={
            "title_first":(first(data.get("titles")),text(b.get("title1"))),
            "description_first":(first(data.get("descriptions")),text(b.get("metadescription1"))),
            "h1_first":(first(data.get("h1")),text(b.get("h11"))),
            "html_canonical_first":(canonical(data,"html") if is_html else None,target(b.get("canonicallinkelement1"))),
            "http_canonical_first":(canonical(data,"http_link") if is_html else None,target(b.get("httpcanonical1"))),
            "meta_robots_first":(first(data.get("meta_robots")) if generic_only else None,text(b.get("metarobots1"))),
            "x_robots_first":(first(data.get("x_robots_tag")),text(b.get("xrobotstag1"))),
        }
        for name,(left,right) in raw_values.items():
            values[name]=field(name,left,right,html_applicable)
        redir=None if l is None or r is None else l==r and l in REDIRECTS
        targets=redirects[url]
        values["redirect_target"]=field("redirect_target",next(iter(targets)) if len(targets)==1 else None,target(b.get("redirecturl")),redir)
        row["fields"]=values;rows.append(row)
    out={"comparison_scope":"explicit_static_sample","sample_urls":len(urls),"population":dict(Counter(x["population"] for x in rows)),
         "shared_html":len(comparable_html),"field_counts":{k:dict(v) for k,v in counts.items()},"rows":rows,
         "extra_seosled_urls":len(set(local)-scope),"extra_external_urls":len(set(remote)-scope),
         "note":"First observed values only, whitespace collapsed; blank CSV value cannot distinguish absent from empty. Differences are review candidates. Indexability, depth and sitemap are not inferred from this List comparison."}
    if strata is not None:
        groups={}
        for row in rows:
            label=strata[row["url"]]
            if label not in groups:
                groups[label]={"sample_urls":0,"shared_html":0,"population":Counter(),
                               "field_counts":{f:Counter({"match":0,"different":0,"unavailable":0,"not_applicable":0}) for f in FIELDS}}
            group=groups[label]
            group["sample_urls"]+=1
            group["shared_html"]+=int(row["url"] in comparable_html)
            group["population"][row["population"]]+=1
            for name,value in row.get("fields",{}).items():
                group["field_counts"][name][value["state"]]+=1
        out["strata"]={label:{"sample_urls":g["sample_urls"],"shared_html":g["shared_html"],
                              "population":dict(g["population"]),
                              "field_counts":{k:dict(v) for k,v in g["field_counts"].items()}}
                       for label,g in sorted(groups.items())}
        out["strata_note"]="Operator-declared sample labels, not inferred templates or evidence of whole-site coverage."
    if link_rows is not None:
        pair_set=set()
        for row in link_rows:
            if row.get("type","").strip().lower()!="hyperlink":continue
            a=key(row.get("source",row.get("from")));b=key(row.get("destination",row.get("to")))
            if a in comparable_html and b in scope and b in local and b in remote:pair_set.add((a,b))
        left={(a,b) for a,b in edges if a in comparable_html and b in local and b in remote}
        out["link_pairs"]={"matched":len(left&pair_set),"only_seosled":sorted(left-pair_set),"only_external":sorted(pair_set-left),
                           "scope":"shared observed HTML sources, requested shared targets; export coverage must be independently verified"}
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",type=Path,required=True)
    p.add_argument("--internal",type=Path,required=True,help="UTF-8 Screaming Frog Internal:All CSV")
    p.add_argument("--sample",type=Path,required=True)
    p.add_argument("--inlinks",type=Path,help="Optional complete All Inlinks export")
    p.add_argument("--output",type=Path,required=True,help="New JSON result file")
    p.add_argument("--strata",type=Path,help="Optional Address,Stratum CSV covering every requested URL")
    p.add_argument("--input-limit-mib",type=int,choices=(128,256,512),default=128,
                   help="Per-file snapshot/CSV byte budget; larger inputs need additional RAM")
    a=p.parse_args()
    max_bytes=a.input_limit_mib*1024*1024
    if a.snapshot.stat().st_size>max_bytes:p.error("snapshot exceeds local input budget")
    urls=sample_file(a.sample)
    strata=strata_file(a.strata,urls) if a.strata else None
    report=json.loads(a.snapshot.read_text(encoding="utf-8"))
    result=compare(report,csv_rows(a.internal,("address","statuscode","content"),max_bytes=max_bytes),urls,
                   csv_rows(a.inlinks,("type",),(("source","from"),("destination","to")),max_bytes=max_bytes) if a.inlinks else None,
                   strata=strata)
    result["input_limit_mib"]=a.input_limit_mib
    def digest(path):
        h=hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
        return h.hexdigest()
    result["input_sha256"]={name:digest(path) for name,path in (("snapshot",a.snapshot),("internal",a.internal),("sample",a.sample),("inlinks",a.inlinks),("strata",a.strata)) if path is not None}
    result["engine_version"]=report.get("crawler_version")
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},ensure_ascii=True),flush=True)


if __name__=="__main__":main()
