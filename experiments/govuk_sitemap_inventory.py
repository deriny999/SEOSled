"""Offline review and deterministic stratification of captured GOV.UK sitemaps.

No network. The XML input is private; only aggregate evidence belongs in Git.
Index and three children must be the same sealed files referenced by their
acquisition summary. Selection creates candidates, not observed HTML pages.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Claim, Response, inspect_response, origin
from crawler_cli import VERSION
from experiments.compare_external import key

INDEX = "https://www.gov.uk/sitemap.xml"
TOKEN = "SeoAuditCrawler"
QUOTAS = {
    "/government/publications": 210, "/government/news": 120,
    "/guidance": 150, "/government/statistics": 100,
    "/government/consultations": 100, "/government/collections": 80,
    "/government/case-studies": 50, "/government/organisations": 50,
    "/government/statistical-data-sets": 50, "/foreign-travel-advice": 50,
    "/government/calls-for-evidence": 25, "/service-manual": 15,
}
TARGET = sum(QUOTAS.values())
ASSETS = (".pdf",".doc",".docx",".xls",".xlsx",".csv",".zip",".jpg",".jpeg",
          ".png",".gif",".svg",".xml",".json",".mp4",".webp",".gz")
EXCLUDED_SEGMENTS = {"sign-in","login","logout","register","apply","payment",
                     "payments","checkout","account","print","search"}


def parse_xml(body):
    from lxml import etree

    if len(body)>16*1024**2 or b"\0" in body or b"<!DOCTYPE" in body.upper():
        raise ValueError("unsafe XML or response bound")
    doc=etree.fromstring(body,parser=etree.XMLParser(resolve_entities=False,no_network=True,
                                                    load_dtd=False,huge_tree=False))
    kind=etree.QName(doc).localname
    if kind not in ("sitemapindex","urlset"):
        raise ValueError("unexpected sitemap root")
    child="sitemap" if kind=="sitemapindex" else "url"
    locs=[]
    for node in doc.xpath("./*[local-name()=$child]",child=child):
        values=node.xpath("./*[local-name()='loc']/text()")
        if len(values)!=1 or not values[0].strip():
            raise ValueError("ambiguous location")
        locs.append(values[0].strip())
        if len(locs)>50000:
            raise ValueError("entry cap")
    return kind,locs


def compare(url,body):
    kind,locs=parse_xml(body)
    obs=inspect_response(Claim(1,"sitemap",url,1,"govuk"),
                         Response(200,body,{"content-type":"application/xml"}))
    refs=[r for r in obs.references if r.relation=="sitemap_entry"]
    raw=Counter(r.raw for r in refs)
    expected=Counter(locs)
    canonical=Counter(key(r.target) for r in refs)
    ref=Counter(key(x) for x in locs)
    s={"url":url,"kind":kind,"native_state":obs.reason,"entries":len(locs),
       "native_entries":len(refs),"unique":len(expected),"bytes":len(body),
       "sha256":sha256(body).hexdigest(),"raw_match":raw==expected,
       "normalized_match":canonical==ref,"missing_raw":sum((expected-raw).values()),
       "extra_raw":sum((raw-expected).values())}
    return s,locs


def group(url,policy):
    try:
        a=urlsplit(url)
        if (origin(url)!=origin(INDEX) or a.query or a.fragment or
            not a.path.startswith("/") or "%" in a.path or
            a.path.lower().endswith(ASSETS) or
            any(s.lower() in EXCLUDED_SEGMENTS for s in a.path.split("/")) or
            not policy.can_fetch(url,TOKEN)):
            return None
    except ValueError:
        return None
    return next((g for g in QUOTAS if a.path.startswith(g+"/")),None)


def selection(children,policy):
    seen=set()
    by=defaultdict(lambda:defaultdict(list))
    for pos,locs in enumerate(children):
        for url in locs:
            if url in seen:
                continue
            seen.add(url)
            g=group(url,policy)
            if g is None:
                continue
            depth=min(5,len(urlsplit(url).path.strip("/").split("/")))
            by[g][pos,depth].append(url)
    queues={}
    for g,buckets in by.items():
        queues[g]=deque(deque(sorted(rows,key=lambda u:sha256(u.encode()).hexdigest()))
                        for _,rows in sorted(buckets.items()))
    def take(g):
        q=queues.get(g)
        if not q:
            return None
        b=q.popleft()
        u=b.popleft()
        if b:
            q.append(b)
        return u
    chosen=[]
    for g,n in QUOTAS.items():
        for _ in range(n):
            u=take(g)
            if u is None:
                break
            chosen.append({"url":u,"group":g})
    # Explicitly reallocate any undersized template quota to publications.
    while len(chosen)<TARGET:
        u=take("/government/publications")
        if u is None:
            break
        chosen.append({"url":u,"group":"/government/publications"})
    if len({r["url"] for r in chosen})!=len(chosen):
        raise ValueError("duplicate candidate")
    return chosen,{g:sum(len(v) for v in buckets.values()) for g,buckets in by.items()}


def load_body(path,record):
    if path.stat().st_size>16*1024**2:
        raise ValueError("body bound")
    b=path.read_bytes()
    if len(b)!=record["bytes"] or sha256(b).hexdigest()!=record["sha256"]:
        raise ValueError("body checksum mismatch")
    return b


def run(index_root,child_root,out):
    from protego import Protego

    receipt_path=child_root/"summary.json"
    if receipt_path.stat().st_size>64*1024:
        raise ValueError("receipt bound")
    receipt=json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt["halt"] is not None or len(receipt["children"])!=3 or receipt["index"]["url"]!=INDEX:
        raise ValueError("incomplete acquisition")
    idx,urls=compare(INDEX,load_body(index_root/"sitemap.xml",receipt["index"]))
    if idx["kind"]!="sitemapindex" or len(urls)<3 or not idx["raw_match"] or not idx["normalized_match"]:
        raise ValueError("index mismatch")
    expected=[urls[i] for i in (0,len(urls)//2-1,len(urls)-1)]
    if [r["url"] for r in receipt["children"]]!=expected:
        raise ValueError("unexpected sample identity")
    maps=[]
    children=[]
    for i,record in enumerate(receipt["children"]):
        s,locs=compare(record["url"],load_body(child_root/f"child-{i}.xml",record))
        if s["kind"]!="urlset" or s["native_state"]!="urlset":
            raise ValueError("child parse state")
        maps.append(s)
        children.append(locs)
    robots=(index_root/"robots.txt").read_bytes()
    if len(robots)>512*1024 or not robots.strip():
        raise ValueError("robots bound")
    policy=Protego.parse(robots.decode("utf-8-sig"))
    chosen,available=selection(children,policy)
    if len(chosen)!=TARGET:
        raise ValueError("insufficient sample candidates")
    out.mkdir(parents=True,exist_ok=False)
    raw=json.dumps(chosen,indent=2,ensure_ascii=True).encode()
    (out/"candidates.json").write_bytes(raw)
    s={"engine":VERSION,"scope":"offline XML index + three child maps, no HTML requests",
       "index":idx,"children":maps,"page_entries":sum(x["entries"] for x in maps),
       "unique_locations":len({u for rows in children for u in rows}),
       "candidate_count":len(chosen),"candidate_groups":dict(Counter(r["group"] for r in chosen)),
       "available_by_group":available,"candidate_sha256":sha256(raw).hexdigest(),
       "robots_sha256":sha256(robots).hexdigest(),"live_requests":0}
    (out/"summary.json").write_text(json.dumps(s,indent=2),encoding="utf-8")
    print(json.dumps(s),flush=True)
    if any(not x["raw_match"] or not x["normalized_match"] for x in maps):
        raise RuntimeError("sitemap differences require triage")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--index-root",type=Path,required=True)
    p.add_argument("--child-root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    run(a.index_root,a.child_root,a.output)


if __name__=="__main__":
    main()
