# ADR-003: batched durable writer and bounded Chromium pool

Status: implemented in the isolated 0.3.0-dev.3 worktree. Experimental,
opt-in; default concurrency remains one. No RC2 migration or public release.

## Transactional writer

The coordinator collects at most one completed response per lane. Parsing
and preparation of observations occur before acquiring the write transaction.
The owner commits the prepared observations, task/attempt state, links,
discovery, recovery updates and (when allowed) a new reservation together.
The new request is dispatched only after commit. The claim path consults
the newly updated pacing gate, robots policy and Retry-After inside the same
transaction. A stale lease or invalid batch fails atomically; new interned
link-container IDs are published to the in-memory cache only after commit.
A failed transaction clears the policy cache rather than retaining speculative
state. Batch size is bounded by concurrency. Sequential completion keeps its
existing public contract. No new SQLite backend, unsafe PRAGMA, or weakening
of durability is introduced.

Identical artificial response fixtures, 32 tasks, 60 ms delay, 10 ms dispatch
interval, durable SQLite on Windows, three repetitions per mode. Measurements
include queue processing; trace callback counts commits with changes since the
previous commit. Schema initialization is excluded from commit counts. Both
versions use the same instrumented benchmark, without changing baseline engine
code. The 10 ms test interval is below the workspace minimum and does not
represent an endorsed live crawl configuration.

| Lanes | dev.2 median s | dev.3 median s | dev.2 write commits | dev.3 write commits |
|---:|---:|---:|---:|---:|
| 1 | 4.343156 | 4.320824 | 64 | 64 |
| 2 | 2.635221 | 2.046494 | 64 | 34 |
| 4 | 2.648819 | 1.688033 | 64 | 35 |
| 8 | 2.625984 | 1.688651 | 64 | 35 |

Exact same fixture digest for all modes and both versions (observations
excluding time-dependent evidence and link edges). At four lanes: 45.3% fewer
write commits, 1.57x speed versus dev.2, 2.56x versus dev.3 sequential.
This is a small synthetic result, not a measured live-crawl throughput or
proof that 8 lanes are beneficial. Larger durable workloads remain necessary.

## Chromium pool

Up to two JavaScript lanes (static HTML still up to eight). Each lane owns
its synchronous HTTP client and reusable isolated browser worker process.
Fresh browser contexts and existing replay, timeout, failure circuit,
recycling, process-tree cleanup, body and dependency limits remain in place.
The browser itself still cannot access the external network. Approved
same-origin dependencies are fetched by the validated HTTP transport;
arbitrary cross-origin resources, unsupported requests and unapproved data
URLs are not permitted. A captured partial DOM does not establish complete
coverage or negative evidence. This is not an unrestricted live browser
or a replacement for the existing transport's synchronous socket stack.

The asyncio owner thread mediates dependency operations through a bounded
thread-to-owner bridge. One invocation reservation budget covers page,
robots, resource and browser dependency requests; slots are consumed before
dispatch, including response reuse. Both main and dependency reservations
use the same origin pacing/recovery gates. Responses already in flight
cannot be recalled when a 429/503 is received. New work obeys the durable
gate after the response is committed. Pausing prevents new main/dependency
reservations and drains already issued work. An interrupted or timed-out
replay may retain a partial or fallback observation. Owner-side DB errors
fail the invocation, even if a lane catches an exception while rendering.
On shutdown lane joins occur away from the event loop to avoid blocking
pending bridge callbacks.

Dependency reservations additionally carry their owning lease token; new
requests cannot be completed by a later lease for the same task. The core
checks the per-page dependency count and exact approved JSON URLs at
reservation. Unfinished dependency reservations are separately counted,
not counted as completed network attempts. The token is not exported.
Existing records are preserved with a nullable new column; old sealed
snapshots are not rewritten.

Concurrency is an immutable run-profile setting. Changing it requires a new
run. UI and CLI enforce the two-JavaScript-lane cap and retain the default
one lane. Mission Control shows the experimental pool and unfinished
dependency reservations. No new dependencies added.

## Validation

Ten focused regressions: atomic rollback and cache consistency, one-commit
finish/claim, Retry-After, duplicate/oversize completion rejection, stale
dependency token, shared budget and DB owner thread, dependency backoff,
owner-side DB failure, real two-worker Chromium DOM discovery/policy,
timeout isolation and clean sequential/concurrent DOM/link parity.
(Atomicity and one-commit behavior share a test.)
Full suites and production UI build are required before committing the
increment. No real-site rerun was made. Broader JS workload benchmarking,
coverage/evidence precision, Site Explorer, Issue Center and comparison UX
remain open. Native async transport and Rust remain optional candidates,
subject to measured benefit.
