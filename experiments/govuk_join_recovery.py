"""Offline-only union of the original observed projection and a reviewed continuation.

The acquisition ledgers retain their real request accounting and halt history.
The one uncertain original attempt remains an explicit gap, not an HTTP response.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.govuk_completed_prefix import file_hash
from experiments.govuk_population_receipt import require,reconcile
from experiments.govuk_transport_recovery import review


def readonly(path):
    require(path.is_file(),"missing ledger")
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    return db


def join(root,manifest,checksum,source_sha,observed,out):
    from experiments.govuk_p2_batch import AGENT,MAX_BODY,MAX_CORPUS

    receipt,remaining=review(root,manifest,checksum,source_sha)
    segment=root/("reviewed-recovery-"+source_sha[:16])
    require(not (segment/"collector.lock").exists(),"continuation collector active")
    require(json.loads((segment/"recovery.json").read_text(encoding="utf-8"))==receipt,
            "continuation scope identity")
    source=root/"capture.sqlite"
    projected=observed/"capture.sqlite"
    continued=segment/"capture.sqlite"
    require(all(p.is_file() for p in (source,projected,continued)),"missing input")
    hashes=[file_hash(p) for p in (source,projected,continued)]
    require(hashes[0]==source_sha,"original source changed")
    deriv=json.loads((observed/"derivation.json").read_text(encoding="utf-8"))
    require(deriv["kind"]=="derived_offline_observed_halt_prefix" and
            deriv["source_sha256"]==source_sha and deriv["derived_sha256"]==hashes[1] and
            deriv["excluded_uncertain_attempts"]==1 and deriv["live_resume_authorized"] is False,
            "observed projection identity")
    through=receipt["source_halt_batch"]
    pop=reconcile(observed,manifest,checksum,through)
    require(pop["selected"]==receipt["source_attempted_or_blocked"]-1,"observed population")
    with closing(readonly(source)) as original, closing(readonly(projected)) as left, closing(readonly(continued)) as right:
        for db in (original,left,right):
            require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                    and not db.execute("PRAGMA foreign_key_check").fetchone(),"input ledger integrity")
        require(dict(left.execute("SELECT k,v FROM meta"))==
                {"agent":AGENT,"candidates_sha256":checksum,"offline_only":"1"},"offline identity")
        require(dict(right.execute("SELECT k,v FROM meta"))==
                {"agent":AGENT,"candidates_sha256":receipt["continuation_scope_sha256"]},"segment identity")
        original_rows=original.execute("SELECT * FROM captures ORDER BY batch_id,rowid").fetchall()
        uncertain=original_rows[-1]
        require(uncertain["state"]=="attempting","missing uncertain request")
        require([tuple(r) for r in original_rows[:-1]]==
                [tuple(r) for r in left.execute("SELECT * FROM captures ORDER BY batch_id,rowid")],
                "observed projection changed")
        left_batches=left.execute("SELECT * FROM batches ORDER BY id").fetchall()
        original_batches=original.execute("SELECT * FROM batches ORDER BY id").fetchall()
        require(len(left_batches)==len(original_batches)==through,"original batch population")
        for a,b in zip(original_batches,left_batches):
            expected=dict(a)
            if a["id"]==through:
                expected.update(state="done",halt=None,requests=a["requests"]-1)
            require(expected==dict(b),"observed batch projection changed")
        batches=right.execute("SELECT * FROM batches ORDER BY id").fetchall()
        require(batches and all(b["id"]==i and b["state"]=="done" and b["halt"] is None
                    for i,b in enumerate(batches,1)),"continuation incomplete or halted")
        rows=right.execute("SELECT * FROM captures ORDER BY batch_id,rowid").fetchall()
        require([(r["url"],r["grp"]) for r in rows]==[(r["url"],r["group"]) for r in remaining[:len(rows)]],
                "continuation is not fixed remaining prefix")
        require(not ({r["url"] for r in original_rows}&{r["url"] for r in rows}),
                "duplicate/uncertain URL in continuation")
        counts=Counter()
        statuses=Counter()
        total=pop["bytes"]
        for b in batches:
            rb=b["robots_body"]
            require(rb is not None and len(rb)<=512*1024 and sha256(rb).hexdigest()==b["robots_hash"]
                    and not json.loads(b["robots_headers"]).get("retry-after"),"continuation robots evidence")
            members=[r for r in rows if r["batch_id"]==b["id"]]
            require(1<=len(members)<=(12 if b["id"]==1 else 36)
                    and b["requests"]==1+sum(r["state"]=="observed" for r in members),
                    "continuation request accounting")
            for r in members:
                counts[r["state"]]+=1
                if r["state"]=="blocked":
                    require(r["reason"]=="robots" and all(r[k] is None for k in ("status","body","headers","hash")),
                            "invalid blocked evidence")
                    continue
                body=r["body"]
                require(r["state"]=="observed" and r["status"] in (200,404,410)
                        and body is not None and len(body)<=MAX_BODY
                        and sha256(body).hexdigest()==r["hash"]
                        and not json.loads(r["headers"]).get("retry-after"),"invalid continuation response")
                total+=len(body)
                require(total<=MAX_CORPUS,"combined corpus bound")
                statuses[str(r["status"])]+=1
        require(not out.exists(),"fresh offline output required")
        out.mkdir(parents=True,exist_ok=False)
        (out/"OFFLINE_ONLY").write_text("Derived offline evidence. Never collect here.\n",encoding="utf-8")
        dest=out/"capture.sqlite"
        with closing(sqlite3.connect(dest)) as copy:
            left.backup(copy)
            copy.execute("PRAGMA foreign_keys=ON")
            with copy:
                for b in batches:
                    values=dict(b)
                    values["id"]+=through
                    copy.execute("INSERT INTO batches VALUES(?,?,?,?,?,?,?)",
                                 tuple(values[k] for k in ("id","state","robots_body","robots_hash","robots_headers","halt","requests")))
                for r in rows:
                    values=dict(r)
                    values["batch_id"]+=through
                    copy.execute("INSERT INTO captures VALUES(?,?,?,?,?,?,?,?,?)",
                                 tuple(values[k] for k in ("url","grp","batch_id","state","status","headers","body","hash","reason")))
            require(copy.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                    and not copy.execute("PRAGMA foreign_key_check").fetchone(),"combined integrity")
    require([file_hash(p) for p in (source,projected,continued)]==hashes and
            not (root/"collector.lock").exists() and not (segment/"collector.lock").exists(),"input changed")
    result={"kind":"derived_offline_recovery_union","source_sha256":hashes[0],
            "observed_projection_sha256":hashes[1],"segment_sha256":hashes[2],
            "derived_sha256":file_hash(dest),"manifest_sha256":checksum,
            "through_batch":through+len(batches),"source_halted_batch":through,
            "source_attempted_or_blocked":receipt["source_attempted_or_blocked"],
            "uncertain_manifest_position":receipt["source_attempted_or_blocked"],
            "uncertain_group":uncertain["grp"],"uncertain_response_count":1,
            "segment_selected":len(rows),"segment_states":dict(counts),"segment_statuses":dict(statuses),
            "selected":pop["selected"]+len(rows),
            "actual_source_requests":deriv["actual_source_requests"]+sum(b["requests"] for b in batches),
            "projected_requests":pop["requests"]+sum(b["requests"] for b in batches),
            "never_attempted":len(remaining)-len(rows),"bytes":total,
            "source_unchanged":True,"network_requests":0,"live_resume_authorized":False}
    with (out/"derivation.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","candidates","observed","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--source-sha256",required=True)
    a=p.parse_args()
    join(a.root,a.candidates,a.sha256,a.source_sha256,a.observed,a.output)
