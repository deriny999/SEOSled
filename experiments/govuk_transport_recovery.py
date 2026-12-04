"""Explicit, conservative continuation after a reviewed transport reset.

Only previously unattempted fixed-manifest URLs. The original halted
ledger is never modified or used for live collection again. No retry
of the uncertain request, new network identity, or bypass of robots.
A separate scope-bound segment uses a slower request interval; any
new access/rate/transport failure stops the existing collector.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.govuk_completed_prefix import file_hash
from experiments.govuk_population_receipt import reconcile,require

COOLDOWN=900
INTERVAL=5.0
PILOT_LIMIT=12
CONTINUATION_LIMIT=36


def review(root,manifest,checksum,source_sha,*,now=None):
    from experiments import govuk_p2_batch as batch

    source=root/"capture.sqlite"
    require(source.is_file() and not (root/"collector.lock").exists(),"source collector active or missing")
    require(not (root/"OFFLINE_ONLY").exists() and not (root/"derivation.json").exists(),"original ledger required")
    require(file_hash(source)==source_sha,"source receipt changed")
    now=time.time() if now is None else now
    require(now-source.stat().st_mtime>=COOLDOWN,"transport review cooldown not elapsed")
    rows=batch.candidates(manifest,checksum)
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        require(dict(db.execute("SELECT k,v FROM meta"))=={"candidates_sha256":checksum,"agent":batch.AGENT},
                "source identity")
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
                and not db.execute("PRAGMA foreign_key_check").fetchone(),"source integrity")
        batches=db.execute("SELECT * FROM batches ORDER BY id").fetchall()
        require(len(batches)>=2 and all(b["state"]=="done" and b["halt"] is None for b in batches[:-1]),
                "source batch sequence")
        last=batches[-1]
        require(last["state"]=="halt" and isinstance(last["halt"],str)
                and last["halt"].startswith("ReadError:") and "[WinError 10054]" in last["halt"],
                "not an eligible reviewed transport reset")
        require(last["id"]==len(batches),"source batch identity")
        completed=reconcile(root,manifest,checksum,last["id"]-1)
        rb=last["robots_body"]
        require(rb is not None and len(rb)<=512*1024 and sha256(rb).hexdigest()==last["robots_hash"],
                "last robots evidence")
        require(not json.loads(last["robots_headers"]).get("retry-after"),"robots retry-after")
        prior=db.execute("SELECT * FROM captures ORDER BY batch_id,rowid").fetchall()
        require(0<len(prior)<len(rows) and
                [(r["url"],r["grp"]) for r in prior]==[(r["url"],r["group"]) for r in rows[:len(prior)]],
                "source not a fixed manifest prefix")
        require(sum(r["state"]=="attempting" for r in prior)==1 and
                prior[-1]["state"]=="attempting" and prior[-1]["batch_id"]==last["id"],
                "uncertain attempt must be unique and last")
        require(all(prior[-1][k] is None for k in ("status","headers","body","hash")),
                "uncertain attempt contains response evidence")
        suffix=[r for r in prior if r["batch_id"]==last["id"]]
        require(len(suffix)==len(prior)-completed["selected"] and
                last["requests"]==1+sum(r["state"] in ("observed","attempting") for r in suffix),
                "halted request accounting")
        require(len(suffix)>1 and any(r["state"]=="observed" for r in suffix),"no successful halted observations")
        for r in prior:
            if r["state"]=="attempting":
                continue
            if r["state"]=="blocked":
                require(r["reason"]=="robots" and r["body"] is None and r["status"] is None,
                        "invalid blocked evidence")
                continue
            require(r["state"]=="observed" and r["status"] in (200,404,410),
                    "unexpected prior access/rate/outage evidence")
            body=r["body"]
            require(body is not None and len(body)<=batch.MAX_BODY and sha256(body).hexdigest()==r["hash"],
                    "source response checksum")
            require(not json.loads(r["headers"]).get("retry-after"),"response retry-after")
        remaining=rows[len(prior):]
        seen={r["url"] for r in prior}
        require(not (seen&{r["url"] for r in remaining}),"duplicate recovery scope")
        binding=sha256(json.dumps({"manifest":checksum,"source":source_sha,"rows":remaining},
                                  sort_keys=True,separators=(",",":")).encode()).hexdigest()
        receipt={"schema":1,"source_sha256":source_sha,"manifest_sha256":checksum,
                 "source_halt_batch":last["id"],"source_attempted_or_blocked":len(prior),
                 "source_observed":sum(r["state"]=="observed" for r in prior),
                 "uncertain_not_retried":1,"remaining_unattempted":len(remaining),
                 "continuation_scope_sha256":binding,"minimum_interval":INTERVAL,
                 "cooldown_seconds":COOLDOWN,"halt_category":"ReadError / WinError 10054",
                 "no_prior_retry_after":True,"source_unchanged":True}
    require(file_hash(source)==source_sha and not (root/"collector.lock").exists(),"source ledger changed")
    return receipt,remaining


def recover(root,manifest,checksum,source_sha,limit,*,live=False):
    from experiments import govuk_p2_batch as batch

    receipt,remaining=review(root,manifest,checksum,source_sha)
    if not live:
        print(json.dumps(receipt),flush=True)
        return receipt
    require(1<=limit<=CONTINUATION_LIMIT,"recovery batch bound")
    out=root/("reviewed-recovery-"+source_sha[:16])
    plan=out/"recovery.json"
    if not out.exists():
        require(limit<=PILOT_LIMIT,"first reviewed recovery is pilot only")
        out.mkdir(parents=False,exist_ok=False)
        with plan.open("x",encoding="utf-8") as f:
            json.dump(receipt,f,indent=2)
    else:
        require(plan.is_file() and json.loads(plan.read_text(encoding="utf-8"))==receipt,
                "recovery scope receipt mismatch")
        if not (out/"capture.sqlite").is_file():
            require(limit<=PILOT_LIMIT,"first reviewed recovery is pilot only")
    require(file_hash(root/"capture.sqlite")==source_sha,"source changed before continuation")
    # The original manifest checksum is deliberately NOT the segment
    # ledger identity. Standard full-manifest collection cannot use it.
    # The fixed scope contains only addresses never attempted in source.
    try:
        result=batch.collect(out,remaining,receipt["continuation_scope_sha256"],limit,
                             minimum_interval=INTERVAL)
    finally:
        require(file_hash(root/"capture.sqlite")==source_sha,"source changed during continuation")
    print(json.dumps({"kind":"reviewed_transport_continuation","scope":receipt["continuation_scope_sha256"],
                      "segment":result,"original_halt_preserved":True}),flush=True)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--candidates",type=Path,required=True)
    p.add_argument("--sha256",required=True)
    p.add_argument("--source-sha256",required=True)
    p.add_argument("--limit",type=int,default=PILOT_LIMIT)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    recover(a.root,a.candidates,a.sha256,a.source_sha256,a.limit,live=a.live)
