"""Offline batch review of the fixed Agenty scale sample.

Only completed, hash-bound batch manifests and revalidated sealed build bytes.
Actual independent Chromium and production List replay; no live browser network.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
import json,sqlite3,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from render_check import _browser_session,_browser_executable,_headers
from audit import audit_report
from findings import collect
from experiments.agenty_capture import BASE,ROBOTS,UA,TOKEN,MIME,INTERVAL,require,digest,declared,mime
from experiments.agenty_scale_capture import fixed_plan,read_records,policy_for,product_witness,BATCH,SAMPLE
from experiments.agenty_browser_review import load as load_pilot,compare,dump,WAIT,FIELDS
from experiments.vendure_browser_review import PROJECT

def response(row,body):
    h={k:tuple(v) for k,v in row["headers"].items()}
    return Response(row["status"],body,{k:", ".join(v) for k,v in h.items()},header_lines=h)


def completed(capture,pilot):
    raw=(capture/"plan.json").read_bytes()
    plan=json.loads(raw);state=json.loads((capture/"state.json").read_bytes())
    require(plan==fixed_plan(pilot) and state["plan_sha256"]==digest(raw),"fixed plan identity")
    batches=state["completed_batches"]
    require([b["batch"] for b in batches]==list(range(1,len(batches)+1)) and len(batches)<=10,"completed batch sequence")
    return plan,state


def load_batch(capture,pilot,n):
    plan,state=completed(capture,pilot)
    require(type(n) is int and 1<=n<=len(state["completed_batches"]),"batch not complete")
    def load_phase(name,sha,expected):
        p=capture/name;raw=(p/"manifest.json").read_bytes()
        require(digest(raw)==sha,"phase manifest hash")
        m=json.loads(raw)
        require(m["plan_sha256"]==state["plan_sha256"] and m["agent"]==UA and m["phase"]==name
                and m["complete"] is True and m["halt"] is None and m["expected"]==expected
                and m["attempts"]==expected,"phase identity")
        return m,read_records(p,m)
    bm,build=load_phase("build",state["build_sha256"],[ROBOTS,*plan["assets"]])
    rows=plan["batches"][n-1];pages=[r["url"] for r in rows]
    m,docs=load_phase(f"batch-{n:02d}",state["completed_batches"][n-1]["sha256"],[ROBOTS,*pages])
    pilot_records,_,_=load_pilot(pilot)
    require(docs[ROBOTS][1]==build[ROBOTS][1]==pilot_records[ROBOTS].body,"robots identity")
    assets={u:x["kind"] for u,x in plan["assets"].items()}
    for phase,rec,urls in ((bm,build,[*assets,*pages]),(m,docs,[*assets,*pages])):
        require(phase["interval"]>=policy_for(rec[ROBOTS][1],rec[ROBOTS][0]["headers"],urls,INTERVAL),"robots pacing")
    for u,x in plan["assets"].items():
        r,b=build[u]
        require(r["kind"]==x["kind"] and mime(r["headers"]) in MIME[x["kind"]] and digest(b)==x["sha256"] and len(b)==x["bytes"],"build bytes")
    require(set(m["witnesses"])==set(pages),"product witness population")
    for row in rows:
        u=row["url"];r,b=docs[u]
        require(r["kind"]=="page" and mime(r["headers"])=="text/html" and declared(u,b)==assets,"document build identity")
        require(product_witness(b,row["id"])==m["witnesses"][u],"product witness receipt")
    records={u:response(*v) for u,v in docs.items()}
    records.update({u:response(*build[u]) for u in assets})
    return records,pages,assets,m,{"plan_sha256":state["plan_sha256"],"build_sha256":state["build_sha256"],
        "batch_sha256":state["completed_batches"][n-1]["sha256"]}


def reference(records,pages,assets,manifest,out):
    result={}
    with _browser_session({"browser_executable":_browser_executable(None)}) as browser:
        for u in pages:
            context=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent=UA)
            served=Counter();blocked=[];errors=[]
            try:
                context.route_web_socket("**/*",lambda ws:ws.close())
                page=context.new_page()
                def route(rt):
                    q=rt.request;t=q.url
                    allowed=q.method=="GET" and ((q.is_navigation_request() and q.frame==page.main_frame and t==u and not served[u])
                              or (not q.is_navigation_request() and t in assets and q.resource_type==assets[t]))
                    if allowed:
                        served[t]+=1;v=records[t]
                        rt.fulfill(status=v.status,headers=_headers(v),body=v.body)
                    else:
                        blocked.append({"url":t[:4096],"type":q.resource_type});rt.abort("blockedbyclient")
                context.route("**/*",route)
                page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                page.goto(u,wait_until="domcontentloaded",timeout=20000)
                page.wait_for_timeout(int(WAIT*1000))
                require(page.url==u and served[u]==1,"reference address")
                fields=page.evaluate(PROJECT)
                witness=product_witness(page.content().encode("utf-8"),manifest["witnesses"][u]["id"])
                environment=page.evaluate("() => ({locale:Intl.DateTimeFormat().resolvedOptions().locale,timezone:Intl.DateTimeFormat().resolvedOptions().timeZone})")
                result[u]={"address_verified":True,"fields":fields,"blocked":blocked,"errors":errors,
                    "served":dict(served),"browser_version":browser.version,"product":witness,"environment":environment}
            finally:context.close()
            if len(result)%5==0:print("reference",len(result),"of",len(pages),flush=True)
    dump(out/"reference.json",result)
    return result


def production(records,pages,assets,out):
    calls=Counter();missing=Counter()
    def fetch(c,**kw):
        calls[c.kind]+=1
        if c.kind=="robots" and c.url==ROBOTS:return records[c.url]
        if c.kind=="page" and c.url in pages:return records[c.url]
        if c.kind=="render_asset" and c.url in assets:return records[c.url]
        if c.kind=="render_asset":
            missing[c.url]+=1
            return Response(None,error="dependency_unavailable",failure_stage="local_dependency",retryable=False)
        raise AssertionError("unapproved fixture request")
    fetch.user_agent=UA
    profile=Profile(BASE+"/",product_token=TOKEN,mode="list",entry_urls=tuple(pages),
        rendering="javascript",render_strategy="full",render_timeout=45,render_wait=WAIT,
        render_max_requests=40,request_interval=0,lease_seconds=75,max_attempts=1,
        max_discovered=50,canonical_targets=False,resources=False,probe_sitemap=False)
    with Crawl(out/"crawl.sqlite",profile) as c:
        result=run_crawl(c,fetch,max_requests=len(pages)*41+10,deadline=time.monotonic()+len(pages)*50+60)
        report=c.report()
        require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not c.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
    require(result.stop_reason is None and calls["page"]==len(pages) and calls["robots"]==1,"fixture population")
    dump(out/"snapshot.json",report)
    return report,{"attempts":result.network_attempts,"calls":dict(calls),"unavailable":dict(missing)}


def reconcile_db(out,report,pages,assets,receipt):
    with closing(sqlite3.connect((out/"crawl.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not db.execute("PRAGMA foreign_key_check").fetchall(),"DB integrity")
        tasks={}
        for k,u,s,a,h,r,o in db.execute("SELECT kind,url,state,attempts,http_status,reason,observation FROM task"):
            tasks[(k,u)]={"kind":k,"url":u,"state":s,"attempts":a,"http_status":h,"reason":r,"observation":json.loads(o or "{}")}
        require(tasks=={(t["kind"],t["url"]):t for t in report["tasks"]},"stored task identity")
        require(set(tasks)=={("robots",ROBOTS),*(("page",u) for u in pages)} and all(t["state"]=="done" for t in tasks.values()),"task population")
        require(db.execute("SELECT count(*) FROM edge").fetchone()[0]==len(report["links"]),"edge denominator")
        attempts=db.execute("SELECT count(*) FROM attempt").fetchone()[0]
        deps=db.execute("SELECT count(*) FROM render_request").fetchone()[0]
        require(attempts==len(report["attempts"])==len(pages)+1 and deps==len(report["render_requests"]),"attempt denominator")
        require(db.execute("SELECT count(*) FROM render_request WHERE finished IS NULL").fetchone()[0]==0,"unfinished reservations")
        require(attempts+deps==receipt["attempts"],"attempt total")
    require(all((r["url"] in assets and r["http_status"]==200 and not r["error"])
             or (r["url"] not in assets and r["http_status"] is None and r["error"]=="dependency_unavailable")
             for r in report["render_requests"]),"dependency identity")
    require(receipt["calls"]=={"robots":1,"page":len(pages),"render_asset":deps},"native fetch accounting")
    require(receipt["unavailable"]==dict(Counter(r["url"] for r in report["render_requests"] if r["error"]=="dependency_unavailable")),"missing dependency accounting")
    return {"tasks":len(tasks),"edges":len(report["links"]),"attempts":attempts,"dependencies":deps,
            "dependency_200":sum(r["http_status"]==200 for r in report["render_requests"]),
            "dependency_unavailable":sum(r["error"]=="dependency_unavailable" for r in report["render_requests"]),"integrity":"ok"}


def summarize(records,pages,assets,manifest,ref,report,receipt,out):
    require(set(ref)==set(pages) and all(r["served"].get(u)==1 and set(r["served"])<={u,*assets} for u,r in ref.items()),"reference fixture identity")
    rows,stats=compare(records,pages,ref,report)
    identity=Counter();categories=Counter();vendors=Counter();stock=Counter();variants=Counter();env=Counter()
    for u in pages:
        a,b=manifest["witnesses"][u],ref[u]["product"]
        keyset=set(a)-{"preview_sha256"}
        require(set(a)==set(b),"product witness fields")
        identity["structural_match" if all(a[k]==b[k] for k in keyset) else "structural_different"]+=1
        identity["preview_equal" if a["preview_sha256"]==b["preview_sha256"] else "preview_changed"]+=1
        categories[a["category"]]+=1;vendors[a["vendor"]]+=1
        stock[str(a["in_stock"]).lower()]+=1;variants["rows"]+=a["variants"]
        variants["unique_skus_per_page_sum"]+=a["variant_skus"];variants["pages_with_variants"]+=a["variants"]>0
        env[ref[u]["environment"]["locale"]+"|"+ref[u]["environment"]["timezone"]]+=1
    rules=Counter();native_errors=Counter()
    for task in report["tasks"]:
        if task["kind"]!="page":continue
        info=task["observation"].get("rendering",{})
        native_errors["pages_with_errors"]+=bool(info.get("errors"))
    for r in collect(report,audit_report(report,profile="standard")).values():
        if r["rule_id"] in ("render.incomplete","meta.title.missing","meta.h1.missing","canonical.missing","canonical.invalid","index.noindex","markup.jsonld","markup.hreflang.conflict"):
            rules[r["rule_id"]+":"+r["status"]]+=1
    db=reconcile_db(out,report,pages,assets,receipt)
    require(sum(stats["counts"].get(f+":"+s,0) for s in ("match","different","unavailable") for f in FIELDS)==len(pages)*len(FIELDS),"field denominator")
    return rows,{**stats,"products":dict(identity),"categories":dict(categories),"vendors":dict(vendors),
                 "stock":dict(stock),"variants":dict(variants),"environment":dict(env),"native_errors":dict(native_errors),
                 "rule_states":dict(rules),"durable":db}


def run(capture,pilot,out,n):
    records,pages,assets,manifest,lineage=load_batch(capture,pilot,n)
    out.mkdir(parents=True,exist_ok=False)
    ref=reference(records,pages,assets,manifest,out)
    report,receipt=production(records,pages,assets,out)
    rows,stats=summarize(records,pages,assets,manifest,ref,report,receipt,out)
    result={"engine":VERSION,"batch":n,"pages":len(pages),**lineage,"native":receipt,**stats,"live_requests":0}
    dump(out/"rows.json",rows);dump(out/"summary.json",result)
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("capture","pilot","output"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--batch",type=int,required=True)
    a=p.parse_args()
    run(a.capture,a.pilot,a.output,a.batch)
