# P2 — Agenty separate continuation after the reviewed timeout

Date: 2026-12-05. Engine 0.6.0-dev.28. Research, tests, and
documentation only. PR #76 merged at 5471ce1 after exact-head
Windows/Linux CI 47519954613 passed; previous Windows failure
47516197712 was corrected with a bounded concurrency-test rendezvous.
Post-merge main CI 47520423524 status when this checkpoint was
written: in_progress / pending.

## Reviewed network decision and scope

The original fixed sample of 200 public Agenty sandbox product
addresses produced 86 observed HTTP 200 responses, one attempted
address with no response, and 113 never attempted. The observed
ReadTimeout does not identify the exact transport/server cause.
No HTTP access/rate-denial status was observed. The public sandbox
explicitly invites bounded scraping/browser testing; retain the
prior honest user agent, origin, verified TLS and network route.
After an intervening stop and read-only evidence review, choose a
separate bounded acquisition of only the previously unattempted
addresses. No retries of the unresolved URL, no alternate egress,
identity changes, auth, robots bypass or scope expansion.
The prior halted capture remains read-only, with live_resume_authorized
false. A new receipt is not authorization to repeat either acquisition.

Derive the continuation from the exact reviewed state and halt
manifest hashes, verify original evidence via the existing loader,
exclude all 87 prior product attempts, and require exactly 113
remaining fixed candidates in the original order: 13 from the
interrupted batch and five batches of 20. Use a new output directory
and a separate immutable plan/phase ledger. Refactor only the research
collector into a shared internal bounded plan runner; preserve the
original capture command's behavior.

Conservative one lane, minimum five seconds after each response,
or greater allowed crawl-delay. Fresh robots before build and each
batch, exact pilot robots equality, independent native/Protego
policy agreement. Reacquire the 17 product build dependencies once,
require byte equality to the pinned prior build, and validate each
new product's exact declared asset set and product JSON preview.
No redirect following, cookies, automatic retry, external origin,
new dependency expansion or browser network. Stop on any new failure.
Same per-body/total/phase/invocation bounds as the original collector.

## Completed checkpoint: 99 reviewed pages

All 17 build dependencies successfully revalidated; the first
13 remaining product responses were successfully captured and
independently reviewed. This includes all previously unattempted
addresses in the original interrupted batch; the timed-out request
is still unresolved and is not repeated. No further live failure
had been recorded at the checkpoint.

Actual Dev.28 isolated production replay vs independent Chrome:
13/13 verified native/reference DOMs, 78/78 field-family comparisons,
13/13 structural product witnesses, all 13 partial with observed
JavaScript errors and blocked resources. No full-product preview
value equality claim. Fourteen SQLite tasks, 144 edges, 14
document/robots attempts and 234 dependency attempts (208 successful,
26 unavailable); no unfinished reservations, integrity/FK pass.

The combined read-only receipt revalidates the prior 86-page
acceptance, the original capture hashes and the separate
continuation plan/batch identity. Combined completed comparison
population at this checkpoint: 99 pages, 594/594 SEO field-family
comparisons, 15 categories, 20 vendors, 330 variant rows, all
99 partial, zero differences. Six durable DBs, 105 tasks, 1095
edge rows, 1887 fixture attempts (1584 successful dependency
responses, 198 unavailable; 105 document/robots attempts).
Original unresolved response is not counted as a captured page.
The full 200-candidate acceptance has not yet been established;
only sealed, independently reviewed pages count.

Private aggregate SHA-256:
- original state: 9c2eaf4ea7880198b2f50acae3f69a16f1a33603383e88c3758eea9805f6d810
- original halt: 24ac7693e50cd0d4d58c4ef76f9f4f0568df1824c227b5202875b1c8a4ad5d26
- continuation plan: 20280286b28d358f701ea7fb97d043b8ac9f967ca85f9a85c41db6564362d8a2
- continuation build: 90a6e48241dc9790795d5b1f78c903580901b637c8306e6343c4189d03290d30
- first batch: f94c6d3c11b337d53b0e98a1a7fc0b8ac03917bb2d955fb2ba30c6ef418c709d
- first batch review: f87e2df6931be9463905729269fc01edb2cee63fbf3ac72b9486f40e4f25ed22
- first batch rows: 1015a5d1f4aa49b3e34cf773640ef97a0e1b78271087c67072e89d4d18a23213

## Tests and review commands

