"""Compare owner-side render transactions in separate processes.

Use an explicit source checkout (no modification to the reference), identical
sealed HTML/assets, selected supported lanes, no network or callbacks. Count successful
transactions and transactions with row changes via the existing write context.
Wall-clock and timing are descriptive, not live crawling benchmarks.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager,ExitStack
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--lanes",type=int,choices=(1,2),default=2)
    p.add_argument("--mode",choices=("static","javascript"),required=True)
    p.add_argument("--corpus",type=Path,required=True)
    p.add_argument("--assets",type=Path)
    p.add_argument("--reference",type=Path)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    source=a.source.resolve()
    if not (source/"crawler.py").is_file():p.error("expected explicit reviewed source")
    sys.path.insert(0,str(source))
    import crawler
    import crawl_runner
    import concurrent_runner
    from crawler_cli import VERSION
    from experiments import vendure_concurrency_review as lab
    assert Path(crawler.__file__).resolve().parent==source
    assert Path(crawl_runner.__file__).resolve().parent==source
    if a.mode=="static":
        docs={}
        for i in range(10):
            batch=lab.documents(a.corpus,"scale",lab.SAMPLE_SHA,i)
            lab.require(not set(docs)&set(batch),"duplicate sample")
            docs.update(batch)
        lab.require(len(docs)==200,"unexpected static sample")
        assets={};reference={}
    else:
        if a.assets is None or a.reference is None:p.error("assets/reference required")
        docs=lab.documents(a.corpus)
        assets,_=lab.load_assets(a.assets,lab.ASSET_SHA)
        reference=json.loads(a.reference.read_text(encoding="utf-8"))
        lab.require(set(reference)==set(docs),"unexpected reference")
    original=crawler.Crawl._write
    counts=Counter();elapsed=Counter()
    @contextmanager
    def measured(self):
        before=self.db.total_changes;t=perf_counter()
        with original(self):
            yield
        duration=perf_counter()-t
        changed=self.db.total_changes!=before
        counts["successful_write_contexts"]+=1
        counts["contexts_with_row_changes"]+=int(changed)
        elapsed["write_context_seconds"]+=duration
        if changed:elapsed["row_change_context_seconds"]+=duration
    a.output.mkdir(parents=True,exist_ok=False)
    histogram=Counter()
    gateway=concurrent_runner._RenderGateway
    original_flush=getattr(gateway,"_flush_writes",None)
    def measured_flush(self):
        histogram[len(self._pending_writes)]+=1
        return original_flush(self)
    with ExitStack() as stack:
        stack.enter_context(patch.object(crawler.Crawl,"_write",measured))
        if original_flush is not None:
            stack.enter_context(patch.object(gateway,"_flush_writes",measured_flush))
        summary,projection=lab.run_case(a.mode,a.lanes,docs,assets,a.output/"case",reference,0.)
    report={"engine":VERSION,"runner_sha256":hashlib.sha256((source/"crawl_runner.py").read_bytes()).hexdigest(),
            "scope":"exact offline fixture responses, no callbacks; successful _write contexts include initialization; row-change count is not fsync count",
            "gateway_batch_histogram":dict(histogram),
            "gateway_sha256":hashlib.sha256((source/"concurrent_runner.py").read_bytes()).hexdigest(),
            "summary":summary,"transaction_counts":dict(counts),
            "transaction_seconds":{k:round(v,6) for k,v in elapsed.items()}}
    dest=a.output/"summary.json"
    dest.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report),flush=True)
    print("summary_sha256",hashlib.sha256(dest.read_bytes()).hexdigest(),flush=True)
if __name__=="__main__":main()
