"""Verify actual Dev.35 functions against a single independent scan."""
from pathlib import Path
from collections import Counter,defaultdict
from contextlib import closing
import sqlite3,json,hashlib,time,bisect
from unittest.mock import patch
from workspace_app.catalog import Workspace
from workspace_app import findings_store as f
from release_version import RELEASE_VERSION
from crawler_cli import VERSION
from experiments.p3_graph_explorer_review import identity,sha,sig,readonly,times,require
from experiments.p3_analytics_read_review import AID,RID,COUNTS
r=Path(__import__("sys").argv[1]).resolve();o=r/"p3-performance-dev33-20261207"
assert (RELEASE_VERSION,VERSION)==("0.6.0-dev.35","0.6.0-dev.29")
class RO(Workspace):
    def __init__(self,p):self.root=p.resolve();self.catalog=self.root/"workspace.sqlite"
    def connect(self,readonly=False):
        require(readonly,"write prohibited");return super().connect(True)
ws=RO(r/"acceptance-1.0-scale-100k/analysis/workspace");a=ws.get("analysis",AID)
src=ws.analysis_dir(a)/"findings.sqlite";copy=o/"search-group-prototype.sqlite";out=o/"dev35-large-read-native.json"
assert not out.exists()
before={"original":identity(src),"copy":identity(copy),"catalog":identity(ws.catalog)}
assert before["original"][src.name]["sha256"]==json.loads((o/"search-group-prototype.json").read_bytes())["source_sha256"]
fold=str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz")
records=[];error=None
try:
    with readonly(copy) as db:
        example=db.execute("SELECT url FROM result WHERE status='FAIL' ORDER BY id LIMIT 1").fetchone()[0]
        needle=example.translate(fold);missing="nomatchingfixturez947"
        refs={k:[] for k in ("fail_url","all_url","fail_broad","all_broad","fail_absent","all_absent")}
        groups=defaultdict(lambda:[0,set(),0,None]);counts=Counter();sizes=Counter()
        rank={"info":0,"low":1,"medium":2,"high":3};started=time.perf_counter()
        def add(k,i):
            sizes[k]+=1;v=refs[k]
            if len(v)<201 or i<v[-1]:
                bisect.insort(v,i)
                if len(v)>201:v.pop()
        db.set_progress_handler(lambda:int(time.perf_counter()-started>180),2000)
        for i,rid,status,url,target,gid,sev in db.execute("SELECT id,rule_id,status,url,target,group_id,severity FROM result NOT INDEXED"):
            counts[status]+=1
            u=url.translate(fold);t=(target or "").translate(fold)
            for key,q in (("url",needle),("broad","fixture.test"),("absent",missing)):
                if q in u or q in t:
                    add("all_"+key,i)
                    if status=="FAIL":add("fail_"+key,i)
            if status=="FAIL":
                g=groups[(gid,rid)];g[0]+=1;g[1].add(url);g[2]=max(g[2],rank[sev])
                if target is not None and (g[3] is None or target>g[3]):g[3]=target
        db.set_progress_handler(None,0)
    assert dict(counts)==COUNTS and len(groups)==7364 and sizes["fail_url"]==2 and sizes["all_absent"]==sizes["fail_absent"]==0
    print(json.dumps({"reference_s":time.perf_counter()-started,"counts":dict(counts),"search_counts":dict(sizes),"groups":len(groups)}),flush=True)
    def measured(name,fn,check):
        v,m=times(fn,3);check(v)
        row={"case":name,"timing":m,"sha256":sig(v),"items":len(v["items"]),"has_more":v["has_more"]}
        records.append(row);print(json.dumps({k:q for k,q in row.items() if k!="timing"}|{"median_s":m["median_s"],"max_s":m["max_s"]}),flush=True)
        return v
    def check_ids(v,expected):
        require([q["id"] for q in v["items"]]==expected[:100] and v["has_more"]==(len(expected)>100),"search parity")
    with patch.object(f,"index_path",return_value=(a,copy)),patch.object(f,"_legacy_result_rows",side_effect=AssertionError("covering path required")):
        for key in refs:
            status="FAIL" if key.startswith("fail") else "all"
            q={"url":example.upper(),"broad":"fixture.test","absent":"NoMatchingFixtureZ947"}[key.split("_")[1]]
            v=measured(key,lambda status=status,q=q:f.results(ws,AID,status=status,query=q,limit=100),lambda v,key=key:check_ids(v,refs[key][:101]))
            if v["has_more"]:
                measured(key+"_next",lambda status=status,q=q,v=v:f.results(ws,AID,status=status,query=q,limit=100,after_id=v["next_after_id"]),lambda v,key=key:check_ids(v,refs[key][100:201]))
    # Group optimisation is applied to the original immutable historical DB.
    ordered=sorted(groups)
    def group_check(v,after):
        keys=[k for k in ordered if k[0]>after][:101]
        expected=[(k[0],k[1],groups[k][3],groups[k][0],len(groups[k][1]),groups[k][2]) for k in keys[:100]]
        actual=[(q["group_id"],q["rule_id"],q["target"],q["findings"],q["urls"],q["rank"]) for q in v["items"]]
        require(actual==expected and v["has_more"]==(len(keys)>100),"group exact projection")
    g=measured("legacy_original_groups",lambda:f.groups(ws,AID,limit=100),lambda v:group_check(v,""))
    measured("legacy_original_groups_next",lambda:f.groups(ws,AID,limit=100,after_id=g["next_after_id"]),lambda v:group_check(v,g["next_after_id"]))
except Exception as e:error=type(e).__name__+": "+str(e)
require(before=={"original":identity(src),"copy":identity(copy),"catalog":identity(ws.catalog)},"source changed")
res={"app":RELEASE_VERSION,"engine":VERSION,"source":before,"records":records,"error":error,"accepted":error is None,"origin_requests":0,"search_index_copy_only":True}
with out.open("x",encoding="utf-8") as stream:json.dump(res,stream,indent=2)
print(json.dumps({"accepted":res["accepted"],"cases":len(records),"error":error,"receipt":sha(out)}),flush=True)
require(error is None,error)

