"""Research-only lossless browser-input compression trial.

Preserve exact JSON payloads and current 32 MiB uncompressed/input/output
bounds. No shared asset cache, no browser-context reuse, no change to
resource policy, scheduling, durable reservations or default waits.
Only the local parent/worker input representation differs.
"""
from __future__ import annotations
import argparse
import base64
import binascii
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import inspect
import json
from pathlib import Path
import statistics
import sys
import textwrap
import time
from unittest.mock import patch
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import crawl_render
import render_check as rc
from crawler_cli import VERSION
from experiments.usgs_products26 import encoded,require
from experiments.govuk_link_flag_delta import projection
from experiments.echarts_dev29_durable_review import reconcile_batch

LIMIT=32*1024*1024
SERIALIZE='data=json.dumps(payload,ensure_ascii=True,allow_nan=False).encode("utf-8")+b"\\n"'
WORKER='worker=Path(__file__).with_name("render_check.py")'

def raw_packet(payload):
    return json.dumps(payload,ensure_ascii=True,allow_nan=False).encode("utf-8")+b"\n"

def pack(raw,enabled):
    if not enabled or len(raw)>LIMIT:return raw
    # Independent message, no dictionaries or state shared across pages.
    compressed=b"Z"+base64.b64encode(zlib.compress(raw,1))+b"\n"
    return compressed if len(compressed)<len(raw) else raw

def unpack(frame):
    require(isinstance(frame,bytes) and 0<len(frame)<=LIMIT and frame.endswith(b"\n"),"bounded input frame")
    if frame.startswith(b"Z"):
        try:
            value=base64.b64decode(frame[1:-1],validate=True)
            z=zlib.decompressobj()
            raw=z.decompress(value,LIMIT+1)
        except (binascii.Error,zlib.error) as e:
            raise ValueError("invalid compressed frame") from e
        require(len(raw)<=LIMIT and z.eof and not z.unused_data and not z.unconsumed_tail and raw.endswith(b"\n"),
                "single bounded complete compressed payload")
    else:raw=frame
    payload=json.loads(raw)
    require(isinstance(payload,dict) and payload.get("full_crawl") is True,"full crawl payload")
    return payload

def worker_main():
    """Same current bounded worker loop; only decode input differently."""
    try:
        first=sys.stdin.buffer.readline(LIMIT+1)
        if not first or len(first)>LIMIT:return
        payload=unpack(first)
        with rc._browser_session(payload) as browser:
            for _ in range(64):
                if payload.get("full_crawl") is not True:return
                result=rc._worker(payload,shared_browser=browser)
                data=json.dumps(result,ensure_ascii=True,allow_nan=False).encode("utf-8")
                if len(data)>=LIMIT:data=b'{"error":"browser_output_limit"}'
                sys.stdout.buffer.write(data+b"\n");sys.stdout.buffer.flush()
                raw=sys.stdin.buffer.readline(LIMIT+1)
                if not raw or len(raw)>LIMIT:return
                payload=unpack(raw)
    except Exception as exc:
        try:
            sys.stdout.write(json.dumps({"error":"browser_error:"+type(exc).__name__})+"\n");sys.stdout.flush()
        except Exception:pass

@contextmanager
def browser_variant(enabled):
    original=crawl_render.ReplayBrowser
    require(original.LIMIT==rc._STREAM_LIMIT==LIMIT,"same current IPC limits")
    rows=[]
    def packet(payload):
        started=time.perf_counter();raw=raw_packet(payload);wire=pack(raw,enabled)
        # Exact semantic equality is verified separately for the codec
        # contracts; the actual child independently reconstructs this payload.
        rows.append({"url":payload["document"]["url"],"raw_bytes":len(raw),
            "wire_bytes":len(wire),"compressed":wire.startswith(b"Z"),
            "encode_seconds":time.perf_counter()-started})
        return wire
    namespace=dict(vars(crawl_render))
    namespace.update(_research_packet=packet,_research_worker=Path(__file__).resolve())
    call=textwrap.dedent(inspect.getsource(original.__call__))
    require(call.count(SERIALIZE)==1,"reviewed parent serialization boundary")
    exec(compile(call.replace(SERIALIZE,"data=_research_packet(payload)",1),"<research-ipc-call>","exec"),namespace)
    attrs={"__call__":namespace["__call__"]}
    if enabled:
        start=textwrap.dedent(inspect.getsource(original._start))
        require(start.count(WORKER)==1,"reviewed worker path boundary")
        # Retain the exact process launch, Windows job/process group and
        # cleanup implementation; only select this alternate local worker.
        exec(compile(start.replace(WORKER,"worker=_research_worker",1),"<research-ipc-start>","exec"),namespace)
        attrs["_start"]=namespace["_start"]
    subclass=type("MeasuredReplayBrowser",(original,),attrs)
    with patch.object(crawl_render,"ReplayBrowser",subclass):
        yield rows

def read(p):return json.loads(p.read_bytes())
def sha(p):return sha256(p.read_bytes()).hexdigest()
def write(p,v):
    with p.open("xb") as f:f.write(encoded(v))
