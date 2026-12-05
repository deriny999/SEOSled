"""Reconcile the sealed Agenty browser pilot without rerendering or network."""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
import json,sqlite3,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audit import audit_report
from findings import collect
from experiments.agenty_browser_review import load,compare,dump,PILOT_SHA,FIELDS
from experiments.agenty_capture import require,digest,ROBOTS


def verify(root,review):
    records,pages,assets=load(root)
    snap=json.loads((review/"snapshot.json").read_text(encoding="utf-8"))
    ref=json.loads((review/"reference.json").read_text(encoding="utf-8"))
    summary=json.loads((review/"summary.json").read_text(encoding="utf-8"))
    rows=json.loads((review/"rows.json").read_text(encoding="utf-8"))
    computed,stats=compare(records,pages,ref,snap)
    require(computed==rows and all(summary[k]==v for k,v in stats.items()),"comparison receipt mismatch")
    require(summary["capture_sha256"]==PILOT_SHA and summary["pages"]==len(pages)
            and summary["assets"]==len(assets) and summary["live_requests"]==0,"summary identity")
    require(stats["different_pages"]==0 and all(stats["counts"].get(f+":match")==len(pages) for f in FIELDS),"field acceptance")
    require(all(r["native_verified"] and r["reference_verified"] and r["native_status"]=="partial" for r in rows),"partial capture scope")
    with closing(sqlite3.connect((review/"crawl.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not db.execute("PRAGMA foreign_key_check").fetchall(),"SQLite integrity")
        tasks={}
        for k,u,s,a,h,r,o in db.execute("SELECT kind,url,state,attempts,http_status,reason,observation FROM task"):
            tasks[(k,u)]={"kind":k,"url":u,"state":s,"attempts":a,"http_status":h,"reason":r,"observation":json.loads(o or "{}")}
        require(tasks=={(t["kind"],t["url"]):t for t in snap["tasks"]},"stored task identity")
        require(set(tasks)=={("robots",ROBOTS),*(("page",u) for u in pages)} and all(t["state"]=="done" for t in tasks.values()),"task scope")
        require(db.execute("SELECT count(*) FROM edge").fetchone()[0]==len(snap["links"]),"edge population")
        attempts=db.execute("SELECT count(*) FROM attempt").fetchone()[0]
        deps=db.execute("SELECT count(*) FROM render_request").fetchone()[0]
        require(attempts==len(snap["attempts"])==len(pages)+1 and deps==len(snap["render_requests"]),"attempt population")
        require(db.execute("SELECT count(*) FROM render_request WHERE finished IS NULL").fetchone()[0]==0,"unfinished dependency reservation")
        require(attempts+deps==summary["native"]["attempts"],"attempt total")
    actual=Counter((r["http_status"],r["error"]) for r in snap["render_requests"])
    require(sum(actual.values())==deps,"dependency denominator")
    require(all((r["url"] in assets and r["http_status"]==200 and not r["error"])
                or (r["url"] not in assets and r["http_status"] is None and r["error"]=="dependency_unavailable")
                for r in snap["render_requests"]),"dependency response identity")
    rules=Counter()
    for r in collect(snap,audit_report(snap,profile="standard")).values():
        if r["rule_id"] in ("render.incomplete","meta.title.missing","meta.h1.missing","canonical.missing","canonical.invalid","index.noindex","markup.jsonld","markup.hreflang.conflict"):
            rules[r["rule_id"]+":"+r["status"]]+=1
    require(rules["render.incomplete:FAIL"]==len(pages) and all(k.endswith(":UNKNOWN") or k=="render.incomplete:FAIL" for k in rules),"incomplete DOM finding semantics")
    return {"summary_sha256":digest((review/"summary.json").read_bytes()),"rows_sha256":digest((review/"rows.json").read_bytes()),
            "tasks":len(tasks),"edges":len(snap["links"]),"document_and_robots_attempts":attempts,
            "dependency_attempts":deps,"dependency_statuses":[{"status":s,"error":e,"count":n} for (s,e),n in sorted(actual.items(),key=str)],
            "rule_states":dict(rules),"integrity":"ok","live_requests":0}


def hydration(root,path):
    _,pages,assets=load(root)
    rows=json.loads(path.read_text(encoding="utf-8"))["rows"]
    cases=("default","en-US","UTC","en-US-UTC")
    require(len(rows)==12 and {(r["url"],r["case"]) for r in rows}=={(u,c) for u in pages[1:] for c in cases},"locale matrix identity")
    states=Counter()
    for r in rows:
        require(r["served"].get(r["url"])==1 and set(r["served"])<={r["url"],*assets},"diagnostic fixture scope")
        states[r["case"]+":error_pages"]+=bool(r["errors"])
        states[r["case"]+":date_match"]+=r["source_date"]==r["date"]
    return {"cases":len(rows),"states":dict(states),"sha256":digest(path.read_bytes())}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","review","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--hydration",type=Path)
    a=p.parse_args()
    result=verify(a.root,a.review)
    if a.hydration:result["hydration"]=hydration(a.root,a.hydration)
    dump(a.output,result)
    print(json.dumps(result),flush=True)
