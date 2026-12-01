# 0.6.0-dev.14 candidate — serial completion and reservation coalescing

2026-12-02. Base e5058d9eff6b2b85412586d478c41aac0cc8f212 after PR #38 (Windows/Linux CI 46755921072). Measured preparation: docs/render-profiling-1.0.md and docs/concurrency-profiling-1.0.md.

## Change and boundary

The serial runner previously committed each main task completion and following reservation separately. Reuse the existing transactional Crawl.finish_and_claim operation (already used by the concurrent coordinator) when neither stop_requested nor on_progress is supplied, and the invocation request budget permits another task. The transaction applies the previous completion, evaluates the remaining deadline and host/robots/lease/queue policy, then reserves at most one next eligible task. The new task is dispatched only after the transaction commits. If the transaction does not reserve a task, the existing polling path handles due times, exhaustion and deadlines. Once a claim is durably returned, it follows the same dispatch rule as the existing ordinary claim; the commit itself may consume some of the remaining deadline.

No transaction durability settings, per-dependency reservation/finish operations, network permission, request pacing, response reuse, schema or concurrency caps changed. If a control or progress callback is present, use the original separate commit path: callbacks still see already committed tasks, and a pause is not allowed to strand a new unsent lease. This is a limited optimization for unattended serial invocations (including ordinary CLI without progress JSON), not an asserted speedup of the single-lane interactive workspace. Do not weaken the interactive stop semantics merely to claim this result there. The parallel runner already coalesces eligible main-task operations and is unchanged.

A failure in the combined transaction rolls back both the previous completion and the next reservation, preserving the existing lease recovery contract. A crash after commit retains the completed task and the durable next lease; expiration permits a later invocation to recover an unsent task without replaying the previous completed task. No claim of exactly-once HTTP delivery across a process crash.

## Native targeted regression

22 tests passed on Windows Python 3.14.7: five new serial commit contracts, four existing writer contracts and thirteen existing engine contracts. New contracts check independent reader visibility of previous attempts/current reservation before fetch, exact budget and time boundary, callbacks and pause, Crawl-delay plus Retry-After, and interruption/lease-expiry recovery. Existing transactional rollback, outage, reuse, list and progress cases retained. Engine/application/frontend version dev.14; registry remains v4.

## Measured serial static evidence

Actual separate source processes, baseline checkout with dev.13 runtime at f3103388f04d5171791dd5832f1d8ac53ed9506b (same runtime as integrated base), candidate source dev.14, native Python 3.14.7. Identical sealed 200-route commerce subset, one lane, 5 ms fixture request interval, no callbacks or live network. Four sequential trials in ABBA order, fresh database each. experiments/serial_transaction_review.py uses the original and candidate source paths, records successful _write contexts and contexts with row changes, and wraps the same evidence validator. Counts include initialization; counts with row changes are not a count of OS fsync calls. Times descriptive for this local workload.

| Case | Elapsed s | Successful write contexts | Contexts with row changes | Write context s |
|---|---:|---:|---:|---:|
| Dev.13 A | 20.220741 | 404 | 403 | 15.203840 |
| Dev.14 A | 13.270740 | 204 | 203 | 8.299694 |
| Dev.14 B | 13.169900 | 204 | 203 | 8.166538 |
| Dev.13 B | 20.380749 | 404 | 403 | 15.382676 |

Mean elapsed 20.300745 -> 13.220320 s, approximately 34.9% less. Row-changing contexts 403 -> 203 (49.6% less), not fewer fixture HTTP requests. All four cases had 200 pages, 201 fixture requests including synthetic robots, complete=true, no unfinished reservations, SQLite integrity ok and no FK errors. Exact common page/link/dependency/finding projection SHA-256 410452e1f20a2da3e732de6ca05f9faf7ae3e4b15135d09b255f9ed22295b0a9. Parent CPU approximately 4.9-5.1 s in each case. This does not establish a network or interactive UI speedup.

Runner SHA-256 dev.13 baecf625cea35b4d040753ece6204b0d068941f7ead6fad12b7f016d70448ca4, candidate 1f6c81bdcad58f71ee03be2557a1f6fe011b6613c4254c684b69114d50cda67b (local checkout bytes). Summary SHA-256s in run order: d7e3a4c52fa6993c675707d6fffbfaef9dd702cdef05148ac12d822e4099df5f; 65fc226aaaff66043b3d31eaaa920f68bdd30ad86464281c6c40ed929e750bef; c623125ae9510f16bd51197194779dcfa95cdbec8e374d1985e0e085d7da9347; 8619900f0bfb1b0dcbc604436a8a36d237fe5906fc2613019d8604da6bda4616.


