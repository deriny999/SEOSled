# SEOSled 0.3 — Hybrid Engine / Nexus: implementation contract

Status: implementation contract for the 0.3.0-rc.1 candidate. RC2 remains
an independent baseline. Automated regressions use synthetic fixtures; a local
external diagnostic comparison was completed without committing its raw data.

## Non-negotiable boundaries

- SQLite WAL remains the authoritative durable store for projects, settings, queue,
  attempt evidence, immutable run history, and operator workflow decisions.
- Keep the standalone local app; no required remote service, server DB or telemetry.
- Preserve existing single-origin validation, DNS/IP pinning, TLS verification, robots,
  Retry-After, body/time limits and browser isolation. An async rewrite must pass the
  existing safety fixtures before it replaces the baseline.
- Keep complete / partial / unknown / not-run separate. Do not convert missing evidence
  into a PASS. Distinguish network, HTML, rendering and analysis coverage.
- No private crawl data, local paths, logs, session tokens, or client names in source.
- RC acceptance and upgrade verification must not mutate the original operator workspace.

## Engine workstreams

1. Measure the existing engine and document bottlenecks: transport, browser replay,
   durable queue, extraction, report materialization, analytics.
2. Introduce explicit bounded scheduling / transport / writer contracts and an opt-in
   async pipeline. One transactional SQLite writer, bounded work and result queues;
   fair page/sitemap/resource scheduling. No unchecked sharing of synchronous
   transports between threads. Reserve budgets and leases before network work;
   commit with task identity, attempt, lease and profile revision; preserve recovery.
   Per-origin pacing and Retry-After gates apply across all concurrent workers.
3. Prototype a browser pool with fresh contexts, bounded memory, recycle / timeout
   handling and the same validated parent-only dependency transport. Before enabling
   higher concurrency, test deterministic results, request accounting, pause/resume,
   crash recovery, robots expiry, response reuse, and failure classification.
4. Benchmark SQLite indexed SQL vs DuckDB (embedded analytical SQL) and Polars
   (DataFrame compute). Optional packages isolated in an experimental environment.
   Compare identical frozen synthetic inputs, including conversion time and disk
   footprint; verify exact rollups and five-state results. No in-place conversion of
   authoritative data. Prefer one derived analytics implementation over two overlapping
   stacks if neither separate responsibility nor benefit is demonstrated. If a derived
   columnar store wins, it is rebuildable from a versioned immutable snapshot. Evaluate
   Parquet only for that derived layer; no required network extension.
5. Profile Rust/PyO3/Maturin candidates only after measuring Python hotspots; require
   demonstrated benefit (target at least 2x on the selected operation), parity including
   Unicode / URLs / invalid inputs, predictable memory, and Windows/Linux packaging.
   Keep a Python fallback. No language rewrite for its own sake.

Acceptance: use 1k / 10k / 100k synthetic page scales, measure median and p95 with
multiple repetitions, peak RSS in independent child processes, total bytes and
conversion/build overhead. Record machine/runtime/backend versions. No invented
network throughput or parity claims. Finish the RC pilot and analyze observed evidence
before setting final speed/coverage targets. Candidate adoption additionally requires
repeatable wins on realistic workloads and maintenance/installer review. In the absence
of these, SQLite and Python stay the defaults.

## Nexus workstreams — code first

No editable mockups or external design service. Working React/TypeScript/CSS components,
local assets, semantic tokens and repeatable Playwright checks. Preserve existing
Russian-language operations, keyboard/focus support, legible dense tables, honest
empty/unknown states, accessibility and reduced-motion behavior.

Start with Mission Control: progress of known work, task-kind breakdown, actual
terminal outcomes, request rate, transport/recovery state, clear action hierarchy.
Use existing API evidence; don't invent a health score or forecast undiscovered URLs.
Then Site Explorer / URL Inspector, Issue Center, SEO Health, Compare Studio,
and a bounded Site Graph (sampled/clustered with explicit coverage).
Keep the visual reference/design knowledge as design-time inputs, not runtime
services. Evaluate shadcn/Radix, Tailwind, TanStack, ECharts, Motion,
Sigma/Graphology only against actual component requirements; do not install every
candidate automatically. Use code-first review at key screen milestones.

## Integration gates

- Prototype code and generated test state stay in the isolated branch/worktree.
- The RC pilot and its data are not modified; analyze its final observations first.
- Integrate with compatible API/storage contracts, migration copies and regression
  tests; do not overwrite sealed observations. New version run records engine identity.
- Build and browser-test the new UI, measure synthetic and comparable acceptance
  runs, then review publication; no release or public branch change at this stage.

## Implementation checkpoints

