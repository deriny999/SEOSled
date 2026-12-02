"""Paired IIPC saved-evidence comparison for shared source tokenization.

Compare actual mock-backed production crawler observations, excluding
only fetch observation time and explicit wall-clock render-request
timestamps. Browser request/error/coverage evidence remains included.
"""
import argparse,json,sys,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def projection(folder):
    report=read(folder/"snapshot.json")
    for t in report["tasks"]:
        t["observation"].get("fetch_evidence",{}).pop("observed_at",None)
    result={k:report[k] for k in ("tasks","links","sitemap_gaps","counts","coverage","complete")}
    if "render_requests" in report:
        requests=report["render_requests"]
        for row in requests:
            row.pop("started",None);row.pop("finished",None)
        result["render_requests"]=requests
        result["rendering_counts"]=report["rendering_counts"]
    result["requests"]=read(folder/"requests.json")
    result["invocations"]=read(folder/"invocations.json")
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=Path,required=True)
    p.add_argument("--candidate",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    base=read(a.baseline/"summary.json");new=read(a.candidate/"summary.json")
    if (base["revision"],base["fixture_sha256"],base["mode"],base["selected"])!=(new["revision"],new["fixture_sha256"],new["mode"],new["selected"]):
        raise ValueError("fixture identity")
    if base["errors"] or new["errors"]:raise ValueError("fixture errors")
    counts=("expected","unexpected","missed","overcrawled","mock_requests","completed")
    if any(base[k]!=new[k] for k in counts):raise ValueError("expectation denominator mismatch")
    differences=[]
    for name in base["selected"]:
        left,right=projection(a.baseline/name),projection(a.candidate/name)
        changes=[k for k in sorted(left.keys()|right.keys()) if left.get(k)!=right.get(k)]
        if changes:differences.append({"case":name,"fields":changes})
    result={"scope":"paired complete saved task/link projections, excluding fetch observation time and render-request timestamps",
            "baseline_sha256":sha(a.baseline/"summary.json"),"candidate_sha256":sha(a.candidate/"summary.json"),
            "mode":new["mode"],"cases":new["completed"],"counts":{k:new[k] for k in counts},
            "different":differences}
    with a.output.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
    if differences:raise SystemExit("paired IIPC evidence differs")
if __name__=="__main__":main()