## Actual browser comparison and deadline regression correction

Initial runtime commit 2c1e7a24b9fc5e8a8bdad120196068e701b3f04e. Separate sequential native 10-route browser pilot with 1.2 s wait: dev.13 elapsed 60.257469 s, dev.14 elapsed 60.288295 s; successful write contexts 524 -> 514, row-changing contexts 523 -> 513, measured write context seconds 18.415220 -> 18.580159. Both have all 250 dependency observations, 261 fixture attempts, ten verified partial native DOMs, 60/60 independent field-family matches and identical native observation/render/link/dependency/rule projection SHA-256 92004ffaf871003c756a4cf6feee2438b29546ab7d30b87712f662e6cb30e1f3. Summary SHA-256s 32c2bb6389b6d66baf35db04d86b2a98b8e667afffa8a65b890f726f06de56e9 and 9a4cb0849e77ed8d1d79e49e91aa61eadf02e37d785fa77221851e137fa2345f. Entire six-case comparison command exit 0. This main-task coalescing does not measurably accelerate JS on this sample, because the 500 dependency reservation/finish transactions and browser dwell dominate. Do not claim a browser speedup.

Initial CI 46757721178 Linux and local native suite exposed test_cli_passes_remaining_time_budget_to_active_request: after finish_and_claim's deadline clock returned None, the outer loop sampled the already-expired deadline again, exhausting the existing finite virtual-clock oracle. The completion had committed and no next lease was issued. Corrected runtime 91073b49877a4a0f3a46ea973bbe3cb7c29c6e44 explicitly propagates the observed expiration and stops immediately after commit with time_budget. No test oracle weakened. All 23 focused tests (original 22 plus existing failed CLI deadline test) now pass.

Repeat the corrected source on both samples, same controlled conditions and separate outputs: static 13.166515 s, 204 successful/203 row-changing contexts, 201 fixture attempts, 200 pages, exact same static projection, SQLite/FK valid. JS 59.667502 s, 514 successful/513 row-changing contexts, 261 fixture attempts, 250 dependency observations, 10 partial DOMs, 60/60 reference matches, exact same JS projection. Minor measured JS variance is not a repeatable gain. Corrected runner SHA-256 3cc0ad59f7d5c3cff422278bf727ce587e3c10716770d3c40d44ac55362cf860; corrected static/JS summaries 9e65ba2ac98a89b64a97d9b0883b57636eb184fc467c3c02aa025b87d0622a18 and 3709832a92a6dec0b8ae464dcdc2aa70e532c954c91cea8d938467730eb1c3e4. Corrected comparison command exit 0. Initial ABBA timing remains separate evidence; corrected static run confirms the same order of improvement and exact transaction count. No operator app or workspace overwritten.


## Final runtime validation and installed acceptance

Corrected commit 91073b49877a4a0f3a46ea973bbe3cb7c29c6e44. Windows/Linux CI 46758142040 passed: Windows 451 discovered, 443 passed, 8 optional skipped; Linux 451 discovered, 414 passed, 37 optional skipped. Native Windows Python 3.14.7 complete suite 451 discovered, 443 passed, 8 optional skipped in 109.520 s. All eight skipped cases (four independent sandbox/sitemap contracts, TLS/SNI integration, three UA comparison contracts) subsequently passed in the existing independent dependency environment. All 451 scenarios passed across those local environments. No runtime test was removed or relaxed.

Compiled UI and clean 63-file package passed. Native archive SHA-256 b0a1968d13909d1d71b078c4186f5d9fcdb9e045c456ecf83e9de8e2d6308853. Isolated actual Windows/Python 3.14.7 upgrade from accepted dev.13 package fe6aa0d7f126f5ebe401777b1185e1f8f527e0d0: previous artifacts and queues immutable, stale-engine execution blocked, new analysis/comparison, issue workflow retained, new-engine resume, all six exports. Fresh static, full JavaScript and adaptive fixtures passed, real launcher auto-port, occupied-port, duplicate workspace, API authentication and cross-origin checks passed, zero browser page errors and no Node runtime dependency. All five new serial commit tests passed directly against installed package. Acceptance command completed exit 0. No public release or modification of the operator's current working installation.

Next work: the 500 separately durable dependency transactions remain the dominant non-browser cost in the JS pilot. Explore bounded owner-side completion/reservation grouping only with preserved pre-fetch durability, callback visibility, lease/outage/robots gates and failure/crash contracts. Existing two-lane cap and all security policy remain unchanged. P2 representative production-site validation and P3 interactive optimization are still open. PR #39 integration awaits exact-head CI on the documentation follow-up.
