"""Bounded four-page public next-intl demonstration capture and offline review."""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit,urljoin

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.kubernetes_sitemap_hreflang import AGENT,TOKEN,require,digest,dump
from experiments.kubernetes_html_clusters import atomic
from experiments.vendure_hreflang_review import header_rows,ACTIVE,expected,actual,native_rows
from crawler import Crawl,Profile,Response
from crawl_runner import run_crawl
from crawler_cli import VERSION
from audit import audit_report
from findings import collect

BASE="https://next-intl-example-app-router.vercel.app"
ROBOTS=BASE+"/robots.txt"
PAGES=tuple(BASE+x for x in ("/en","/de","/en/pathnames","/de/pfadnamen"))
INTERVAL=5.0
MAX_BODY=2*1024**2
MAX_TOTAL=10*1024**2
MAX_SECONDS=100
HEADERS=("content-type","content-encoding","retry-after","location","link","x-robots-tag")


def policy(status,body,headers):
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    require(not headers.get("retry-after"),"robots retry-after")
    require(status==200 and headers.get("content-type",[""])[0].split(";",1)[0].strip().lower()=="text/plain","robots unavailable or unexpected format")
    text=body.decode("utf-8-sig",errors="strict")
    p=Protego.parse(text);native=RobotsPolicy.parse(text,TOKEN)
    require(all(p.can_fetch(u,TOKEN) and native.can_fetch(u) for u in PAGES),"robots denial or disagreement")
    delay=max(INTERVAL,float(p.crawl_delay(TOKEN) or 0))
    require(delay<=10,"robots delay exceeds budget")
    return delay


def capture(out):
    import httpx
    out.mkdir(parents=True,exist_ok=False)
    (out/"bodies").mkdir()
    path=out/"manifest.json"
    m={"agent":AGENT,"pages":list(PAGES),"attempts":[],"responses":[],"complete":False,"halt":None}
    atomic(path,m)
    total=0;delay=INTERVAL;last=None;started=time.monotonic()
    try:
        with httpx.Client(timeout=12,follow_redirects=False,trust_env=False,headers={"User-Agent":AGENT,"Accept-Encoding":"identity"}) as client:
            for url in (ROBOTS,*PAGES):
                if last is not None:time.sleep(max(0,last+delay-time.monotonic()))
                require(time.monotonic()-started<MAX_SECONDS,"time budget")
                m["attempts"].append(url);atomic(path,m)
                client.cookies.clear()
                with client.stream("GET",url) as r:
                    require(str(r.url)==url,"response URL mismatch")
                    require(r.headers.get("content-encoding","identity").lower()=="identity","unexpected encoding")
                    h={k:r.headers.get_list(k) for k in HEADERS if k in r.headers}
                    b=bytearray()
                    for chunk in r.iter_bytes(65536):
                        require(len(b)+len(chunk)<=MAX_BODY and total+len(b)+len(chunk)<=MAX_TOTAL and time.monotonic()-started<MAX_SECONDS,"body/time budget")
                        b.extend(chunk)
                    b=bytes(b)
                    name=f"bodies/{len(m['responses']):02d}.body"
                    with (out/name).open("xb") as f:
                        f.write(b);f.flush()
                        import os
                        os.fsync(f.fileno())
                    total+=len(b)
                    m["responses"].append({"url":url,"status":r.status_code,"headers":h,"body":name,"bytes":len(b),"sha256":digest(b)})
                    atomic(path,m)
                    last=time.monotonic()
                    require(not h.get("retry-after"),"retry-after")
                    if url==ROBOTS:
                        delay=policy(r.status_code,b,h)
                    else:
                        require(r.status_code==200 and h.get("content-type",[""])[0].split(";",1)[0].lower()=="text/html","unexpected page response")
                    print(json.dumps({"url":url,"status":r.status_code,"link":h.get("link",[]),"bytes":len(b)}),flush=True)
        m["complete"]=True
    except Exception as e:m["halt"]=type(e).__name__+": "+str(e)[:160]
    finally:
        m.update(bytes=total,interval=delay,seconds=round(time.monotonic()-started,3))
        atomic(path,m)
    print(json.dumps({k:v for k,v in m.items() if k not in ("responses","attempts")}),flush=True)
    require(m["complete"],"capture incomplete: "+str(m["halt"]))


def load(root):
    m=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    require(m["agent"]==AGENT and m["pages"]==list(PAGES) and m["attempts"]==[ROBOTS,*PAGES] and m["complete"] is True and m["halt"] is None,"capture plan/completion")
    require([r["url"] for r in m["responses"]]==m["attempts"],"response population")
    records={};total=0
    for r in m["responses"]:
        p=(root/r["body"]).resolve()
        require(p.parent==(root/"bodies").resolve() and p.stat().st_size<=MAX_BODY,"body bound")
        b=p.read_bytes()
        require(len(b)==r["bytes"] and digest(b)==r["sha256"] and not r["headers"].get("retry-after"),"body receipt")
        total+=len(b)
        records[r["url"]]=(r["status"],b,r["headers"])
    require(total==m["bytes"] and total<=MAX_TOTAL,"capture byte total")
    require(m["interval"]>=policy(*records[ROBOTS]),"robots pacing")
    require(all(records[u][0]==200 and records[u][2].get("content-type",[""])[0].split(";",1)[0].lower()=="text/html" for u in PAGES),"page status or MIME")
    require(all(h.get("content-encoding",["identity"])==["identity"] for _,_,h in records.values()),"capture encoding")
    return records


