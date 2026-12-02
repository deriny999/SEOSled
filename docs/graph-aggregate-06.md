# Dev.23 — bounded exact Graph Studio aggregation

Application-only development candidate 0.6.0-dev.23; crawl/analysis
engine remains 0.6.0-dev.22. PR #51 merged at b8b60bdfedd248b9a9683ab6261d98d324a45153;
exact-head CI 46926867169 and integrated main CI 46931244365 succeeded.
The complete local WooCommerce product population gate is accepted;
broader authorized live-site P2 coverage is still open.

## Decision and contract

Add an explicit opt-in "all relations of selected URLs" mode, not a
replacement of the existing fast prefix projection. API parameter
aggregation=sample (default) or full. Selection is still the bounded
ordered page-task prefix, including the existing 64 MiB retained
address-string estimate, node budgets and top-18-plus-remainder
cluster grouping. Counts concern saved internal relation occurrences,
not a claim of full site discovery, links from unrecorded pages or
distinct-link counts. Destination membership restricted to selected
page tasks. Support link, static_link, canonical, redirect.

Full mode requires the existing pinned query-only SQLite transaction.
COUNT at most 1,000,001 eligible rows before GROUP BY. Aggregate the
same relation and source predicate, joining destinations by exact
stored URL and page kind, inside the same read snapshot. Reconcile
total/outside/cluster-pair counts. No inferred missing edges.
SQLite progress handler and one 15-second monotonic deadline cover
page selection, preflight and grouping. A process-local nonblocking
single slot bounds concurrent full aggregations; release the slot and
progress handler on success or exception. At the row or time cap,
return a clear error, never a successful truncated exact projection.
No DB migrations, write permissions, durability, network or engine
identity changes. The row cap limits matched occurrences, not SQLite
VM steps or total process RSS; the deadline also covers sparse scans.
The one-slot bound is per application process, not global across
independent installations. Imported snapshots without edge tables
retain unavailable status.

UI: accessible mode selector, responsive filter grid, full/fast
coverage text, mode-specific occurrence threshold, explicit advice
to reduce the URL sample or return to fast mode on error. Keep
the existing graph/cluster navigation and read-only API auth boundary.

## Validation

The prior SQL feasibility experiment is documented in
woocommerce-full-catalogue-1.0.md. New production function compared
against independently streamed source/destination memberships on two
completed databases. 12 configurations per database: six link
selection/depth combinations and two depths each for canonical,
redirect and static_link. All 24 exact projections match. Zero
redirect/static_link occurrences on the two static corpora are empty
observations, not positive coverage of those relation families;
synthetic tests explicitly include both.

| Dataset / depth 2 / limit 10000 | Fast prefix | Full |
|---|---:|---:|
| Samsung 2030 saved pages | 50000 | 642097 |
| Samsung targets outside recorded page sample | 42705 | 539775 |
| Samsung cluster pairs (full) | — | 153 |
| WooCommerce 1050 products | 43260 | 43260 |
| WooCommerce targets outside selected population | 31092 | 31092 |
| WooCommerce cluster pairs (full) | — | 81 |

Full Samsung query median of three trials 0.656507 s at depth 2,
0.705335 s at depth 1. WooCommerce corresponding medians 0.045336
and 0.044284 s. These are local read-only query measurements, not
site crawl speed. Exact mode provides coverage rather than claiming
speed over the intentionally smaller fast projection. All independent
counts, cluster pairs and truncation flags reconcile.

Receipt SHA256:
- Samsung: 176476d8bdbb8c51b706387a4ce3c823e796ba14caed4868e0e352e438467be7
- WooCommerce: cd581149443ae96b67aeef797f7988e89647e5e7ee8e43eb21333a91ca2f22e7

Seven new graph contracts plus four existing graph tests passed on
Python 3.11.9 and 3.14.7. Include real WAL pinned snapshot vs concurrent
writer, repeated target occurrences, source/page boundary, all four
relations, absent edge table, cap/deadline/slot cleanup. Extended
actual FastAPI authorization, invalid mode, over-cap rejection and
successful fallback passed. TypeScript/Vite build passed. Initial
native Chromium integration failed to find the newly added exact
accessible label; explicit aria-label resolves it, no test timeouts
changed. Full browser workflow including full-mode success, simulated
cap rejection, absence of misleading graph, prefix recovery, full
mode retry and existing keyboard/URL navigation passed on 3.14.7.

Clean native package for 47d0486398db5ed6f9250a8181da44e0760e057f
(63 files; SHA256 4ab0c2c2b8669e011521fa819e7e4878c0505ca295fba9123f146c8dd254f067),
same-engine upgrade and all 13 installed graph/API/browser tests passed.
Exact-head Windows/Linux CI 46943554376 and integrated main CI
46945402953 passed via explicit unchanged workflow dispatch because
automatic runs were not visible. PR #52 merged at bbcce5b. See
shared-html-events-06.md for the subsequent parser candidate. No public release or
operator installation changes. Next P3: shared HTML event extraction
prototype, full resource/rendered observation parity and independent
corpus validation before changing runtime parsing.