- dev.2: [bounded static coordinator](adr-002-concurrent-static.md).
- dev.3: [transactional writer and bounded Chromium pool](adr-003-writer-browser-pool.md).
  Defaults remain unchanged; larger workload and external comparable acceptance
  are still pending.

- dev.4: [Site Explorer and bounded observed neighborhood](adr-004-site-explorer.md).
  URL Inspector remains the evidence view; no global graph coverage is implied.

- dev.5: Issue Center: bounded SQL workflow projection, category/workflow filters,
  actionable queue, evidence summaries and explicit full-crawl recheck requirements.
  Decisions never modify technical outcomes or historical snapshots.

- dev.6: SEO Health: selected immutable analysis, distinct observation populations,
  bounded page-index projections, observed depth, five-state category matrix and
  navigation into Issue Center. No synthetic health score or index presence claims.

- dev.7: Compare Studio: selected historical pair, coverage and profile diagnostics,
  category/state finding filters, before/after evidence, read-only URL and observed
  link-graph change indexes. Legacy comparisons remain read-only; regenerate only
  the comparison to obtain the new URL projection. The comparison classifications
  retain the prior conservative semantics. External and large-scale acceptance
  and release validation remain pending.


- dev.8: first controlled acceptance pass and results-screen navigation.

## Acceptance checkpoint (dev.7 engine, dev.8 UI refinements)

Controlled Windows x64 / Ryzen 5 7600X / Python 3.14.7 static fixtures;
Python 3.11.15 and installed Chromium for browser replay. All measurements
are single runs except the read-query medians (3 repetitions).
No live network requests were made. Reproduce using
experiments/acceptance_bench.py and experiments/browser_acceptance.py.
Artificial zero dispatch interval (static) or 20 ms (browser) is a fixture
setting, not a recommendation for public websites.

| Page URLs | Lanes | Storage | Artificial response delay | Crawl seconds | Peak process RSS MiB |
|---:|---:|---|---:|---:|---:|
| 1000 | 1 | durable disk | 30 ms | 95.375 | 47.5 |
| 1000 | 4 | durable disk | 30 ms | 38.171 | 52.0 |
| 10000 | 1 | memory | 0 | 4.426 | 204.8 |
| 10000 | 4 | memory | 0 | 6.081 | 210.6 |
| 100000 | 1 | memory | 0 | 45.891 | 1773.2 |

Every static fixture matched the independently expected page count and HTTP
status distribution, no duplicate fetches, exact observation/edge hash
parity at the paired 1k and 10k scales. 100k: 92,640 HTML, 4,305 HTTP 404,
3,055 HTTP 301; 100,001 logical requests including robots; 286,350 edges;
logical SQLite size 284,868,608 bytes; materializing the report took 5.209 s.
Peak RSS includes report materialization and verification. This was not
durable 100k ingestion or full analysis/export. The 10k zero-latency
fixture favors the sequential runner; preserve default concurrency 1.
Disk 1k integrity verified. The 4-lane disk run peaked at two overlapping
fetches; configured lanes are a ceiling, not guaranteed simultaneous requests.

Separate synthetic durable read models (bulk inserted, NOT crawled):

| URLs | Edges | DB bytes | First 100 rows ms | Filter 404 ms | Partial DOM filter ms | Neighborhood ms | HTTP/depth summary ms |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1000 | 3000 | 630784 | .40 | .19 | .50 | .15 | 1.71 |
| 10000 | 30000 | 6086656 | 1.09 | 1.05 | 3.53 | .17 | 15.05 |
| 100000 | 300000 | 63623168 | 8.78 | 15.68 | 42.24 | .18 | 150.18 |

100k read-model peak process RSS about 38.6 MiB. Queries exercise actual
Site Explorer and SEO Health SQL projections. Excludes HTTP API and browser
rendering, and does not establish timings for all Issue Center / Compare Studio
queries or real-world database sizes. Full report/analysis memory still requires
optimization and larger durable acceptance.

Actual Chromium + synthetic parent HTTP fixture, 16 HTML pages, including
blocked scripts and address changes: 7.453 s (one lane), 4.734 s (two lanes).
Both observed 12 complete, 2 partial, 2 fallback, 31 total logical attempts
including 14 dependencies, exact same observation/edge digest. Blocked
cross-origin and robots-disallowed dependencies not sent. No URL-change
DOM misattribution. Still isolated replay, not general browser parity.

Visual review uses experiments/nexus_acceptance.py with a synthetic local
catalog and actual Chromium. Check results and comparison at 1440, 1024,
390 CSS px; no document horizontal overflow or JS page errors in initial
review. Fix static DOM summary (not run vs zero), severity ordering, second
precision in comparison timestamps and keyboard-focusable results shortcuts.
Review artifacts stay outside the repository.

