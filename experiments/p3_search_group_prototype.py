"""Bounded research: a compact covering search index and paged group aggregation.
Copy the immutable historical index; never modify original or operator data.
"""
from pathlib import Path
from contextlib import closing
from collections import Counter,defaultdict
import json,sqlite3,time,hashlib,shutil,sys
r=Path(__import__("sys").argv[1]).resolve()
o=r/"p3-performance-dev33-20261207"
w=r/"acceptance-1.0-scale-100k/analysis/workspace"
src=next(w.glob("projects/*/sites/*/runs/*/analyses/*/findings.sqlite"))
dst=o/"search-group-prototype.sqlite";out=o/"search-group-prototype.json"
assert not dst.exists() and not out.exists()
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
before=sha(src);original_size=src.stat().st_size
assert before==json.loads((o/"analytics-dev34-continuation.json").read_bytes())["source"][src.name][src.name]["sha256"]
assert not src.with_name(src.name+"-wal").exists() or src.with_name(src.name+"-wal").stat().st_size==0
assert shutil.disk_usage(o).free>8*1024**3
t=time.perf_counter();shutil.copyfile(src,dst);copy_s=time.perf_counter()-t
assert sha(dst)==before
print(json.dumps({"copied_bytes":original_size,"copy_s":copy_s}),flush=True)
def query(db,sql,args=(),limit=5):
    t=time.perf_counter();db.set_progress_handler(lambda:int(time.perf_counter()-t>limit),2000)
    try:
        rows=[tuple(v) for v in db.execute(sql,args)]
        return {"state":"accepted","seconds":time.perf_counter()-t,"rows":rows}
    except sqlite3.OperationalError as e:
        if "interrupted" not in str(e).lower():raise
        return {"state":"bounded_rejection","seconds":time.perf_counter()-t,"rows":None}
    finally:db.set_progress_handler(None,0)
def plan(db,sql,args=()):return [v[3] for v in db.execute("EXPLAIN QUERY PLAN "+sql,args)]
def measure(db,name,sql,args,expected):
    results=[]
    for _ in range(3):
        v=query(db,sql,args)
        if v["state"]=="accepted":
            assert v["rows"]==expected,(name,"parity")
        results.append({k:q for k,q in v.items() if k!="rows"})
    result={"case":name,"plan":plan(db,sql,args),"runs":results,"expected_rows":len(expected)}
    print(json.dumps(result),flush=True)
    return result
records=[];error=None;built=None
try:
 with closing(sqlite3.connect(dst,isolation_level=None)) as db:
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    example=db.execute("SELECT url FROM result WHERE status='FAIL' ORDER BY id LIMIT 1").fetchone()[0]
    missing="NoMatchingFixtureZ947"
    refstart=time.perf_counter()
    group=defaultdict(lambda:[0,set(),0,None])
    matched=[];bad=[];counts=Counter()
    fold=str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz");needle=example.translate(fold);absent=missing.translate(fold)
    ranks={"info":0,"low":1,"medium":2,"high":3}
    db.set_progress_handler(lambda:int(time.perf_counter()-refstart>180),2000)
    try:
      for id,rid,status,url,target,gid,sev in db.execute("SELECT id,rule_id,status,url,target,group_id,severity FROM result NOT INDEXED"):
        counts[status]+=1;u=url.translate(fold);v=(target or "").translate(fold)
        if absent in u or absent in v:bad.append(id)
        if status=="FAIL":
            if needle in u or needle in v:matched.append((id,))
            g=group[(gid,rid)];g[0]+=1;g[1].add(url);g[2]=max(g[2],ranks[sev])
            if target is not None and (g[3] is None or target>g[3]):g[3]=target
    finally:db.set_progress_handler(None,0)
    assert sum(counts.values())==3383294 and counts["FAIL"]==196945 and not bad and len(matched)==2 and len(group)==7364
    expected_groups=[(k[0],k[1],v[3],v[0],len(v[1]),v[2]) for k,v in sorted(group.items())]
    expected_search=sorted(matched)[:101]
    print(json.dumps({"reference_s":time.perf_counter()-refstart,"rows":sum(counts.values()),"matches":len(matched),"groups":len(group)}),flush=True)
    # Test a group-first CTE using only the existing group index. 101
    # distinct group IDs suffice for the first 101 group/rule rows.
    group_sql="""WITH selected AS MATERIALIZED (
        SELECT DISTINCT group_id FROM result INDEXED BY result_group
        WHERE group_id>? AND status='FAIL' ORDER BY group_id LIMIT ?)
        SELECT r.group_id,r.rule_id,MAX(r.target),COUNT(*),COUNT(DISTINCT r.url),
        MAX(CASE r.severity WHEN 'high' THEN 3 WHEN 'medium' THEN 2 WHEN 'low' THEN 1 ELSE 0 END)
        FROM selected g CROSS JOIN result r INDEXED BY result_group
        ON r.group_id=g.group_id AND r.status='FAIL'
        GROUP BY r.group_id,r.rule_id ORDER BY r.group_id LIMIT ?"""
    for name,after,expected in (("group_first_cte","",expected_groups[:101]),("group_next_cte",expected_groups[99][0],[x for x in expected_groups if x[0]>expected_groups[99][0]][:101])):
        records.append(measure(db,name,group_sql,(after,101,101),expected))
    db.execute("ROLLBACK")
    db.execute("PRAGMA query_only=OFF")
    start=time.perf_counter()
    # Narrow covering projection for exact substring search. No derived
    # data semantics or schema version changes; measure cost separately.
    db.set_progress_handler(lambda:int(time.perf_counter()-start>180),2000)
    try:
        db.execute("CREATE INDEX result_search_cover ON result(status,id,url,target,rule_id,severity,group_id)")
    finally:db.set_progress_handler(None,0)
    built={"seconds":time.perf_counter()-start,"bytes_before":original_size,"bytes_after":dst.stat().st_size}
    print(json.dumps({"cover_build":built}),flush=True)
    db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
    for status,q,want,name in (("FAIL",example.upper(),expected_search,"fail_url"),("FAIL",missing,[],"fail_absent"),("all",missing,[],"all_absent")):
        where="id>? AND (instr(lower(url),lower(?))>0 OR instr(lower(COALESCE(target,'')),lower(?))>0)"
        args=["",q,q]
        if status!="all":where+=" AND status=?";args.append(status)
        sql="SELECT id FROM result INDEXED BY result_search_cover WHERE "+where+" ORDER BY id LIMIT 101"
        records.append(measure(db,name,sql,tuple(args),want))
    # Positive all-status control from the exact matching original URL.
    ref=db.execute("SELECT id FROM result INDEXED BY result_url WHERE url=? ORDER BY id",(example,)).fetchall()
    # Only a URL-equality subset, not a full all-status substring oracle.
    print(json.dumps({"positive_url_equality_rows":len(ref)}),flush=True)
    db.execute("ROLLBACK")
except Exception as exc:error=type(exc).__name__+": "+str(exc)
assert sha(src)==before
receipt={"source_sha256":before,"source_unchanged":True,"copy_seconds":copy_s,"build":built,"results":records,"error":error,"production_changes":False,"origin_requests":0}
with out.open("x",encoding="utf-8") as f:json.dump(receipt,f,indent=2)
print(json.dumps({"cases":len(records),"error":error,"receipt":sha(out),"build":built}),flush=True)
if error:raise ValueError(error)

