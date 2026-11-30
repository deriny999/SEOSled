"""Offline read-model benchmark for the professional explorer; not a crawl."""
from pathlib import Path
from tempfile import TemporaryDirectory
from statistics import median
from time import perf_counter
import argparse
import json
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.acceptance_bench import read_model
from workspace_app.graph_studio import graph_studio
from workspace_app.site_explorer import task_page

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch",type=Path,required=True)
    args=parser.parse_args()
    with TemporaryDirectory(dir=args.scratch,prefix="professional-bench-") as folder:
        root=Path(folder)
        result=read_model(root,100000)
        db=sqlite3.connect((root/"projection.sqlite").as_uri()+"?mode=ro",uri=True)
        db.row_factory=sqlite3.Row
        try:
            kwargs={"after_id":0,"limit":100,"kind":"page","query":"","state":None}
            tests={
                "url_sort":lambda:task_page(db,**kwargs,sort="url"),
                "http_desc":lambda:task_page(db,**kwargs,sort="http",direction="desc"),
                "http_404_sorted":lambda:task_page(db,**kwargs,sort="url",http="404"),
                "graph_2000":lambda:graph_studio(db,limit=2000,depth=2)}
            measurements={}
            for name,fn in tests.items():
                timings=[]
                for i in range(5):
                    start=perf_counter()
                    value=fn()
                    timings.append((perf_counter()-start)*1000)
                    if name=="graph_2000":
                        assert value["total_saved_pages"]==100000 and value["sampled_pages"]==2000
                        assert value["pages_truncated"] and value["sampled_occurrences"]==6000
                    else:
                        assert len(value["tasks"])==100 and value["has_more"]
                        if name=="http_desc":assert all(row["http_status"]==404 for row in value["tasks"])
                        if name=="http_404_sorted":assert all(row["http_status"]==404 for row in value["tasks"])
                measurements[name]={"median_ms":round(median(timings),2),"max_ms":round(max(timings),2)}
            result["professional_queries"]=measurements
            print(json.dumps(result,indent=2))
        finally:db.close()

if __name__=="__main__":main()
