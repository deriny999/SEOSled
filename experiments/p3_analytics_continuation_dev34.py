"""Finish large historical read acceptance in one bounded sequential reference pass."""
from pathlib import Path
from collections import Counter,defaultdict
from contextlib import closing
import json,sys,time,sqlite3,hashlib,heapq
root=Path(__import__("sys").argv[1]).resolve()
install=root/"issue-overview-dev34-native-review/install"
sys.path.insert(0,str(install/"app"))
from workspace_app.catalog import Workspace
from workspace_app.findings_store import results,groups,link_target_review
from workspace_app.artifacts import page_analysis
from workspace_app.api import create_app
from release_version import RELEASE_VERSION
from crawler_cli import VERSION
from experiments.p3_graph_explorer_review import identity,sha,readonly,require,sig,times
from experiments.p3_analytics_read_review import AID,RID,COUNTS,EXPORTS
import httpx,uvicorn,threading,socket
assert (RELEASE_VERSION,VERSION)==("0.6.0-dev.34","0.6.0-dev.29")
class RO(Workspace):
    def __init__(self,p):self.root=p.resolve();self.catalog=self.root/"workspace.sqlite"
    def connect(self,readonly=False):
        require(readonly,"write prohibited")
        return super().connect(True)
ws=RO(root/"acceptance-1.0-scale-100k/analysis/workspace")
a=ws.get("analysis",AID)
folder=ws.analysis_dir(a);idx=folder/"findings.sqlite";pidx=ws.run_dir(RID)/"analysis.sqlite"
out=root/"p3-performance-dev33-20261207"
previous=json.loads((out/"analytics100k-dev34-complete.json").read_bytes())
assert len(previous["results"])==8 and all(q["state"]=="accepted" for q in previous["results"])
paths=[ws.catalog,idx,pidx,ws.snapshot(RID),*[folder/n for n in EXPORTS]]
before={p.name:identity(p) for p in paths}
assert before==previous["source"],"prior source identity"
queries=[];records=[];error=None
def perform(name,fn):
    start=time.perf_counter()
    try:
        v,t=times(fn,3)
        row={"case":name,"state":"observed","timing":t,"sha256":sig(v)}
        records.append(row);print(json.dumps(row),flush=True);return v,row
    except ValueError as e:
        if "local read budget" not in str(e):raise
        row={"case":name,"state":"bounded_rejection","seconds":time.perf_counter()-start,"reason":str(e)}
        records.append(row);print(json.dumps(row),flush=True);return None,row
def match(v,rows,expected):
    if v is None:return
    require([n["id"] for n in v["items"]]==expected[:100] and v["has_more"]==(len(expected)>100),"finding parity")
    rows["state"]="accepted"
