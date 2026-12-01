"""Bounded read-only User-Agent experiment on the authorized loopback lab.

Compare actual responses to three test User-Agent strings, not Google index
status. No authentication, redirects, external requests or DOM execution.
Retain raw bytes locally, compare production and independent source fields,
and disclose status/placement changes between agents separately.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys,time
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Response,inspect_response
from crawler_cli import VERSION
from experiments.compare_external import key
from experiments.vendure_local_acceptance import manifest_check,CASES
from experiments.scrapy_public_reference import extraction,resolve
from scrapy.http import HtmlResponse
import httpx

BASE="http://127.0.0.1:18766"
AGENTS={"crawler":"SeoAuditCrawler/1.0-evaluation",
        "googlebot_test":"Googlebot/2.1 (+http://www.google.com/bot.html)",
        "bingbot_test":"Bingbot/2.0"}
MAX_BODY=2*1024*1024
MAX_TOTAL=96*1024*1024
MAX_SECONDS=180

def sha(b):return sha256(b).hexdigest()
def dump(path,value):path.write_text(json.dumps(value,indent=2,ensure_ascii=True),encoding="utf-8")

def select_routes(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[(r["kind"],r["locale"])].append(r)
    result=[]
    for (kind,locale),items in sorted(groups.items()):
        items=sorted(items,key=lambda x:x["url"])
        n=min(len(items),4 if kind=="product" else 1)
        selected=[items[i*(len(items)-1)//(n-1)] for i in range(n)] if n>1 else items[:1]
        result.extend(selected)
    if len(result)>30 or len({r["url"] for r in result})!=len(result):
        raise ValueError("unexpected route sample")
    return result

def normalized(values):
    return [" ".join(v.split()) for v in values] if isinstance(values,list) else None

def project(url,status,headers,body,ordinal):
    h={k:tuple(v) for k,v in headers.items()}
    n=inspect_response(Claim(ordinal,"page",url,1,"vendure-user-agent"),
        Response(status,body,{k:", ".join(v) for k,v in h.items()},header_lines=h))
    resp=HtmlResponse(url=url,status=status,body=body,headers=dict(h))
    # Inspect the independent HTML tree even on HTTP 404; the production
    # HTML metadata contract is only evaluated for its observed HTML state.
    doc=resp.selector
    bases=doc.xpath("//head/base[@href]/@href").getall()
    base=(resolve(url,bases[0]) if bases else url) or url
    canon=[]
    for v in doc.xpath("//link[@rel]"):
        if "canonical" in v.attrib.get("rel","").lower().split():
            target=resolve(base,v.attrib.get("href",""))
            canon.append((key(target) if target else None,"head" if v.xpath("ancestor::head") else "body"))
    title=[" ".join("".join(v.root.itertext()).split()) for v in doc.xpath("//title[not(ancestor::template or ancestor::svg)]")]
    robots=doc.xpath("//meta[translate(normalize-space(@name),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='robots']/@content").getall()
    row={"status":status,"reference_titles":title,"reference_canonicals":canon,
         "reference_robots":robots,"native_reason":n.reason,"native_noindex":n.data.get("noindex"),
         "native_canonical":n.data.get("canonical"),"comparison":"not_applicable_nonhtml_or_non200"}
    if status==200 and n.reason=="html":
        _,d=extraction(resp)
        nc=[(key(v["target"]) if v.get("target") else None,v["placement"])
            for v in n.data.get("canonical_evidence",[]) if v.get("source")=="html"]
        left={"titles":normalized(n.data.get("titles")),"h1":normalized(n.data.get("h1")),
              "descriptions":normalized(n.data.get("descriptions")),
              "meta_robots":normalized(n.data.get("meta_robots")),
              "canonicals":nc}
        right={"titles":normalized(d["titles"]),"h1":normalized(d["h1"]),
               "descriptions":normalized(d["descriptions"]),"meta_robots":normalized(d["meta_robots"]),
               "canonicals":canon}
        row["field_matches"]={k:(left[k]==right[k] if left[k] is not None and right[k] is not None else None)
                              for k in left}
        row["comparison"]="match" if all(v is True for v in row["field_matches"].values()) else "review"
    elif status==200:
        row["comparison"]="review"
    return row

def run(client,selected,out,*,clock=time.monotonic,wait=time.sleep):
    out.mkdir(parents=True,exist_ok=False);(out/"bodies").mkdir()
    started=clock();total=0;rows=[];halt=None
    for case in selected:
        for agent,ua in AGENTS.items():
            url=case["url"]
            p=urlsplit(url)
            if (p.scheme,p.netloc)!=("http","127.0.0.1:18766") or p.fragment or p.username or p.password:
                raise ValueError("out-of-scope fixture URL")
            if clock()-started>MAX_SECONDS:raise TimeoutError("agent review time budget")
            client.cookies.clear()
            with client.stream("GET",url,headers={"User-Agent":ua,"Accept":"text/html","Accept-Encoding":"identity"}) as response:
                if str(response.url)!=url or response.status_code not in (200,404,410):
                    raise ValueError("unexpected response identity/status")
                if response.status_code!=200 and case["kind"]!="known_missing":
                    raise ValueError("unexpected missing valid fixture")
                body=bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if clock()-started>MAX_SECONDS:raise TimeoutError("agent review time budget")
                    if len(body)+len(chunk)>MAX_BODY or total+len(body)+len(chunk)>MAX_TOTAL:
                        raise ValueError("agent review body budget")
                    body.extend(chunk)
                body=bytes(body)
                headers={h:response.headers.get_list(h) for h in ("content-type","x-robots-tag","link","vary","cache-control") if h in response.headers}
                if not ",".join(headers.get("content-type",[])).lower().startswith("text/html"):
                    raise ValueError("expected HTML response")
            name=f"bodies/{len(rows):03d}.body";(out/name).write_bytes(body);total+=len(body)
            row={"url":url,"kind":case["kind"],"locale":case["locale"],"agent":agent,
                 "body":name,"bytes":len(body),"sha256":sha(body),"headers":headers,
                 **project(url,response.status_code,headers,body,len(rows)+1)}
            rows.append(row)
            wait(.15)
    by_agent={a:Counter() for a in AGENTS}
    fields=Counter()
    pairs=defaultdict(dict)
    for r in rows:
        c=by_agent[r["agent"]];c["responses"]+=1;c["status_"+str(r["status"])]+=1
        locations={p for _,p in r["reference_canonicals"]}
        for place in locations:c["canonical_"+place+"_pages"]+=1
        if not locations:c["canonical_absent_pages"]+=1
        c["comparison_"+r["comparison"]]+=1
        for field,value in r.get("field_matches",{}).items():
            fields[field+(":match" if value is True else ":different" if value is False else ":unavailable")]+=1
        pairs[r["url"]][r["agent"]]=r
    changes={}
    for agent in AGENTS:
        if agent=="crawler":continue
        counts=Counter()
        for variants in pairs.values():
            a,b=variants["crawler"],variants[agent]
            for field in ("status","reference_titles","reference_canonicals","reference_robots"):
                if a[field]!=b[field]:counts[field+"_changed"]+=1
            if [t for t,_ in a["reference_canonicals"]]==[t for t,_ in b["reference_canonicals"]] and a["reference_canonicals"]!=b["reference_canonicals"]:
                counts["same_canonical_targets_different_placement"]+=1
        changes[agent]=dict(counts)
    m={"engine":VERSION,"scope":"authorized loopback source UA variants; no actual search-engine request or rendered DOM",
       "sample":len(selected),"responses":len(rows),"bytes":total,"seconds":round(clock()-started,3),
       "by_agent":{k:dict(v) for k,v in by_agent.items()},"field_counts":dict(fields),
       "agent_changes_vs_crawler":changes,
       "known_missing":[{k:r[k] for k in ("locale","agent","status","reference_titles","reference_robots","native_noindex")} for r in rows if r["kind"]=="known_missing"],
       "source_manifest_sha256":CASES["scale"]["sha"]}
    dump(out/"rows.json",rows);dump(out/"summary.json",m)
    print(json.dumps(m,ensure_ascii=True),flush=True)
    print("summary_sha256",sha((out/"summary.json").read_bytes()),flush=True)
    return m

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live-local",action="store_true",help="Explicit opt-in to bounded local fixture GET requests")
    a=p.parse_args()
    if not a.live_local:p.error("--live-local required")
    manifest_check(a.corpus.resolve(),"scale")
    source=json.loads((a.corpus/"manifest.json").read_text(encoding="utf-8"))
    selected=select_routes(source["responses"])
    with httpx.Client(follow_redirects=False,trust_env=False,timeout=10) as client:
        run(client,selected,a.output)

if __name__=="__main__":main()
