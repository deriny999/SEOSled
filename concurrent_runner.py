"""Bounded concurrent crawler with one transactional SQLite owner.

The asyncio coordinator uses independent synchronous HTTP lanes. JavaScript
lanes own independent persistent ReplayBrowser processes (max two). Every
browser dependency is authorized and recorded on the same coordinator thread.
"""
from __future__ import annotations

import asyncio
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event
from time import monotonic, time

from crawler import Crawl, Response
from crawl_runner import RunResult
from crawl_status import progress_from_db


class _RenderGateway:
    """Thread-to-owner bridge. Lanes never touch the SQLite connection."""
    def __init__(self,crawl,loop,max_requests,deadline):
        self.crawl=crawl
        self.loop=loop
        self.profile=crawl.profile
        self.origin=crawl.origin
        self.max_requests=max_requests
        self.deadline=deadline
        self.issued=0
        self.requests=0
        self.reused=0
        self.stopped=Event()
        self.closed=Event()
        self.fatal=None
        self._pending_writes=[]
        self._flush_scheduled=False

    def _call(self,fn,*args):
        if self.closed.is_set():
            raise RuntimeError("render gateway closed")
        result=Future()
        def apply():
            if self.closed.is_set():
                result.set_exception(RuntimeError("render gateway closed"))
                return
            try:
                result.set_result(fn(*args))
            except BaseException as exc:
                # A DB failure must fail the invocation even if render_page's
                # fallback path catches the exception in the lane.
                self.fatal=exc
                self.stopped.set()
                result.set_exception(exc)
        self.loop.call_soon_threadsafe(apply)
        return result.result()

    def render_policy(self,claim,now):
        return self._call(lambda:self.crawl.render_policy(claim,time()))

    def _queue_write(self,kind,args,future):
        if self.closed.is_set():
            future.set_exception(RuntimeError("render gateway closed"))
            return
        self._pending_writes.append((kind,args,future))
        if not self._flush_scheduled:
            self._flush_scheduled=True
            # Collect only work already queued for this event-loop turn.
            # Do not wait for a second lane or defer a completion by a timer.
            self.loop.call_soon(self._flush_writes)

    def _write_call(self,kind,*args):
        if self.closed.is_set():
            raise RuntimeError("render gateway closed")
        result=Future()
        self.loop.call_soon_threadsafe(self._queue_write,kind,args,result)
        return result.result()

    def _flush_writes(self):
        self._flush_scheduled=False
        batch,self._pending_writes=self._pending_writes,[]
        if not batch:
            return
        if self.closed.is_set():
            for _,_,future in batch:
                future.set_exception(RuntimeError("render gateway closed"))
            return
        issued,requests,reused=self.issued,self.requests,self.reused
        results=[]
        try:
            if len(batch)>self.profile.concurrency:
                raise RuntimeError("render write batch exceeds lane cap")
            # Known completions (especially Retry-After) gate new
            # reservations even if a reserve arrived earlier in this turn.
            # Results become visible to lanes only after durable commit.
            with self.crawl._write():
                for kind,args,future in sorted(batch,key=lambda op:op[0]!="finish"):
                    if kind=="finish":
                        identifier,claim,response,error=args
                        self.crawl._finish_render_request_in_tx(identifier,claim,response,time(),error=error)
                        hit=response is not None and response.reused_from is not None
                        reused+=int(hit)
                        requests+=int(not hit)
                        result=None
                    else:
                        if self.stopped.is_set():
                            result=None,None,"operator_or_time_budget"
                        elif monotonic()>=self.deadline:
                            result=None,None,"render_time_budget"
                        elif issued>=self.max_requests:
                            result=None,None,"invocation_request_budget"
                        else:
                            claim,url,dependency_kind=args
                            result=self.crawl._reserve_render_request_in_tx(claim,url,dependency_kind,time())
                            if result[0] is not None:
                                issued+=1
                    results.append((future,result))
        except BaseException as exc:
            self.fatal=exc
            self.stopped.set()
            for _,_,future in batch:
                future.set_exception(exc)
            return
        self.issued,self.requests,self.reused=issued,requests,reused
        for future,result in results:
            future.set_result(result)

    def flush_ready(self):
        # Do not issue a main-queue reservation ahead of a render
        # completion that has already reached the owner. A scheduled
        # empty flush is harmless if this drains it first.
        if not self._pending_writes:
            return False
        self._flush_writes()
        return True

    def reserve_render_request(self,claim,url,kind,now):
        return self._write_call("reserve",claim,url,kind)

    def finish_render_request(self,identifier,claim,response,now,error=None):
        return self._write_call("finish",identifier,claim,response,error)

    def stop_requested(self):
        return "paused" if self.stopped.is_set() or self.closed.is_set() else None


