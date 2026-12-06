"""Measure current browser IPC and durable-request overhead without policy changes.

Actual accepted source corpora, original renderer and browser process.
Parent-side instrumentation only: measured exclusive JSON encoding,
exchange wall time, JSON decoding, nested reserve/finish and repetition
of exact document/asset bodies in consecutive requests. No live traffic.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import statistics
import sys
import threading
import time
from unittest.mock import patch

import crawl_render
import concurrent_runner
from crawler import Crawl
from crawler_cli import VERSION
from experiments.usgs_products26 import encoded,require
from experiments.govuk_link_flag_delta import projection
from experiments.echarts_dev29_durable_review import reconcile_batch

def digest(p):return sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))

class IPCProfile:
    def __init__(self):
        self.lock=threading.Lock()
        self.local=threading.local()
        self.rows=[]
        self.db=[]
        self.previous={}
        self.next_worker=0
    def record_db(self,kind,seconds):
        with self.lock:self.db.append((kind,seconds))
    def run(self,fn):
        original=crawl_render.ReplayBrowser.__call__
        close=crawl_render.ReplayBrowser.close
        dump=json.dumps;load=json.loads
        gateway=concurrent_runner._RenderGateway
        def dumps(value,*args,**kw):
            row=getattr(self.local,"row",None)
            start=time.perf_counter()
            result=dump(value,*args,**kw)
            if row is not None and value is row["_payload"]:
                row["encode_seconds"]=time.perf_counter()-start
                row["wire_bytes"]=len(result.encode("utf-8"))+1
            return result
        def loads(value,*args,**kw):
            # The response is parsed on the exchange thread. Match only a
            # browser worker result while running this exact instrumented
            # fixture; store parse timings separately, not as an exclusive
            # parent stage or wall-time sum across lanes.
            start=time.perf_counter()
            result=load(value,*args,**kw)
            if isinstance(value,bytes) and isinstance(result,dict) and "rendered_html" in result and "capture" in result:
                self.record_db("browser_response_decode",time.perf_counter()-start)
            return result
        def invoke(worker,payload,timeout):
            u=payload["document"]["url"]
            with self.lock:
                if not hasattr(worker,"_research_ipc_id"):
                    self.next_worker+=1;worker._research_ipc_id=self.next_worker
                wid=worker._research_ipc_id
            body_rows=[payload["document"],*payload.get("scripts",[]),*payload.get("assets",[])]
            # Count immutable body objects and URL/type metadata equality
            # by content, not URL alone. Hash work is outside timed call.
            bodies={}
            for item in body_rows:
                k=(item["url"],item.get("type","document"))
                require(k not in bodies,"unique body identity in fixture")
                body=item["body"];bodies[k]=(sha256(body.encode("ascii")).hexdigest(),len(body))
            prior=self.previous.get(wid)
            same_worker=(worker.process is not None and worker.uses<48 and worker.process.poll() is None and prior is not None
                         and prior[0]==worker.process.pid and prior[1]==u)
            repeat=sum(v[1] for k,v in bodies.items() if same_worker and prior[2].get(k)==v)
            row={"worker":wid,"url":u,"assets":len(payload.get("assets",[])),
                "body_base64_bytes":sum(v[1] for v in bodies.values()),"same_page_repeated_body_bytes":repeat,
                "timeout_seconds":timeout,"wait_seconds":payload["wait_seconds"],"_payload":payload}
            self.local.row=row;start=time.perf_counter()
            try:
                result,error=original(worker,payload,timeout)
                row["error"]=error
                row["verified"]=isinstance(result,dict) and result.get("capture",{}).get("reason")=="captured" and result["capture"].get("final_url")==u
                if worker.process is not None and not error:
                    self.previous[wid]=(worker.process.pid,u,bodies)
                else:self.previous.pop(wid,None)
                return result,error
            finally:
                row["roundtrip_seconds"]=time.perf_counter()-start
                self.local.row=None;row.pop("_payload")
                with self.lock:self.rows.append(row)
        def finish(worker):
            wid=getattr(worker,"_research_ipc_id",None)
            if wid is not None:self.previous.pop(wid,None)
            return close(worker)
        def wrapper(cls,name,label):
            method=getattr(cls,name)
            def timed(*a,**kw):
                start=time.perf_counter()
                try:return method(*a,**kw)
                finally:self.record_db(label,time.perf_counter()-start)
            return timed
        start=time.perf_counter()
        with ExitStack() as stack:
            stack.enter_context(patch.object(crawl_render.ReplayBrowser,"__call__",invoke))
            stack.enter_context(patch.object(crawl_render.ReplayBrowser,"close",finish))
            stack.enter_context(patch.object(json,"dumps",dumps))
            stack.enter_context(patch.object(json,"loads",loads))
            for cls,name,label in ((gateway,"reserve_render_request","lane_reserve"),
                (gateway,"finish_render_request","lane_finish"),(gateway,"_flush_writes","owner_flush"),
                (Crawl,"_reserve_render_request_in_tx","db_reserve_in_tx"),
                (Crawl,"_finish_render_request_in_tx","db_finish_in_tx")):
                stack.enter_context(patch.object(cls,name,wrapper(cls,name,label)))
            result=fn()
        return result,time.perf_counter()-start

def summarize(rows,db):
    require(rows and all(r.get("verified") and not r.get("error") and "wire_bytes" in r and "encode_seconds" in r for r in rows),"verified actual IPC scope")
    require(all(0<=r["same_page_repeated_body_bytes"]<=r["body_base64_bytes"]<=r["wire_bytes"]<=32*1024**2 for r in rows),"IPC evidence bounds")
    stages=defaultdict(list)
    for k,v in db:stages[k].append(v)
    return {"roundtrips":len(rows),"workers":len({r["worker"] for r in rows}),
        "pages":len({r["url"] for r in rows}),"wire_bytes":sum(r["wire_bytes"] for r in rows),
        "base64_body_bytes":sum(r["body_base64_bytes"] for r in rows),
        "same_page_repeated_body_bytes":sum(r["same_page_repeated_body_bytes"] for r in rows),
        "roundtrip_lane_seconds_sum":round(sum(r["roundtrip_seconds"] for r in rows),6),
        "parent_encode_seconds_sum":round(sum(r["encode_seconds"] for r in rows),6),
        "db_and_decode_nested":{k:{"calls":len(v),"seconds":round(sum(v),6),
            "median_ms":round(statistics.median(v)*1000,4)} for k,v in sorted(stages.items())},
        "timers_overlap_across_lanes":True,"repeated_bytes_not_measured_savings":True}

def run(root,out):
    require(VERSION=="0.6.0-dev.29" and sys.version_info[:2]==(3,14),"reviewed engine")
    from experiments import render_cross_pass_regression as reg
    out.mkdir(parents=True,exist_ok=False)
    prof=IPCProfile()
    _,seconds=prof.run(lambda:reg.echarts(root,out))
    result=read(out/"result.json");selection=read(out/"selection.json")
    require(result["verified"]==result["compared"]==12 and result["different_pages"]==0 and result["frame_count_matches"]==9 and result["states"]=={"partial":6,"complete":6},"existing chart acceptance")
    durable=reconcile_batch(out/"batch-1",selection["routes"])
    summary=summarize(prof.rows,prof.db)
    require(summary["roundtrips"]==63 and summary["db_and_decode_nested"]["db_reserve_in_tx"]["calls"]>=durable["render_reservations"]
            and summary["db_and_decode_nested"]["db_finish_in_tx"]["calls"]==durable["render_reservations"],"actual ledger accounting")
    receipt={"engine":VERSION,"elapsed_seconds":round(seconds,6),"selection_sha256":digest(out/"selection.json"),
        "matrix_sha256":digest(out/"result.json"),"durable":durable,"metrics":summary,
        "production_changed":False,"network_requests":0}
    write(out/"ipc-rows.json",prof.rows);write(out/"ipc-profile.json",receipt)
    print(json.dumps(receipt),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.output)
