"""Measure actual interactive workspace worker with sealed source fixtures.

No real transport. Neutral test origin because workspace rejects private IPs;
response bytes are unchanged. Compare fresh workspaces on explicit reviewed
source checkouts. Count crawl DB write contexts and real progress publications.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager,closing
import hashlib,json,sqlite3,sys
from pathlib import Path
from time import perf_counter,sleep
from unittest.mock import patch
from urllib.parse import urlsplit

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--delay-seconds",type=float,choices=(0.,.12),required=True)
    a=p.parse_args()
    root=a.source.resolve()
    sys.path.insert(0,str(root))
    import crawler
    from crawler_cli import VERSION
    from workspace_app import worker
    from workspace_app.catalog import Workspace
    from experiments.vendure_local_acceptance import manifest_check
    from experiments.vendure_concurrency_review import projection,digest
    assert Path(crawler.__file__).resolve().parent==root
    assert Path(worker.__file__).resolve().parent.parent==root
    manifest=manifest_check(a.corpus.resolve(),"pilot")
    raw=json.loads((a.corpus/"manifest.json").read_bytes())
    base="https://interactive-fixture.test/"
    docs={}
    for r in raw["responses"]:
        u=urlsplit(r["url"])
        url=base.rstrip("/")+u.path+("?" + u.query if u.query else "")
        body=(a.corpus/r["body"]).read_bytes()
        assert len(body)==r["bytes"] and hashlib.sha256(body).hexdigest()==r["sha256"]
        assert url not in docs
        h={k:tuple(v) for k,v in r["headers"].items()}
        docs[url]=crawler.Response(r["status"],body,{k:", ".join(v) for k,v in h.items()},header_lines=h)
    assert len(docs)==54
    a.output.mkdir(parents=True,exist_ok=False)
    ws=Workspace(a.output/"workspace")
    project=ws.create_project("Interactive acceptance fixture")
    site=ws.create_site(project["id"],"Sealed pilot",base,
         {"mode":"list","entry_urls":list(docs),"request_interval":.1,
          "probe_sitemap":False,"canonical_targets":False,"resources":False,
          "max_attempts":1,"max_requests":100,"max_seconds":90,
          "analysis_profile":"quick","concurrency":1})
    run=ws.create_run(site["id"])
    calls=Counter()
    publications=[]
    counts=Counter()
    timings=Counter()
    original=crawler.Crawl._write
    @contextmanager
    def measured(self):
        before=self.db.total_changes;start=perf_counter()
        with original(self):yield
        elapsed=perf_counter()-start
        counts["crawl_write_contexts"]+=1
        counts["row_changing_contexts"]+=int(before!=self.db.total_changes)
        timings["crawl_write_seconds"]+=elapsed
    @contextmanager
    def factory(run_,site_):
        def fetch(claim,**kw):
            calls[claim.url]+=1
            if a.delay_seconds:sleep(a.delay_seconds)
            if claim.kind=="robots" and claim.url==base+"robots.txt":
                return crawler.Response(404)
            assert claim.kind=="page" and claim.url in docs,"unexpected fixture request"
            return docs[claim.url]
        yield fetch
    original_run=worker.run_crawl
    def monitored(c,fetch,**kwargs):
        progress=kwargs["on_progress"]
        def publish(data):
            assert data["counts"]["leased"]==0,"progress while reserved"
            assert not c.db.in_transaction,"uncommitted progress"
            publications.append(data["invocation_network_attempts"])
            progress(data)
        kwargs["on_progress"]=publish
        return original_run(c,fetch,**kwargs)
    start=perf_counter()
    with patch.object(crawler.Crawl,"_write",measured),patch.object(worker,"run_crawl",monitored):
        assert worker.process_one(ws,fetch_factory=factory)
    elapsed=perf_counter()-start
    final=ws.get("run",run["id"])
    assert final["state"]=="finished",final["state"]
    directory=ws.run_dir(final)
    report=json.loads(ws.snapshot(final).read_text(encoding="utf-8"))
    pages={t["url"]:t for t in report["tasks"] if t["kind"]=="page"}
    assert report["complete"] and set(pages)==set(docs)
    assert set(calls)==set(docs)|{base+"robots.txt"} and all(v==1 for v in calls.values())
    assert len(report["attempts"])==55 and report["counts"]["leased"]==0
    assert publications[0]==0 and publications[-1]==55 and sorted(publications)==publications
    with closing(sqlite3.connect((directory/"crawl.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    result={"engine":VERSION,"scope":"actual process_one and catalog callbacks; static sealed HTML replay under neutral origin; 0.1s request interval; synthetic delay only",
            "pages":len(pages),"attempts":sum(calls.values()),"elapsed_seconds":round(elapsed,6),
            "delay_seconds":a.delay_seconds,"counts":dict(counts),
            "timings":{k:round(v,6) for k,v in timings.items()},
            "progress_publications":publications,"projection_sha256":digest(projection(report)),
            "manifest_sha256":manifest["manifest_sha256"],"sqlite_quick_check":"ok","foreign_key_errors":0}
    dest=a.output/"summary.json";dest.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result),flush=True)
    print("summary_sha256",hashlib.sha256(dest.read_bytes()).hexdigest(),flush=True)
if __name__=="__main__":main()