Pending: full durable large-run and full analysis/export acceptance,
real-site comparison using a separate workspace, rendering coverage
improvements guided by observed evidence, release build/installation and
cross-platform CI. No stable claim and no mutation of RC2 data.


- dev.9: single-materialization snapshot publication and offline analysis,
  shared workbook styles, full analytical acceptance at 100k page URLs.

## Full offline analysis acceptance (dev.9 implementation)

Actual production analysis, page index, rule registry, HTML/CSV/XLSX/PDF/JSON
exports, using frozen synthetic crawl snapshots from acceptance_bench.py.
Run experiments/analysis_acceptance.py in the browser/report environment.
Import is measured separately. No outbound HTTP and no modification of RC2.
Reference code: dev.8, 8479983. Identical fixture SHA-256 for each paired
before/after measurement. Single runs, Windows x64, Python 3.11.15.
Peak process RSS includes import, analysis and artifact verification; analysis
elapsed excludes import and subsequent validation. MiB/GiB use powers of 1024.

| Page URLs | Evaluations | FAIL | Analysis seconds before | After | Peak RSS bytes before | After |
|---:|---:|---:|---:|---:|---:|---:|
| 1000 | 33830 | 1970 | 4.016 | 3.594 | 65036288 | 62734336 |
| 10000 | 338324 | 19694 | 22.610 | 20.141 | 246849536 | 207548416 |
| 100000 | 3383294 | 196945 | not measured | 202.765 | not measured | 1661243392 |

At 1k and 10k exact SHA-256 parity for all ten text artifacts and every
logical findings row, including evidence and stable IDs. All six
professional exports ready, Excel finding count checked, PDF signature,
aggregate export redaction, source checksum and SQLite quick_check verified.
Binary XLSX/PDF metadata can vary; byte identity of those formats is not
claimed. At 10k export_all fell from 6.313 to 4.079 seconds, full analysis
time by 10.9%, and peak RSS by 15.9%. Results are fixture-specific and
not a live-site speed guarantee. No baseline 100k measurement.

100k synthetic fixture imported through the normal 256 MiB limit
(266,965,347 bytes). Import 26.297 s, 3,383,294 evaluations, 196,945 FAIL,
714,468 NOT_APPLICABLE, 100,000 NOT_RUN, 2,334,100 PASS, 37,781 UNKNOWN.
All six exports ready, Excel 196,945 finding data rows, index integrity
and source checksum verified. Analysis files 2,826,353,998 bytes; whole
temporary workspace 3,422,289,586 bytes; findings index 2,411,347,968 bytes.
Build-index 129.266 s; professional exports 40.312 s. This is offline
analysis of a real engine-generated synthetic snapshot, not 100k durable
crawl throughput. The full analysis still materializes one report and one
audit. Storage growth of the full rule index is the next measurable
bottleneck; no schema/format change made here.

Fresh snapshot writer verifies the published bytes against the temporary
file's checksum and reuses the report for sealing. Crash recovery decodes
the published snapshot with a before/after checksum check. Fresh analysis
loads and validates the frozen source once, calculates the audit once,
writes the same bundle artifacts, and indexes the same Python objects;
professional export follows release of these large objects. Recovery from
a published bundle still reads the source and audit from disk, validates
the manifest and rebuilds derived outputs. Existing public formats and
rule semantics remain unchanged. Three added workspace regressions cover
fresh sealing and tamper rejection, object identity and no duplicate
calculation on recovery, and tampered sealed source rejection.

Pending release gates: larger durable crawl, representative live-site
comparison, full visual/functional review and release packaging/CI.


- dev.10: durable disk acceptance, real process interruption and workspace
  backup recovery, correct imported JavaScript request accounting.

## Durable crawl acceptance (dev.10 checkpoint)

Reproduce with experiments/durable_acceptance.py in a new synthetic-only
scratch directory. Four lanes, zero artificial dispatch interval, short
8-second fixture leases, physical SQLite WAL storage with existing durability
settings. No external network. The zero interval/short lease are fixture-only,
not public-site defaults. The parent calculates a sequential in-memory
reference using the identical deterministic catalog. Child 1 pauses and
drains. The parent validates a SQLite online backup and reopens it. Child 2
applies a response inside a transaction and calls os._exit before commit.
The parent checks the committed DB without cleanup from the child. Child 3
recovers expired abandoned reservations with fresh tokens and drains.
Check exact per-terminal task, attempt and edge evidence hashes across
checkpoints; compare final report observation/edge hash against the reference
(excluding time-specific fetch metadata). Verify quick_check, foreign keys,
unique completed attempts and dispatch history. Actual process exit, not
just an exception injection. No claim of surviving arbitrary hardware failure.

