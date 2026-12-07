"""Bounded cold-start and worker recycle checks on version-matched Chromium.

Run against the accepted installed app, with the pinned browser executable.
No origin traffic, no timeout increase, no retries of failed trials.
Fresh worker starts and long-lived worker replacement are separate scopes.
"""
from __future__ import annotations
import argparse,json,sys,time,statistics
from pathlib import Path
from hashlib import sha256
from collections import Counter
from importlib.metadata import version

URL="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}
CASES={
    "plain":(b"<title>Source</title><h1>Ready</h1>",0.),
    "timer25":(b'<title>Source</title><script>setTimeout(()=>location.href="/next",25)</script>',.3),
    "history_return":(b'<title>Source</title><script>history.replaceState(null,"","/next");setTimeout(()=>{history.replaceState(null,"","/");document.title="Returned"},25)</script>',.3),
    "subframe":(b'<title>Source</title><iframe src="/next"></iframe>',.3),
    "hang":(b"<script>while(true){}</script>",0.),
}
def require(v,msg):
    if not v:raise ValueError(msg)

def run(source,out):
    require(not out.exists(),"fresh receipt")
    sys.path.insert(0,str(source.resolve()))
    from crawler import Response
    from crawler_cli import VERSION
    from release_version import RELEASE_VERSION
    from render_check import _entry
    from crawl_render import ReplayBrowser
    from experiments.browser_timeout_trace import traced_browser_launch,pinned_executable
    import crawl_render
    from unittest.mock import patch
    import httpx
    require((RELEASE_VERSION,VERSION)==("0.6.0-dev.31","0.6.0-dev.29"),"accepted package identity")
    require(Path(crawl_render.__file__).resolve().parent==source.resolve(),"installed runtime required")
    manifest=json.loads((source/"release-manifest.json").read_bytes())
    require(manifest["commit"]=="d3ca29888bdca83920ccaace3c382c96a7d75082","accepted archive commit")
    exe=pinned_executable()
    require(version("playwright")=="1.63.0","pinned browser library")
    with Path(exe).open("rb") as f:exe_hash=__import__("hashlib").file_digest(f,"sha256").hexdigest()
    rows=[];failure=None;browser=ReplayBrowser()
    def trial(phase,index,case,timeout=15,trace_start=False):
        body,wait=CASES[case]
        payload={"document":_entry(URL,Response(200,body,HTML)),
                 "scripts":[],"assets":[],"mode":"browser","full_crawl":True,
                 "data_urls":[],"wait_seconds":wait,"browser_executable":exe,"user_agent":"Fixture"}
        before=browser.process.pid if browser.process else None
        uses=browser.uses
        t=time.monotonic()
        with traced_browser_launch(trace_start) as diagnostic:
            result,error=browser(payload,timeout)
            trace=diagnostic() if error and trace_start else ""
        cap=(result or {}).get("capture") or {}
        blocked=(result or {}).get("blocked_resources",[])
        main=any(x.get("navigation_frame")=="main" and x.get("url")==URL+"next" for x in blocked)
        sub=any(x.get("navigation_frame")=="subframe" and x.get("url")==URL+"next" for x in blocked)
        pid=browser.process.pid if browser.process else None
        row={"phase":phase,"trial":index,"case":case,"seconds":round(time.monotonic()-t,4),
             "error":error,"capture_reason":cap.get("reason"),"final_url":cap.get("final_url"),
             "html_present":bool((result or {}).get("rendered_html")),
             "main_blocked":main,"subframe_blocked":sub,
             "worker_before":before,"worker_after":pid,"uses_before":uses,"uses_after":browser.uses}
        rows.append(row);print(json.dumps(row),flush=True)
        if trace:row["failure_trace"]=trace
        if case=="hang":
            require(result is None and error=="browser_timeout" and browser.process is None,"timeout did not terminate worker")
            return row
        require(not error and result is not None,"unexpected browser error")
        require(result.get("event_log_version")==2 and not result.get("events_truncated"),"event evidence")
        if case=="timer25":
            require(main and not result["rendered_html"] and cap["reason"] in ("document_url_changed","document_navigation_blocked"),"forbidden navigation attribution")
        else:
            require(cap["reason"]=="captured" and cap["final_url"]==URL and result["rendered_html"],"valid DOM capture")
            if case=="history_return":require("<title>Returned</title>" in result["rendered_html"],"returned document state")
            if case=="subframe":require(sub and not main,"subframe evidence")
            if case=="plain":require("<h1>Ready</h1>" in result["rendered_html"],"plain DOM")
        return row
    try:
        with patch.object(httpx,"Client",side_effect=AssertionError("network forbidden")):
            for i in range(12):
                browser.close()
                trial("cold",i+1,"timer25" if i%2==0 else "plain",trace_start=True)
            browser.close()
            old=None
            for i in range(52):
                row=trial("reuse",i+1,("plain","timer25","history_return","subframe")[i%4],
                          trace_start=i in (0,48))
                if i==0:old=row["worker_after"]
                elif i==48:
                    require(row["worker_after"]!=old and row["uses_after"]==1,"worker recycle at 48")
                    old=row["worker_after"]
                else:require(row["worker_after"]==old and row["uses_after"]==(i%48)+1,"worker reused")
            row=trial("timeout_recovery",1,"hang",timeout=1.5)
            require(row["worker_after"] is None,"timed-out worker retained")
            trial("timeout_recovery",2,"plain",trace_start=True)
    except Exception as e:
        failure=type(e).__name__+": "+str(e)
    finally:
        browser.close()
    timings={}
    for phase in ("cold","reuse","timeout_recovery"):
        vals=[r["seconds"] for r in rows if r["phase"]==phase and r["case"]!="hang"]
        if vals:timings[phase]={"n":len(vals),"median_s":round(statistics.median(vals),4),"max_s":max(vals)}
    result={"schema":"browser-lifecycle-current-v1","app":RELEASE_VERSION,"engine":VERSION,
            "python":sys.version.split()[0],"playwright":version("playwright"),"browser_sha256":exe_hash,
            "package_commit":manifest["commit"],"trials":len(rows),"timings":timings,
            "errors":dict(Counter(r["error"] for r in rows if r["error"])),
            "accepted":failure is None and len(rows)==66,
            "failure":failure,"origin_requests":0,"rows":rows}
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2,ensure_ascii=True)
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}),flush=True)
    require(result["accepted"],"lifecycle review not accepted; preserve failure")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--source",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.source,a.output)

