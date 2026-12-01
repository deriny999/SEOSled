"""Pair immutable audited ECharts matrices and detect exact observation changes."""
import argparse,json,sys
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.echarts_archive_pilot import sha,dump
from experiments.echarts_large_matrix import native_fields

def load(matrix,audit_file):
    audit=json.loads(audit_file.read_text(encoding="utf-8"))
    assert audit["complete_matrix"] and audit["aggregate_crosscheck"]
    assert sha((matrix/"result.json").read_bytes())==audit["final_result_sha256"]
    rows={r["url"]:r for r in audit["rows"]}
    fields={}
    for batch in audit["batches"]:
        p=matrix/f'batch-{batch["batch"]}'/"snapshot.json"
        assert sha(p.read_bytes())==batch["snapshot_sha256"]
        report=json.loads(p.read_text(encoding="utf-8"))
        for t in report["tasks"]:
            if t["kind"]!="page":continue
            assert t["url"] not in fields
            cap=t["observation"]["rendering"]["capture"]
            fields[t["url"]]={"parent":native_fields(report,t),"inline":cap.get("inline_frames")}
    assert set(rows)==set(fields)
    return audit,rows,fields

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("before","after","before-audit","after-audit","output"):
        p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args()
    assert json.loads((a.before/"manifest.json").read_text(encoding="utf-8"))==json.loads((a.after/"manifest.json").read_text(encoding="utf-8"))
    old,left,lf=load(a.before,a.before_audit);new,right,rf=load(a.after,a.after_audit)
    assert old["reference_sha256"]==new["reference_sha256"] and set(left)==set(right)
    states=Counter();frame_transitions=Counter();parent_changes=Counter();new_diffs=[];recovered=[];remaining=[]
    for url in sorted(left):
        x,y=left[url],right[url]
        states[str(x["status"])+"->"+str(y["status"])]+=1
        frame_transitions[str(x["frame_match"])+"->"+str(y["frame_match"])]+=1
        for field,value in lf[url]["parent"].items():
            if value!=rf[url]["parent"][field]:parent_changes[field]+=1
        if x["frame_match"] is False and y["frame_match"] is True:recovered.append(url)
        if x["frame_match"] is True and y["frame_match"] is False:new_diffs.append(url)
        if y["frame_match"] is False:remaining.append(url)
    result={"scope":"Identical pinned manifest, exact audited route population and independent reference; parent field values compared directly",
        "before_result_sha256":old["final_result_sha256"],"after_result_sha256":new["final_result_sha256"],
        "routes":len(left),"status_transitions":dict(states),"frame_transitions":dict(frame_transitions),
        "parent_value_changes":dict(parent_changes),"recovered_frames":len(recovered),"new_frame_differences":len(new_diffs),
        "remaining_frame_differences":len(remaining),"recovered_routes":recovered,"new_differences":new_diffs,"remaining_routes":remaining}
    dump(a.output,result)
    print(json.dumps({k:v for k,v in result.items() if k not in {"recovered_routes","new_differences","remaining_routes"}},ensure_ascii=True),flush=True)
if __name__=="__main__":main()
