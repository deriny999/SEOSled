"""Read-only verification of sealed ECharts matrix batches.

Reconstruct comparison from exact saved parent fields and separately captured
inline-frame counts, verify per-batch URL sets and SQLite integrity. Can report
completed batches before the full matrix finishes; no mutation of databases.
"""
from __future__ import annotations
import argparse,json,sqlite3,statistics,sys
from collections import Counter
from contextlib import closing
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.echarts_large_matrix import native_fields,BATCH
from experiments.echarts_archive_pilot import sha,dump

def summary(rows):
    return {"pages":len(rows),"states":dict(Counter(x["status"] or "not_run" for x in rows)),
        "verified":sum(x["verified"] for x in rows),"compared":sum(x["compared"] for x in rows),
        "field_observations":sum(x["field_count"] for x in rows),
        "field_differences":dict(Counter(k for x in rows for k in x["differences"])),
        "different_pages":sum(bool(x["differences"]) for x in rows),
        "both_clean":sum(x["clean"] for x in rows),
        "both_clean_fields_match":sum(x["clean"] and not x["differences"] for x in rows),
        "frames_compared":sum(x["frame_match"] is not None for x in rows),
        "frames_match":sum(x["frame_match"] is True for x in rows),
        "reference_ready_and_native_canvas_svg":sum(x["reference_ready"] and bool(x["canvas_svg"]) for x in rows),
        "script_data_fetched":sum(x["script_data_fetched"] for x in rows),
        "blocked_types":dict(Counter(t for x in rows for t in x["blocked_types"])),
        "denied_reasons":dict(Counter(t for x in rows for t in x["denied_reasons"])),
        "replay_passes":dict(Counter(x["passes"] for x in rows if x["passes"] is not None)),
        "error_pages":sum(x["errors"]>0 for x in rows)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--reference",type=Path,required=True);p.add_argument("--matrix",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    manifest=json.loads((a.reference.parent/"manifest.json").read_text(encoding="utf-8"))
    assert manifest==json.loads((a.matrix/"manifest.json").read_text(encoding="utf-8"))
    ref={x["url"]:x for x in json.loads(a.reference.read_text(encoding="utf-8"))["rows"]}
    routes=manifest["routes"];assert len(routes)==len(set(routes))==len(ref)==297
    assert set(routes)==set(ref)
    all_rows=[];batches=[]
    for i in range(0,len(routes),BATCH):
        d=a.matrix/f"batch-{i//BATCH+1}";p=d/"snapshot.json";stat=d/"summary.json"
        if not p.is_file() or not stat.is_file():break
        report=json.loads(p.read_text(encoding="utf-8"));stats=json.loads(stat.read_text(encoding="utf-8"))
        assert stats["stop_reason"] is None
        tasks=[x for x in report["tasks"] if x["kind"]=="page"]
        assert {x["url"] for x in tasks}==set(routes[i:i+BATCH])
        assert len(tasks)==len(routes[i:i+BATCH]) and all(x["state"] in {"done","failed","skipped"} for x in tasks)
        with closing(sqlite3.connect((d/"crawl.sqlite").resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
            db.execute("PRAGMA query_only=ON");assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
            assert db.execute("SELECT count(*) FROM task WHERE state IN ('pending','leased')").fetchone()[0]==0
        rows=[]
        for t in tasks:
            o=t.get("observation") or {};r=o.get("rendering") or {};cap=r.get("capture") or {};other=ref[t["url"]]
            verified=cap.get("reason")=="captured" and cap.get("final_url")==t["url"]
            comparable=verified and other["verified"]
            native=native_fields(report,t) if comparable else {}
            dif=[k for k,v in native.items() if v!=other["fields"].get(k)]
            f=cap.get("inline_frames") or {};items=f.get("items") or []
            a_counts=[(x["canvas_count"],x["svg_count"]) for x in items] if len(items)==f.get("observed") and not f.get("truncated") and all(x.get("status")=="observed" and not x.get("truncated") for x in items) else None
            b_counts=[(x["canvas_count"],x["svg_count"]) for x in other.get("frames",[])] if other["verified"] and not other.get("frames_truncated") else None
            rows.append({"url":t["url"],"status":r.get("status"),"verified":verified,"compared":comparable,"field_count":len(native),"differences":dif,
                "reference_ready":other["ready"],"clean":verified and other["ready"] and not other["blocked"] and not other["errors"] and r.get("status")=="complete",
                "frame_match":a_counts==b_counts if comparable and a_counts is not None and b_counts is not None else None,
                "canvas_svg":sum(x+y for x,y in a_counts) if a_counts is not None else None,
                "script_data_fetched":sum(x.get("approval_type")=="script_data" and x.get("status")=="fetched" for x in r.get("discoveries",[])),
                "blocked_types":[x.get("type","unknown") for x in r.get("blocked_resources") or []],
                "denied_reasons":[x.get("reason","unknown") for x in r.get("denied") or []],
                "passes":r.get("replay_passes"),"errors":len(r.get("errors") or [])})
        all_rows.extend(rows)
        s={**stats,**summary(rows),"snapshot_sha256":sha(p.read_bytes()),"sqlite_quick_check":"ok"}
        batches.append(s);print(json.dumps(s,ensure_ascii=True),flush=True)
    result={"complete_matrix":len(all_rows)==len(routes),"expected_pages":len(routes),"combined":summary(all_rows),"batches":batches,"rows":all_rows,
        "reference_sha256":sha(a.reference.read_bytes())}
    final=a.matrix/"result.json"
    if final.is_file() and result["complete_matrix"]:
        saved=json.loads(final.read_text(encoding="utf-8"));c=result["combined"]
        for key,value in (("processed",c["pages"]),("verified",c["verified"]),("compared",c["compared"]),
                          ("states",c["states"]),("different_pages",c["different_pages"]),("field_differences",c["field_differences"]),
                          ("both_clean",c["both_clean"]),("both_clean_field_matches",c["both_clean_fields_match"]),
                          ("frame_count_comparable",c["frames_compared"]),("frame_count_matches",c["frames_match"])):
            assert saved[key]==value,key
        result["aggregate_crosscheck"]=True
        result["final_result_sha256"]=sha(final.read_bytes())
    dump(a.output,result)
    print(json.dumps({"complete_matrix":result["complete_matrix"],"combined":result["combined"],"aggregate_crosscheck":result.get("aggregate_crosscheck")},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
