"""Decision-first read-path review on a previously accepted synthetic 100k index.

Read only the immutable finding databases; use an isolated catalog copy for
synthetic workflow decisions. No network or operator data.
"""
from __future__ import annotations
import argparse, hashlib, json, sqlite3, statistics, sys, time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from workspace_app.catalog import Workspace
from workspace_app import findings_store as f
from release_version import RELEASE_VERSION
from crawler_cli import VERSION

def digest(path):
    with path.open("rb") as h:return hashlib.file_digest(h,"sha256").hexdigest()

def main(root,output):
    assert (RELEASE_VERSION,VERSION)==("0.6.0-dev.36","0.6.0-dev.29")
    root=root.resolve();output=output.resolve()
    output.mkdir(exist_ok=False)
    origin=root/"acceptance-1.0-scale-100k/analysis/workspace"
    class RO(Workspace):
        def __init__(self,p,catalog):
            self.root=p.resolve();self.catalog=catalog.resolve()
        def connect(self,readonly=False):
            assert readonly,"workspace writes prohibited"
            return super().connect(True)
    original=RO(origin,origin/"workspace.sqlite")
    aid="f0da1444e5af4842a864816e6b301bdd"
    analysis=original.get("analysis",aid)
    run=original.get("run",analysis["run_id"])
    assert analysis["summary"]["pages"]==100000
    old=original.analysis_dir(analysis)/"findings.sqlite"
    cover=root/"p3-performance-dev33-20261207/search-group-prototype.sqlite"
    paths=(old,cover,original.catalog)
    prior=json.loads((root/"dev35-final-filter-review-20261207/receipt-complete.json").read_bytes())
    assert prior["source_unchanged"]
    for i,path in enumerate(paths):
        p=prior["source"][path.name+str(i)]
        assert (path.stat().st_size,path.stat().st_mtime_ns)==(p["size"],p["mtime_ns"])
    catalog=output/"fixture-catalog.sqlite"
    with closing(sqlite3.connect(original.catalog.as_uri()+"?mode=ro",uri=True)) as src, closing(sqlite3.connect(catalog)) as dest:
        src.backup(dest)
    workspace=RO(origin,catalog)
    def decode(row):
        v=dict(row)
        for name in ("evidence","discriminator"):v[name]=json.loads(v[name])
        return v
    with f.open_index(cover) as db:
        fail=[decode(r) for r in db.execute("SELECT * FROM result WHERE status='FAIL' ORDER BY id LIMIT 120")]
        passed=decode(db.execute("SELECT * FROM result WHERE status='PASS' ORDER BY id LIMIT 1").fetchone())
    assert len(fail)==120
    site=run["site_id"];foreign="fixture-foreign-site"
    with closing(sqlite3.connect(catalog)) as db:
        assert db.execute("SELECT count(*) FROM finding_workflow WHERE site_id=?",(site,)).fetchone()[0]==0
        db.execute("INSERT INTO site(id,project_id,name,seed,defaults,archived,created) SELECT ?,project_id,'Foreign fixture','https://foreign.fixture.test/',defaults,0,created FROM site WHERE id=?",(foreign,site))
        decisions=[]
        states=("accepted","in_progress","excluded")
        for i,row in enumerate(fail):
            state=states[i%3]
            # Deliberately retain stale decisions and cross-site collisions.
            version=row["rule_version"]+(i%11==0)
            decisions.append((site,row["id"],version,state,"Synthetic "+str(i),float(i+1)))
            if i%11==0:
                decisions.append((foreign,row["id"],row["rule_version"],state,"Foreign only",float(i+1)))
        decisions.append((site,passed["id"],passed["rule_version"],"accepted","Non-FAIL fixture",200.0))
        decisions.append((site,"f"*64,1,"accepted","Unknown finding",201.0))
        db.executemany("INSERT INTO finding_workflow(site_id,finding_id,rule_version,state,note,updated) VALUES(?,?,?,?,?,?)",decisions)
        db.commit()
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    rows={r["id"]:r for r in fail+[passed]}
    def reference(opts,limit,after):
        expected=[]
        for sid,fid,version,state,note,updated in decisions:
            r=rows.get(fid)
            if sid!=site or r is None or r["status"]!="FAIL" or version!=r["rule_version"] or state!=opts["workflow_state"] or fid<=after:continue
            if any(k in opts and r[k]!=opts[k] for k in ("rule_id","severity","group_id")):continue
            if "category" in opts and f.RULES[r["rule_id"]].category!=opts["category"]:continue
            query=opts.get("query","").lower()
            if query and query not in r["url"].lower() and query not in (r["target"] or "").lower():continue
            expected.append({**r,"workflow":{"state":state,"note":note,"updated":updated}})
        expected.sort(key=lambda r:r["id"])
        items=expected[:limit]
        return {"items":items,"has_more":len(expected)>limit,"next_after_id":items[-1]["id"] if items else after}
    cases=[]
    for state in states:
        cases.extend({"workflow_state":state,**q} for q in ({},{"query":"FIXTURE.TEST"},{"query":"NoMatchingFixtureZ947"}))
    chosen=fail[3]
    for opt in ({"rule_id":chosen["rule_id"]},{"severity":chosen["severity"]},{"group_id":chosen["group_id"]},{"category":f.RULES[chosen["rule_id"]].category},{"query":chosen["url"].upper()}):
        cases.append({"workflow_state":"accepted",**opt})
    results=[]
    for label,index in (("legacy",old),("cover",cover)):
        for i,opts in enumerate(cases):
            elapsed=[];seen=[];after="";pages=0
            with patch.object(f,"index_path",return_value=(analysis,index)),patch.object(f,"_legacy_result_rows",side_effect=AssertionError("legacy scan")),patch.object(f,"_covered_result_rows",side_effect=AssertionError("cover scan")):
                while True:
                    exp=reference(opts,7,after)
                    t=time.monotonic()
                    actual=f.results(workspace,aid,limit=7,after_id=after,**opts)
                    elapsed.append(time.monotonic()-t)
                    assert actual==exp,(label,i,after)
                    seen.extend(r["id"] for r in actual["items"]);pages+=1
                    if not actual["has_more"]:break
                    after=actual["next_after_id"]
                    assert pages<30
            assert len(seen)==len(set(seen))
            record={"index":label,"case":i,"state":opts["workflow_state"],"filters":sorted(k for k in opts if k!="workflow_state"),"items":len(seen),"pages":pages,"median_s":statistics.median(elapsed),"max_s":max(elapsed)}
            results.append(record);print(json.dumps(record),flush=True)
    for i,path in enumerate(paths):
        p=prior["source"][path.name+str(i)]
        assert (path.stat().st_size,path.stat().st_mtime_ns,digest(path))==(p["size"],p["mtime_ns"],p["sha256"])
    receipt={"app":RELEASE_VERSION,"engine":VERSION,"accepted":True,"synthetic_decisions":len(decisions),"cases":results,"source_unchanged":True,"network_requests":0}
    path=output/"receipt.json"
    with path.open("x",encoding="utf8") as h:json.dump(receipt,h,indent=2)
    print(json.dumps({"accepted":True,"cases":len(results),"page_calls":sum(r["pages"] for r in results),"max_s":max(r["max_s"] for r in results),"sha256":digest(path)}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();main(a.root,a.output)
