# ADR-002: bounded concurrent static engine

Historical dev.2 decision. Superseded for completion batching and JavaScript
concurrency by [ADR-003](adr-003-writer-browser-pool.md). Other safety constraints
remain applicable.

Status: implemented as an opt-in 0.3 development mode. Default concurrency is 1.
SQLite remains the authoritative store. This does not enable concurrent JavaScript
rendering and does not replace the validated HTTP transport with an async socket stack.

## Execution contract

- Profile concurrency is an immutable semantic/operational characteristic of a run,
  1..8. Old profiles default to 1. Changing it creates a new run, not a resume.
  Both comparison metadata and workspace configuration preserve it.
- The synchronous entry point is called by the dedicated workspace worker or CLI.
  An asyncio coordinator owns the SQLite connection and all queue operations on
  that thread. It rejects nested event loops before allocating any leases.
  Each lane owns one dedicated executor thread and one transport context. No
  sharing of a mutable HttpTransport, cookie jar, connection pool, or response
  cache across lanes. The existing DNS/IP/TLS and same-origin validation remains.
- A database trigger bounds the active lease count; the legacy single-lease index
  remains for concurrency=1. A local advisory lock prevents a second concurrent
  engine owner for the same database. All claim and finish changes are transactional.
- Reservations are recorded durably with a token, task, attempt, reservation time
  and outcome (reserved/finished/abandoned). They are not HTTP response evidence.
  A reserved slot consumes one invocation budget unit even on response reuse.
  Completed network-attempt statistics retain the previous logical-attempt meaning;
  abandoned reservations are reported separately, not as completed requests.
- Claim pacing and Retry-After are shared across lanes, not multiplied by lane count.
  This is a reservation/dispatch interval, not an exact wire-packet interval.
  After observing 429/503 the coordinator commits the host gate before issuing
  further work. Already-dispatched work is not recalled. A later response from
  another lane cannot clear an open recovery circuit, replace its probe, or spend
  its probe allowance. Only the exclusive control probe can close it.
- Robots fetch/redirect/refresh and recovery probes remain exclusive. On expiry of
  the robots policy, drain active work before refresh and do not authorize new
  page/asset claims with the old policy.
- Normal pause/finish stops new claims and drains active responses. Abrupt worker
  exit or an unexpected transport failure can leave durable reserved leases; after
  expiry they are abandoned and recovered with new tokens. Late completion cannot
  publish through an expired or different token. Even an expired token owned by a
  live lane is protected from reissue in its current invocation; an overrun fails
  the invocation instead of sending the same task concurrently. The trusted
  transport must respect its bounded deadline. Threads are not forcibly killed.
- Discovery can occur in completion order. Exact semantic parity is verified on
  deterministic fixtures without truncation, not guaranteed under discovery caps,
  changing remote content, different retry timing, or lane-local cache hits.
  Memory is bounded by the configured lane count times per-transport body/cache
  budgets, not constant independent of concurrency. Browser replay remains
  sequential (JS + concurrency>1 rejected in config and core).

## Reproducible synthetic latency benchmark

Use experiments/concurrency_bench.py with the same parameters on a quiet machine.
The fixture uses artificial responses, 60 ms delay, 10 ms dispatch interval.
Timings include queue processing/commit but not a real network, browser or full
SEO analysis. Exact hash parity for stored observations (excluding time-specific
fetch_evidence) and edges across all modes. No real site data.

| Storage / tasks | repetitions | 1 lane | 2 lanes | 4 lanes | 8 lanes |
|---|---:|---:|---:|---:|---:|
| In-memory / 62 | 3 (median) | 3.776 s | 1.972 s | 1.082 s | .849 s |
| Durable disk / 32 | 1 (single sample) | 4.278 s | 2.674 s | 2.694 s | 2.665 s |

Peak observed simultaneous fetches were 1/2/4/6 for memory, 1/2/2/2 on disk.
The memory result is 4.45x faster at eight lanes, but the disk single-sample
result is about 1.61x. Do not generalize these numbers to live network crawling.
The tested 10 ms interval is for synthetic fixtures, below the workspace UI
minimum of 100 ms. With a longer configured interval than response latency,
concurrency may give little or no speedup. Disk commit overhead limits the
benefit; future work must examine writer batching and bounded result staging
without weakening SQLite durability or recovery. Preserve default 1 pending
broader production validation.

## Validation and rollout

Eleven new targeted tests cover lease/owner cap, pacing, robots refresh,
Retry-After, late recovery responses, expired and abandoned reservations,
pause/budget/parity, independent client lifecycle, validated local HTTP overlap,
nested event-loop rejection, and workspace analysis. Browser workflow chooses
the experimental static mode and verifies JS forces one lane. It executes
test jobs on a dedicated owner thread, analogous to the actual worker process,
rather than embedding the coordinator in Playwright's loop.

Nexus exposes the lane count, active task list and separate reservation
counts. No external API or dependencies added. CLI uses --concurrency 2..8
with --rendering static, normal safe pacing and a separate database.

Do not migrate or resume the existing RC2 acceptance database with this
development branch. Use an isolated test workspace. Next: bounded transactional
writer batching, browser pool design with shared dependency budgets, and
native async transport evaluation if justified by measured bottlenecks.