| Pages | Paused attempts | Committed at crash | Abandoned reservations | Final attempts | Whole test seconds |
|---:|---:|---:|---:|---:|---:|
| 500 | 153 | 252 | 2 | 501 | 22.868 |
| 10000 | 2510 | 4509 | 2 | 10001 | 438.970 |

10k: 9,263 HTML/200, 431 HTTP 404, 306 HTTP 301, 28,631 edges;
29,638,656-byte final crawl DB, 10,698,752-byte paused backup. Final
pending/leased/failed all zero. Both scales exact reference parity and
all committed evidence retained. 10k elapsed includes reference, backup,
process creation, interrupted transactions and verification; not pure
HTTP throughput. Two abandoned reservations are not extra confirmed
attempts. A real interrupted request may be transmitted again if its
response was never committed. The test demonstrates exactly-once
committed evidence for this deterministic workload, not exactly-once
network delivery. 100k durable ingestion remains unmeasured.

Added workspace integration regression: abrupt child-process exit before
page commit, automatic interrupted-state recovery, real workspace ZIP
backup, non-destructive restore to a new directory, resume same run and
session history, seal and analysis. Short five-second lease is test-only.
The original interrupted workspace remains unchanged by the restored copy.

Historical imports now include completed browser dependencies and separate
reuse and unfinished reservation counts. If the dependency log is absent
or invalid, the known main-attempt counter is explicitly scoped rather
than presented as an all-request total. Imported progress preserves
per-kind task counts, and the UI does not infer historical executor count
from current site defaults. An incomplete legacy log is not zero.
Existing historical indexes/snapshots remain unchanged; reimport in a
separate workspace to obtain the new projection.

Pending release gates: representative external comparison, final
functional/visual validation, packaged clean-install and cross-platform CI.
The former RC1/RC2 pilot is a mixed-version, partial diagnostic baseline.


- dev.11: render diagnostics with field-level observations and explicit
  capture verification. Do not relax complete-HTML or SEO rule semantics.

## External comparison and rendering evidence checkpoint

A new sequential JS run against the previous public crawler test fixture
completed in 4,046.505 seconds with a matching crawl profile (one lane,
1.05 s dispatch interval). Both historical and new snapshots contain
1,229 tasks, 1,146 page tasks, 1,083 shared pages with final HTTP evidence.
Historical baseline is partial and spans two engine versions; the new
snapshot is also partial. 2,766 vs 2,760 recorded network attempts, 1,528
render dependency attempts each; 806 vs 807 HTML pages; 13 vs 12 sitemap
gaps. All six exports and comparison publication succeeded. No changes
in comparable page fields; 1,247 persistent, 12 first detected, 12 not
rechecked, zero confirmed resolved or regressed findings. The 12
nonmatching page identities on either side are generated expiry/session
URL variants. This is diagnostic real-site evidence, not full browser
parity, absolute crawl completeness or a controlled speed comparison.
No user data, actual URLs or saved artifacts committed.

The observed capture outcomes of the new run were 789 DOM captures
(48 complete in isolation, 741 partial), 18 fallback. Every recorded
fallback has a document-address-change capture reason. For the 741
partial captures, saved Title/Description/H1/Canonical collections
equal their saved initial HTML collections. Nonblank values are present
on 733/719/713/150 pages respectively. This establishes particular
observations, not a reliable negative check or complete HTML coverage.

New browser protocol records blocked navigation frame provenance
(main/subframe/unknown) and distinguishes failed DOM capture from
event-log truncation. Parent validates capture identity before accepting
DOM, preserves source fallback with the precise capture reason, and
marks missing or malformed diagnostic arrays as incomplete. Legacy
fallback truncation markers may be ambiguous; never fabricate a full
historical event log. No additional outbound resource permissions.
The third-party scripts and favicon blocks remain evidence of incomplete
dependency coverage; no allowlist or blanket tracker exception added.

URL Inspector labels each source/DOM field as observed present, blank,
mixed, empty collection, or unavailable, and distinguishes same/different
observations from completeness. It shows blocked navigation targets as
attempts, not HTTP redirects. Site Explorer provides an on-demand sealed
snapshot render diagnostics panel and example navigation. The authenticated
read-only API reads the task DB (including imports) with a cooperative
five-second query budget and up to 50k HTML rows. Count unique affected
pages per recorded resource URL/type; retain at most 4,096 identities,
return at most 20 groups, disclose incomplete scans and identity limits.
Counts refer to recorded events, not all possible resource requests.
Partial-field matrix is restricted to saved partial DOM captures. No
snapshot migrations, network requests, new dependencies or changes to
rule IDs, PASS/FAIL/UNKNOWN semantics or complete-HTML predicate.

Remaining gates: release packaging and final functional/visual acceptance.
General unrestricted JS rendering and browser/Googlebot parity are not
implemented. Large durable 100k ingestion remains unmeasured.
