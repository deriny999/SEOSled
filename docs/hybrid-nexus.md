# SEOSled 0.3 — Hybrid Engine / Nexus: implementation contract

Status: local development proposal, not a released architecture. The RC2 worktree and
operator workspace remain independent. All tests in this branch use synthetic fixtures.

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
- The currently running RC acceptance test must not load this branch's code or DB.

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
