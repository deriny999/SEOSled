"""Measure streamed graph projection on synthetic indexed saved observations, not a crawl."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from time import perf_counter
from statistics import median
import argparse,json,sqlite3,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from workspace_app.graph_studio import graph_studio
from experiments.analytics_bench import peak_rss

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scratch",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    n=100000
    def url(i):return f"https://fixture.test/section-{i%16}/page-{i}"
    with TemporaryDirectory(dir=args.scratch,prefix="graph-scale-") as d:
        path=Path(d)/"projection.sqlite"
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""CREATE TABLE task(id INTEGER PRIMARY KEY,kind TEXT,url TEXT,http_status INTEGER,UNIQUE(kind,url));
                CREATE TABLE edge(source_id INTEGER,position INTEGER,relation TEXT,target TEXT,in_scope INTEGER,PRIMARY KEY(source_id,position));
                CREATE INDEX explorer_internal_target ON edge(target,relation,source_id) WHERE in_scope=1;""")
            db.executemany("INSERT INTO task VALUES(?,?,?,?)",((i,"page",url(i),404 if i%23==0 else 200) for i in range(1,n+1)))
            db.executemany("INSERT INTO edge VALUES(?,?,?,?,?)",((i,j,"link",url((i+j)%n+1),1) for i in range(1,n+1) for j in range(3)))
            db.commit()
        measures={}
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            for limit in (2000,10000,50000,100000):
                samples=[]
                for _ in range(3):
                    t=perf_counter();r=graph_studio(db,limit=limit);samples.append(round((perf_counter()-t)*1000,2))
                    assert r["sampled_pages"]==limit and r["sampled_occurrences"]==3*limit
                    assert r["pages_truncated"]==(limit<n) and not r["edges_truncated"] and not r["page_byte_limit_reached"]
                    assert sum(x["pages"] for x in r["clusters"])==limit
                    assert sum(x["occurrences"] for x in r["links"])+r["outside_sample_occurrences"]==3*limit
                    assert len(r["clusters"])==16
                    if limit==n:assert r["outside_sample_occurrences"]==0
                measures[str(limit)]={"median_ms":round(median(samples),2),"max_ms":max(samples),
                     "sampled_pages":r["sampled_pages"],"sampled_occurrences":r["sampled_occurrences"],
                     "clusters":len(r["clusters"]),"response_bytes":len(json.dumps(r,ensure_ascii=False).encode())}
                print(limit,measures[str(limit)],flush=True)
        output={"synthetic":True,"pages":n,"edges":3*n,"db_bytes":path.stat().st_size,
                "process_peak_rss_bytes":peak_rss(),"measurements":measures}
        args.output.write_text(json.dumps(output,indent=2),encoding="utf-8")
        print(json.dumps(output,indent=2),flush=True)
if __name__=="__main__":main()
