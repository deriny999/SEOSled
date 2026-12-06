"""Read-only verification of the completed coalescing experiment.

Keep exact edge records and allow only the observed ECharts loading
indicator class change in a separate comparison. Never normalize a
production link or persisted container.
"""
from __future__ import annotations
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from experiments.govuk_link_flag_delta import projection
from experiments.react_docs_batch_chain import nontrace
from experiments.usgs_products26 import encoded,require

SUMMARY_SHA="1b8e7ffda285d5a93adb8f41994ac63e4e5d1feaf05e95e1ba129535878074a9"
def sha(p):return sha256(p.read_bytes()).hexdigest()

def compare_edges(rows):
    result=[]
    for r in rows:
        c=r[-1]
        if r[0]=="page" and r[1].startswith("https://echarts.apache.org/examples/en/view.html?c=") and isinstance(c,str):
            for state in ("pace-running","pace-done"):
                marker="html > body."+state+" > "
                if c.startswith(marker):
                    c="html > body.EXPERIMENT_VOLATILE_PACE > "+c[len(marker):]
                    break
        result.append((*r[:-1],c))
    return Counter(result)

def review(root,out):
    p=root/"summary.json";require(sha(p)==SUMMARY_SHA,"pinned completed experiment")
    summary=json.loads(p.read_bytes())
    require(summary["selected_semantics_equal"] and not summary["differences"] and not summary["production_candidate_accepted"],"research scope")
    runs=[projection(root/f"charts-{i}"/"batch-1/crawl.sqlite") for i in range(1,5)]
    base=runs[0];changes=[]
    for i,(tasks,edges,attempts) in enumerate(runs[1:],2):
        require(nontrace(tasks)==nontrace(base[0]) and attempts==base[2],"native nontrace and attempt parity")
        a,b=Counter(base[1]),Counter(edges)
        require(compare_edges(base[1])==compare_edges(edges),"only reviewed indicator class delta")
        changes.append({"trial":i,"removed":[[list(r),n] for r,n in (a-b).items()],
            "added":[[list(r),n] for r,n in (b-a).items()]})
    result={"engine":"0.6.0-dev.29","experiment_sha256":SUMMARY_SHA,
        "exact_nontrace_observations":True,"exact_attempts":True,
        "exact_edge_rows_equal":all(not r["removed"] and not r["added"] for r in changes),
        "edge_rows_equal_after_reviewed_indicator_classification":True,
        "raw_edge_changes":changes,"production_normalized":False,"network_requests":0}
    with out.open("xb") as f:f.write(encoded(result))
    print(json.dumps({"receipt":sha(out),"raw_delta_occurrences":[sum(x[1] for x in r["removed"]) for r in changes]}),flush=True)

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();review(a.root,a.output)
