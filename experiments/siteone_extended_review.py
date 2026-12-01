"""Independent extended static-field comparison using already saved SiteOne output.

Do not re-request URLs. Match exact path/query identities. Compare only
semantically compatible, observable projections; blanks/truncated values and
SiteOne's first-only generic robots rule remain explicit limitations.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Response,inspect_response
from crawler_cli import VERSION
from experiments.siteone_catalog_review import path_query
from experiments.vendure_local_acceptance import manifest_check

FIELDS={"og_title":"og:title","og_description":"og:description",
        "twitter_title":"twitter:title","twitter_description":"twitter:description"}
COLUMNS={"og_title":"ogTitle","og_description":"ogDescription",
         "twitter_title":"twitterTitle","twitter_description":"twitterDescription"}
ALL_FIELDS=("meta_keywords",*FIELDS,"h2_count","h2_values","first_robots_noindex","generic_noindex")
SITEONE_REPORT_SHA="62a064cbce52350fae720e304c2439bd7c7a250ea679936673aaab916293590d"

def sha(b):return hashlib.sha256(b).hexdigest()
def require(ok,message):
    if not ok:raise ValueError(message)
def normalized(x):
    return " ".join(x.split()) if isinstance(x,str) else None

class HeadingList(HTMLParser):
    """Decode SiteOne's escaped h1..h3 labels within its list presentation."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.labels=[];self.invalid=False
    def handle_starttag(self,tag,attrs):
        if tag=="li":
            value=[];self.labels.append(value);self.stack.append(value)
    def handle_endtag(self,tag):
        if tag=="li":
            if self.stack:self.stack.pop()
            else:self.invalid=True
    def handle_data(self,data):
        if self.stack:self.stack[-1].append(data)

def heading_values(row):
    if not isinstance(row,dict) or not isinstance(row.get("headingsHtml"),str):return None
    count=row.get("headingsCount")
    if not isinstance(count,str) or not count.isascii() or not count.isdecimal():return None
    p=HeadingList();p.feed(row["headingsHtml"]);p.close()
    if p.invalid or p.stack or len(p.labels)!=int(count):return None
    values=[]
    for raw in p.labels:
        m=re.fullmatch(r"<h([123])>(?:\s+(.*))?",normalized("".join(raw)))
        if not m:return None
        values.append((int(m[1]),m[2] or ""))
    return values

def native_first(bucket):
    if not isinstance(bucket,dict) or type(bucket.get("count")) is not int or bucket["count"]<0:
        return None
    if bucket["count"]==0:return ""
    values=bucket.get("values")
    if not isinstance(values,list) or not values:return None
    first=values[0]
    if not isinstance(first,dict) or first.get("truncated") is not False:return None
    return normalized(first.get("value"))

def pairs(data,seo,og,heading):
    content=data.get("content")
    if not isinstance(content,dict) or content.get("version")!=1:
        return {f:(None,None) for f in ALL_FIELDS}
    social=content.get("social")
    pairs={"meta_keywords":(native_first(content.get("meta_keywords")),normalized(seo.get("keywords")))}
    for f,key in FIELDS.items():
        bucket=social.get(key,{"count":0}) if isinstance(social,dict) else None
        pairs[f]=(native_first(bucket),normalized(og.get(COLUMNS[f])))
    native_h2=content.get("h2") or {}
    tree=heading_values(heading)
    native_count=native_h2.get("count")
    count=native_count if type(native_count) is int and native_count>=0 else None
    h2=None if tree is None else [v for level,v in tree if level==2]
    pairs["h2_count"]=(count,len(h2) if h2 is not None else None)
    nv=native_h2.get("values")
    left=None
    if (count is not None and native_h2.get("values_truncated") is False
            and isinstance(nv,list) and len(nv)==count and all(isinstance(v,dict) and v.get("truncated") is False and isinstance(v.get("value"),str) for v in nv)):
        left=[normalized(v["value"]) for v in nv]
    # SiteOne appends [#id] to heading text. Do not silently strip a
    # possibly literal suffix from a heading string. Withhold such rows.
    right=h2 if h2 is not None and not any(re.search(r"\s\[#.*\]$",v) for v in h2) else None
    pairs["h2_values"]=(left,right)
    robots=data.get("meta_robots")
    first=None
    if isinstance(robots,list) and all(isinstance(v,str) for v in robots):
        # Match SiteOne v2.5.1's documented-in-source first-meta substring
        # semantics exactly, not a normative interpretation of robots.
        first="noindex" in robots[0].lower() if robots else False
    r=seo.get("robotsIndex");right=False if r=="1" else True if r=="0" else None
    pairs["first_robots_noindex"]=(first,right)
    # Separate actual native generic noindex projection. A mismatch here
    # may be a deliberate semantic difference (all tags and HTTP headers).
    native=data.get("noindex")
    pairs["generic_noindex"]=(native if type(native) is bool else None,right)
    return pairs

