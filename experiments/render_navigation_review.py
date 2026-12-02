"""Bounded offline Chromium navigation regression; no network or data writes.

Exercise immediate and timer-triggered navigation after the initial
sealed document. Keep each ReplayBrowser invocation within its original
parent timeout, record actual blocked requests, capture and elapsed time.
"""
from __future__ import annotations
import argparse,json,sys,time
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Response
from crawler_cli import VERSION
from render_check import _entry
from crawl_render import ReplayBrowser

URL="https://fixture.test/"
HEADERS={"content-type":"text/html; charset=utf-8"}
CASES=(
    ("immediate",'<title>Source</title><script>location.href="/next"</script>',.3),
    ("timer0",'<title>Source</title><script>setTimeout(()=>location.href="/next",0)</script>',.3),
    ("timer25",'<title>Source</title><script>setTimeout(()=>location.href="/next",25)</script>',.3),
    ("domready",'<title>Source</title><script>document.addEventListener("DOMContentLoaded",()=>location.href="/next")</script>',.3),
    ("meta",'<title>Source</title><meta http-equiv="refresh" content="0;url=/next">',.3),
    ("history",'<title>Source</title><script>history.replaceState(null,"","/next");document.title="Changed";</script>',.3),
    ("history_back",'<title>Source</title><script>history.replaceState(null,"","/next");setTimeout(()=>{history.replaceState(null,"","/");document.title="Returned"},25)</script>',.3),
    ("same_url",'<title>Source</title><script>setTimeout(()=>location.reload(),25)</script>',.3),
    ("iframe",'<title>Source</title><iframe src="/next"></iframe>',.3),
    ("plain",'<title>Source</title><h1>Unchanged</h1>',.3),
)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--repeats",type=int,choices=(1,2,3,5),default=3)
    p.add_argument("--fresh",action="store_true")
    a=p.parse_args()
    if a.output.exists():p.error("fresh output required")
    rows=[];counts=Counter()
    browser=ReplayBrowser()
    try:
        for i in range(a.repeats):
            for name,html,wait in CASES:
                if a.fresh:browser.close()
                payload={"document":_entry(URL,Response(200,html.encode(),HEADERS)),
                    "scripts":[],"assets":[],"mode":"browser","full_crawl":True,
                    "data_urls":[],"wait_seconds":wait,"browser_executable":None,
                    "user_agent":"Fixture"}
                t=time.monotonic()
                result,error=browser(payload,15)
                elapsed=time.monotonic()-t
                result=result or {}
                cap=result.get("capture") or {}
                row={"case":name,"repeat":i+1,"error":error,"seconds":round(elapsed,4),
                    "capture":cap,"html_present":bool(result.get("rendered_html")),
                    "events_truncated":result.get("events_truncated"),
                    "blocked":result.get("blocked_resources",[]),"errors":result.get("errors",[])}
                rows.append(row);counts[error or cap.get("reason","unknown")]+=1
                print(json.dumps({k:v for k,v in row.items() if k not in ("blocked","errors")}),flush=True)
    finally:browser.close()
    with a.output.open("x",encoding="utf-8") as f:json.dump({"engine":VERSION,"fresh":a.fresh,"counts":dict(counts),"rows":rows},f,indent=2)
if __name__=="__main__":main()
