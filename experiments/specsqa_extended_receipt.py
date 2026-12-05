"""Read-only reconciliation and independent stratified rerun of SpecsQA evidence.

All inputs are the existing pinned saved-DOM research corpus. No network,
browser execution, original-site status claim or mutation of the old DB.
The second-interpreter sample is explicitly not a full cross-version run.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor,wait,FIRST_COMPLETED
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.specsqa_dom_review import verify_archive,load_manifest,select,ARCHIVE_SHA,MANIFEST_SHA
from experiments.specsqa_scale_review import selected_captures,load_receipts
from experiments.wcxb_review import FIELD_NAMES
from experiments.specsqa_extended_markup_review import measure,occurrence_digest,require
from crawler_cli import VERSION


def inputs(root):
    verify_archive(root/"specsqa-pinned.tar.xz")
    selected=selected_captures(load_manifest(root/"specsqa-pinned-manifest.json"))
    prior=load_receipts(root/"specsqa-dev22-dom-full"/"pages.jsonl")
    require(len(selected)==2030,"retrieval population")
    return selected,prior


def sample_rows(selected):
    rows=select(list(selected.values()),3)
    require(len(rows)==93 and len({r["category"] for r in rows})==26 and
            len({(r["category"],r["layout"],r["size"]>2*1024**2) for r in rows})==33,
            "sample strata")
    return rows


def reconcile_rows(rows,selected,prior,summary):
    members={r["member"]:(u,r) for u,r in selected.items()}
    require(len(rows)==len(members)==2030 and {r["member"] for r in rows}==set(members),
            "full population identity")
    require([r["member"] for r in rows]==sorted(members),"deterministic row order")
    totals=Counter();groups=defaultdict(Counter);diffs=Counter()
    for r in rows:
        u,m=members[r["member"]]
        old=prior[r["member"]]
        require(r["body_sha256"]==m["sha256"]==old["sha256"] and
                r["category"]==m["category"] and r["layout"]==m["layout"],"member lineage")
        c=r["counts"]
        require(c["prior_field_checks"]==len(FIELD_NAMES) and
                all(c[k]==1 for k in ("json_ld_checks","hreflang_raw_checks",
                         "raw_anchor_multiplicity_checks","prior_saved_link_projection_checks")),
                "per-page denominator")
        require(c["all_anchor_occurrences"]==old["anchor_occurrences"] and
                c["same_origin_occurrences"]==old["same_origin_occurrences"],
                "prior occurrence accounting")
        require(c["simple_same_origin_link_checks"]+c["other_raw_occurrences"]==old["anchor_occurrences"],
                "resolved and withheld denominator")
        require(0<=c["simple_same_origin_link_checks"]<=c["same_origin_occurrences"],
                "comparable link bound")
        totals.update(c);groups[r["category"]].update(c);diffs.update(r["differences"])
    require(summary["engine"]==VERSION and summary["archive_sha256"]==ARCHIVE_SHA and summary["manifest_sha256"]==MANIFEST_SHA and summary["counts"]==dict(totals) and
            summary["by_category"]=={k:dict(v) for k,v in sorted(groups.items())} and
            summary["differences"]==dict(diffs) and summary["different_pages"]==sum(bool(r["differences"]) for r in rows)
            and summary["snapshots"]==2030 and summary["categories"]==26 and summary["live_requests"]==0,
            "aggregate reconciliation")
    require(not diffs and not totals["simple_same_origin_link_missing"] and
            not totals["simple_same_origin_link_extra"],"unresolved difference")
    return totals


def verify_sample(selected,rows,sample):
    expected={r["member"] for r in sample_rows(selected)}
    observed=sample["rows"]
    require(len(observed)==len(expected)==93 and {r["member"] for r in observed}==expected
            and sample["sample"]==93 and sample["categories"]==26 and sample["strata"]==33,
            "stratified sample identity")
    full={r["member"]:r for r in rows}
    total=Counter()
    for r in observed:
        require(r==full[r["member"]] and not r["differences"],"interpreter sample mismatch")
        total.update(r["counts"])
    require(sample["counts"]==dict(total) and sample["differences"]==0,"sample aggregate")
    return {"pages":93,"categories":26,"strata":33,"counts":dict(total),"equal":True}


def verify(root,folder,sample_path=None):
    selected,prior=inputs(root)
    raw=(folder/"summary.json").read_bytes()
    rows_raw=(folder/"pages.json").read_bytes()
    summary=json.loads(raw);rows=json.loads(rows_raw)
    totals=reconcile_rows(rows,selected,prior,summary)
    with closing(sqlite3.connect((root/"specsqa-dev22-durable-full"/"crawl.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        require(db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and
                not db.execute("PRAGMA foreign_key_check").fetchall(),"database integrity")
        tasks=db.execute("SELECT url,state,reason,http_status FROM task WHERE kind='page'").fetchall()
        require(len(tasks)==2030 and {t[0] for t in tasks}==set(selected)
                and all(t[1:]==("done","html",200) for t in tasks),"stored task population")
        a,n=db.execute("SELECT count(*),sum(in_scope) FROM edge WHERE relation='link'").fetchone()
        require((a,n)==(totals["all_anchor_occurrences"],totals["same_origin_occurrences"]),
                "database occurrence totals")
        attempts=db.execute("SELECT count(*) FROM attempt").fetchone()[0]
        require(attempts==2031,"historical fixture attempts")
    result={"pages":len(rows),"categories":summary["categories"],
            "summary_sha256":sha256(raw).hexdigest(),"rows_sha256":sha256(rows_raw).hexdigest(),
            "counts":dict(totals),"prior_durable_tasks":len(tasks),"prior_durable_attempts":attempts,
            "database_integrity":"ok","differences":0}
    if sample_path is not None:
        sample_raw=sample_path.read_bytes()
        result["second_interpreter_sample"]=verify_sample(selected,rows,json.loads(sample_raw))
        result["second_interpreter_sample"]["sha256"]=sha256(sample_raw).hexdigest()
    return result


def rerun_sample(root):
    selected,prior=inputs(root)
    rows=sample_rows(selected)
    by_member={r["member"]:u for u,r in selected.items()}
    stage=root/"specsqa-dev22-durable-full"/"bodies"
    results=[]
    with closing(sqlite3.connect((root/"specsqa-dev22-durable-full"/"crawl.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        def jobs():
            for row in rows:
                u=by_member[row["member"]]
                task=db.execute("SELECT id FROM task WHERE kind='page' AND url=? AND state='done' AND reason='html'",(u,)).fetchone()
                require(task is not None,"missing task")
                old=occurrence_digest(db.execute("SELECT raw,target FROM edge WHERE source_id=? AND relation='link'",(task[0],)))
                path=stage/(row["sha256"]+".html")
                require(not path.is_symlink() and path.stat().st_size==row["size"],"staged member identity")
                body=path.read_bytes()
                yield row,u,body,prior[row["member"]],old
        pending=set()
        with ProcessPoolExecutor(max_workers=2) as pool:
            def harvest():
                done,_=wait(pending,return_when=FIRST_COMPLETED)
                for f in done:
                    pending.remove(f)
                    results.append(f.result())
            for job in jobs():
                pending.add(pool.submit(measure,job))
                while len(pending)>=4:harvest()
            while pending:harvest()
    results.sort(key=lambda r:r["member"])
    require(len(results)==93 and len({r["member"] for r in results})==93,"sample population")
    total=Counter()
    for r in results:
        require(not r["differences"],"unresolved sample difference")
        total.update(r["counts"])
    return {"sample":93,"categories":26,"strata":33,"counts":dict(total),"differences":0,"rows":results}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--review",type=Path)
    p.add_argument("--sample",type=Path)
    p.add_argument("--rerun-sample",action="store_true")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if a.rerun_sample:
        if a.review or a.sample:p.error("sample rerun and acceptance verification are separate")
        result=rerun_sample(a.root)
    else:
        if not a.review:p.error("--review required")
        result=verify(a.root,a.review,a.sample)
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2,sort_keys=True)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True),flush=True)
