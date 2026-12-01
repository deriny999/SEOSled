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