Four new continuation contracts cover fixed disjoint candidate
selection, unreviewed halt refusal, stricter pacing and new capture
scope, exact sealed response/manifest checks, and tampering refusal.
All 25 focused concurrency/Agenty contracts pass on Python 3.11.9
and 3.14.7. Minimal app environment 18 pass, seven independent
research contracts skipped. No production runtime change.

Offline, use the sealed continuation after a completed batch:
`python -B experiments/agenty_scale_continuation.py review --original <original> --pilot <pilot> --capture <continuation> --batch <1..6> --output <new-review>`.

Reconcile both scopes and actual completed review receipts:
`python -B experiments/agenty_scale_continuation_receipt.py --original <original> --pilot <pilot> --original-reviews <original-reviews> --halt-review <halt-review> --capture <continuation> --reviews <continuation-reviews> --output <new-receipt.json>`.

The continuation collector requires explicit --live, the exact
reviewed original state and a fresh destination. Do not rerun
network acquisition to reproduce an offline receipt. If all 113
remaining pages are observed and independently verified, the
fixed sample will have 199 actual responses and one unresolved
attempt, not 200 successful responses. Do not claim complete DOM
or close representative real merchant/JS P2 solely on this sandbox.
No private source bytes, per-page receipts or local paths committed.

## Final fixed-sample reconciliation: 199 observed / 200 accounted

PR #77 merged as c38983c87846239d07ff26de46b8e714d490c4c4 after
exact-head Windows/Linux CI 47520735787 PASS; post-merge main CI
47545043177 PASS. All six previously captured continuation batches
(13 + five batches of 20) are sealed and independently reviewed.
The separate continuation finished without another halt; 137 actual
requests and responses, including seven robots, 17 revalidated
build assets and 113 HTML 200 product documents; 5744930 body bytes.
Original capture remains unchanged: 110 requests, 109 observed
responses, 86 product documents and one unresolved transport attempt.
Combined 247 actual requests, 246 observed responses, 10336700
body bytes. Fixed candidate accounting: 199 actual HTML 200 product
responses, one unresolved, zero never-attempted addresses.
No retry or further network acquisition was performed for this receipt.

| Criterion | Final result |
|---|---:|
| Independently verified native / reference DOMs | 199 / 199 |
| Selected SEO field-family comparisons | 1194 / 1194 |
| Structural product witness comparisons | 199 / 199 |
| Categories / vendors | 15 / 20 |
| In stock / out of stock | 175 / 24 |
| Variant rows (per-page distinct SKUs summed) | 651 |
| Partial native DOM / JavaScript error pages | 199 / 199 |
| Unaccepted observed pages | 0 |
| Durable terminal tasks across 11 databases | 210 |
| Stored edge rows | 2200 |
| Document/robots fixture attempts | 210 |
| Dependency attempts (3184 successful / 398 unavailable) | 3582 |
| Total offline fixture attempts | 3792 |

Each selected family (title, H1, description, generic robots, canonical,
internal anchor multiset) matches for all 199 pages. All 199 complete
product preview digests changed between source and reference, so the
structural witness comparisons are not full product-value equivalence.
All DOMs remain partial; render.incomplete FAIL=199,
index.noindex UNKNOWN=995 per-agent rows and UNKNOWN=199 each for the
six previously documented absence/indexability-related rules.
No complete DOM or indexing claim.

Final read-only receipt, independently repeated from the exact merged
main worktree on Python 3.14.7 and 3.11.9, is byte-identical to both
earlier local research-worktree receipts. SHA-256:
8d818c4e2b57894be8ea767d4dce60f4a4fdcb2ea054003082c923407cb3d134.
Continuation state SHA-256:
4076435c1dfb4446adae267d887b12eee74450220963eab944ab6265e5c6e47c.
Original state and halt hashes remain as recorded above. The browser
replays themselves were performed once on Python 3.14.7; the final
offline receipt reconciliation was repeated on both interpreters.

Five additional aggregation-contract tests distinguish fully accounted
candidates from full response coverage, refuse acceptance when a
review is missing, and reject tampered rows, inconsistent request
totals, and duplicate continuation URLs. All 30 focused concurrency
and Agenty tests pass on both interpreters. These synthetic contract
tests mock the inner validators; the real sealed-data receipt above
is independent evidence of the actual validation path.

The bounded sandbox sample's observed acceptance is complete. The
single original unresolved attempt remains unresolved; neither
capture is authorized for repeated live collection. Representative
real production merchant, representative complete JavaScript and
positive public HTTP Link alternate gates remain open. P2 is not
closed. No runtime, dependencies, installation, user data or
release change.
