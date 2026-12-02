"""Pinned SpecsQA saved-DOM comparison, offline and bounded.

Data: SpecsQA (Samsung UK product snapshots, November 2025), CC BY-ND 4.0.
Source: https://github.com/corneliocristina/DualGraphRAG/tree/edb67df0debf47cc27720039e4acddae1b65d1eb/SpecsQA
Do not execute archived scripts, request origin pages, or publish archive
content. Saved Selenium DOMs are not original HTTP responses; synthetic
status/MIME below permit parser comparison only. All raw data stay local.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
import hashlib
import json
import lzma
from pathlib import Path, PurePosixPath
import sys
import tarfile
import time
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import origin, MAX_DOCUMENT_BYTES
from crawler_cli import VERSION
from experiments.wcxb_review import production, independent, FIELD_NAMES, digest

ARCHIVE_SHA = "c36c45c9b39356d183ed113cb81e2e50f5a995f6a806b25af0585d550aa80631"
ARCHIVE_BYTES = 80308404
MANIFEST_SHA = "042f6b1edd89ded704323c6efd688b986156975b5709bed2948b17ed771893b1"
SOURCE_REVISION = "edb67df0debf47cc27720039e4acddae1b65d1eb"
MAX_MEMBER = 16*1024*1024
MAX_TOTAL = 12*1024**3
LIMIT = 4*1024*1024

def sha_file(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def verify_archive(path):
    if path.stat().st_size!=ARCHIVE_BYTES or sha_file(path)!=ARCHIVE_SHA:
        raise ValueError("unexpected SpecsQA archive identity")

def members(path):
    """Read archive members without extracting filesystem paths."""
    names=set()
    total=0
    with lzma.open(path,"rb") as stream,tarfile.open(fileobj=stream,mode="r|",bufsize=1024*1024) as tar:
        for member in tar:
            name=PurePosixPath(member.name)
            if (name.is_absolute() or ".." in name.parts or len(name.parts)>3
                    or name.parts[0]!="scraped_data" or member.name in names):
                raise ValueError("unsafe or duplicate member")
            names.add(member.name)
            if len(names)>20000:raise ValueError("inventory limit")
            if member.isdir():
                yield member,None
                continue
            if not member.isfile() or member.size>MAX_MEMBER:raise ValueError("unsupported member")
            total+=member.size
            if total>MAX_TOTAL:raise ValueError("expanded inventory limit")
            # tarfile's stream is valid only before advancing to the next member.
            yield member,tar

def inventory(archive,output):
    counts=Counter();sizes=Counter();keys=Counter();meta=[];html=[]
    for member,tar in members(archive):
        if tar is None:
            counts["directories"]+=1
            continue
        name=PurePosixPath(member.name)
        suffix=name.suffix.lower()
        counts[suffix]+=1;sizes[suffix]+=member.size
        body=tar.extractfile(member).read(member.size+1)
        if len(body)!=member.size:raise ValueError("short member")
        checksum=hashlib.sha256(body).hexdigest()
        if suffix==".html":
            html.append({"member":member.name,"size":member.size,"sha256":checksum,"stem":name.stem})
        elif suffix==".json":
            d=json.loads(body)
            keys.update(d.keys())
            urls={k:v for k,v in d.items() if isinstance(v,str) and len(v)<8192 and v.startswith(("https://","http://"))}
            value=d.get("html")
            raw=value.encode("utf-8") if isinstance(value,str) else None
            meta.append({"member":member.name,"size":member.size,"sha256":checksum,
                         "html_sha256":hashlib.sha256(raw).hexdigest() if raw is not None else None,
                         "html_bytes":len(raw) if raw is not None else None,
                         "url_fields":urls,"category":d.get("category"),"layout":d.get("layout_type")})
    result={"archive_sha256":ARCHIVE_SHA,"counts":dict(counts),"sizes":dict(sizes),
            "metadata_keys":dict(keys),"html":html,"meta":meta}
    # Windows text output translates line endings; preserve the original
    # inventory's platform-specific digest by explicitly writing CRLF.
    with output.open("x",encoding="utf-8",newline="\r\n") as f:json.dump(result,f,ensure_ascii=True,indent=2)
    if sha_file(output)!=MANIFEST_SHA:
        raise ValueError("generated inventory differs from pinned receipt")
    print(json.dumps({"counts":result["counts"],"sizes":result["sizes"],"manifest_sha256":MANIFEST_SHA}),flush=True)

def load_manifest(path):
    if path.stat().st_size>32*1024*1024 or sha_file(path)!=MANIFEST_SHA:
        raise ValueError("unexpected SpecsQA manifest")
    data=json.loads(path.read_text(encoding="utf-8"))
    if data["archive_sha256"]!=ARCHIVE_SHA or len(data["html"])!=2162 or len(data["meta"])!=5386:
        raise ValueError("invalid inventory")
    by=defaultdict(set);layouts=defaultdict(set)
    for r in data["meta"]:
        url=r["url_fields"]["url"]
        if origin(url)!=("https","www.samsung.com",443) or not urlsplit(url).path.startswith("/uk/"):
            raise ValueError("unexpected URL scope")
        stem=hashlib.md5(url.encode("utf-8")).hexdigest()[:16]
        by[stem].add(url);layouts[stem].add(r["layout"])
    seen=set();rows=[]
    for row in data["html"]:
        stem=row["stem"]
        if len(by[stem])!=1 or len(layouts[stem])!=1 or stem in seen:
            raise ValueError("ambiguous document identity")
        seen.add(stem)
        url=next(iter(by[stem]))
        group=urlsplit(url).path.split("/")[2]
        if not 0<row["size"]<=LIMIT:
            raise ValueError("unexpected document bound")
        rows.append({**row,"url":url,"layout":next(iter(layouts[stem])),"category":group})
    if len(seen)!=len(by) or len({r["url"] for r in rows})!=2162:
        raise ValueError("URL coverage mismatch")
    return rows

def select(rows, per_stratum, all_rows=False):
    if all_rows:return sorted(rows,key=lambda r:r["member"])
    strata=defaultdict(list)
    for row in rows:strata[row["category"],row["layout"],row["size"]>MAX_DOCUMENT_BYTES].append(row)
    selected=[]
    for key,group in sorted(strata.items()):
        group=sorted(group,key=lambda r:(r["size"],r["sha256"]))
        n=min(per_stratum,len(group))
        selected.extend(group[i*len(group)//n] for i in range(n))
    return sorted(selected,key=lambda r:r["member"])

def measure(row,body):
    started=time.monotonic()
    if len(body)!=row["size"] or hashlib.sha256(body).hexdigest()!=row["sha256"]:
        raise ValueError("selected member identity mismatch")
    # UTF-8 saved DOM, no original response status or headers available.
    o,native=production(row["url"],body,LIMIT)
    if o.reason!="html" or native is None:
        raise ValueError("native document not observed: "+o.reason)
    reference=independent(row["url"],body)
    if set(native)!=set(FIELD_NAMES) or set(reference)!=set(FIELD_NAMES):
        raise ValueError("projection field inventory")
    fields={}
    for key in FIELD_NAMES:
        left,right=native[key],reference[key]
        fields[key]={"same":left==right,"native_sha256":digest(left),"reference_sha256":digest(right),
                     "native_empty":not bool(left),"reference_empty":not bool(right)}
        if isinstance(left,(list,dict,str,int)) and isinstance(right,type(left)):
            if type(left) is int:
                fields[key].update(native_count=left,reference_count=right)
            else:
                fields[key].update(native_count=len(left),reference_count=len(right))
    # Source graph observations stay hashes/counts, not raw URLs/content.
    links=[r for r in o.references if r.relation=="link"]
    canonicals=[r for r in o.references if r.relation=="canonical"]
    return {"member":row["member"],"sha256":row["sha256"],"size":row["size"],
            "category":row["category"],"layout":row["layout"],
            "over_default_limit":row["size"]>MAX_DOCUMENT_BYTES,"fields":fields,
            "anchor_occurrences":len(links),"unique_link_targets":len({r.target for r in links}),
            "same_origin_occurrences":sum(origin(r.target)==origin(row["url"]) for r in links),
            "canonical_occurrences":len(canonicals),"seconds":round(time.monotonic()-started,3)}

def run(archive,manifest,output,per_stratum,all_rows,workers):
    import scrapy
    from lxml import etree
    rows=load_manifest(manifest)
    chosen=select(rows,per_stratum,all_rows)
    wanted={r["member"]:r for r in chosen}
    output.mkdir(parents=True,exist_ok=False)
    receipts=[]
    start=time.monotonic()
    with (output/"pages.jsonl").open("x",encoding="utf-8") as log,ProcessPoolExecutor(max_workers=workers) as pool:
        pending={}
        def harvest(block=False):
            if not pending:return
            done,_=wait(pending,return_when=FIRST_COMPLETED) if block else (set(f for f in pending if f.done()),set())
            for f in done:
                row=pending.pop(f)
                try:result=f.result()
                except Exception as exc:
                    result={"member":row["member"],"error":type(exc).__name__,"message":str(exc)[:200]}
                receipts.append(result)
                log.write(json.dumps(result,ensure_ascii=True)+"\n");log.flush()
                if len(receipts)%20==0:print("compared",len(receipts),"of",len(chosen),flush=True)
        for member,tar in members(archive):
            if member.name not in wanted:continue
            row=wanted.pop(member.name)
            body=tar.extractfile(member).read(member.size+1)
            pending[pool.submit(measure,row,body)]=row
            while len(pending)>=workers*2:harvest(True)
            harvest()
            if not wanted:break
        while pending:harvest(True)
    if wanted or len(receipts)!=len(chosen):raise ValueError("incomplete selected corpus")
    counts={k:Counter() for k in FIELD_NAMES}
    successful=[r for r in receipts if "error" not in r]
    for row in successful:
        for key,field in row["fields"].items():
            counts[key]["same" if field["same"] else "different"]+=1
            if field["native_empty"] and field["reference_empty"]:counts[key]["both_empty"]+=1
    result={"scope":"Saved Selenium DOM bytes, static parser comparison against Scrapy/lxml; synthetic HTTP 200/UTF-8, no network or JS execution",
            "revision":SOURCE_REVISION,"archive_sha256":ARCHIVE_SHA,"manifest_sha256":MANIFEST_SHA,
            "engine":VERSION,"python":sys.version.split()[0],"scrapy":scrapy.__version__,
            "lxml":list(etree.LXML_VERSION),"inventory":len(rows),"selected":len(chosen),
            "compared":len(successful),"errors":len(receipts)-len(successful),
            "strata":len({(r["category"],r["layout"],r["size"]>MAX_DOCUMENT_BYTES) for r in chosen}),
            "categories":len({r["category"] for r in chosen}),
            "over_default":sum(r["size"]>MAX_DOCUMENT_BYTES for r in chosen),
            "html_bytes":sum(r["size"] for r in chosen),
            "field_counts":{k:dict(v) for k,v in counts.items()},
            "anchor_occurrences":sum(r["anchor_occurrences"] for r in successful),
            "same_origin_occurrences":sum(r["same_origin_occurrences"] for r in successful),
            "seconds":round(time.monotonic()-start,3)}
    with (output/"summary.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
    if result["errors"]:raise SystemExit("comparison errors require review")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--inventory",action="store_true")
    p.add_argument("--all",action="store_true")
    p.add_argument("--per-stratum",type=int,default=3,choices=range(1,9))
    p.add_argument("--workers",type=int,default=4,choices=range(1,5))
    a=p.parse_args()
    verify_archive(a.archive)
    if a.inventory:
        inventory(a.archive,a.manifest)
    else:
        if a.output is None:p.error("--output is required for comparison")
        run(a.archive,a.manifest,a.output,a.per_stratum,a.all,a.workers)

if __name__=="__main__":main()
