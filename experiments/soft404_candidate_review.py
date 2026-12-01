"""Adjudicate the narrow soft-404 rule using already saved fixture evidence.

The two missing product URLs have known fixture labels; the other 52 pilot
routes and the archived Books to Scrape catalog are specificity controls for
this explicit error-template rule, not Google indexing ground truth. No
network or raw-body transfer. Verify inputs; leave old snapshots immutable.
"""
from __future__ import annotations
import argparse,hashlib,json,sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Claim,Response,inspect_response
from crawler_cli import VERSION
from findings import _soft404_candidate,RULESET_VERSION,FAIL,PASS

PILOT_SHA="a848f10fa877323ee0921bae44cb4dda8748e5b4e0a688da74a7c29048b65b92"
CATALOG_SHA="a29d431307b24db36954318ad58618851209a939d014df615435866927aa52f1"
def sha(b):return hashlib.sha256(b).hexdigest()

def pilot(root):
    raw=(root/"manifest.json").read_bytes()
    if sha(raw)!=PILOT_SHA:raise ValueError("pilot manifest hash mismatch")
    m=json.loads(raw)
    if not m["completed"] or len(m["responses"])!=54:raise ValueError("unexpected pilot inventory")
    counts=Counter();matches=[];expected_count=0;seen=set()
    for i,r in enumerate(m["responses"],1):
        p=(root/r["body"]).resolve()
        if p.parent!=(root/"bodies").resolve() or p.stat().st_size>2*1024*1024:
            raise ValueError("unsafe pilot body")
        b=p.read_bytes()
        if sha(b)!=r["sha256"] or len(b)!=r["bytes"] or r["url"] in seen:
            raise ValueError("body hash or URL identity mismatch")
        seen.add(r["url"])
        h={k:tuple(v) for k,v in r["headers"].items()}
        o=inspect_response(Claim(i,"page",r["url"],1,"soft404-review"),
                            Response(r["status"],b,{k:", ".join(v) for k,v in h.items()},header_lines=h))
        task={"url":r["url"],"state":o.state,"reason":o.reason,"http_status":r["status"],"observation":o.data}
        expected=urlsplit(r["url"]).path.endswith("/product/nonexistent-seosled-fixture")
        expected_count+=int(expected)
        state,detail=_soft404_candidate(task,o.data)
        counts[state]+=1
        if state==FAIL:matches.append({"url":r["url"],"expected":expected,"evidence":detail})
        if expected and state!=FAIL or not expected and state==FAIL:
            raise AssertionError("labeled control mismatch "+r["url"])
    assert expected_count==len(matches)==2
    return {"sample":len(seen),"expected_candidates":expected_count,"states":dict(counts),
            "candidate_rows":matches,"manifest_sha256":PILOT_SHA}

def catalog(path):
    raw=path.read_bytes()
    if sha(raw)!=CATALOG_SHA:raise ValueError("catalog snapshot hash mismatch")
    r=json.loads(raw)
    tasks=[t for t in r["tasks"] if t["kind"]=="page"]
    if len(tasks)!=1195 or len({t["url"] for t in tasks})!=1195:
        raise ValueError("unexpected catalog inventory")
    counts=Counter();review=[]
    for t in tasks:
        d=t.get("observation") or {}
        state,evidence=_soft404_candidate(t,d)
        counts[state]+=1
        if state!=PASS:review.append({"url":t["url"],"state":state,"evidence":evidence})
    return {"sample":len(tasks),"states":dict(counts),"nonpass_rows":review,
            "snapshot_sha256":CATALOG_SHA,"labels":"archived catalog specificity controls; not search index labels"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,required=True)
    p.add_argument("--catalog",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    result={"engine":VERSION,"ruleset_version":RULESET_VERSION,"pilot":pilot(a.pilot),"catalog":catalog(a.catalog)}
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"summary.json").write_text(json.dumps(result,ensure_ascii=True,indent=2),encoding="utf-8")
    print(json.dumps({"engine":VERSION,"ruleset_version":RULESET_VERSION,"pilot":result["pilot"],
                      "catalog":{k:v for k,v in result["catalog"].items() if k!="nonpass_rows"}},ensure_ascii=True),flush=True)

if __name__=="__main__":main()
