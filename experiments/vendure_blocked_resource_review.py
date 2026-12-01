"""Classify *observed* blocked requests from sealed isolated browser batches.

This is descriptive evidence, not a new dependency approval or an assertion
that a request is harmless. Never request a URL from an event log.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json,hashlib,sqlite3
from pathlib import Path
import sys
from urllib.parse import urlsplit,parse_qsl

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from experiments.vendure_browser_review import BASE,load_scale_sample,require,compare
from audit import audit_report
from findings import collect
from experiments.vendure_browser_batch_summary import summarize_batch

def classify(event):
    kind=event.get("type")
    raw=event.get("url")
    if not isinstance(raw,str) or not isinstance(kind,str) or len(raw)>4096:
        return "unclassified"
    try:
        p=urlsplit(raw)
        if p.scheme!="http" or p.netloc!=urlsplit(BASE).netloc or p.fragment:
            return "outside_fixture_origin"
        pairs=parse_qsl(p.query,keep_blank_values=True,max_num_fields=32)
        if kind=="image" and p.path=="/_next/image":
            keys=[k for k,_ in pairs]
            if len(keys)==3 and set(keys)=={"url","w","q"}:
                src=urlsplit(dict(pairs)["url"])
                if src.scheme and src.netloc:
                    return "optimizer_absolute_cross_origin" if (src.scheme,src.netloc)!=(p.scheme,p.netloc) else "optimizer_absolute_same_origin"
                return "optimizer_relative_or_other"
            return "optimizer_other_parameters"
        if kind in {"fetch","xhr"} and any(k=="_rsc" for k,_ in pairs):
            # Only URL-shape evidence. The query name does not establish
            # the actual purpose, safety or effect of this request.
            segments=p.path.strip("/").split("/")
            if segments and segments[0] in ("en","de"):segments=segments[1:]
            if segments and segments[0] in {"cart","checkout","account","login","register","order","orders"}:
                return "rsc_query_commerce_or_account_route"
            return "rsc_query_other_route"
        return "other_"+kind if kind in {"script","stylesheet","font","image","fetch","xhr","document","websocket"} else "other_resource"
    except (ValueError,UnicodeError):
        return "unclassified"

def verify_native_snapshot(directory,expected,reference,rows,summary):
    snapshot=json.loads((directory/"snapshot.json").read_text(encoding="utf-8"))
    # Recompute the actual six comparisons from independently captured DOM
    # projections and saved production observations, not just receipt totals.
    recomputed,projection=compare({r["url"]:None for r in expected},reference,snapshot)
    require(json.loads(json.dumps(recomputed))==rows,"snapshot row comparison mismatch")
    require(all(summary[k]==v for k,v in projection.items()),"snapshot projection mismatch")
    db=(directory/"crawl.sqlite").resolve()
    require(db.is_file(),"native database absent")
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=5) as conn:
        require(conn.execute("PRAGMA quick_check").fetchone()[0]=="ok","native SQLite integrity")
        require(not conn.execute("PRAGMA foreign_key_check").fetchall(),"native SQLite foreign keys")
        tasks={}
        for kind,url,state,attempts,status,reason,data in conn.execute(
                "SELECT kind,url,state,attempts,http_status,reason,observation FROM task"):
            tasks[(kind,url)]={"kind":kind,"url":url,"state":state,"attempts":attempts,
                               "http_status":status,"reason":reason,"observation":json.loads(data or "{}")}
        require(tasks=={(t["kind"],t["url"]):t for t in snapshot["tasks"]},"native database/snapshot task mismatch")
        require(all(t["state"]=="done" for t in tasks.values()),"native unfinished task")
        attempts=conn.execute("SELECT COUNT(*) FROM attempt").fetchone()[0]
        deps=conn.execute("SELECT COUNT(*) FROM render_request").fetchone()[0]
        require(not conn.execute("SELECT 1 FROM render_request WHERE finished IS NULL LIMIT 1").fetchone(),"unfinished render reservation")
        require(attempts==len(snapshot["attempts"])==21 and deps==len(snapshot["render_requests"]),"native request accounting mismatch")
        require(attempts+deps==summary["production"]["attempts"],"fixture attempt denominator")
    a=audit_report(snapshot,profile="standard")
    counts=Counter()
    watched={"canonical.invalid","canonical.missing","canonical.conflict","http.page",
             "http.soft404_candidate","render.incomplete","index.noindex"}
    for row in collect(snapshot,a).values():
        if row["rule_id"] in watched:counts[row["rule_id"]+":"+row["status"]]+=1
    return counts,attempts+deps,deps

def review(root,sample,sample_sha,asset_sha):
    metrics=Counter();events=Counter();pages=Counter();native_rules=Counter();completed=[];missing=[];audit_counts=Counter()
    for i in range(10):
        expected=load_scale_sample(sample,sample_sha,i)
        d=root/f"browser-scale-dev13-batch-{i:02d}"
        if not (d/"summary.json").is_file() or not (d/"rows.json").is_file():
            missing.append(i);continue
        s,receipt=summarize_batch(d,expected,i,sample_sha,asset_sha)
        ref=json.loads((d/"reference.json").read_text(encoding="utf-8"))
        rows=json.loads((d/"rows.json").read_text(encoding="utf-8"))
        require(set(ref)=={r["url"] for r in expected},"reference identity mismatch")
        rules,attempts,deps=verify_native_snapshot(d,expected,ref,rows,s)
        audit_counts.update(rules)
        metrics["verified_sqlite_databases"]+=1
        metrics["durable_fixture_attempts"]+=attempts
        metrics["durable_asset_requests"]+=deps
        for r in rows:
            rr=ref[r["url"]]
            require(rr["address_verified"]==r["reference_address_verified"] and
                    len(rr["blocked"])==r["reference_blocked"] and
                    len(rr["errors"])==r["reference_errors"],"reference receipt mismatch")
            cats=Counter(classify(e) for e in rr["blocked"])
            events.update(cats);pages.update(cats.keys())
            metrics["blocked_events"]+=len(rr["blocked"])
            if r["native_address_verified"] is True:
                require("source_canonicals" in r and "dom_canonicals" in r,"canonical comparison evidence absent")
                metrics["canonical_placement_and_targets_unchanged" if r["source_canonicals"]==r["dom_canonicals"] else "canonical_projection_changed"]+=1
            else:metrics["canonical_projection_unavailable"]+=1
        native_rules.update(s["native_denied_reasons"])
        completed.append(receipt)
    require(sum(events.values())==metrics["blocked_events"],"event denominator mismatch")
    require(sum(metrics[k] for k in ("canonical_placement_and_targets_unchanged","canonical_projection_changed","canonical_projection_unavailable"))==20*len(completed),"canonical denominator mismatch")
    return {"engine":VERSION,"scope":"saved blocked-request shapes; no dependency approvals or SEO harmlessness inference",
            "completed_pages":20*len(completed),"planned_pages":200,"missing_batches":missing,
            "sample_manifest_sha256":sample_sha,"asset_manifest_sha256":asset_sha,
            "reference_event_counts":dict(events),"pages_with_event_category":dict(pages),
            "native_denied_reasons":dict(native_rules),"professional_rule_counts":dict(audit_counts),"metrics":dict(metrics)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--sample",type=Path,required=True)
    p.add_argument("--sample-sha256",required=True);p.add_argument("--asset-sha256",required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    r=review(a.root,a.sample,a.sample_sha256,a.asset_sha256)
    a.output.mkdir(parents=True,exist_ok=False);dest=a.output/"summary.json"
    dest.write_text(json.dumps(r,indent=2,ensure_ascii=True),encoding="utf-8")
    print(json.dumps(r,ensure_ascii=True),flush=True)
    print("summary_sha256",hashlib.sha256(dest.read_bytes()).hexdigest(),flush=True)
if __name__=="__main__":main()
