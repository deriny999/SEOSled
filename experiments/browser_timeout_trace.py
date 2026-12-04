"""Test-only bounded diagnostics for the real isolated browser worker.

The production launcher, worker source, sandbox and timeout are unchanged.
Only the offline regression test may opt into this helper. Trace contains
function names, source line numbers and elapsed times, plus Playwright
launch diagnostics. This is used only with synthetic test payloads. No external requests or diagnostic pipes to drain.
"""
from __future__ import annotations

from contextlib import contextmanager
import faulthandler
import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
from unittest.mock import patch

TRACE_LIMIT=48*1024
EVENT_LIMIT=512
FUNCTIONS={"_browser_session","_worker","_navigate_full_document",
           "_navigation_capture_failure","_crawl_worker_main","intercept",
           "_inline_frame_metrics"}


def worker_trace(worker):
    target=Path(worker).resolve()
    sys.path.insert(0,str(target.parent))
    sys.argv=[str(target),"--crawl-worker"]
    start=time.monotonic()
    events=0
    def trace(frame,event,arg):
        nonlocal events
        if event=="call":
            if frame.f_code.co_filename!=str(target) or frame.f_code.co_name not in FUNCTIONS:
                return None
        if events<EVENT_LIMIT and event in {"call","line","return","exception"}:
            events+=1
            print(f"trace {time.monotonic()-start:.4f} {frame.f_code.co_name}:{frame.f_lineno} {event}",
                  file=sys.stderr,flush=True)
        return trace
    print("browser worker trace started",file=sys.stderr,flush=True)
    faulthandler.dump_traceback_later(10,repeat=False,file=sys.stderr,exit=False)
    sys.settrace(trace)
    try:
        runpy.run_path(str(target),run_name="__main__")
    finally:
        sys.settrace(None)
        faulthandler.cancel_dump_traceback_later()


@contextmanager
def traced_browser_launch(enabled):
    """Preserve the actual ReplayBrowser launch/job-object path.

    A real file (not PIPE) prevents backpressure and is retained only for
    the duration of this test. Only the exact crawl-worker command is
    instrumented; other subprocesses are passed through unchanged.
    """
    if not enabled:
        yield lambda: ""
        return
    import crawl_render
    original=crawl_render.subprocess.Popen
    source=Path(crawl_render.__file__).with_name("render_check.py").resolve()
    helper=Path(__file__).resolve()
    with tempfile.TemporaryFile(mode="w+b") as trace:
        def launch(args,*a,**kw):
            if (isinstance(args,(list,tuple)) and len(args)==4 and
                    args[1]=="-B" and Path(args[2]).resolve()==source and
                    args[3]=="--crawl-worker"):
                args=[args[0],"-B",str(helper),"worker",str(source)]
                env=dict(kw.get("env") or os.environ)
                env["DEBUG"]="pw:browser"
                kw={**kw,"stderr":trace,"env":env}
            return original(args,*a,**kw)
        def diagnostic():
            trace.flush()
            trace.seek(0)
            raw=trace.read(TRACE_LIMIT+1)
            if len(raw)>TRACE_LIMIT:
                raw=raw[:TRACE_LIMIT]+b"\n[trace truncated]"
            return raw.decode("utf-8",errors="replace")
        with patch.object(crawl_render.subprocess,"Popen",side_effect=launch):
            yield diagnostic


def pinned_executable():
    from importlib.metadata import version
    from playwright.sync_api import sync_playwright
    if version("playwright")!="1.63.0":
        raise ValueError("unexpected Playwright version for this pinned CI contract")
    with sync_playwright() as pw:
        path=Path(pw.chromium.executable_path)
    if not path.is_absolute() or not path.is_file():
        raise ValueError("pinned Chromium was not installed")
    return str(path)


if __name__=="__main__":
    if sys.argv[1:]==["executable"]:
        print(pinned_executable())
    elif len(sys.argv)==3 and sys.argv[1]=="worker":
        worker_trace(sys.argv[2])
    else:
        raise SystemExit("test-only browser worker trace")
