# P3 — bounded owner-write coalescing feasibility

Base PRs #97 and #98 integrated at bd8d66f00370f3f1530ef22d6f7176ab7a9ebf12.
Exact-head CI 47678858447 / 47679239070 passed Windows and Linux.
Integrated main CI 47680439445 passed both platforms. The DNS timing
test correction is integrated, with no transport timing behavior change.
Engine remains 0.6.0-dev.29. Research only.

## Actual bounded candidate

Previous current-owner profiling found 437 nonempty flush callbacks and
13.742 s aggregate owner flush time on the fixed 12-route ECharts
sample. The accepted runtime groups work already ready in one loop
turn. Test an additional 5 ms coalescing opportunity using a temporary
research subclass; no source/runtime replacement. Flush immediately
when both lanes have queued work, for a known 429/503 finish, or
when stopped. Preserve the original transaction, finish-before-reserve
ordering, lease/revision/robots/host gate checks, cap, rollback and
commit-before-ack. The existing coordinator flush_ready still drains
observed writes before main task reservations. No weakening of WAL or
synchronous settings, cache/security policy, browser waits or caps.
The timer is an opportunity, not a guaranteed maximum queue delay.

Six actual prior gateway controls (three per mode) pass: shared
request budget/thread isolation, Retry-After blocking, DB failure
propagation. Seven new deterministic contracts cover single/pair
admission, coordinator drain, urgent finish ordering, closed pending
timer, rollback of an uncommitted pair, expiry recheck and the narrowly
classified indicator-class delta. New contracts pass in three local
environments; related 50-test suites each have 47 PASS and three
expected optional-browser skips (Python 3.14.7 and 3.11.9).

## Four actual current-engine trials, ABBA

All trials use the same immutable 12 chart routes, original independent
reference, two renderer lanes, 0.75 s wait, 40 requests and six passes
maximum, same typed approvals and current DB policy. No other browser
benchmark ran concurrently. Fresh databases, actual isolated Chromium,
offline fixtures; not a live throughput or statistical performance claim.

| Mode | Invocation seconds | Nonempty owner flushes | Sum owner flush seconds | Maximum owner queue delay ms |
| --- | ---: | ---: | ---: | ---: |
| Current A1 | 41.872699 | 420 | 13.897113 | 6.328 |
| Coalesce B1 | 41.986016 | 314 | 9.901097 | 21.667 |
| Coalesce B2 | 42.185608 | 367 | 11.355936 | 21.115 |
| Current A2 | 43.579406 | 416 | 13.684275 | 10.109 |

Medians (two observations each): current 42.726053 s and 418 flushes;
candidate 42.085812 s and 340.5 flushes. 18.54% fewer nonempty
flush callbacks and 1.50% lower median wall time. Flush callbacks
can include no-op reserve checks; not all represent row-changing
commits. Owner timer sums overlap lane work and are not standalone
fsync measurements. The two modes' elapsed ranges overlap. Delaying
work reduces flushes but actual queued delay can exceed the nominal
5 ms. No material speed improvement established.

All four runs: 63 passes, 237 durable dependency reservations and
finishes, 120/120 root-field comparisons, six complete and six partial,
nine matched frames (three known frame differences unchanged),
13 tasks/48 edges/13 attempts. Selected per-route evidence and all
successfully fetched resource multisets equal. Three comparisons
differ only in the already reviewed exact unavailable timestamp-bearing
d3 requests, including between the two baseline runs. Preserve actual
request URLs; no global normalization or exact all-request equality claim.

Additional independent read-only SQLite projection: all nontrace native
observations and attempt rows equal. Exact edges differ by 7, 7, 6
occurrences versus A1, solely the body.pace-running/body.pace-done
container indicator; the A1/A2 raw comparison also differs. Exact
edge rows and deltas retained. A separate narrowly scoped research
classification verifies remaining full edge fields identical;
no production normalization or concealment of raw differences.

Benchmark summary SHA-256
1b8e7ffda285d5a93adb8f41994ac63e4e5d1feaf05e95e1ba129535878074a9.
Additional durable review SHA-256
6b265d6f2bd0884d8ee3ab8c20ce6965acd4cf7ce2573a5bbafa0d3a60acaceb.

Decision: reject additional timer coalescing. Keep the accepted
immediate ready-batch/commit-before-ack strategy. Earlier measurements
also rejected serial empty-poll optimization, unhelpful IPC compression,
and the unsafe no-deferral variant. Do not repeatedly benchmark the
same discarded ideas or reduce durability to obtain a speed number.
P3 next priority: concrete Compare Studio UX and keyboard accessibility.
Source review of CompareStudio.tsx identifies URL detail lacking a close
action and both detail paths lacking explicit focus management; verify
on actual compiled/installed browser before choosing any UI fix. This
is a source-level finding, not yet a measured browser failure.
No installation/release/runtime change.
