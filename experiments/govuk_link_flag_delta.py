"""Verify the bounded Dev.28 change on identical durable GOV.UK replays."""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sqlite3


def readonly(path):
    # The SQLite projection is intentionally independent of the optional
    # Scrapy/lxml research extractor, including in the minimal CI env.
    if not path.is_file():
        raise ValueError("missing SQLite input")
    c=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    return c


def projection(path):
    with closing(readonly(path)) as c:
        if c.execute("PRAGMA quick_check").fetchone()[0]!="ok" or c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("SQLite integrity")
        tasks=[{**dict(r),"observation":json.loads(r["observation"] or "{}")} for r in c.execute(
            "SELECT kind,url,state,attempts,http_status,reason,observation FROM task ORDER BY kind,url")]
        edges=[tuple(r) for r in c.execute("""SELECT t.kind,t.url,e.position,e.relation,e.raw,e.target,e.in_scope,e.context,l.value
            FROM edge e JOIN task t ON t.id=e.source_id LEFT JOIN link_container l ON l.id=e.container_id
            ORDER BY t.kind,t.url,e.position""")]
        attempts=[tuple(r) for r in c.execute("""SELECT t.kind,t.url,a.number,a.http_status,a.reason,a.error,a.failure_stage
            FROM attempt a JOIN task t ON t.id=a.task_id ORDER BY t.kind,t.url,a.number""")]
    return tasks,edges,attempts


def run(before,after,before_errors,after_errors,before_rules,after_rules,out):
    summary=Counter()
    for l,r in ((before,after),(before_errors,after_errors)):
        names={p.name for p in l.glob("*.sqlite")}
        if names!={p.name for p in r.glob("*.sqlite")}:
            raise ValueError("database population")
        for name in sorted(names):
            a,e,f=projection(l/name)
            b,g,h=projection(r/name)
            if e!=g or f!=h or len(a)!=len(b):
                raise ValueError("edge, attempt or task population change")
            summary["equal_edges"]+=len(e)
            summary["equal_attempts"]+=len(f)
            for x,y in zip(a,b):
                if x["kind"]=="page":
                    summary["page_tasks"]+=1
                if x==y:
                    summary["unchanged_tasks"]+=1
                    continue
                if x["kind"]!="page" or x["reason"]!="html" or y["reason"]!="html":
                    raise ValueError("unexpected task change")
                xo=x["observation"]
                yo=y["observation"]
                cw=xo.get("canonical_header_warnings")
                hw=xo.get("markup",{}).get("http_link_warnings")
                if not cw or set(cw)!={"malformed_link_parameters"} or not hw or set(hw)!={"malformed_link_parameters"}:
                    raise ValueError("unexpected prior warning")
                if yo.get("canonical_header_warnings")!=[] or yo.get("markup",{}).get("http_link_warnings")!=[]:
                    raise ValueError("candidate warning not resolved")
                summary["canonical_warnings_removed"]+=len(cw)
                summary["markup_warnings_removed"]+=len(hw)
                summary["corrected_html_tasks"]+=1
                xo["canonical_header_warnings"]=[]
                xo["markup"]["http_link_warnings"]=[]
                if x!=y:
                    raise ValueError("non-warning observation changed")
    old=json.loads((before_rules/"differences.json").read_text(encoding="utf-8"))
    new=json.loads((after_rules/"differences.json").read_text(encoding="utf-8"))
    corrected=Counter()
    for d in old:
        if d["rule"] not in {"canonical.missing","canonical.invalid","canonical.conflict"} or d["actual"]!="UNKNOWN":
            raise ValueError("unexplained baseline rule difference")
        corrected[d["rule"]+":"+d["expected"]]+=1
    if new:
        raise ValueError("candidate rule differences")
    if len(old)!=3*summary["corrected_html_tasks"]:
        raise ValueError("rule correction denominator")
    result={"scope":"same sealed corpus, saved page observations/edges/attempts; only two false warning arrays may change",
            "counts":dict(summary),"baseline_rule_differences":len(old),"candidate_rule_differences":len(new),
            "corrected_rule_states":dict(corrected)}
    out.mkdir(parents=True,exist_ok=False)
    (out/"summary.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("before","after","before-errors","after-errors","before-rules","after-rules","output"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    run(a.before,a.after,a.before_errors,a.after_errors,a.before_rules,a.after_rules,a.output)
