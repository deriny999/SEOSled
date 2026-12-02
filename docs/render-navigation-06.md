# Dev.25 — terminal blocked-main navigation capture guard

Application and engine development candidate 0.6.0-dev.25. Dev.24
integrated at 94673c1849887875c28000a4cd35b556ac5d2722 (PR #53).
Exact-head dispatch CI 46947134535 succeeded Windows/Linux. Additional
PR CI 46949206516 failed on Windows in the existing
test_blocked_main_navigation_keeps_source_and_records_target:
browser_timeout, one failure in 539 tests (eight skips). Linux passed.
Integrated main CI 46950355675 passed both platforms. This intermittent
failure had also occurred before dev.24. Do not claim that shared HTML
tokenization caused it.

## Observed risk and scope

Native Windows baseline: 27 independent fresh worker/browser trials,
three repeats of nine isolated navigation cases, all passed. Original
CI timeout was not reproduced locally; exact cause remains unproven.
Nevertheless the worker waits for the initial DOMContentLoaded event
and then evaluates DOM even after a positively observed forbidden
main-frame navigation. A superseded or aborted document can make those
operations wait for a lifecycle that is no longer relevant.

Full-crawl worker only: register DOMContentLoaded before goto(commit),
retain the existing 30-second readiness ceiling and parent process
deadline, pump browser events in at most 20ms slices. A positively
observed blocked main-frame request is terminal for DOM capture, even
if the actual page address has not changed yet. Keep the existing
event log and attempted target, never substitute the target for the
actual observed address. If the address differs, preserve
document_url_changed; if it is still the source, report
document_navigation_blocked. Source HTML remains the observation basis.
A blocked subframe alone does not invalidate the main document capture.
For nonblocked documents retain DOM readiness and the configured
post-DOM delay, checking the final address after that wait. Temporary
History API navigation that returns to the source during hydration
remains capturable. Recheck attribution after DOM/frame/charset
evaluations. Do not suppress unrelated Playwright errors; recovery
requires positive evidence of a blocked main navigation.

No additional network permissions, dependency approvals, timeout
increase, browser sandbox change, profile default change or scheduler/
database migration. The parent still terminates truly hung workers.
Diagnostic comparison mode (not full crawl) keeps its previous lifecycle.
New fallback reason is labelled in the UI. Engine identity advances
because a new explicit terminal capture outcome is possible.

## Native evidence

Initial exploratory candidate, nine cases x three fresh workers:
27/27 without errors. A subsequent review identified a possible
premature rejection of a transient History API URL; corrected before
final acceptance. Final candidate, ten cases x three fresh workers:
30/30 without errors, 18 recorded blocked main-frame requests;
19 document_url_changed, two document_navigation_blocked, nine
captured. The nine captured results are ordinary pages, blocked
subframe pages and History API return-to-source controls. No main
navigation document was attributed to the source. Same-origin reload
also remains blocked. Tests use actual offline sandboxed Chromium
through the existing bounded ReplayBrowser process, no live network.

Six deterministic lifecycle/attribution tests and an actual ten-case
browser test; extended parent diagnostics ensure blocked-navigation
result never replaces source HTML. All 40 related tests pass on Python
3.11.9 and 3.14.7 (browser enabled), including genuine infinite-script
timeout/restart, whole-crawl dependency budgets, static fallback and
workspace sealing. TypeScript/Vite build passed. Existing 15-second
parent timeout not enlarged. The initial candidate passed six IIPC
actual JS cases with all saved task/link/coverage/request projections
identical to dev.24 apart from existing timing exclusions (14/17
archive expectations, zero forbidden requests, 30 mock requests).
The subsequent History API refinement is covered by the final native
tests. Clean native cross-engine package and upgrade passed at
80c0a48486cbe10bb99f4333b2dc4ef36a8db307: 63 files, SHA256
c7724818a65ebc9dcea464ebf8b86df6c7cc021c232291a5817823edbf224b79.
Historical artifacts/queues unchanged, old engine resume explicitly
blocked, new workflow, six exports and launcher safety verified.
Initial isolated installed-test run omitted test_http_transport.py;
after copying only that test helper, all 40 installed tests passed.
Exact-head dispatch CI 46953244269 and PR CI 46953128450 pass both
platforms. PR #54 merged at ffffbb0; post-merge CI 46954268980 passed.
Research-only PR #55 later reproduced the existing Windows browser_timeout
(CI 46955328236 attempt 1); unchanged rerun and integrated main passed.
The intermittent timeout remains unresolved.

Receipts SHA256:
- dev.24 baseline 63acf7d7e222e2d63638848d72d026246062323219f9979e2eb0e89d5ee27f26
- final candidate 4bc7138c2907bd8a2247b797bd91f723b0495c157f33299c40462f9ab78da881
- initial IIPC parity 9b34c7a9f014646696063e0540a11e0a6eb016f0eb7b61fed9f2f983a7f1263d

Reproduce: experiments/render_navigation_review.py --output <fresh JSON>
--repeats 3 --fresh, with the local approved Chrome/Edge. The original
CI flake remains a monitorable risk; this candidate closes a concrete
navigation-attribution/lifecycle hazard, not a proven root-cause fix
for every browser timeout. No public release or user installation change.
