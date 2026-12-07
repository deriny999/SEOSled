"""Verify a preserved real robots 429 halt and the native fail-closed path.

Replay only the original observed robots response in a new database.
The seven unattempted HTML addresses are not supplied synthetic responses.
No live network, retries, policy bypass or runtime change.
"""
from __future__ import annotations
import argparse,json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from experiments import obp_catalog_pilot as pilot
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

OBSERVED_BODY_SHA="893ae88b0ffd24ac82874661d47d6c0f6238be40c591592a1a8f84d99fd79bcf"

def load(root):
    path=root/"manifest.json";raw=path.read_bytes();m=json.loads(raw)
    require(m["agent"]==pilot.collector.AGENT and m["pages"]==list(pilot.PAGES)
            and m["attempts"]==[pilot.ROBOTS] and len(m["responses"])==1
            and m["complete"] is False and m["halt"]=="ValueError: fresh robots unavailable",
            "preserved stopped scope")
    row=m["responses"][0]
    require(row["url"]==pilot.ROBOTS and row["status"]==429
            and row["sha256"]==OBSERVED_BODY_SHA and row["bytes"]==25117
            and row["headers"]=={"content-type":["text/html; charset=utf-8"]},"observed robots rate response")
    p=(root/row["body"]).resolve()
    require(p.parent==(root/"bodies").resolve() and p.stat().st_size==row["bytes"],"captured robots path/length")
    body=p.read_bytes()
    require(sha256(body).hexdigest()==row["sha256"] and m["bytes"]==len(body),"captured robots checksum")
    h={k:tuple(v) for k,v in row["headers"].items()}
    return sha256(raw).hexdigest(),Response(429,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)

def replay(response,db):
    import httpx
    profile=Profile(pilot.BASE+"/",mode="list",entry_urls=pilot.PAGES,
                    product_token=pilot.collector.TOKEN,request_interval=5,
                    max_attempts=1,max_discovered=100,resources=False,probe_sitemap=False)
    calls=[];t=[1000.]
    def clock():return t[0]
    def wait(s):t[0]+=s
    def fetch(c,**kw):
        require(c.kind=="robots" and c.url==pilot.ROBOTS and not calls,"page/retry request forbidden in rate-halt fixture")
        calls.append(c.url)
        return response
    with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden in rate-halt fixture")):
        with Crawl(db,profile) as crawl:
            result=run_crawl(crawl,fetch,max_requests=10,deadline=clock()+600,
                             wall_clock=clock,monotonic_clock=clock,wait=wait)
            report=crawl.report()
            require(crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                    and not crawl.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
        tasks,edges,attempts=projection(db)
    require(calls==[pilot.ROBOTS] and result.network_attempts==1,"only captured robots response")
    robots=[v for v in tasks if v["kind"]=="robots"]
    pages=[v for v in tasks if v["kind"]=="page"]
    require(len(robots)==1 and robots[0]["http_status"]==429
            and robots[0]["reason"]=="retryable_http_response" and robots[0]["state"]=="failed","native unavailable robots evidence")
    require({v["url"] for v in pages}==set(pilot.PAGES)
            and all(v["attempts"]==0 and v["http_status"] is None and v["state"]=="pending" and v["observation"]=={}
                    for v in pages),"unobserved pages remain unobserved")
    require(len(attempts)==1 and attempts[0][0]=="robots" and attempts[0][3]==429
            and not report["complete"] and not report["ready_for_analysis"] and report["html_pages"]==0 and not edges,"incomplete evidence scope")
    return {"fixture_requests":len(calls),"page_requests":0,"observed_robots_status":429,
            "robots_state":robots[0]["state"],"robots_reason":robots[0]["reason"],
            "page_states":dict(__import__("collections").Counter(v["state"] for v in pages)),
            "page_reasons":dict(__import__("collections").Counter(v["reason"] for v in pages)),
            "unobserved_pages":len(pages),"complete":report["complete"],
            "html_pages":report["html_pages"],"stop_reason":result.stop_reason,
            "coverage":report["coverage"],"ready_for_analysis":report["ready_for_analysis"],"durable":{"tasks":len(tasks),"edges":len(edges),"attempts":len(attempts)},
            "max_attempts":1,"actual_network_requests":0}

def run(root,out):
    h,response=load(root)
    out.mkdir(parents=True,exist_ok=False)
    result={"schema":"obp-observed-rate-halt-v1","engine":VERSION,"source_manifest_sha256":h,
            "source_body_sha256":OBSERVED_BODY_SHA,"review":replay(response,out/"crawl.sqlite"),
            "accepted_rate_halt_scope":True,"source_catalog_acceptance":False}
    require(sha256((root/"manifest.json").read_bytes()).hexdigest()==h,"original manifest changed")
    with (out/"summary.json").open("xb") as f:f.write(encoded(result))
    print(json.dumps(result),flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.output)