def totals(rows):
    require(rows and all(0<r["wire_bytes"]<=r["raw_bytes"]<=LIMIT for r in rows),"measured wire bound")
    return {"roundtrips":len(rows),"raw_bytes":sum(r["raw_bytes"] for r in rows),
        "wire_bytes":sum(r["wire_bytes"] for r in rows),"compressed_frames":sum(r["compressed"] for r in rows),
        "encode_seconds_sum":round(sum(r["encode_seconds"] for r in rows),6)}

def chart(root,out,enabled):
    from experiments import render_cross_pass_regression as reg
    from experiments import echarts_replay_cost_audit as cost
    out.mkdir(parents=True,exist_ok=False)
    start=time.perf_counter()
    with browser_variant(enabled) as rows:reg.echarts(root,out)
    elapsed=time.perf_counter()-start
    result=read(out/"result.json");selection=read(out/"selection.json")
    require(result["processed"]==result["verified"]==result["compared"]==12 and result["different_pages"]==0,"chart comparison")
    durable=reconcile_batch(out/"batch-1",selection["routes"])
    tasks,edges,attempts=projection(out/"batch-1/crawl.sqlite")
    metrics={t["url"]:cost.metric(t["observation"]["rendering"]) for t in tasks if t["kind"]=="page"}
    require(Counter(r["url"] for r in rows)==Counter({u:m["passes"] for u,m in metrics.items()}),"actual invocation population")
    selected=("state","status","verified","reference_verified","reference_ready","reference_clean","compared","differences",
        "field_count","frame_counts_match","inline_canvas","inline_svg")
    evidence={r["url"]:{k:r[k] for k in selected} for r in result["rows"]}
    comparison={"mode":"compressed" if enabled else "raw","elapsed_seconds":round(elapsed,6),
        "matrix_seconds":result["seconds"],"wire":totals(rows),"states":result["states"],
        "frame_matches":result["frame_count_matches"],"durable":durable,
        "selection_sha256":sha(out/"selection.json"),"matrix_sha256":sha(out/"result.json"),
        "selected_evidence_sha256":sha256(encoded(evidence)).hexdigest(),"network_requests":0}
    write(out/"wire-rows.json",rows);write(out/"trial.json",comparison)
    print(json.dumps(comparison),flush=True)
    return comparison,metrics,evidence

def tutorial(root,out,enabled):
    from experiments import render_deferral_cost_probe as prior
    start=time.perf_counter()
    with browser_variant(enabled) as rows:result=prior.tutorial_trial(root,out,False)
    require(result["different_pages"]==0 and result["successful_scripts"]==17 and result["requests"]==40,
            "critical script control")
    require(len(rows)==result["passes"],"actual tutorial invocation")
    result={**result,"ipc_mode":"compressed" if enabled else "raw","elapsed_seconds":round(time.perf_counter()-start,6),
            "wire":totals(rows)}
    write(out/"ipc-trial.json",result);return result

def run(root,out):
    require(VERSION=="0.6.0-dev.29" and sys.version_info[:2]==(3,14),"reviewed engine/interpreter")
    source={k:sha(Path(m.__file__)) for k,m in (("parent",crawl_render),("worker",rc))}
    out.mkdir(parents=True,exist_ok=False)
    trials=[]
    for i,enabled in enumerate((False,True,True,False),1):
        trials.append(chart(root,out/f"charts-{i}",enabled))
    a,base,ev=trials[0]
    require(len({t[0]["selection_sha256"] for t in trials})==1,"fixed chart selection")
    for t,metrics,evidence in trials:
        require(evidence==ev and t["durable"]==a["durable"] and t["wire"]["roundtrips"]==a["wire"]["roundtrips"],
                "exact selected chart semantics and durable counts")
        require(all(metrics[u]["fetched_multiset"]==base[u]["fetched_multiset"] and
                    metrics[u]["request_multiset"]==base[u]["request_multiset"] and metrics[u]["passes"]==base[u]["passes"] for u in base),
                "resource and pass parity")
    controls=[tutorial(root,out/f"tutorial-{i}",mode) for i,mode in enumerate((False,True),1)]
    require(controls[0]["reference_sha256"]==controls[1]["reference_sha256"],"same independent tutorial")
    require(source=={k:sha(Path(m.__file__)) for k,m in (("parent",crawl_render),("worker",rc))},"production source unchanged")
    raw=[t[0] for t in trials if t[0]["mode"]=="raw"]
    compressed=[t[0] for t in trials if t[0]["mode"]=="compressed"]
    before=statistics.median(t["elapsed_seconds"] for t in raw)
    after=statistics.median(t["elapsed_seconds"] for t in compressed)
    result={"engine":VERSION,"source_sha256":source,"order":["raw","compressed","compressed","raw"],
        "charts":[t[0] for t in trials],"tutorial":controls,
        "median_seconds":{"raw":before,"compressed":after},
        "wall_reduction_percent":(before-after)/before*100,
        "wire_reduction_percent":(1-statistics.median(t["wire"]["wire_bytes"] for t in compressed)/
                                    statistics.median(t["wire"]["wire_bytes"] for t in raw))*100,
        "all_selected_evidence_equal":True,"production_changed":False,"network_requests":0}
    write(out/"summary.json",result);print(json.dumps(result),flush=True)

if __name__=="__main__":
    if sys.argv[1:]==["--crawl-worker"]:worker_main()
    else:
        p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True)
        p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.root,a.output)
