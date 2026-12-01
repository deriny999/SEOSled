"""Known-answer durable redirect and unbounded-query trap fixtures, no network."""
from __future__ import annotations
import argparse
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys
from time import monotonic
from urllib.parse import urlsplit,parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audit import audit_report,redirect_outcomes
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from findings import collect

BASE="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}
ROBOTS=Response(200,b"User-agent: *\nDisallow: /private/\n",{"content-type":"text/plain"})
RULE="http.redirect_chain"

def verify_db(c):
    assert c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    assert c.db.execute("PRAGMA foreign_key_check").fetchall()==[]

def redirect_fixture(out):
    chain_count=1000;loop_count=79;feed_count=120;error_count=31
    urls=lambda label,i:f"{label}/{i:04d}"
    targets={}
    for i in range(chain_count):targets[urls("chain",i)]=urls("chain",i+1) if i+1<chain_count else "ok"
    for i in range(loop_count):targets[urls("loop",i)]=urls("loop",(i+1)%loop_count)
    for i in range(feed_count):targets[urls("feed",i)]=urls("loop",i%loop_count)
    for i in range(error_count):targets[urls("error",i)]="gone"
    targets.update(external="https://external.test/target",blocked="private/hidden")
    pages=set(targets)|{"ok","gone","invalid","private/hidden"}
    entries=("chain/0000","loop/0000",*(urls("feed",i) for i in range(feed_count)),
             *(urls("error",i) for i in range(error_count)),"external","blocked","invalid")
    profile=Profile(BASE,mode="list",entry_urls=tuple(BASE+x for x in entries),
                    request_interval=0,max_attempts=1,max_discovered=256,max_pages=240)
    calls=Counter();started=monotonic()
    def fetch(c,**kw):
        assert c.url.startswith(BASE) and "/private/" not in c.url
        calls[c.url]+=1
        if c.kind=="robots":return ROBOTS
        p=c.url[len(BASE):]
        if p in targets:
            v=targets[p];return Response(301 if p.startswith("chain/") else 302,
                headers={"location":v if v.startswith("https://") else "/"+v})
        if p=="ok":return Response(200,b"<title>OK</title><main><h1>OK</h1></main>",HTML)
        if p=="gone":return Response(404)
        if p=="invalid":return Response(302,headers={"location":""})
        raise AssertionError("unexpected fixture request "+p)
    path=out/"redirects.sqlite"
    with Crawl(path,profile) as c:
        first=run_crawl(c,fetch,max_requests=100,deadline=monotonic()+60)
        assert first.stop_reason=="request_budget"
        verify_db(c);partial=c.report()
    assert not partial["complete"]
    frozen=dict(calls)
    # Change only allowed operational caps; semantic scope and observations are unchanged.
    with Crawl(path,replace(profile,max_discovered=2000,max_pages=1900),
               allow_operational_changes=True) as c:
        second=run_crawl(c,fetch,max_requests=2000,deadline=monotonic()+300)
        assert second.stop_reason is None
        verify_db(c);report=c.report()
    # A deliberately invalid Location is a terminal failed task. The
    # engine correctly discloses incomplete coverage even though the queue
    # is exhausted; never equate exhaustion with a successful crawl.
    assert not report["complete"] and not report["coverage"]["discovery_lost"]
    assert report["coverage"]["deferred_tasks"]==0
    assert report["counts"]["pending"]==report["counts"]["leased"]==0
    assert report["counts"]["failed"]==report["counts"]["skipped"]==1
    assert set(calls)=={BASE+"robots.txt"}|{BASE+x for x in pages-{"private/hidden"}}
    assert all(v==1 for v in calls.values())
    assert all(calls[u]==v for u,v in frozen.items())
    tasks={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    assert set(tasks)=={BASE+x for x in pages}
    outcomes=redirect_outcomes(tasks,report["links"])
    # Independent ordinary walk on exact fixture identities, no production
    # resolver, memoized algorithm or expected-result inference from output.
    for start in targets:
        current=start;visited=[]
        while current in targets and current not in visited:
            visited.append(current);current=targets[current]
        actual=outcomes[BASE+start]
        assert actual["observed_redirects"]==len(visited),(start,actual)
        if current in visited:
            assert actual["outcome"]=="loop" and actual["loop_at"]==BASE+current
            assert actual["loop_length"]==len(visited)-visited.index(current)
        elif current in ("private/hidden","https://external.test/target"):
            assert actual["outcome"]=="unobserved"
        else:
            assert actual["outcome"]=="final_http" and actual["final_http_status"]==({"ok":200,"gone":404}[current])
    assert outcomes[BASE+"invalid"]["outcome"]=="invalid_location",outcomes[BASE+"invalid"]
    a=audit_report(report,profile="standard")
    rows=collect(report,a)
    rules={v["url"]:v for v in rows.values() if v["rule_id"]==RULE}
    expected={}
    for i in range(chain_count):expected[BASE+urls("chain",i)]="PASS"
    for name,n in (("loop",loop_count),("feed",feed_count),("error",error_count)):
        for i in range(n):expected[BASE+urls(name,i)]="FAIL"
    expected.update({BASE+"invalid":"FAIL",BASE+"external":"UNKNOWN",BASE+"blocked":"UNKNOWN",
                     BASE+"private/hidden":"UNKNOWN",BASE+"ok":"PASS",BASE+"gone":"NOT_APPLICABLE"})
    assert {u:r["status"] for u,r in rules.items()}==expected
    assert len({rules[BASE+urls("loop",i)]["group_id"] for i in range(loop_count)})==1
    assert len({rules[BASE+urls("feed",i)]["group_id"] for i in range(feed_count)})==1
    assert rules[BASE+"loop/0000"]["group_id"]==rules[BASE+"feed/0000"]["group_id"]
    assert a["links"]["redirects"]==[]
    return {"page_tasks":len(tasks),"observed_redirects":len(outcomes),
            "first_invocation_requests":first.network_attempts,"resumed_requests":second.network_attempts,
            "unique_fixture_requests":len(calls),"duplicate_requests":sum(v-1 for v in calls.values()),
            "rule_counts":dict(Counter(expected.values())),"longest_successful_chain":chain_count,
            "cycle_length":loop_count,"cycle_feeders":feed_count,"independent_outcome_mismatches":0,
            "sqlite_quick_check":"ok","foreign_key_errors":0,"complete":report["complete"],
            "queue_exhausted":True,"expected_failed_tasks":report["counts"]["failed"],
            "expected_robots_skipped":report["counts"]["skipped"],"deferred_tasks":report["coverage"]["deferred_tasks"],
            "seconds":round(monotonic()-started,3)}

def trap_fixture(out):
    # Infinite generated family: never follow a real site. Exercise the
    # production page/discovery caps on query identities and preserve frontier.
    variants=("/filter?color=blue&size=m","/filter?size=m&color=blue",
              "/filter?facets=2&facets=3","/filter?facets=3&facets=2",
              "/filter?","/filter","/catalog/a%2Fb","/catalog/a/b")
    profile=Profile(BASE,mode="spider",request_interval=0,max_attempts=1,
                    max_discovered=85,max_pages=80)
    calls=Counter();started=monotonic()
    def anchor(path):return '<a href="'+escape(path,quote=True)+'">Next</a>'
    def fetch(c,**kw):
        assert c.url.startswith(BASE) and "/private/" not in c.url
        calls[c.url]+=1
        if c.kind=="robots":return ROBOTS
        if c.url==BASE:
            links=[f"/trap?branch={i}&step=0" for i in range(60)]
            links.extend(variants)
            links.extend(("/private/hidden","https://external.test/x"))
        else:
            u=urlsplit(c.url)
            if u.path=="/trap":
                q=parse_qs(u.query)
                i=int(q["branch"][0]);step=int(q["step"][0])
                links=[f"/trap?branch={i}&step={step+1}",f"/trap?branch={i}&step={step}#duplicate"]
            elif c.url in {BASE+v.lstrip("/") for v in variants}:
                links=[]
            else:raise AssertionError("unexpected URL "+c.url)
        return Response(200,("<title>Trap fixture</title><main>"+"".join(anchor(x) for x in links)+"</main>").encode(),HTML)
    path=out/"trap.sqlite"
    results=[]
    for cap,disc in ((80,85),(240,250)):
        with Crawl(path,replace(profile,max_pages=cap,max_discovered=disc),allow_operational_changes=cap!=80) as c:
            r=run_crawl(c,fetch,max_requests=cap+10,deadline=monotonic()+120)
            assert r.stop_reason is None
            verify_db(c);report=c.report()
        assert not report["complete"] and not report["coverage"]["discovery_lost"]
        assert report["coverage"]["deferred_tasks"]>0
        assert report["counts"]["pending"]==0 and report["counts"]["leased"]==0
        count=sum(t["kind"]=="page" for t in report["tasks"])
        assert count==cap
        results.append({"page_cap":cap,"page_tasks":count,"deferred_tasks":report["coverage"]["deferred_tasks"],
                        "discovery_lost":report["coverage"]["discovery_lost"],"complete":report["complete"],
                        "unique_fixture_requests":len(calls)})
    assert all(v==1 for v in calls.values())
    assert all(BASE+v.lstrip("/") in calls for v in variants)
    assert BASE+"private/hidden" not in calls
    assert all("#" not in u for u in calls)
    return {"stages":results,"distinct_query_and_path_controls":len(variants),
            "duplicate_requests":sum(v-1 for v in calls.values()),"sqlite_quick_check":"ok",
            "foreign_key_errors":0,"seconds":round(monotonic()-started,3)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    result={"engine":VERSION,"scope":"known-answer offline durable fixtures; no network"}
    result["redirects"]=redirect_fixture(a.output)
    print(json.dumps({"stage":"redirects",**result["redirects"]}),flush=True)
    result["trap"]=trap_fixture(a.output)
    print(json.dumps({"stage":"trap",**result["trap"]}),flush=True)
    (a.output/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print("summary_sha256",sha256((a.output/"summary.json").read_bytes()).hexdigest(),flush=True)

if __name__=="__main__":main()
