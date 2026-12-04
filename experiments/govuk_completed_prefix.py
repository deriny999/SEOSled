"""Derive an offline-only copy of completed batches after a collector halt.

The original acquisition ledger is never changed. Incomplete attempts and
observed responses in the halted suffix remain in the original ledger.
Only the complete prefix may be used by the existing replay adapters.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256, file_digest
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.govuk_population_receipt import reconcile,require


def file_hash(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def derive(root,manifest,checksum,out):
    source=(root/"capture.sqlite").resolve()
    require(source.is_file() and not (root/"collector.lock").exists(),"collector active or ledger missing")
    require(out.resolve()!=root.resolve() and not out.exists(),"fresh derived output required")
    initial=file_hash(source)
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                and not db.execute("PRAGMA foreign_key_check").fetchone(),"ledger integrity")
        require(dict(db.execute("SELECT k,v FROM meta")).get("candidates_sha256")==checksum,"manifest identity")
        batches=db.execute("SELECT id,state,requests,halt,robots_body,robots_hash FROM batches ORDER BY id").fetchall()
        require(batches and [b["id"] for b in batches]==list(range(1,len(batches)+1)),"batch sequence")
        completed=[b["id"] for b in batches if b["state"]=="done"]
        require(completed and completed==list(range(1,len(completed)+1)),"non-prefix completed batches")
        through=len(completed)
        suffix=batches[through:]
        require(len(suffix)==1 and suffix[0]["state"]=="halt" and suffix[0]["halt"],"expected terminal halted batch")
        b=suffix[0]
        rb=b["robots_body"]
        require(rb is not None and sha256(rb).hexdigest()==b["robots_hash"],"halted robots checksum")
        states=Counter()
        statuses=Counter()
        observed_bytes=0
        for r in db.execute("SELECT state,status,body,hash FROM captures WHERE batch_id=?",(b["id"],)):
            states[r["state"]]+=1
            if r["state"]=="observed":
                body=r["body"]
                require(body is not None and sha256(body).hexdigest()==r["hash"],"halted body checksum")
                observed_bytes+=len(body)
                statuses[str(r["status"])]+=1
            elif r["state"]=="attempting":
                require(r["body"] is None and r["status"] is None,"uncertain response evidence")
            elif r["state"]=="blocked":
                require(r["body"] is None and r["status"] is None,"blocked response evidence")
            else:
                raise ValueError("unexpected halted state")
        require(b["requests"]==1+states["observed"]+states["attempting"],"halted request accounting")
        require(states["attempting"]<=1,"multiple unresolved attempts")
        population=reconcile(root,manifest,checksum,through)
        out.mkdir(parents=True,exist_ok=False)
        (out/"OFFLINE_ONLY").write_text("Derived offline evidence. Never collect here.\n",encoding="utf-8")
        target=out/"capture.sqlite"
        with closing(sqlite3.connect(target)) as copy:
            db.backup(copy)
            copy.execute("PRAGMA foreign_keys=ON")
            with copy:
                copy.execute("DELETE FROM captures WHERE batch_id>?",(through,))
                copy.execute("DELETE FROM batches WHERE id>?",(through,))
            require(copy.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                    and not copy.execute("PRAGMA foreign_key_check").fetchone(),"derived ledger integrity")
    require(file_hash(source)==initial and not (root/"collector.lock").exists(),"source ledger changed")
    require(reconcile(out,manifest,checksum,through)==population,"derived population mismatch")
    result={"kind":"derived_offline_completed_prefix","source_sha256":initial,
            "derived_sha256":file_hash(target),"through_batch":through,
            "completed_population":population["selected"],"completed_html":population["html"],
            "excluded_halted_batch":b["id"],"halt_category":b["halt"].split(":",1)[0],
            "excluded_states":dict(states),"excluded_statuses":dict(statuses),
            "excluded_observed_bytes":observed_bytes,"excluded_requests":b["requests"],
            "source_unchanged":True,"network_requests":0,
            "live_resume_authorized":False}
    with (out/"derivation.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    derive(a.root,a.candidates,a.sha256,a.output)
