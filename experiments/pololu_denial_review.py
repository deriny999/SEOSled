"""Native fail-closed List review of the exact observed Pololu robots policy.

Only the two genuinely denied comparison URLs are in the replay. No
document response is fabricated, no additional network call is permitted.
The four allowed but unattempted URLs stay outside this regression scope.
"""
from __future__ import annotations
import argparse,json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from audit import audit_report
from findings import collect
from experiments import pololu_catalog_pilot as p
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

MANIFEST_SHA="abf8aa1df07f514a18393a61ded7406fd9b1f057b0957fe98bb5bcef3d7b8f09"
BODY_SHA="12f966e37e27a1bf457915ca8995ce6ab18f79c98be3680651ff2d9e5f104bb9"
DENIED=(p.BASE+"/search/compare/51",p.BASE+"/search/compare/60")
RULES={"http.page":1,"index.noindex":5,"meta.title.missing":1,
       "canonical.missing":1,"graph.orphan":1}

def load(root):
    raw=(root/"manifest.json").read_bytes()
    require(sha256(raw).hexdigest()==MANIFEST_SHA,"original halt manifest")
    m=json.loads(raw)
    require(m["agent"]==p.collector.AGENT and m["pages"]==list(p.PAGES)
            and m["attempts"]==[p.ROBOTS] and len(m["responses"])==1
            and not m["complete"] and m["halt"]=="ValueError: fixed catalogue robots denial or disagreement",
            "original fixed-scope halt")
    row=m["responses"][0]
    require(row["url"]==p.ROBOTS and row["status"]==200 and row["headers"]=={"content-type":["text/plain"]}
            and row["bytes"]==378 and row["sha256"]==BODY_SHA,"actual robots response identity")
    f=(root/row["body"]).resolve()
    require(f.parent==(root/"bodies").resolve() and f.stat().st_size==378,"robots body path/size")
    body=f.read_bytes()
    require(sha256(body).hexdigest()==BODY_SHA and m["bytes"]==len(body),"actual robots body hash")
    d=p.decisions(row["status"],body,row["headers"])
    require(d["all_agree"] and not d["all_allowed"]
            and tuple(x["url"] for x in d["rows"] if not x["native_allowed"])==DENIED,
            "actual independent robots decisions")
    headers={k:tuple(v) for k,v in row["headers"].items()}
    return d,Response(200,body,{"content-type":"text/plain"},header_lines=headers)

def replay(response,db):
    import httpx
    profile=Profile(p.BASE+"/",mode="list",entry_urls=DENIED,product_token=p.collector.TOKEN,
                    request_interval=5,max_attempts=1,max_discovered=100,resources=False,probe_sitemap=False)
    calls=[];tick=[1000.]
    def clock():return tick[0]
    def wait(s):tick[0]+=s
    def fetch(c,**kw):
        require(c.kind=="robots" and c.url==p.ROBOTS and not calls,"unexpected denied document/retry")
        calls.append(c.url);return response
    with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
        with Crawl(db,profile) as crawl:
            result=run_crawl(crawl,fetch,max_requests=10,deadline=clock()+600,
                             wall_clock=clock,monotonic_clock=clock,wait=wait)
            report=crawl.report()
            require(crawl.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                    and not crawl.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
            findings=collect(report,audit_report(report,profile="standard"))
        tasks,edges,attempts=projection(db)
    pages=[x for x in tasks if x["kind"]=="page"]
    require(calls==[p.ROBOTS] and result.network_attempts==1 and result.stop_reason is None,
            "robots-only execution")
    require(len(pages)==2 and {x["url"] for x in pages}==set(DENIED)
            and all(x["state"]=="skipped" and x["reason"]=="robots" and x["attempts"]==0
                    and x["http_status"] is None and x["observation"]=={} for x in pages),
            "denied pages remain unobserved")
    require(len(tasks)==3 and not edges and len(attempts)==1 and attempts[0][0]=="robots"
            and attempts[0][3]==200,"durable robots-only projection")
    require(report["complete"] and not report["ready_for_analysis"] and report["html_pages"]==0,
            "completed queue is not completed analysis")
    states=Counter()
    for u in DENIED:
        rows=[x for x in findings.values() if x["url"]==u and x["rule_id"] in RULES]
        require(Counter(x["rule_id"] for x in rows)==RULES and all(x["status"]=="UNKNOWN" for x in rows),
                "unobserved SEO evidence must remain UNKNOWN")
        states.update(x["rule_id"]+":"+x["status"] for x in rows)
    return {"fixture_requests":1,"actual_network_requests":0,"denied_page_requests":0,
            "denied_pages":2,"page_states":{"skipped":2},"page_reasons":{"robots":2},
            "selected_rules":dict(states),"selected_rule_checks":sum(states.values()),
            "html_pages":0,"queue_complete":True,"ready_for_analysis":False,
            "durable":{"tasks":3,"edges":0,"attempts":1}}

def run(root,out):
    decisions,response=load(root)
    out.mkdir(parents=True,exist_ok=False)
    result={"schema":"pololu-observed-robots-denial-v1","engine":VERSION,
            "source_manifest_sha256":MANIFEST_SHA,"source_body_sha256":BODY_SHA,
            "decisions":decisions,"review":replay(response,out/"crawl.sqlite"),
            "accepted_denial_scope":True,"catalogue_capture_accepted":False,
            "allowed_unattempted_pages":4}
    require(sha256((root/"manifest.json").read_bytes()).hexdigest()==MANIFEST_SHA,"original manifest preserved")
    with (out/"summary.json").open("xb") as f:f.write(encoded(result))
    print(json.dumps(result),flush=True)
    return result

if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__);q.add_argument("--root",type=Path,required=True);q.add_argument("--output",type=Path,required=True);a=q.parse_args();run(a.root,a.output)

