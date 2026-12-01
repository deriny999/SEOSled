"""Reconcile completed isolated browser batches without inventing observations."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler_cli import VERSION
from experiments.vendure_browser_review import load_scale_sample,require

FIELDS=("titles","h1","descriptions","meta_robots","canonicals","links")
STATES=("match","different","unavailable")
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding="utf-8"))
def summarize_batch(directory,expected,batch,sample_sha,asset_sha):
    summary=read(directory/"summary.json");rows=read(directory/"rows.json")
    urls=[r["url"] for r in rows]
    require(summary["engine"]==VERSION and summary["case"]=="scale" and summary["batch"]==batch
            and summary["sample_manifest_sha256"]==sample_sha and summary["asset_manifest_sha256"]==asset_sha
            and summary["sample"]==20 and urls==[r["url"] for r in expected],"batch identity or coverage mismatch")
    counts=Counter();states=Counter()
    for r in rows:
        states[r["native_status"]]+=1
        valid=r["native_address_verified"] is True and r["reference_address_verified"] is True
        values=r.get("field_states",{})
        if valid:
            require(set(values)==set(FIELDS) and all(x in STATES for x in values.values()),"incomplete field-state inventory")
        else:
            require(not values,"field comparisons without verified document")
            values={f:"unavailable" for f in FIELDS}
        counts.update(f+":"+v for f,v in values.items())
    require(dict(counts)==summary["field_counts"] and dict(states)==summary["render_status"],"batch aggregate mismatch")
    checks={
        "reference_verified":sum(r["reference_address_verified"] is True for r in rows),
        "native_verified":sum(r["native_address_verified"] is True for r in rows),
        "reference_react_witnesses":sum(r["reference_react"] is True for r in rows),
        "reference_blocked_pages":sum(bool(r["reference_blocked"]) for r in rows),
        "reference_error_pages":sum(bool(r["reference_errors"]) for r in rows),
    }
    require(all(summary[k]==v for k,v in checks.items()),"batch browser evidence counts mismatch")
    return summary,{"batch":batch,"rows_sha256":sha(directory/"rows.json"),"summary_sha256":sha(directory/"summary.json")}

def aggregate(root,sample,sample_sha,asset_sha):
    counts=Counter();render=Counter();denied=Counter();blocked=Counter();sources=Counter();dom=Counter();metrics=Counter();batches=[];missing=[];strata=Counter()
    for i in range(10):
        expected=load_scale_sample(sample,sample_sha,i)
        d=root/f"browser-scale-dev13-batch-{i:02d}"
        if not (d/"summary.json").is_file() or not (d/"rows.json").is_file():
            missing.append(i);continue
        s,b=summarize_batch(d,expected,i,sample_sha,asset_sha)
        batches.append(b);strata.update(r["kind"] for r in expected)
        counts.update(s["field_counts"]);render.update(s["render_status"])
        denied.update(s["native_denied_reasons"]);blocked.update(s["native_blocked_types"])
        sources.update(s["source_canonical_placement"]);dom.update(s["dom_canonical_placement"])
        for k in ("reference_verified","native_verified","reference_react_witnesses","reference_blocked_pages","reference_error_pages"):
            metrics[k]+=s[k]
    n=20*len(batches)
    require(all(sum(counts[f+":"+v] for v in STATES)==n for f in FIELDS) and sum(render.values())==n,"aggregate denominator")
    return {"engine":VERSION,"scope":"sealed 200-route sample, completed batches only; actual isolated JS not unrestricted hydration",
            "sample_manifest_sha256":sample_sha,"asset_manifest_sha256":asset_sha,
            "planned_pages":200,"completed_pages":n,"all_batches_present":not missing,
            "missing_batches":missing,"batches":batches,"completed_strata":dict(strata),
            "field_counts":dict(counts),"native_render_status":dict(render),"metrics":dict(metrics),
            "source_canonical_placement":dict(sources),"dom_canonical_placement":dict(dom),
            "native_denied_reasons":dict(denied),"native_blocked_types":dict(blocked)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--sample",type=Path,required=True)
    p.add_argument("--sample-sha256",required=True);p.add_argument("--asset-sha256",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    result=aggregate(a.root,a.sample,a.sample_sha256,a.asset_sha256)
    a.output.mkdir(parents=True,exist_ok=False)
    dest=a.output/"summary.json"
    dest.write_text(json.dumps(result,indent=2,ensure_ascii=True),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=True),flush=True)
    print("summary_sha256",sha(dest),flush=True)
if __name__=="__main__":main()
