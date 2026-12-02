"""Per-page isolated browser replay integrated with the durable crawl queue.

The browser never has a direct network route. Only the parent transport can
fetch bounded, typed same-origin dependencies, with the crawl's pacing,
robots policy and durable request budget. No form submission or interaction.
"""
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
import json
import os
import queue
import signal
import subprocess
import sys
import threading
from pathlib import Path
from time import monotonic, time, sleep
from urllib.parse import urlsplit

from crawler import Claim, MAX_DOCUMENT_BYTES, origin
from render_check import (_entry, _wire_url, _render_with_assets, _declared_media_urls,
                          _ASSET_TYPES, _next_image_source)
from url_resolution import normalize_retrieval_url
from render_strategy import render_decision


@lru_cache(maxsize=1)
def browser_available():
    import importlib.util
    if importlib.util.find_spec("playwright") is None:
        return False
    # Capability detection is intentionally cheap. Runtime launch errors are
    # reported separately rather than claiming a successful browser test.
    from render_check import _browser_executable
    if _browser_executable(None):
        return True
    import os
    from pathlib import Path
    root=Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or (
        Path(os.environ.get("LOCALAPPDATA",Path.home()))/"ms-playwright" if os.name=="nt" else
        Path.home()/("Library/Caches/ms-playwright" if __import__("sys").platform=="darwin" else ".cache/ms-playwright")))
    return any(root.glob("chromium-*/**/chrome*")) if root.is_dir() else False


