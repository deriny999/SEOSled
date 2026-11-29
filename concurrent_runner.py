"""Opt-in bounded concurrent static crawler.

An asyncio coordinator owns the SQLite connection and all lease transitions.
Each transport lane has its own dedicated thread, client, resolver and cache.
The validated synchronous HTTP implementation is unchanged; this is not a
native asynchronous socket transport or a concurrent JS renderer.
"""
from __future__ import annotations

import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from time import monotonic, time

from crawler import Crawl, Response
from crawl_runner import RunResult
from crawl_status import progress_from_db


class _Lane:
    def __init__(self, factory):
        self.factory=factory
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="seosled-http")
        self.stack=None
        self.fetch=None

    def request(self,claim,deadline):
        # Enter, use and close the client on this lane's dedicated thread.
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
        return self.fetch(claim,deadline_seconds=remaining)

    def close(self):
        if self.stack is not None:
            self.stack.close()
            self.stack=None
            self.fetch=None


async def _coordinate(crawl, fetch_factory, max_requests, deadline, stop_requested, on_progress):
    loop=asyncio.get_running_loop()
    lanes=[_Lane(fetch_factory) for _ in range(crawl.profile.concurrency)]
    idle=deque(lanes)
    active={}
    issued=requests=reused=processed=0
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
            eta_scope="currently_known_tasks_only",invocation_network_attempts=requests,
            invocation_reused_observations=reused,invocation_reservations=issued)
        on_progress(data)

    try:
        emit(True)
        while True:
            # Publish observed responses, including Retry-After, before issuing
            # further work. Already dispatched requests cannot be recalled.
            for future in list(active):
                if not future.done():
                    continue
                claim,lane=active.pop(future)
                response=future.result()
                if not isinstance(response,Response):
                    raise TypeError("transport must return Response")
                crawl.finish(claim,response,time())
                requests+=int(response.reused_from is None)
                reused+=int(response.reused_from is not None)
                processed+=1
                idle.append(lane)

            if reason is None and stop_requested is not None:
                decision=stop_requested()
                if decision is not None:
                    if decision not in {"paused","cancelled"}:
                        raise ValueError("invalid stop request")
                    reason=decision
            if reason is None and issued>=max_requests:
                reason="request_budget"
            if reason is None and monotonic()>=deadline:
                reason="time_budget"

            if reason is not None:
                if not active:
                    break
                emit()
                await asyncio.wait(tuple(active),timeout=.1,return_when=asyncio.FIRST_COMPLETED)
                continue

            due=None
            if idle:
                claim,due=crawl.claim(time(),live_tokens=tuple(claim.token for claim,_ in active.values()))
                if claim is not None:
                    lane=idle.popleft()
                    # Reserve budget before the thread can send anything.
                    # A reused response conservatively consumes one slot too.
                    issued+=1
                    bounded_deadline=min(deadline,monotonic()+max(.001,crawl.profile.lease_seconds-1))
                    future=loop.run_in_executor(lane.executor,lane.request,claim,bounded_deadline)
                    active[future]=(claim,lane)
                    emit()
                    # Yield so results already available can be committed
                    # before considering the next dispatch.
                    await asyncio.sleep(0)
                    continue
                if due is None and not active:
                    break
                if due is not None and due-time()>=deadline-monotonic() and not active:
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
        return RunResult(requests,reused,processed,reason)
    finally:
        # On unexpected failure/cancellation, never let a client outlive its
        # thread. Uncommitted reservations are recovered by lease expiry.
        for lane in lanes:
            try:
                lane.executor.submit(lane.close)
            except RuntimeError:
                pass
        for lane in lanes:
            lane.executor.shutdown(wait=True,cancel_futures=False)


def run_concurrent(crawl:Crawl,fetch_factory,*,max_requests:int,deadline:float,
                   stop_requested=None,on_progress=None)->RunResult:
    if type(max_requests) is not int or max_requests<1:
        raise ValueError("invalid invocation request budget")
    if not 2<=crawl.profile.concurrency<=8 or crawl.profile.rendering!="static":
        raise ValueError("concurrent runner requires 2..8 lanes and static HTML")
    # SQLite must stay on its original thread. The application invokes this
    # synchronous entry from a dedicated worker, not inside ASGI/Playwright.
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("concurrent runner requires a synchronous owner thread")
    return asyncio.run(_coordinate(crawl,fetch_factory,max_requests,deadline,stop_requested,on_progress))
