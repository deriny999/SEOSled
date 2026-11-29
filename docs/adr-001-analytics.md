# ADR-001: optional columnar analytics

Status: retain SQLite as the production backend. DuckDB remains an experimental
candidate; do not include Polars in the production dependencies at this stage.

## Reproduced experiment

Use experiments/analytics_bench.py, which generates a deterministic SQLite fixture
for two synthetic snapshots with 33 rule identities per page. It compares rollups
and exact SHA-256 of sorted change identities against indexed SQLite and independently
tests the five-state semantics. A missing observation is not a PASS.

Test environment: Windows x64, Ryzen 5 7600X (6 cores / 12 logical processors),
Python 3.11.15, SQLite 3.53.1, DuckDB 2.0.1, Polars 2.2.0. Each engine runs in a
separate child process; DuckDB and Polars limited to two execution threads.
Five repetitions at each scale, reported median and max (nearest-rank p95 with
only five samples). These are synthetic rollups and joins, not full SEO analyses.

| Pages | Rows across snapshots | Backend | Median seconds | p95 seconds | Peak RSS MiB | Prepare seconds |
|---:|---:|---|---:|---:|---:|---:|
| 1000 | 64565 | SQLite | .0304 | .0310 | 26.0 | .0010 |
| 1000 | 64565 | DuckDB | .0198 | .0235 | 65.4 | .1202 |
| 1000 | 64565 | Polars | .0197 | .0238 | 92.9 | .1789 |
| 10000 | 645652 | SQLite | .3051 | .3553 | 26.2 | .0009 |
| 10000 | 645652 | DuckDB | .1532 | .1703 | 136.8 | .2072 |
| 10000 | 645652 | Polars | .1562 | .1605 | 286.0 | .1928 |
| 100000 | 6456522 | SQLite | 3.0265 | 3.1534 | 26.0 | .0009 |
| 100000 | 6456522 | DuckDB | 1.4033 | 1.4354 | 824.2 | 1.0188 |
| 100000 | 6456522 | Polars | 1.4053 | 1.4206 | 898.4 | .1694 |

Result parity exact for all three scales. SQLite fixture sizes: 5,931,008;
61,120,512; 621,445,120 bytes. CSV conversion sizes: 3,197,528; 33,265,865;
345,570,617 bytes, conversion time: .0755, .8141, 8.1717 seconds.

SQLite uses the indexed on-disk fixture. DuckDB builds an in-memory table
from the CSV; Polars lazily scans CSV and collects the queries. Their preparation
and import costs differ; the query medians do not represent equivalent total
end-to-end operation costs. Peak RSS is process memory, not OS filesystem cache.
The fastest query is not sufficient to justify a mandatory dependency, a duplicated
store or a migration.

At 100k pages the alternative query paths are approximately 2.16x faster but
consume substantially more process RAM. One-shot conversion overhead dominates.
Further evaluation should use versioned derived data, realistic read-only
workloads and repeated queries, plus packaging and memory-budget tests.
The raw experimental logs remain local; no real crawl input was used.

## Rendering evidence and Nexus increment

Separate observed HTTP source fields, captured isolated DOM fields, dependency
coverage and browser capture diagnostics. A captured DOM can still be partial.
Maintain the conservative existing rules; never upgrade a partial observation to
complete merely because a blocked dependency appears decorative. A changed
document URL must remain fallback and report the reason separately from an empty
document or size bound. URL Inspector is a read-only projection for current and
legacy task observations; do not rewrite sealed snapshots. Source/DOM field
differences are descriptive facts, not automatic proof of a site fault.

This increment is versioned 0.3.0-dev.1 so that future analysis versions are not
confused with RC2. The new async scheduler, browser pool, and any native
accelerator are not implemented by this ADR. No release or default backend change.
