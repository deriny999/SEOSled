# 0.6.0-dev.16 candidate — interactive serial commit coalescing

2026-12-02. Base 430f947d593d004db51ed6901b4b746648bc8c78 after PR #40; Windows/Linux final CI 46765157443 passed.

## Boundary and semantics

The existing dev.14 serial completion/reservation coalescing was limited to invocations without control or progress callbacks. Add explicit internal coalesce_between_progress opt-in for the actual one-lane workspace worker only; other callback users and the parallel coordinator retain their current behavior. No public setting, schema or profile changes.

Use the existing atomic finish_and_claim transaction only when another request fits the invocation budget. Its clock callback checks the progress publication boundary, reads the operator command from the separate read-only workspace catalog, rechecks progress/deadline and returns the current wall time only if a next reservation is allowed. No new lease if stop, a due progress publication, deadline or host/queue constraints prevent it. The prior outcome commits even when the read-only catalog control callback raises; propagate that failure only after commit and do not reserve another task.

Do not invoke progress or control callbacks between the successful combined reservation and its dispatch. As for an ordinary claim, a command arriving after the reservation's control-check boundary drains the already selected request. Progress callbacks run only after committed completion with no new lease waiting to dispatch; final publication remains forced. A very slow operation can delay the next progress publication, as previously; no hard real-time guarantee. This opt-in assumes a control lookup that reads the separate workspace catalog and does not touch the crawl DB, hold another write lock, or publish progress. Catalog reads are independent WAL read-only snapshots, not nested crawl transactions. Preserve existing lease expiry/recovery, request/time limits, robots/pacing, Retry-After, partial rendering and security. No weakening of durability.

## Verified controls

Six new deterministic cases: read-only independent DB visibility before send; committed progress with no unsent lease and publication boundary; pause/cancel after fetch; control failure preserves completed attempt; pause raised by progress callback; exact budget and deadline; declared Crawl-delay and Retry-After. (The first test combines two related checks.) Twelve focused tests passed on native Windows Python 3.14.7 including five existing serial contracts and actual WorkspaceTests.test_pause_resume_sessions_and_operator_finish. Existing CLI deadline regression separately passed along with the five legacy serial tests. No existing assertion changed. Initial edit script's docstring marker did not match; the script stopped before writing files and the corrected edit succeeded. Source prototype retains dev.15 version label for the following pre-version-bump experiment.

## Actual workspace-worker measurement

experiments/workspace_serial_review.py uses the actual process_one, catalog control read and progress publication/write path, a separate fresh Workspace for each run, 54 sealed pilot source responses with verified manifest SHA-256 a848f10fa877323ee0921bae44cb4dda8748e5b4e0a688da74a7c29048b65b92 and per-body hashes. Map exact path/query identities to a neutral fixture origin, since the workspace rejects private-IP targets; original response bytes and headers unchanged. This means link-scope observations are only comparable between these runs, not to the previous original-origin commerce comparison. No live network. Configured request interval 0.1 s, one lane, static List, 55 attempts incl. synthetic robots. No user/workspace data. All progress callbacks assert committed SQLite state and zero new reserved leases. Count successful crawl DB write contexts and contexts with row changes, including initialization; these are not fsync counts or total catalog transaction counts. Elapsed includes process_one and final snapshot publication, not subsequent analysis job processing.

| Trial | Added fixture delay s | Elapsed s | Write contexts | Row-changing contexts | Crawl DB write s |
|---|---:|---:|---:|---:|---:|
| Dev.15 A | 0.12 | 16.121574 | 112 | 111 | 4.442570 |
| Prototype A | 0.12 | 14.745674 | 69 | 68 | 3.048812 |
| Prototype B | 0.12 | 14.537482 | 68 | 67 | 3.128978 |
| Dev.15 B | 0.12 | 16.612719 | 112 | 111 | 4.775371 |
| Dev.15 zero delay | 0 | 8.881672 | 130 | 111 | 4.573558 |
| Prototype zero delay | 0 | 8.788858 | 127 | 108 | 4.610722 |

Delayed ABBA mean 16.3671465 -> 14.641578 s (10.5% less elapsed); mean row-changing contexts 111 -> 67.5 (39.2% less). This is a local controlled workload with artificial sleep, not a live network or browser speedup. Zero delay comparison showed no meaningful elapsed improvement; next reservations often still wait for pacing, so coalescing opportunity is small. No pacing setting changed. Progress publications remained ordered from 0 to 55 in every trial (15/13/13/15/8/8 publications respectively), including the forced final observation.

Every case finished and sealed the run, exact 54 page identities, 55 unique attempts, no unfinished main leases, SQLite quick_check ok, foreign keys zero. Identical full native page observations, link/dependency and professional rule projection SHA-256 0326b0d4023e8c21f44e3515905b7061096a1eff95e4bd7205b80be3e99d4974. Baseline A/B summary hashes 27faaa99814fce383848e6ba344629ac6a25058fa599d7da6513f1fb0277dad4 and 8a4d7fc0466f47f8f9ef1782be5d737d4323816ae7041ab41fe996e052eb2f79. Prototype A/B 7f3687847010759669dac617ece69c9cf19dcfa4ac71217aea0a157772682024 and 40e5640429d7e198b0a2db6f69d456c26d2d595bcc57c02014beac99ca2cd556. Zero pair 47ce262cf00568cd1813247033886734e3cd3dd0592ec00ae87c7a7c456c5b61 and 650b446624be5238b3c2de4fe862d7477330df908ce770fa3d6bf2a6e57527b4. Entire six-case command exit 0. No claim that all interactive or JS crawls gain 10.5%. Versioned candidate requires full tests, clean package and installed upgrade acceptance before integration.

Further serial browser dependency optimization must preserve immediate completed-response durability and control visibility; no speculative batching wait or pre-authorizing many requests. Representative authorized production-site acceptance remains open. Raw snapshots, databases and private paths outside Git.


## Native installed acceptance

Runtime commit e2ad8cdfae26b319017feec67384373fa01a50bb. Native Windows Python 3.14.7: 464 discovered, 456 passed, eight optional skipped in 112.448 s; all eight passed separately in the independent dependency environment. Compiled UI and clean 63-file archive built. SHA-256 b8c6a129165303b0d803ee477396e187db60d864287c3c0e4dfdeac6578531fe.

Isolated clean installation and versioned upgrade from accepted dev.15 (2a0d6368a7d9265b5bd6942f193c9553f8a503e6) passed: immutable old artifacts/queues, old-engine continuation blocked, new analysis/comparison, retained workflow, resumed new-engine execution, six exports. Static/full/adaptive browser fixtures and launcher passed, including auto port, occupied port, duplicate workspace, API authentication, cross-origin rejection and zero browser page errors. Six new interactive serial tests and the actual WorkspaceTests.test_pause_resume_sessions_and_operator_finish passed directly against installed modules, zero skips. Acceptance command exit 0. No existing operator installation or workspace overwritten; no public release. PR #41 remains subject to exact-head cross-platform CI before merge.