class _Lane:
    def __init__(self,factory,gateway):
        self.factory=factory
        self.gateway=gateway
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="seosled-http")
        self.stack=None
        self.fetch=None
        self.browser=None

    def request(self,claim,deadline):
        # Enter, use and close the client and browser on one dedicated thread.
        if self.stack is None:
            stack=ExitStack()
            try:
                self.fetch=stack.enter_context(self.factory())
            except BaseException:
                stack.close()
                raise
            self.stack=stack
        remaining=deadline-monotonic()
        if remaining<=0:
            return Response(None,error="deadline_exceeded",failure_stage="budget")
        response=self.fetch(claim,deadline_seconds=remaining)
        if self.gateway.profile.rendering=="javascript" and claim.kind=="page":
            from crawl_render import ReplayBrowser,render_page
            if self.browser is None:
                self.browser=ReplayBrowser()
            response,_,_=render_page(self.gateway,claim,response,self.fetch,
                        deadline_seconds=max(0,deadline-monotonic()),
                        max_requests=self.gateway.profile.render_max_requests,
                        stop_requested=self.gateway.stop_requested,browser_call=self.browser)
        return response

    def close(self):
        try:
            if self.browser is not None:
                self.browser.close()
        finally:
            self.browser=None
            if self.stack is not None:
                self.stack.close()
                self.stack=None
                self.fetch=None