def target(base,href):
    require(href and href.strip()==href and not any(c.isspace() for c in href) and not any(c in href for c in ("\\","%")),"unsupported alternate URL")
    u=urlsplit(urljoin(base,href))
    require(u.scheme=="https" and u.netloc==urlsplit(BASE).netloc and not u.fragment and not u.query and not any(x in (".","..") for x in u.path.split("/")),"unexpected alternate target")
    return BASE+(u.path or "/")


def reference(url,body,headers):
    from lxml import html
    body.decode("utf-8",errors="strict")
    doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    bases=doc.xpath("//base[@href and "+ACTIVE+"]/@href")
    base=target(url,bases[0]) if bases else url
    rows=[]
    for node in doc.xpath("//link[@hreflang and "+ACTIVE+"]"):
        if "alternate" in node.get("rel","").lower().split():
            rows.append(("html",node.get("hreflang"),node.get("href",""),bool(node.xpath("ancestor::head")),bool(node.xpath("ancestor::body"))))
    rows+=header_rows(headers.get("link",[]))
    result=[]
    for method,lang,href,head,body_flag in rows:
        norm=lang.strip().lower()
        require(norm in ("en","de","x-default"),"unexpected locale")
        result.append((method,lang,href,norm,target(base if method=="html" else url,href),head,body_flag))
    return result


def review(root,out):
    records=load(root)
    refs={u:reference(u,*records[u][1:]) for u in PAGES}
    docs={u:Response(status,b,{k:", ".join(v) for k,v in h.items()},header_lines={k:tuple(v) for k,v in h.items()}) for u,(status,b,h) in records.items()}
    out.mkdir(parents=True,exist_ok=False)
    calls=Counter()
    def fetch(c,**kw):
        require(c.url in docs and c.kind in ("robots","page"),"unapproved fixture request")
        calls[c.url]+=1
        return docs[c.url]
    tick=[1000.]
    def clock():return tick[0]
    def wait(s):tick[0]+=s
    with Crawl(out/"crawl.sqlite",Profile(BASE+"/",mode="list",entry_urls=PAGES,product_token=TOKEN,request_interval=0,max_attempts=1,max_discovered=20,canonical_targets=False,resources=False,probe_sitemap=False)) as crawl:
        result=run_crawl(crawl,fetch,max_requests=5,deadline=clock()+3600,wall_clock=clock,monotonic_clock=clock,wait=wait)
        report=crawl.report()
        require(crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not crawl.db.execute("PRAGMA foreign_key_check").fetchone(),"database integrity")
    pages={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    require(set(pages)==set(PAGES) and calls==Counter(docs.keys()) and all(t["state"]=="done" and t["reason"]=="html" and t["http_status"]==200 for t in pages.values()),"durable population")
    counts=Counter();diffs=[]
    for u in PAGES:
        n=native_rows(pages[u])
        for method in ("html","http_link"):
            a,b=Counter(x for x in n if x[0]==method),Counter(x for x in refs[u] if x[0]==method)
            counts[method+"_checks"]+=1
            counts[method+"_occurrences"]+=sum(b.values())
            counts[method+"_positive_pages"]+=bool(b)
            if a!=b:diffs.append({"url":u,"field":method,"native":list(a.elements()),"reference":list(b.elements())})
    states=Counter();pairs=set();rules={};conflicts={}
    if not diffs:
        audit=audit_report(report,profile="standard")
        by={r["url"]:r for r in audit["markup"]["hreflang"]["pages"]}
        require(set(by)==set(PAGES),"graph population")
        for u in PAGES:
            want,rr=expected(u,refs);got=actual(by[u])
            rules.update(rr)
            conflicts[(u,None,None,None)]="FAIL" if want["conflicts"] else "PASS" if refs[u] else "NOT_APPLICABLE"
            for k in want:
                counts["graph_checks"]+=1
                if want[k]!=got[k]:diffs.append({"url":u,"field":"graph."+k})
            for key,n in want["annotations"].items():
                states[key[0]+":"+key[8]]+=n
                if key[0]=="http_link" and key[8]=="observed":pairs.add(tuple(sorted((u,key[4]))))
            for a in by[u]["annotations"]:
                status=200 if a["target"] in refs else None
                info=a["target_observation"]
                counts["target_status_checks"]+=1
                if info["http_status"]!=status or info["non_200"]!=(False if status==200 else None):diffs.append({"url":u,"field":"target_status"})
        actual_rules={"markup.hreflang.return":{},"markup.hreflang.conflict":{}}
        for f in collect(report,audit).values():
            if f["rule_id"] in actual_rules:
                d=f["discriminator"] or [None,None]
                actual_rules[f["rule_id"]][(f["url"],f["target"],*d)]=f["status"]
        for name,ref in (("markup.hreflang.return",rules),("markup.hreflang.conflict",conflicts)):
            for k in sorted(set(ref)|set(actual_rules[name]),key=str):
                counts["rule_checks"]+=1
                if ref.get(k)!=actual_rules[name].get(k):diffs.append({"rule":name,"identity":k,"reference":ref.get(k),"native":actual_rules[name].get(k)})
    summary={"engine":VERSION,"manifest_sha256":digest((root/"manifest.json").read_bytes()),"counts":dict(counts),"reciprocal_http_pairs":len(pairs),"states":dict(states),"fixture_attempts":sum(calls.values()),"differences":len(diffs),"live_requests":0}
    dump(out/"summary.json",summary);dump(out/"differences.json",diffs)
    print(json.dumps(summary),flush=True)
    require(not diffs,"comparison differences")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--capture",type=Path)
    p.add_argument("--review",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if a.capture and a.live and not a.review and not a.output:capture(a.capture)
    elif a.review and a.output and not a.live and not a.capture:review(a.review,a.output)
    else:p.error("explicit capture or offline review")
