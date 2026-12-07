# P3 - investigate historical Windows browser timeout at launch

Base PR #111 accepted and integrated e41a5e2ba9f1e81449c07a40cb7d3899a7673836.
Application Dev.31, engine Dev.29 unchanged. Historical evidence
review; do not attribute every browser timeout to the same cause.

## Observed failure history and localization

Original failed Windows jobs (December 4) 145327850881,
145349606215, 145367746752 and 145375078088 all failed
test_blocked_main_navigation_keeps_source_and_records_target
with browser_timeout. The latter job is the preserved traced
failure, run 47428458802, head
9cfc8563365b4b7e4fc5145815035d517875918b.
Its actual trace reached _crawl_worker_main:1235 and
_browser_session:938, including launch argument evaluation
(939-942) at elapsed 0.718s. After 10s the traceback shows
the Playwright sync event-loop greenlet waiting in Windows
asyncio I/O. No _worker or _navigate_full_document entry
appears in the trace. The exact head source maps this to
playwright.chromium.launch, not document navigation or DOM
readiness. The recorded parent returned browser_timeout.
Underlying launcher/driver/host failure mechanism is not
established by this trace; no general root-cause claim.

Historical job log:
https://github.com/deriny999/SEOSled/actions/runs/47428458802/job/145375078088
Source:
https://github.com/deriny999/SEOSled/blob/9cfc8563365b4b7e4fc5145815035d517875918b/render_check.py#L929-L950

Other subsequently failed jobs had unrelated independent
failure signatures (e.g. concurrency overlap assertion,
DNS timing assertion and optional research import failure).
Do not classify those as browser launch failures.
Current Dev.31 exact-head Windows/Linux CI 47797071108 passes;
this is not a guarantee of zero future startup failures.

## Matched native experiment

Use Playwright 1.63.0's official version-matched Chromium in a
fresh experiment-specific browser directory (no operator
browser/cache change). Run installed Dev.31 code on Python 3.11
and 3.14, exact existing sandbox and worker deadlines. Bound
cold starts, mixed cases across the 48-use worker recycle,
and a deliberate infinite-script timeout/recovery control.
Save actual timing and worker PID evidence, retain failure
trace if any, stop on unexpected discrepancy. No origin
traffic, change to production sandbox, timeout or engine.

## Actual native results

Official Playwright 1.63.0 Chrome for Testing 153.0.8010.12
(Chromium revision 1243) downloaded into a dedicated research
browser directory. Identical browser executable SHA-256:
9b07943f834485b43c9d54caea2951c78715f9f07070a80ab6658465ebd3e711.
Installed app Dev.31 archive commit d3ca29888bdca83920ccaace3c382c96a7d75082;
current engine Dev.29. No browser or system-wide setting changed.

| Python | Cold starts | Reused/recycled calls | Timeout + recovery | Unexpected errors |
| --- | ---: | ---: | ---: | ---: |
| 3.11.9 | 12/12 | 52/52 | 2/2 | 0 |
| 3.14.7 | 12/12 | 52/52 | 2/2 | 0 |

132 executed cases total, 130 successful ordinary/blocked
navigation results and two deliberately induced infinite-script
timeouts. Both persistent sequences reuse the worker for calls
1-48, replace it on call 49, then reuse the new worker through
call 52. Deliberate timeout terminates the process; next call
captures the expected DOM using a fresh worker. Both interpreters:
46 positively captured DOMs and 19 positively observed blocked
main navigations, with no DOM attributed to forbidden navigation.
Subframe and temporary History API return controls pass. Distinct
browser address outcomes (source vs internal Chromium error URL)
remain in the original rows, not normalized.

| Python | Cold median / max (s) | Reused median / max (s) | Post-timeout recovery (s) |
| --- | ---: | ---: | ---: |
| 3.11.9 | 0.9455 / 1.5150 | 0.4530 / 0.9690 | 0.8750 |
| 3.14.7 | 0.9785 / 1.2907 | 0.4585 / 0.9026 | 0.9130 |

Receipt hashes (raw worker IDs and timings intentionally retained):
- Python 3.11.9: 1d20f89da5f8f3ad2f132603b15e4382753daa0a9433be88b7057dad53f3fcb2
- Python 3.14.7: 2712fff81c4f74b27c7a60b99cfe526ae1193faf35c14ccbf0cd35acbbca97e1

Actual sequence exit 0, no origin requests. This is a bounded
native lifecycle test, not a universal browser reliability proof
or a controlled throughput benchmark. The historical hosted
startup timeout was not reproduced. Keep existing timeout,
sandbox, worker-recycle and error-handling behavior. Do not
increase time budgets or introduce a speculative runtime fix.
If the startup problem recurs, retain the original trace and
investigate the launch/driver/host phase. No new app or engine
release.

Reproduce from the accepted installed app with matching
Playwright browser installed into an explicitly separate
PLAYWRIGHT_BROWSERS_PATH. Run
`python -B -m experiments.browser_lifecycle_review --source <installed-app> --output <fresh-receipt>`.
Use the actual Python 3.11 or 3.14 interpreter, Playwright 1.63.0.
The test is opt-in, not a long ordinary CI test. Private raw
receipts remain outside Git.