class ReplayBrowser:
    """Single bounded Chromium worker per invocation; restart on failure.

    Browser process group/job-object isolation is the same as diagnostic
    rendering. Contexts are recreated for every replay. Only the parent can
    authorize HTTP requests; no browser-side network or state is reused.
    """
    LIMIT=32*1024*1024
    def __init__(self):
        self.process=None
        self.close_tree=None
        self.uses=0
        self.failures=0

    def _start(self):
        from render_check import _windows_job
        options={"stdin":subprocess.PIPE,"stdout":subprocess.PIPE,"stderr":subprocess.DEVNULL}
        if os.name!="nt":
            options["start_new_session"]=True
        worker=Path(__file__).with_name("render_check.py")
        process=subprocess.Popen([sys.executable,"-B",str(worker),"--crawl-worker"],**options)
        try:
            if os.name=="nt":
                close_tree=_windows_job(process)
            else:
                def close_tree():
                    try:os.killpg(process.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
        except BaseException:
            process.kill();process.wait()
            if process.stdin:process.stdin.close()
            if process.stdout:process.stdout.close()
            raise
        self.process=process
        self.close_tree=close_tree
        self.uses=0

    def close(self):
        process,close_tree=self.process,self.close_tree
        self.process=self.close_tree=None
        if process is None:
            return
        try:
            if close_tree:close_tree()
            if process.poll() is None:process.kill()
            process.wait(timeout=5)
        finally:
            if process.stdin:process.stdin.close()
            if process.stdout:process.stdout.close()

    def __call__(self,payload,timeout):
        if timeout<=0:
            return None,"render_time_budget"
        if self.failures>=3:
            return None,"browser_failure_circuit"
        if not browser_available():
            return None,"browser_not_available"
        deadline=monotonic()+timeout
        try:
            if self.process is not None and (self.uses>=48 or self.process.poll() is not None):
                self.close()
            if self.process is None:self._start()
            process=self.process
            data=json.dumps(payload,ensure_ascii=True,allow_nan=False).encode("utf-8")+b"\n"
            if len(data)>self.LIMIT:return None,"browser_input_limit"
            outcome=queue.Queue(maxsize=1)
            def exchange():
                try:
                    process.stdin.write(data);process.stdin.flush()
                    raw=process.stdout.readline(self.LIMIT+1)
                    if not raw or len(raw)>self.LIMIT:
                        outcome.put((None,"browser_worker_invalid_output"));return
                    outcome.put((json.loads(raw),""))
                except Exception:
                    outcome.put((None,"browser_worker_failed"))
            thread=threading.Thread(target=exchange,daemon=True)
            thread.start()
            try:
                result,error=outcome.get(timeout=max(0.001,deadline-monotonic()))
            except queue.Empty:
                self.failures+=1
                self.close()
                thread.join(timeout=2)
                return None,"browser_timeout"
            thread.join(timeout=1)
            self.uses+=1
            if error or not isinstance(result,dict) or result.get("error"):
                self.failures+=1;self.close()
                return None,error or (result.get("error","browser_worker_invalid_output") if isinstance(result,dict) else "browser_worker_invalid_output")
            self.failures=0
            return result,""
        except KeyboardInterrupt:
            self.close()
            raise
        except Exception as exc:
            self.failures+=1
            self.close()
            return None,"browser_worker:"+type(exc).__name__


class RenderBudget:
    def __init__(self, crawl, claim, fetch, *, deadline, max_requests, stop_requested=None,
                 clock=monotonic, wall=time, wait=sleep):
        self.crawl=crawl
        self.claim=claim
        self.fetch=fetch
        self.deadline=deadline
        self.max_requests=max_requests
        self.stop_requested=stop_requested
        self.clock=clock
        self.wall=wall
        self.wait=wait
        self.requests=[]
        self.network_attempts=0
        self.reused=0
        self.block_reason=None

    def remaining(self):
        return max(0.0,self.deadline-self.clock())

    def get(self, kind, url):
        if self.block_reason:
            return None,self.block_reason
        if len(self.requests)>=self.max_requests:
            return None,"render_request_budget"
        if origin(url)!=self.crawl.origin:
            return None,"out_of_scope"
        while True:
            if self.stop_requested and self.stop_requested():
                self.block_reason="operator_requested"
                return None,self.block_reason
            remaining=self.remaining()
            if remaining<=0.01:
                return None,"render_time_budget"
            now=self.wall()
            # Reserve first; a crash after reservation must not erase the
            # attempted request from the durable accounting.
            identifier,due,reason=self.crawl.reserve_render_request(self.claim,url,kind,now)
            if reason:
                self.block_reason=reason
                return None,reason
            if identifier is not None:
                break
            delay=max(0,due-now)
            if delay>=remaining:
                return None,"render_time_budget"
            self.wait(min(delay,0.25))
        try:
            response=self.fetch(Claim(self.claim.task_id,kind,url,self.claim.attempt,self.claim.token),
                                deadline_seconds=max(0.001,self.remaining()))
        except Exception as exc:
            self.crawl.finish_render_request(identifier,self.claim,None,self.wall(),error="transport_exception:"+type(exc).__name__)
            self.requests.append({"url":url,"kind":kind,"status":None,"error":"transport_exception"})
            self.network_attempts+=1
            self.block_reason="transport_exception"
            return None,self.block_reason
        self.crawl.finish_render_request(identifier,self.claim,response,self.wall())
        self.requests.append({"url":url,"kind":kind,"status":response.status,"error":response.error,
                              "reused":response.reused_from is not None})
        self.network_attempts+=int(response.reused_from is None)
        self.reused+=int(response.reused_from is not None)
        # Do not send further subrequests after an outage/rate-limit response.
        # The durable host gate also applies to subsequent main-queue tasks.
        if response.status in {429,503}:
            self.block_reason="render_host_backoff"
        elif response.status is None:
            # A trusted fetch adapter can report a missing local dependency
            # without asserting a network outage. The live HTTP transport
            # separately identifies endpoint-local read timeouts. Preserve
            # their failure evidence but allow other approved requests.
            local_missing=(response.failure_stage=="local_dependency" and
                           response.error=="dependency_unavailable" and not response.retryable)
            local_timeout=(response.error=="request_timeout" and
                           response.failure_stage in {"response_wait","response_body"})
            if not (local_missing or local_timeout):
                self.block_reason="render_transport_failure"
        return response,response.error


def render_page(crawl,claim,response,fetch,*,deadline_seconds,max_requests,stop_requested=None,
                renderer=_render_with_assets,browser_call=None):
    profile=crawl.profile
    if (profile.rendering!="javascript" or claim.kind!="page" or response.status!=200 or response.error
            or response.header("content-type").split(";",1)[0].strip().lower() not in {"text/html","application/xhtml+xml"}):
        return response,0,0
    decision=render_decision(response,profile.render_strategy)
    if decision["action"]=="source_only":
        return replace(response,render_info={"version":2,"status":"source_only","basis":"static_html",
                                             "reason":"adaptive_dom_not_run","decision":decision}),0,0
    def fallback(reason,**extra):
        return replace(response,render_info={"version":1,"status":"fallback","basis":"static_html","reason":reason,"decision":decision,**extra})
    limit=min(profile.render_timeout,deadline_seconds)
    if limit<=0.1 or max_requests<0:
        return fallback("render_time_budget"),0,0
    policy=crawl.render_policy(claim,time())
    if policy is None:
        return fallback("robots_policy_unavailable"),0,0
    budget=RenderBudget(crawl,claim,fetch,deadline=monotonic()+limit,
                        max_requests=min(profile.render_max_requests,max_requests),stop_requested=stop_requested)
    payload={"document":_entry(claim.url,response),"scripts":[],"mode":"browser",
             "wait_seconds":profile.render_wait,"browser_executable":None,
             "user_agent":getattr(fetch,"user_agent",profile.product_token),
             "accessibility":False,"full_crawl":True,
             "data_urls":[_wire_url(url) for url in profile.render_data_urls],
             "script_data_urls":[_wire_url(url) for url in profile.render_script_data_urls],
             "svg_data_urls":[_wire_url(url) for url in profile.render_svg_data_urls]}
    try:
        declared,icons,truncated=_declared_media_urls(claim.url,response)
        payload["icon_urls"]=sorted(icons)
        kwargs={"browser_call":browser_call} if browser_call is not None else {}
        result,error,discoveries,denied,more_truncated,passes=renderer(payload,policy,budget,declared,**kwargs)
    except Exception as exc:
        return fallback("browser_error:"+type(exc).__name__,requests=budget.requests),budget.network_attempts,budget.reused
    info={"decision":decision,"requests":budget.requests,"discoveries":discoveries,"denied":denied,"replay_passes":passes,
          "events_truncated":bool(truncated or more_truncated)}
    if error or not isinstance(result,dict):
        return fallback(error or "invalid_browser_result",**info),budget.network_attempts,budget.reused
    # Missing or malformed diagnostic arrays are not proof of zero failures.
    def event_list(key):
        value=result.get(key)
        return value if isinstance(value,list) and all(isinstance(x,dict) for x in value) else None
    info["blocked_resources"]=event_list("blocked_resources")
    info["errors"]=event_list("errors")
    diagnostics_valid=(info["blocked_resources"] is not None and info["errors"] is not None
                       and event_list("discovered_resources") is not None
                       and type(result.get("events_truncated")) is bool)
    if result.get("event_log_version")==2:
        info["event_log_version"]=2
    if not diagnostics_valid:
        info["diagnostics_incomplete"]=True
    if isinstance(result.get("capture"),dict):
        info["capture"]=result["capture"]
    info["events_truncated"]|=bool(result.get("events_truncated"))
    recovery=result.get("replay_recovery")
    if isinstance(recovery,dict):
        info["replay_recovery"]=recovery
    html=result.get("rendered_html")
    capture=info.get("capture",{})
    capture_reason=capture.get("reason")
    # Do not trust even an internally returned nonempty DOM when the
    # capture failed or belongs to another address. Keep the source.
    if capture_reason in ("document_url_changed","document_navigation_blocked","document_size_limit","document_empty"):
        return fallback(capture_reason,**info),budget.network_attempts,budget.reused
    if capture_reason!="captured" or capture.get("final_url")!=payload["document"]["url"]:
        return fallback("document_capture_unverified",**info),budget.network_attempts,budget.reused
    if not isinstance(html,str) or not html:
        return fallback("rendered_document_unavailable",**info),budget.network_attempts,budget.reused
    data=html.encode("utf-8")
    if len(data)>MAX_DOCUMENT_BYTES:
        return fallback("rendered_document_size_limit",**info),budget.network_attempts,budget.reused
    # Results reflect the final replay, not a claim about Googlebot or a live
    # browser. A denied dependency, JS exception or cap invalidates negatives.
    incomplete=bool(not diagnostics_valid or info["blocked_resources"] or info["errors"] or denied or info["events_truncated"] or recovery is not None)
    info.update(version=1,status="partial" if incomplete else "complete",
                basis="rendered_html",reason="replay_recovered_partial" if recovery is not None else "blocked_or_incomplete" if incomplete else "isolated_replay",
                rendered_bytes=len(data))
    return replace(response,rendered_html=data,render_info=info),budget.network_attempts,budget.reused
