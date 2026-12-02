"""Profile serial dependency gate polling on a real disk SQLite fixture.

Virtual clocks eliminate actual dwell; only measured transaction processing
is timed. All requests use sealed captured static assets and no network.
Retain immediate completion durability and compare exact gate schedules.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager,closing
import hashlib,json,sqlite3,sys
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Crawl,Profile,Response
from crawl_render import RenderBudget
from crawler_cli import VERSION
from experiments.vendure_browser_review import BASE,load_assets,require

ASSET_SHA="2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be"

def trial(out,assets,interval):
    out.mkdir(parents=True,exist_ok=False)
    clock=[1000.]
    def now():return clock[0]
    def wait(n):clock[0]+=n
    counts=Counter();seconds=Counter();starts=[]
    original=Crawl._write
    @contextmanager
    def measure(self):
        before=self.db.total_changes;t=perf_counter()
        with original(self):yield
        kind="changed" if before!=self.db.total_changes else "unchanged"
        counts[kind]+=1;seconds[kind]+=perf_counter()-t
    profile=Profile(BASE,mode="list",entry_urls=(BASE+"/en",),rendering="javascript",
                    render_timeout=100,lease_seconds=180,render_max_requests=40,
                    request_interval=interval,max_attempts=1)
    with Crawl(out/"crawl.sqlite",profile) as c:
        claim,_=c.claim(now());c.finish(claim,Response(404),now())
        wait(interval)
        claim,_=c.claim(now())
        require(claim is not None,"page lease")
        def fetch(task,**kw):
            starts.append(now())
            # The reservation must already be externally visible.
            with closing(sqlite3.connect((out/"crawl.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as reader:
                require(reader.execute("SELECT COUNT(*) FROM render_request WHERE finished IS NULL").fetchone()[0]==1,"pre-fetch durability")
            return assets[task.url]
        budget=RenderBudget(c,claim,fetch,deadline=1150.,max_requests=len(assets),
                            clock=now,wall=now,wait=wait)
        with patch.object(Crawl,"_write",measure):
            for url in assets:
                response,error=budget.get("render_asset",url)
                require(not error and response.body==assets[url].body,"dependency result")
        rows=c.report()["render_requests"]
        require(len(rows)==len(assets) and all(r["finished"] is not None for r in rows),"completion durability")
        require(all(b-a>=interval-1e-9 for a,b in zip(starts,starts[1:])),"pacing")
        require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok","integrity")
        require(not c.db.execute("PRAGMA foreign_key_check").fetchall(),"FK")
        c.finish(claim,Response(200,b"<title>Fixture</title>",{"content-type":"text/html"}),now())
    return {"interval":interval,"dependencies":len(assets),"virtual_seconds":round(now()-1000.,6),
            "write_context_counts":dict(counts),"write_context_seconds":{k:round(v,6) for k,v in seconds.items()},
            "unchanged_share":round(seconds["unchanged"]/sum(seconds.values()),6),
            "sqlite_quick_check":"ok","foreign_key_errors":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--assets",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();assets,kinds=load_assets(a.assets,ASSET_SHA)
    selected={u:assets[u] for u in sorted(assets) if kinds[u] in {"script","stylesheet"}}
    selected=dict(list(selected.items())[:24]);require(len(selected)==24,"asset selection")
    a.output.mkdir(parents=True,exist_ok=False)
    cases=[]
    for interval in (.005,.1,1.05):
        for repetition in (1,2):
            r=trial(a.output/f"interval-{interval}-rep-{repetition}",selected,interval)
            cases.append(r);print(json.dumps(r),flush=True)
    result={"engine":VERSION,"scope":"real local SQLite transaction cost with virtual clocks and same sealed asset bytes; no browser or network timing",
            "asset_manifest_sha256":ASSET_SHA,"cases":cases}
    dest=a.output/"summary.json";dest.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print("summary_sha256",hashlib.sha256(dest.read_bytes()).hexdigest(),flush=True)
if __name__=="__main__":main()
