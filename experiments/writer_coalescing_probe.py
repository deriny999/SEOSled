"""Bounded writer coalescing research, no production changes.

Keep the original transaction, finish-before-reserve order, leases, pacing,
request budgets, rollback, commit-before-ack and coordinator flush_ready.
Only the event-loop scheduling of a single pending render write changes.
A timer window is an opportunity, not a hard execution latency guarantee.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
import time
from unittest.mock import patch

import concurrent_runner as runner
from crawler_cli import VERSION
from experiments.echarts_dev29_durable_review import reconcile_batch
from experiments.echarts_replay_cost_audit import metric
from experiments.render_ipc_codec_review import classify
from experiments.govuk_link_flag_delta import projection
from experiments.usgs_products26 import encoded,require

WINDOW=0.005
BASE=runner._RenderGateway

def read(p):return json.loads(p.read_bytes())
def sha(p):return sha256(p.read_bytes()).hexdigest()
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))

class CoalescingGateway(BASE):
    """Research-only subclass; never acknowledge an uncommitted operation."""
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self._research_timer=None

    def _queue_write(self,kind,args,future):
        if self.closed.is_set():
            future.set_exception(RuntimeError("render gateway closed"))
            return
        self._pending_writes.append((kind,args,future))
        # A known rate-limit/outage completion must not be held for the
        # timer; it gates new reservations through the original transaction.
        urgent=(kind=="finish" and args[2] is not None and args[2].status in (429,503))
        if urgent or len(self._pending_writes)>=self.profile.concurrency or self.stopped.is_set():
            self._flush_writes()
        elif not self._flush_scheduled:
            self._flush_scheduled=True
            self._research_timer=self.loop.call_later(WINDOW,self._flush_writes)

    def _flush_writes(self):
        handle=self._research_timer
        self._research_timer=None
        if handle is not None:handle.cancel()
        return super()._flush_writes()

@contextmanager
def variant(enabled):
    require(runner._RenderGateway is BASE,"exact current gateway")
    parent=CoalescingGateway if enabled else BASE
    rows=[]
    class Measured(parent):
        def __init__(self,*a,**kw):
            super().__init__(*a,**kw);self._research_queued={}
        def _queue_write(self,kind,args,future):
            self._research_queued[id(future)]=time.perf_counter()
            return super()._queue_write(kind,args,future)
        def _flush_writes(self):
            batch=list(self._pending_writes)
            started=time.perf_counter()
            try:return super()._flush_writes()
            finally:
                elapsed=time.perf_counter()-started
                if batch:
                    waits=[started-self._research_queued.pop(id(f),started) for _,_,f in batch]
                    rows.append({"size":len(batch),"seconds":elapsed,
                        "max_owner_queue_seconds":max(waits),
                        "kinds":[x[0] for x in batch]})
    with patch.object(runner,"_RenderGateway",Measured):yield rows

def chart(root,out,enabled):
    from experiments import render_cross_pass_regression as reg
    out.mkdir(parents=True,exist_ok=False)
    start=time.perf_counter()
    with variant(enabled) as rows:reg.echarts(root,out)
    seconds=time.perf_counter()-start
    result=read(out/"result.json");selection=read(out/"selection.json")
    require(result["processed"]==result["verified"]==result["compared"]==12 and
        result["different_pages"]==0 and result["states"]=={"complete":6,"partial":6},"accepted chart scope")
    durable=reconcile_batch(out/"batch-1",selection["routes"])
    tasks,edges,attempts=projection(out/"batch-1/crawl.sqlite")
    m={t["url"]:metric(t["observation"]["rendering"]) for t in tasks if t["kind"]=="page"}
    require(len(rows)>0 and all(1<=x["size"]<=2 for x in rows),"measured actual owner batches")
    require(sum(x["kinds"].count("finish") for x in rows)==durable["render_reservations"],"finish ledger reconciliation")
    # Explicitly identify what is compared. Some historical d3 requests
    # have fresh volatile timestamps; preserve full originals and classify
    # only the exact known unavailable shape using the previous oracle.
    fields=("state","status","verified","reference_verified","reference_ready","reference_clean",
            "compared","differences","field_count","frame_counts_match","inline_canvas","inline_svg")
    selected={x["url"]:{k:x[k] for k in fields} for x in result["rows"]}
    t={"mode":"coalesce_5ms" if enabled else "current","elapsed_seconds":round(seconds,6),
        "matrix_seconds":result["seconds"],"flushes":len(rows),"batch_sizes":dict(Counter(x["size"] for x in rows)),
        "owner_flush_seconds_sum":round(sum(x["seconds"] for x in rows),6),
        "owner_queue_max_ms":round(max(x["max_owner_queue_seconds"] for x in rows)*1000,3),
        "owner_queue_median_max_ms":round(median(x["max_owner_queue_seconds"] for x in rows)*1000,3),
        "reserve_calls":sum(x["kinds"].count("reserve") for x in rows),
        "finish_calls":sum(x["kinds"].count("finish") for x in rows),
        "passes":sum(x["passes"] for x in m.values()),"dependencies":sum(x["requests"] for x in m.values()),
        "durable":durable,"selection_sha256":sha(out/"selection.json"),"matrix_sha256":sha(out/"result.json"),
        "selected_evidence_sha256":sha256(encoded(selected)).hexdigest(),"network_requests":0}
    write(out/"owner-flushes.json",rows);write(out/"trial.json",t)
    print(json.dumps(t),flush=True)
    return t,m,selected

def controls(out,enabled):
    import unittest
    import test_writer_pool
    names=("test_shared_budget_and_no_owner_thread_database_violation",
        "test_dependency_retry_after_blocks_main_queue_and_other_lanes",
        "test_gateway_db_failure_aborts_instead_of_deadlocking_or_passing")
    suite=unittest.TestSuite(test_writer_pool.GatewayTests(n) for n in names)
    with variant(enabled) as rows:
        r=unittest.TextTestRunner(verbosity=1).run(suite)
    require(r.wasSuccessful() and r.testsRun==3,"actual gateway negative controls")
    result={"mode":"coalesce_5ms" if enabled else "current","tests":r.testsRun,"failures":len(r.failures),
        "errors":len(r.errors),"measured_nonempty_flushes":len(rows),"network_requests":0}
    write(out,result);return result

def run(root,out):
    require(VERSION=="0.6.0-dev.29" and sys.version_info[:2]==(3,14),"reviewed engine/interpreter")
    source=sha(Path(runner.__file__))
    out.mkdir(parents=True,exist_ok=False)
    controls_result=[controls(out/f"controls-{i}.json",mode) for i,mode in enumerate((False,True),1)]
    trials=[chart(root,out/f"charts-{i}",mode) for i,mode in enumerate((False,True,True,False),1)]
    base,metrics,evidence=trials[0]
    require(len({t[0]["selection_sha256"] for t in trials})==1,"fixed route scope")
    deltas=[];differences=[]
    for i,(t,m,ev) in enumerate(trials,1):
        if ev!=evidence or t["durable"]!=base["durable"]:differences.append({"trial":i,"field":"selected_or_durable"})
        require(set(m)==set(metrics),"same page population")
        for u,a in metrics.items():
            b=m[u]
            for k in ("passes","fetched_multiset"):
                if a[k]!=b[k]:differences.append({"trial":i,"url":u,"field":k})
            if a["request_multiset"]!=b["request_multiset"]:
                if classify(u,a["request_multiset"])!=classify(u,b["request_multiset"]):
                    differences.append({"trial":i,"url":u,"field":"unreviewed_request_multiset"})
                else:deltas.append({"trial":i,"url":u,"old":a["request_multiset"],"new":b["request_multiset"]})
    require(source==sha(Path(runner.__file__)),"production source unchanged")
    a=[t[0] for t in trials if t[0]["mode"]=="current"]
    b=[t[0] for t in trials if t[0]["mode"]=="coalesce_5ms"]
    before=median(t["elapsed_seconds"] for t in a);after=median(t["elapsed_seconds"] for t in b)
    result={"engine":VERSION,"source_sha256":source,"order":["current","coalesce_5ms","coalesce_5ms","current"],
        "window_seconds":WINDOW,"controls":controls_result,"trials":[t[0] for t in trials],
        "median_seconds":{"current":before,"candidate":after},"wall_reduction_percent":100*(before-after)/before,
        "median_flushes":{"current":median(t["flushes"] for t in a),"candidate":median(t["flushes"] for t in b)},
        "differences":differences,"volatile_unavailable_request_deltas":deltas,
        "selected_semantics_equal":not differences,"production_changed":False,"network_requests":0,
        "production_candidate_accepted":False,
        "decision":"Research only; evaluate measured benefit and further correctness/stability gates before any runtime change."}
    write(out/"summary.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="volatile_unavailable_request_deltas"}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.output)
