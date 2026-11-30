"""Isolated synthetic analytics experiment; not a production backend.

Every backend receives the same frozen SQLite fixture. Candidate engines use
a normalized CSV export of that fixture, with conversion cost reported apart.
No real site data, network calls or database extensions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter

STATES = ("PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE", "NOT_RUN")
SCHEMA = """
CREATE TABLE result(phase INTEGER NOT NULL,row_id INTEGER NOT NULL,
 url TEXT NOT NULL,rule TEXT NOT NULL,status TEXT NOT NULL,
 PRIMARY KEY(phase,row_id));
CREATE INDEX result_rollup ON result(phase,rule,status);
"""
ROLLUP = """SELECT phase,rule,status,COUNT(*) FROM result
 GROUP BY phase,rule,status ORDER BY phase,rule,status"""
DELTA = """
WITH prior AS (SELECT row_id,rule,status FROM result WHERE phase=0),
 later AS (SELECT row_id,rule,status FROM result WHERE phase=1)
SELECT p.row_id,p.rule,CASE WHEN l.status='FAIL' THEN 'persists'
 WHEN l.status='PASS' THEN 'resolved' ELSE 'not_rechecked' END AS outcome
 FROM prior p LEFT JOIN later l ON l.row_id=p.row_id WHERE p.status='FAIL'
UNION ALL
SELECT l.row_id,l.rule,'new' AS outcome FROM later l
 LEFT JOIN prior p ON p.row_id=l.row_id
 WHERE l.status='FAIL' AND (p.status IS NULL OR p.status!='FAIL')
