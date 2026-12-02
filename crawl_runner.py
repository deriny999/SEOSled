"""Cooperative execution service shared by the CLI and future local workers."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from time import monotonic, sleep, time
from typing import Callable

from crawler import Crawl
from crawl_status import progress_from_db


@dataclass(frozen=True)
class RunResult:
    network_attempts: int
    reused_observations: int
    processed_tasks: int
    stop_reason: str | None


def run_crawl(crawl: Crawl, fetch, *, max_requests: int, deadline: float,
              wall_clock: Callable[[], float] = time,
              monotonic_clock: Callable[[], float] = monotonic,
              wait: Callable[[float], None] = sleep,
              stop_requested: Callable[[], str | None] | None = None,
              on_progress: Callable[[dict], None] | None = None,
              coalesce_between_progress: bool = False) -> RunResult:
    """Execute a bounded invocation, preserving the durable queue on pause.

    Deadlines are monotonic; persisted pacing and lease times use wall clock.
    A cooperative stop is applied between committed tasks, not by deleting a
    lease. A network request cannot be interrupted by a pause callback.

    The workspace may explicitly opt into between-progress coalescing:
    its stop callback is a read-only control lookup in a separate catalog,
    safe to invoke inside a crawl transaction. Progress is published only
    after a completion without a next reservation, never while a new
    lease is waiting to be dispatched. Other callback users keep the
    original committed-task boundary.
    """
    if crawl.profile.concurrency!=1:
        raise ValueError("use the concurrent runner with an independent transport factory")
    if type(max_requests) is not int or max_requests < 1:
        raise ValueError("invalid invocation request budget")
    if coalesce_between_progress and (stop_requested is None or on_progress is None):
        raise ValueError("interactive coalescing requires stop and progress callbacks")
    requests = reused = processed = 0
    reason = None
    recent = deque(maxlen=1000)
    last_progress = None

    def emit(force=False):
        nonlocal last_progress
        if on_progress is None:
            return
        now = monotonic_clock()
        if not force and last_progress is not None and now - last_progress < 1:
            return
        last_progress = now
        while recent and now - recent[0][0] > 30:
            recent.popleft()
        data = progress_from_db(crawl.db)
        terminal = data["terminal_tasks"]
        if recent and terminal < recent[-1][1]:
            recent.clear()
        recent.append((now, terminal))
        rate = None
        if recent[-1][0] - recent[0][0] >= 1 and terminal - recent[0][1] >= 3:
            rate = (terminal - recent[0][1]) / (recent[-1][0] - recent[0][0])
        data["recent_tasks_per_second"] = rate
        data["known_queue_eta_seconds"] = (max(0, data["ready_at"] - wall_clock()) + data["pending_tasks"] / rate
                                           if rate and data["pending_tasks"] and data["recovery_state"] == "normal" else None)
        data["eta_scope"] = "currently_known_tasks_only"
        data["invocation_network_attempts"] = requests
        data["invocation_reused_observations"] = reused
        on_progress(data)

    def read_stop():
        if stop_requested is None:
            return None
        decision = stop_requested()
        if decision is not None and decision not in {"paused", "cancelled"}:
            raise ValueError("invalid stop request")
        return decision

    # No progress or control callback is invoked between a successful
    # combined reservation and dispatch. As for an ordinary claim, a
    # command arriving after the control check drains that request.
    coalesce = (stop_requested is None and on_progress is None) or coalesce_between_progress
    reserved = None
    browser=None
    if crawl.profile.rendering=="javascript":
        from crawl_render import ReplayBrowser
        browser=ReplayBrowser()
    try:
        emit(force=True)
        while requests < max_requests:
            if reserved is None:
                decision = read_stop()
                if decision is not None:
                    reason = decision
                    break
                remaining = deadline - monotonic_clock()
                if remaining <= 0:
                    reason = "time_budget"
                    break
                now = wall_clock()
                claim, next_poll = crawl.claim(now)
            else:
                # The next request is already durably reserved and was
                # chosen within the prior deadline/budget check. Dispatch
                # it just as after an ordinary claim; do not strand a lease
                # because the commit crossed the deadline boundary.
                claim, reserved = reserved, None
                next_poll = None
            if claim is not None:
                remaining = max(0.001, deadline - monotonic_clock())
                response = fetch(claim, deadline_seconds=remaining)
                main_request=int(response.reused_from is None)
                if crawl.profile.rendering=="javascript" and claim.kind=="page":
                    from crawl_render import render_page
                    response,extra_requests,extra_reuse=render_page(crawl,claim,response,fetch,
                        deadline_seconds=max(0,deadline-monotonic_clock()),
                        max_requests=max_requests-requests-main_request,stop_requested=stop_requested,
                        browser_call=browser)
                    requests+=extra_requests
                    reused+=extra_reuse
                completed_at = wall_clock()
                deadline_reached = False
                stop_after_commit = None
                control_error = None

                def next_clock():
                    nonlocal deadline_reached, stop_after_commit, control_error
                    now = monotonic_clock()
                    if coalesce_between_progress:
                        if last_progress is None or now - last_progress >= 1:
                            return None
                        try:
                            stop_after_commit = read_stop()
                        except BaseException as exc:
                            # Preserve the preceding HTTP outcome if the
                            # separate control catalog cannot be read.
                            control_error = exc
                            return None
                        if stop_after_commit is not None:
                            return None
                        now = monotonic_clock()
                        if now - last_progress >= 1:
                            return None
                    deadline_reached = now >= deadline
                    return None if deadline_reached else wall_clock()
                if coalesce and requests + main_request < max_requests:
                    reserved, _ = crawl.finish_and_claim(
                        [(claim, response, completed_at)], clock=next_clock)
                else:
                    crawl.finish(claim, response, completed_at)
                reused += int(response.reused_from is not None)
                requests += main_request
                processed += 1
                if control_error is not None:
                    raise control_error
                if stop_after_commit is not None:
                    reason = stop_after_commit
                    break
                if on_progress is not None and reserved is None:
                    emit()
                if deadline_reached:
                    reason = "time_budget"
                    break
            elif next_poll is None:
                break
            elif next_poll - now >= remaining:
                reason = "time_budget"
                break
            else:
                delay = max(0, next_poll - wall_clock())
                wait(min(delay, 0.25) if stop_requested is not None or on_progress is not None else delay)
                emit()
        else:
            reason = "request_budget"
    except KeyboardInterrupt:
        reason = "interrupted"
    finally:
        if browser is not None:
            browser.close()
    emit(force=True)
    return RunResult(requests, reused, processed, reason)