def table(doc,name,scope):
    rows=doc["tables"][name]["rows"]
    if isinstance(rows,dict):rows=list(rows.values())
    result={}
    for row in rows:
        k=row["urlPathAndQuery"]
        require(k in scope and k not in result,"unexpected or duplicate SiteOne row")
        result[k]=row
    require(set(result)==scope,"SiteOne table coverage mismatch")
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    started=time.monotonic()
    evidence=manifest_check(a.corpus.resolve(),"scale")
    raw=a.report.read_bytes()
    require(sha(raw)==SITEONE_REPORT_SHA,"unexpected sealed SiteOne report")
    doc=json.loads(raw)
    manifest=json.loads((a.corpus/"manifest.json").read_bytes());rows=manifest["responses"]
    scope={path_query(r["url"]) for r in rows}
    require(len(scope)==evidence["pages"],"path/query identity collision")
    seo=table(doc,"seo",scope);og=table(doc,"open-graph",scope);headings=table(doc,"seo-headings",scope)
    counts={f:Counter({"match":0,"different":0,"unavailable":0}) for f in ALL_FIELDS}
    populated=Counter();differences=[]
    for i,r in enumerate(rows,1):
        body=(a.corpus/r["body"]).read_bytes()
        require(len(body)==r["bytes"] and sha(body)==r["sha256"],"body changed")
        h={k:tuple(v) for k,v in r["headers"].items()}
        native=inspect_response(Claim(i,"page",r["url"],1,"siteone-extended"),Response(
            r["status"],body,{k:", ".join(v) for k,v in h.items()},header_lines=h))
        require(native.reason=="html","unexpected native observation")
        k=path_query(r["url"])
        values=pairs(native.data,seo[k],og[k],headings[k])
        for f,(left,right) in values.items():
            state="unavailable" if left is None or right is None else "match" if left==right else "different"
            counts[f][state]+=1
            if left not in (None,"",[],False,0) or right not in (None,"",[],False,0):populated[f]+=1
            if state!="match":differences.append({"path":k,"field":f,"state":state,"native":left,"siteone":right})
        if i%500==0:print(json.dumps({"processed":i,"sample":len(rows)}),flush=True)
    require(all(sum(c.values())==len(rows) for c in counts.values()),"field denominator mismatch")
    a.output.mkdir(parents=True,exist_ok=False)
    summary={"engine":VERSION,"scope":"static same captured source, extended SiteOne observable projections; not indexing verification",
             "siteone_report_sha256":SITEONE_REPORT_SHA,"corpus_manifest_sha256":evidence["manifest_sha256"],
             "sample":len(rows),"fields":{f:dict(v) for f,v in counts.items()},
             "nonblank_or_positive_pages":{f:populated[f] for f in ALL_FIELDS},
             "seconds":round(time.monotonic()-started,3)}
    (a.output/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    (a.output/"differences.json").write_text(json.dumps(differences,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=True),flush=True)
    print("summary_sha256",sha((a.output/"summary.json").read_bytes()),flush=True)
if __name__=="__main__":main()