async def _coordinate(crawl,fetch_factory,max_requests,deadline,stop_requested,on_progress):
    loop=asyncio.get_running_loop()
    gateway=_RenderGateway(crawl,loop,max_requests,deadline)
    lanes=[_Lane(fetch_factory,gateway) for _ in range(crawl.profile.concurrency)]
    idle=deque(lanes)
    active={}
    requests=reused=processed=0
    reason=None
    observations=deque(maxlen=64)
    last_progress=None

    def emit(force=False):
        nonlocal last_progress
        if on_progress is None:
            return
        now=monotonic()
        if not force and last_progress is not None and now-last_progress<1:
            return
        last_progress=now
        data=progress_from_db(crawl.db)
        terminal=data["terminal_tasks"]
        while observations and now-observations[0][0]>30:
            observations.popleft()
        if observations and terminal<observations[-1][1]:
            observations.clear()
        observations.append((now,terminal))
        elapsed=now-observations[0][0]
        increase=terminal-observations[0][1]
        rate=increase/elapsed if elapsed>=1 and increase>=3 else None
        data.update(recent_tasks_per_second=rate,known_queue_eta_seconds=(
            max(0,data["ready_at"]-time())+data["pending_tasks"]/rate
            if rate and data["pending_tasks"] and data["recovery_state"]=="normal" else None),
            eta_scope="currently_known_tasks_only",invocation_network_attempts=requests+gateway.requests,
            invocation_reused_observations=reused+gateway.reused,invocation_reservations=gateway.issued)
        on_progress(data)

    def check_stop():
        nonlocal reason
        if gateway.fatal is not None:
            raise gateway.fatal
        # An operator command may supersede the request budget while draining.
        if stop_requested is not None and reason not in {"paused","cancelled"}:
            decision=stop_requested()
            if decision is not None:
                if decision not in {"paused","cancelled"}:
                    raise ValueError("invalid stop request")
                reason=decision
                gateway.stopped.set()
        if reason is None and gateway.issued>=max_requests:
            reason="request_budget"
        if monotonic()>=deadline:
            if reason is None:
                reason="time_budget"
            gateway.stopped.set()

    def dispatch(claim):
        lane=idle.popleft()
        gateway.issued+=1
        bounded_deadline=min(deadline,monotonic()+max(.001,crawl.profile.lease_seconds-1))
        future=loop.run_in_executor(lane.executor,lane.request,claim,bounded_deadline)
        active[future]=(claim,lane)

    try:
        emit(True)
        while True:
            # No new reservations until the observed completion batch is
            # committed, including its host Retry-After/circuit transitions.
            check_stop()
            if gateway.flush_ready():
                check_stop()
            finished=[]
            for future,(claim,lane) in list(active.items()):
                if future.done():
                    response=future.result()
                    if not isinstance(response,Response):
                        raise TypeError("transport must return Response")
                    finished.append((future,claim,lane,response,time()))
            claim=None
            due=None
            attempted=False
            if finished:
                batch=[(c,r,now) for _,c,_,r,now in finished]
                finished_futures={f for f,_,_,_,_ in finished}
                live_tokens=tuple(c.token for f,(c,_) in active.items() if f not in finished_futures)
                if reason is None:
                    # One commit can publish the ready batch and reserve a
                    # next task. The transport only starts AFTER that commit.
                    claim,due=crawl.finish_and_claim(batch,clock=lambda:time() if monotonic()<deadline else None,
                                                     live_tokens=live_tokens)
                    attempted=True
                else:
                    crawl.finish_many(batch)
                for future,_,lane,response,_ in finished:
                    active.pop(future)
                    requests+=int(response.reused_from is None)
                    reused+=int(response.reused_from is not None)
                    processed+=1
                    idle.append(lane)
                if claim is not None:
                    dispatch(claim)
                    emit()
                    await asyncio.sleep(0)
                    continue

            check_stop()
            if reason is not None:
                if not active:
                    break
                emit()
                await asyncio.wait(tuple(active),timeout=.1,return_when=asyncio.FIRST_COMPLETED)
                continue

            if idle and not attempted:
                claim,due=crawl.claim(time(),live_tokens=tuple(c.token for c,_ in active.values()))
                attempted=True
                if claim is not None:
                    dispatch(claim)
                    emit()
                    await asyncio.sleep(0)
                    continue
            if attempted and not active:
                if due is None:
                    break
                if due-time()>=deadline-monotonic():
                    reason="time_budget"
                    continue
            emit()
            delay=.1
            if due is not None:
                delay=max(.005,min(delay,due-time()))
            if active:
                await asyncio.wait(tuple(active),timeout=delay,return_when=asyncio.FIRST_COMPLETED)
            else:
                await asyncio.sleep(delay)
        emit(True)
        return RunResult(requests+gateway.requests,reused+gateway.reused,processed,reason)
    finally:
        # Closing a lane may await a bridge callback. Do NOT synchronously
        # join lane threads on the owner loop. Reject further reservations,
        # keep the loop pumping until clients/browser trees are closed.
        gateway.stopped.set()
        gateway.closed.set()
        def shutdown():
            for lane in lanes:
                try:
                    lane.executor.submit(lane.close)
                except RuntimeError:
                    pass
            for lane in lanes:
                lane.executor.shutdown(wait=True,cancel_futures=False)
        await loop.run_in_executor(None,shutdown)


def run_concurrent(crawl:Crawl,fetch_factory,*,max_requests:int,deadline:float,
                   stop_requested=None,on_progress=None)->RunResult:
    if type(max_requests) is not int or max_requests<1:
        raise ValueError("invalid invocation request budget")
    cap=2 if crawl.profile.rendering=="javascript" else 8
    if not 2<=crawl.profile.concurrency<=cap:
        raise ValueError("invalid concurrent lane count")
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("concurrent runner requires a synchronous owner thread")
    return asyncio.run(_coordinate(crawl,fetch_factory,max_requests,deadline,stop_requested,on_progress))
