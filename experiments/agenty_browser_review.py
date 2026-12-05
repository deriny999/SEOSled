"""Isolated browser comparison of the sealed public Agenty pilot.

No live browser network. Both engines use exactly the captured documents
and declared typed assets. Missing dependencies remain explicit limits.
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
from crawler import Claim,Crawl,Profile,Response,inspect_response,origin
from crawler_cli import VERSION
from crawl_runner import run_crawl
from render_check import _browser_session,_browser_executable,_headers
from url_resolution import normalize_retrieval_url
from experiments.agenty_capture import BASE,ROBOTS,SITEMAP,UA,TOKEN,MAX_BODY,MAX_TOTAL,MAX_ASSETS,INTERVAL,declared,select_pages,asset_kind,mime,MIME,require,digest
from experiments.vendure_browser_review import PROJECT,canon_obs,canon_ref,norm_text
WAIT=1.2
FIELDS=("titles","h1","descriptions","meta_robots","canonicals","links")
PILOT_SHA="bef649b5e6dc72ac3d248c5cd56db32733db1a71db942dd702dc35f2ef151380"

def dump(p,v):
    with p.open("x",encoding="utf-8") as f:json.dump(v,f,indent=2,ensure_ascii=True)

def load(root,expected=PILOT_SHA):
    raw=(root/"manifest.json").read_bytes()
    require(digest(raw)==expected,"manifest checksum")
    m=json.loads(raw)
    require(m["complete"] is True and m["halt"] is None and m["agent"]==UA and
            m["attempts"]==[r["url"] for r in m["responses"]],"capture history")
    records={};kinds={};total=0
    for r in m["responses"]:
        u=r["url"];p=(root/r["body"]).resolve()
        require(u not in records and p.parent==(root/"bodies").resolve() and p.stat().st_size<=MAX_BODY,"body identity")
        body=p.read_bytes()
        require(r["status"]==200 and len(body)==r["bytes"] and digest(body)==r["sha256"]
                and not r["headers"].get("retry-after"),"body integrity")
        h={k:tuple(v) for k,v in r["headers"].items()}
        records[u]=Response(200,body,{k:", ".join(v) for k,v in h.items()},header_lines=h)
        kinds[u]=r["kind"];total+=len(body)
    require(total==m["bytes"] and total<=MAX_TOTAL,"corpus size")
    pages=select_pages(records[BASE+"/"].body)
    require(m["pages"]==pages and m["attempts"][:6]==[ROBOTS,SITEMAP,*pages],"page plan")
    assets={}
    for u in pages:assets.update(declared(u,records[u].body))
    require(m["assets"]==assets and len(assets)<=MAX_ASSETS and
            set(records)=={ROBOTS,SITEMAP,*pages,*assets},"asset plan")
    for u,k in assets.items():
        require(kinds[u]==asset_kind(u)==k and mime(records[u].header_lines) in MIME[k],"asset type")
    require(all(kinds[u]=="page" and mime(records[u].header_lines)=="text/html" for u in pages),"HTML type")
    require(kinds[ROBOTS]=="robots" and kinds[SITEMAP]=="sitemap","preflight type")
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy
    rt=records[ROBOTS].body.decode("utf-8-sig",errors="strict")
    a=Protego.parse(rt);b=RobotsPolicy.parse(rt,TOKEN)
    require(SITEMAP in list(a.sitemaps) and all(a.can_fetch(u,TOKEN) and b.can_fetch(u)
            for u in [SITEMAP,*pages,*assets]),"robots evidence")
    require(m["interval"]>=max(INTERVAL,float(a.crawl_delay(TOKEN) or 0)),"pacing evidence")
    return records,pages,assets

def reference(records,pages,assets,out):
    result={}
    with _browser_session({"browser_executable":_browser_executable(None)}) as browser:
        print("reference browser",browser.version,flush=True)
        for u in pages:
            context=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent=UA)
            blocked=[];errors=[];served=Counter()
            try:
                context.route_web_socket("**/*",lambda ws:ws.close())
                page=context.new_page()
                def route(rt):
                    q=rt.request;t=q.url
                    allowed=(q.method=="GET" and
                        ((q.is_navigation_request() and q.frame==page.main_frame and t==u and not served[u]) or
                        (not q.is_navigation_request() and t in assets and q.resource_type==assets[t])))
                    if allowed:
                        served[t]+=1
                        v=records[t];rt.fulfill(status=v.status,headers=_headers(v),body=v.body)
                    else:
                        blocked.append({"url":t[:4096],"type":q.resource_type});rt.abort("blockedbyclient")
                context.route("**/*",route)
                page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                page.goto(u,wait_until="domcontentloaded",timeout=20000)
                page.wait_for_timeout(int(WAIT*1000))
                require(page.url==u and served[u]==1,"document attribution")
                fields=page.evaluate(PROJECT)
                result[u]={"address_verified":True,"fields":fields,"blocked":blocked,"errors":errors,
                            "served":dict(served),"browser_version":browser.version}
            finally:context.close()
            print(json.dumps({"reference":len(result),"react":fields["react_attached"],"blocked":len(blocked),"errors":len(errors)}),flush=True)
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
            missing["unavailable_sealed_dependency"]+=1
            return Response(None,error="dependency_unavailable",failure_stage="local_dependency",retryable=False)
        raise AssertionError("unapproved fixture task")
    fetch.user_agent=UA
    profile=Profile(BASE+"/",product_token=TOKEN,mode="list",entry_urls=tuple(pages),
        rendering="javascript",render_strategy="full",render_timeout=45,render_wait=WAIT,
        render_max_requests=40,request_interval=0,lease_seconds=75,max_attempts=1,
        max_discovered=50,canonical_targets=False,resources=False,probe_sitemap=False)
    with Crawl(out/"crawl.sqlite",profile) as c:
        result=run_crawl(c,fetch,max_requests=200,deadline=time.monotonic()+300)
        report=c.report()
        require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and
                not c.db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity")
    require(result.stop_reason is None and calls["page"]==len(pages) and calls["robots"]==1,
            "fixture replay population")
    dump(out/"snapshot.json",report)
    return report,{"attempts":result.network_attempts,"calls":dict(calls),"unavailable":dict(missing)}

def internal(items):
    return Counter(normalize_retrieval_url(u) for u in items if origin(u)==origin(BASE))

def compare(records,pages,ref,report):
    tasks={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    require(set(tasks)==set(pages)==set(ref),"page population")
    counts=Counter();status=Counter();blocked=Counter();denied=Counter();rows=[]
    links=defaultdict(list)
    for e in report["links"]:
        if e["source_kind"]=="page" and e["relation"]=="link":links[e["source"]].append(e["target"])
    for u in pages:
        t=tasks[u];o=t["observation"];info=o.get("rendering",{});cap=info.get("capture",{})
        state=info.get("status","missing");status[state]+=1
        valid=state in ("complete","partial") and cap.get("reason")=="captured" and cap.get("final_url")==u
        rf=ref[u]["fields"]
        row={"url":u,"native_status":state,"native_verified":valid,"reference_verified":ref[u]["address_verified"],
            "reference_react":rf["react_attached"],"reference_errors":len(ref[u]["errors"]),
            "reference_blocked":len(ref[u]["blocked"]),"native_reason":info.get("reason")}
        blocked.update(e["type"] for e in ref[u]["blocked"])
        denied.update(e.get("reason","unknown") for e in info.get("denied",[]) or [])
        counts["native_verified"]+=valid
        counts["reference_verified"]+=ref[u]["address_verified"]
        counts["reference_react"]+=rf["react_attached"]
        counts["reference_error_pages"]+=bool(ref[u]["errors"])
        counts["reference_blocked_pages"]+=bool(ref[u]["blocked"])
        source=inspect_response(Claim(1,"page",u,1,"source"),records[u])
        require(source.reason=="html","source observation")
        src=source.data
        sl=internal(r.target for r in source.references if r.relation=="link")
        changes={}
        if valid:
            a={f:norm_text(o.get(f)) for f in FIELDS[:4]}
            b={f:norm_text(rf.get(f)) for f in FIELDS[:4]}
            a.update(canonicals=canon_obs(o),links=internal(links[u]))
            b.update(canonicals=canon_ref(rf["canonicals"]),links=internal(rf["anchors"]))
            old={f:norm_text(src.get(f)) for f in FIELDS[:4]}
            old.update(canonicals=canon_obs(src),links=sl)
            for f in FIELDS:
                s="unavailable" if a[f] is None or b[f] is None else "match" if a[f]==b[f] else "different"
                counts[f+":"+s]+=1
                changes[f]=old[f]!=b[f]
                if s=="different":row.setdefault("differences",[]).append(f)
            row["field_states"]={f:"unavailable" if a[f] is None or b[f] is None else "match" if a[f]==b[f] else "different" for f in FIELDS}
            row["source_to_reference_changes"]=changes
            row["source_internal_links"]=sum(sl.values())
            row["dom_internal_links"]=sum(b["links"].values())
            counts["source_to_dom_changed_pages"]+=any(changes.values())
        else:
            for f in FIELDS:counts[f+":unavailable"]+=1
        rows.append(row)
    return rows,{"counts":dict(counts),"render_states":dict(status),
                 "reference_blocked_types":dict(blocked),"native_denied_reasons":dict(denied),
                 "different_pages":sum(bool(r.get("differences")) for r in rows)}

def run(root,out):
    records,pages,assets=load(root)
    out.mkdir(parents=True,exist_ok=False)
    ref=reference(records,pages,assets,out)
    report,receipt=production(records,pages,assets,out)
    rows,stats=compare(records,pages,ref,report)
    summary={"engine":VERSION,"capture_sha256":PILOT_SHA,"pages":len(pages),
        "assets":len(assets),"reference_browser":next(iter(ref.values()))["browser_version"],
        "native":receipt,**stats,"live_requests":0}
    dump(out/"rows.json",rows);dump(out/"summary.json",summary)
    print(json.dumps(summary),flush=True)
    return summary

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    run(a.root,a.output)
