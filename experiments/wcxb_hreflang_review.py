"""Archived real HTML hreflang evidence, not a live HTTP or indexability audit.

Read verified WCXB members; never execute archived script or contact origins.
Use independent lxml tree projections and a narrow URL grammar; ambiguous
placement, legacy encodings and complex URL forms are separately counted.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit,urlunsplit,urljoin
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Response,inspect_response,origin
from crawler_cli import VERSION
from experiments.wcxb_review import items,ARCHIVE_SHA

ACTIVE="not(ancestor::template or ancestor::svg or ancestor::math or ancestor::noscript or ancestor::iframe or ancestor::noembed or ancestor::noframes)"
LANG=re.compile(r"^[A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*$")
SIMPLE_URL=re.compile(r"^[\x21-\x7e]+$")


def language(value):
    v=value.strip()
    return v.lower() if LANG.fullmatch(v) else None


def simple_target(base,raw):
    """Independent common ASCII HTTP URL subset, not a replacement resolver."""
    v=raw.strip()
    if not v or not SIMPLE_URL.fullmatch(v) or any(c in raw for c in "\r\n\t") or "\\" in v:
        return None
    # Restrict to unescaped simple path/query/host forms. Leave any ambiguous
    # URL, encoded character, dot-segment or explicit credentials out.
    if "%" in v or "%" in base or "\\" in base or any(ord(c)>127 for c in base+v):
        return None
    try:
        j=urlsplit(urljoin(base,v))
        if j.scheme not in ("https","http") or not j.hostname or j.username is not None or j.password is not None:
            return None
        if ":" in j.hostname or not re.fullmatch(r"[A-Za-z0-9.-]+",j.hostname):
            return None
        if j.port is not None and j.port not in (80,443):
            return None
        if any(x in (".","..") for x in j.path.split("/")):
            return None
        if not re.fullmatch(r"[A-Za-z0-9/_.~!$&'()*+,;=:@-]*",j.path):
            return None
        if not re.fullmatch(r"[A-Za-z0-9/_.~!$&'()*+,;=:@?\-]*",j.query):
            return None
        authority=j.hostname.lower()
        if j.port is not None and j.port!=(443 if j.scheme=="https" else 80):
            authority+=":"+str(j.port)
        return urlunsplit((j.scheme,authority,j.path or "/",j.query,""))
    except ValueError:
        return None


def reference(body,u):
    from lxml import html
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    base=u
    bases=doc.xpath("//base[@href and "+ACTIVE+"]/@href")
    if bases:
        base=simple_target(u,bases[0])
    out=[]
    for node in doc.xpath("//link[@hreflang and "+ACTIVE+"]"):
        if "alternate" not in node.get("rel","").lower().split():
            continue
        lang=node.get("hreflang","")
        raw=node.get("href","")
        out.append({"hreflang":lang,"href":raw,"language":language(lang),
                    "target":simple_target(base,raw) if base is not None else None,
                    "reference_head":bool(node.xpath("ancestor::head")),
                    "reference_body":bool(node.xpath("ancestor::body"))})
    return out


def raw_key(row):
    return row["hreflang"],row["href"]


def compare_page(native,ref):
    counts=Counter()
    differences=[]
    a,b=Counter(map(raw_key,native)),Counter(map(raw_key,ref))
    counts["native_annotations"]=sum(a.values())
    counts["reference_annotations"]=sum(b.values())
    if a!=b:
        counts["raw_different_pages"]+=1
        differences.append({"field":"raw_occurrences","native_only":sum((a-b).values()),"reference_only":sum((b-a).values())})
        return counts,differences
    counts["raw_match_pages"]+=1
    counts["raw_matching_occurrences"]+=sum(a.values())
    # Duplicate raw pairs can have different source placements, so compare
    # language/target projection as a multiset, not by accidental tree order.
    by=defaultdict(list)
    for r in native:by[raw_key(r)].append(r)
    for r in ref:
        candidates=by[raw_key(r)]
        n=candidates.pop()
        counts["language_checks"]+=1
        if n["language"]!=r["language"]:
            differences.append({"field":"language"})
        if r["target"] is None:
            counts["target_withheld"]+=1
        else:
            counts["target_checks"]+=1
            if n["target"]!=r["target"]:
                differences.append({"field":"target","native":n["target"],"reference":r["target"]})
        # lxml can repair or infer head/body. Retain disagreements for review
        # rather than treating its tree placement as explicit source syntax.
        if n.get("in_explicit_body")!=r["reference_body"] or n.get("in_explicit_head")!=r["reference_head"]:
            counts["placement_review"]+=1
    return counts,differences


def run(archive,out):
    out.mkdir(parents=True,exist_ok=False)
    counts=Counter();positive=[];differences=[];t=time.monotonic()
    for split,name,kind,m,body in items(archive):
        counts["members"]+=1
        u=m.get("url")
        if not isinstance(u,str) or len(u)>8192 or not origin(u) or len(body)>8*1024**2:
            counts["excluded"]+=1
            continue
        counts["eligible"]+=1
        if b"hreflang" not in body.lower():
            counts["without_literal_token"]+=1
            continue
        counts["token_candidates"]+=1
        ref=reference(body,u)
        ob=inspect_response(Claim(1,"page",u,1,"wcxb-hreflang"),Response(200,body,{"content-type":"text/html; charset=utf-8"}),max_document_bytes=8*1024**2)
        if ob.state!="done" or ob.reason!="html":
            raise ValueError("unexpected parser outcome: "+ob.reason)
        native=[r for r in ob.data["markup"]["hreflang"] if r["source"]=="html"]
        c,d=compare_page(native,ref)
        counts.update(c)
        if native or ref:
            counts["positive_pages"]+=1
            positive.append({"member":name,"url":u,"kind":kind,"sha256":sha256(body).hexdigest(),"native":native,"reference":ref})
        if d:
            differences.append({"member":name,"url":u,"sha256":sha256(body).hexdigest(),"differences":d})
        if counts["token_candidates"]%50==0:
            print(json.dumps({"candidates":counts["token_candidates"],"positive":counts["positive_pages"],"different_pages":len(differences)}),flush=True)
    result={"engine":VERSION,"archive_sha256":ARCHIVE_SHA,"counts":dict(counts),"positive_hosts":len({urlsplit(p["url"]).netloc for p in positive}),"different_pages":len(differences),"differences":sum(len(r["differences"]) for r in differences),"network_requests":0}
    for name,data in (("summary.json",result),("positive.json",positive),("differences.json",differences)):
        (out/name).write_text(json.dumps(data,indent=2),encoding="utf-8")
    print(json.dumps({**result,"elapsed":round(time.monotonic()-t,2)}),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    run(a.archive,a.output)