try:
    with readonly(idx) as db:
        example=db.execute("SELECT url FROM result WHERE status='FAIL' ORDER BY id LIMIT 1").fetchone()[0]
    missing="NoMatchingFixtureZ947"
    for name,status,q in (("findings_url","FAIL",example.upper()),("findings_absent","FAIL",missing),("all_rules_absent","all",missing)):
        v,row=perform(name,lambda status=status,q=q:results(ws,AID,status=status,query=q,limit=100))
        queries.append((name,status,q,v,row))
    g,gr=perform("groups_first",lambda:groups(ws,AID,limit=100))
    ng,ngr=(None,None)
    if g and g["has_more"]:
        ng,ngr=perform("groups_next",lambda:groups(ws,AID,limit=100,after_id=g["next_after_id"]))
    targets,tr=perform("unknown_link_targets",lambda:link_target_review(ws,AID))
    # One sequential table pass. No new index or random per-row lookups.
    # SQLite lower semantics are ASCII; keep independent Python comparator exact.
    start=time.perf_counter()
    ascii_lower=str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz")
    needle=example.translate(ascii_lower);absent=missing.translate(ascii_lower)
    ids=[];notfound=Counter();group_counts=defaultdict(lambda:[0,set(),0]);unknown=Counter();seen=Counter()
    ranks={"info":0,"low":1,"medium":2,"high":3}
    with readonly(idx) as db:
        db.set_progress_handler(lambda:int(time.perf_counter()-start>180),2000)
        for id,rid,status,url,target,gid,sev,evidence in db.execute("""SELECT id,rule_id,status,url,target,group_id,severity,
            CASE WHEN status='UNKNOWN' AND rule_id='link.target' THEN evidence END FROM result NOT INDEXED"""):
            seen[status]+=1
            u=url.translate(ascii_lower);t=(target or "").translate(ascii_lower)
            if absent in u or absent in t:notfound[status]+=1
            if status=="FAIL":
                if needle in u or needle in t:ids.append(id)
                rec=group_counts[(gid,rid)];rec[0]+=1;rec[1].add(url);rec[2]=max(rec[2],ranks[sev])
            elif status=="UNKNOWN" and rid=="link.target" and target:
                try:e=json.loads(evidence)
                except (ValueError,TypeError):continue
                if isinstance(e,dict) and "http_status" in e and e["http_status"] is None:unknown[target]+=1
            if sum(seen.values())%100000==0:require(time.perf_counter()-start<180,"reference scan bound")
        db.set_progress_handler(None,0)
    require(dict(seen)==COUNTS and not notfound,"reference population/absence")
    ids.sort()
    print(json.dumps({"sequential_reference_s":time.perf_counter()-start,"rows":sum(seen.values()),"groups":len(group_counts),"url_matches":len(ids),"unknown_targets":len(unknown)}),flush=True)
    for name,status,q,v,row in queries:
        match(v,row,ids if name=="findings_url" else [])
    ordered=sorted(group_counts)
    def check_group(v,row,after=""):
        if v is None:return
        keys=[k for k in ordered if k[0]>after][:101]
        wanted=[(k[0],k[1],group_counts[k][0],len(group_counts[k][1]),group_counts[k][2]) for k in keys[:100]]
        actual=[(r["group_id"],r["rule_id"],r["findings"],r["urls"],r["rank"]) for r in v["items"]]
        require(actual==wanted and v["has_more"]==(len(keys)>100),"group projection")
        row["state"]="accepted"
    check_group(g,gr)
    if ngr:check_group(ng,ngr,g["next_after_id"])
    if targets is not None:
        expected=sorted(unknown.items(),key=lambda q:(-q[1],q[0]))[:501]
        require([(r["url"],r["pairs"]) for r in targets["targets"]]==expected[:500] and targets["truncated"]==(len(expected)>500) and targets["excluded"]==0,"link target parity")
        tr["state"]="accepted"
    with readonly(pidx) as db:
        samples=db.execute("SELECT url,payload FROM page_result WHERE analysis_id=? ORDER BY url LIMIT 2",(AID,)).fetchall()
    for i,(url,payload) in enumerate(samples):
        v,row=perform("page_detail_"+str(i),lambda url=url:page_analysis(ws,AID,url))
        require(v==json.loads(payload),"page detail parity");row["state"]="accepted"
    v,row=perform("page_absent",lambda:{"value":page_analysis(ws,AID,"https://fixture.test/no-such-page-z947")})
    require(v=={"value":None},"page absence");row["state"]="accepted"
    # Exercise real authenticated loopback streaming of all six historical
    # exports. Explicitly disable lifespan to avoid touching the old lockfile;
    # scheduler disabled, only actual GET API and original immutable files.
    listener=socket.socket();listener.bind(("127.0.0.1",0));listener.listen(32);port=listener.getsockname()[1]
    token="synthetic-large-read-review";base=f"http://127.0.0.1:{port}"
    app=create_app(ws,token,port,start_scheduler=False)
    server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,lifespan="off",access_log=False,proxy_headers=False,log_level="error"))
    thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
    try:
        deadline=time.monotonic()+10
        while not server.started and time.monotonic()<deadline:time.sleep(.05)
        require(server.started,"local API start")
        with httpx.Client(base_url=base,trust_env=False,timeout=30) as client:
            auth={"Authorization":"Bearer "+token}
            endpoint="/api/analyses/"+AID+"/download/"
            require(client.get(endpoint+EXPORTS[0]).status_code==401,"unauthenticated download")
            require(client.get(endpoint+EXPORTS[0],headers=auth|{"Origin":"https://outside.test"}).status_code==403,"cross origin")
            require(client.get(endpoint+"findings.sqlite",headers=auth).status_code==404,"private index download")
            for name in EXPORTS:
                start=time.perf_counter();digest=hashlib.sha256();n=0
                with client.stream("GET",endpoint+name,headers=auth) as res:
                    require(res.status_code==200 and "attachment" in res.headers["content-disposition"],"download response")
                    for chunk in res.iter_bytes(1024*1024):digest.update(chunk);n+=len(chunk)
                require(n==before[name][name]["bytes"] and digest.hexdigest()==before[name][name]["sha256"],"download byte parity")
                row={"case":"download_"+name,"state":"accepted","bytes":n,"sha256":digest.hexdigest(),"seconds":time.perf_counter()-start}
                records.append(row);print(json.dumps(row),flush=True)
    finally:
        server.should_exit=True;thread.join(timeout=10);listener.close()
except Exception as exc:error=type(exc).__name__+": "+str(exc)
after={p.name:identity(p) for p in paths};require(before==after,"original source changed")
receipt={"schema":"p3-large-read-continuation-v1","app":RELEASE_VERSION,"engine":VERSION,"previous_sha256":sha(out/"analytics100k-dev34-complete.json"),"source":before,
    "previous_accepted":8,"new_cases":records,"counts":dict(Counter(r["state"] for r in records)),"error":error,"original_unchanged":True,"origin_requests":0}
with (out/"analytics-dev34-continuation.json").open("x",encoding="utf-8") as stream:json.dump(receipt,stream,indent=2)
print(json.dumps({"counts":receipt["counts"],"error":error,"receipt":sha(out/"analytics-dev34-continuation.json")}),flush=True)
require(error is None,error)