ORDER BY 1
"""


def generated_rows(pages, rules):
    for page in range(pages):
        url=f"https://fixture.test/p/{page}"
        for rule in range(rules):
            identity=page*rules+rule
            # Deterministic distribution, with a smaller proportion of failures.
            bucket=(page*31+rule*19+page//17)%100
            status=("FAIL" if bucket<8 else "UNKNOWN" if bucket<16 else
                    "NOT_RUN" if bucket<20 else "NOT_APPLICABLE" if bucket<26 else "PASS")
            label=f"rule-{rule:02d}"
            yield 0,identity,url,label,status
            if (identity+7)%23==0:
                continue  # absent is never a PASS
            if (identity+3)%11==0:
                status="PASS" if status=="FAIL" else "FAIL"
            elif (identity+1)%17==0:
                status="UNKNOWN"
            yield 1,identity,url,label,status


def create_fixture(root, pages, rules):
    start=time.perf_counter()
    db=sqlite3.connect(root/"fixture.sqlite")
    try:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO result VALUES(?,?,?,?,?)",generated_rows(pages,rules))
        db.commit()
        rows=db.execute("SELECT COUNT(*) FROM result").fetchone()[0]
        fixture_s=time.perf_counter()-start
        start=time.perf_counter()
        with (root/"fixture.csv").open("w",encoding="utf-8",newline="") as stream:
            writer=csv.writer(stream)
            writer.writerow(("phase","row_id","url","rule","status"))
            writer.writerows(db.execute("SELECT phase,row_id,url,rule,status FROM result ORDER BY phase,row_id"))
        export_s=time.perf_counter()-start
    finally:
        db.close()
    return {"rows":rows,"fixture_seconds":fixture_s,"conversion_seconds":export_s,
            "sqlite_bytes":(root/"fixture.sqlite").stat().st_size,"csv_bytes":(root/"fixture.csv").stat().st_size}


def signature(rows):
    digest=hashlib.sha256()
    counts=Counter()
    for identity,rule,outcome in rows:
        digest.update(json.dumps([identity,rule,outcome],separators=(",",":")).encode("utf-8"))
        digest.update(b"\n")
        counts[outcome]+=1
    return {"sha256":digest.hexdigest(),"counts":dict(sorted(counts.items()))}


def sql_digest(connection, chunked=False):
    cursor=connection.execute(ROLLUP)
    rollup=[list(row) for row in cursor.fetchall()]
    cursor=connection.execute(DELTA)
    def iter_chunks():
        while rows:=cursor.fetchmany(4096):
            yield from rows
    delta=signature(iter_chunks() if chunked else cursor)
    return {"rollup":rollup,"delta":delta}


def sqlite_engine(root):
    connection=sqlite3.connect((root/"fixture.sqlite").resolve().as_uri()+"?mode=ro",uri=True)
    connection.execute("PRAGMA query_only=ON")
    return lambda:sql_digest(connection),connection.close,sqlite3.sqlite_version


def duckdb_engine(root):
    import duckdb
    connection=duckdb.connect(":memory:")
    connection.execute("SET threads=2")
    connection.execute("""CREATE TABLE result AS SELECT * FROM read_csv(?,
       header=true, columns={'phase':'INTEGER','row_id':'BIGINT','url':'VARCHAR',
       'rule':'VARCHAR','status':'VARCHAR'})""",[str(root/"fixture.csv")])
    return lambda:sql_digest(connection,chunked=True),connection.close,importlib.metadata.version("duckdb")


def polars_engine(root):
    os.environ.setdefault("POLARS_MAX_THREADS","2")
    import polars as pl
    schema={"phase":pl.Int32,"row_id":pl.Int64,"url":pl.String,"rule":pl.String,"status":pl.String}
    lf=pl.scan_csv(root/"fixture.csv",schema=schema)
    def query():
        rollup=lf.group_by("phase","rule","status").len().sort("phase","rule","status")
        prior=lf.filter(pl.col("phase")==0).select("row_id","rule","status")
        later=lf.filter(pl.col("phase")==1).select("row_id","rule","status")
        old=(prior.filter(pl.col("status")=="FAIL")
             .join(later.select("row_id",pl.col("status").alias("next_status")),on="row_id",how="left")
             .select("row_id","rule",pl.when(pl.col("next_status")=="FAIL").then(pl.lit("persists"))
              .when(pl.col("next_status")=="PASS").then(pl.lit("resolved"))
              .otherwise(pl.lit("not_rechecked")).alias("outcome")))
        new=(later.filter(pl.col("status")=="FAIL")
             .join(prior.filter(pl.col("status")=="FAIL").select("row_id"),on="row_id",how="anti")
             .select("row_id","rule",pl.lit("new").alias("outcome")))
        delta=pl.concat([old,new]).sort("row_id").collect(engine="streaming")
        return {"rollup":[list(r) for r in rollup.collect(engine="streaming").iter_rows()],
                "delta":signature(delta.iter_rows())}
    return query,lambda:None,pl.__version__


def peak_rss():
    if os.name=="nt":
        import ctypes
        class Counters(ctypes.Structure):
            _fields_=[("cb",ctypes.c_ulong),("PageFaultCount",ctypes.c_ulong)]+[
                (k,ctypes.c_size_t) for k in ("PeakWorkingSetSize","WorkingSetSize",
                "QuotaPeakPagedPoolUsage","QuotaPagedPoolUsage","QuotaPeakNonPagedPoolUsage",
                "QuotaNonPagedPoolUsage","PagefileUsage","PeakPagefileUsage")]
        value=Counters();value.cb=ctypes.sizeof(value)
        ctypes.windll.kernel32.GetCurrentProcess.restype=ctypes.c_void_p
        ctypes.windll.psapi.GetProcessMemoryInfo.argtypes=[ctypes.c_void_p,ctypes.POINTER(Counters),ctypes.c_ulong]
        if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(),ctypes.byref(value),value.cb):
            return value.PeakWorkingSetSize
    else:
        import resource
        peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if sys.platform=="darwin" else peak*1024
    return None


def run_engine(backend, root, repeats):
    start=time.perf_counter()
    try:
        query,close,version={"sqlite":sqlite_engine,"duckdb":duckdb_engine,"polars":polars_engine}[backend](root)
    except ModuleNotFoundError as exc:
        if backend!="sqlite" and exc.name==backend:
            return {"backend":backend,"status":"not_installed"}
        raise
    try:
        prepare=time.perf_counter()-start
        samples=[]
        previous=None
        for _ in range(repeats):
            start=time.perf_counter()
            result=query()
            samples.append(time.perf_counter()-start)
            if previous is not None and result!=previous:
                raise AssertionError(f"non-deterministic results: {backend}")
            previous=result
        ordered=sorted(samples)
        return {"backend":backend,"version":version,"status":"ok","prepare_seconds":prepare,
                "query_seconds":samples,"median_seconds":statistics.median(samples),
                "p95_seconds":ordered[math.ceil(.95*len(ordered))-1],"peak_rss_bytes":peak_rss(),
                "result":previous}
    finally:
        close()


def benchmark(root,pages,rules,repeats,backends):
    fixture=create_fixture(root,pages,rules)
    output={"pages":pages,"rules":rules,"repetitions":repeats,"fixture":fixture,"backends":[]}
    reference=None
    for backend in ("sqlite",*[x for x in backends if x!="sqlite"]):
        child=subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),
            "--worker",backend,"--root",str(root),"--repeats",str(repeats)],
            check=True,capture_output=True,text=True,encoding="utf-8")
        row=json.loads(child.stdout)
        if row["status"]=="ok":
            result=row.pop("result")
            if backend=="sqlite":
                reference=result
            elif result!=reference:
                raise AssertionError(f"semantic parity failed: {backend}")
            row["parity"]="reference" if backend=="sqlite" else "exact"
            row["delta"]=result["delta"]
            row["conversion_seconds"]=0 if backend=="sqlite" else fixture["conversion_seconds"]
        output["backends"].append(row)
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages",type=int,default=1000)
    parser.add_argument("--rules",type=int,default=33)
    parser.add_argument("--repeats",type=int,default=5)
    parser.add_argument("--backends",nargs="+",choices=("sqlite","duckdb","polars"),default=["duckdb","polars"])
    parser.add_argument("--scratch",type=Path)
    parser.add_argument("--worker",choices=("sqlite","duckdb","polars"))
    parser.add_argument("--root",type=Path)
    args=parser.parse_args()
    if not 1<=args.repeats<=30:
        parser.error("repeats must be 1..30")
    if args.worker:
        if args.root is None:parser.error("worker requires fixture directory")
        result=run_engine(args.worker,args.root,args.repeats)
    else:
        if not 1<=args.pages<=100000 or not 1<=args.rules<=100:parser.error("unsupported synthetic scale")
        if args.scratch is not None:
            args.scratch.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="seosled-analytics-",dir=args.scratch) as folder:
            result=benchmark(Path(folder),args.pages,args.rules,args.repeats,list(dict.fromkeys(args.backends)))
    print(json.dumps(result,ensure_ascii=True,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
