# P3 preparation — measured shared-database lane scaling

2026-12-02. Runtime 0.6.0-dev.13, experiment started from accepted main 3a72b6bd1b4bf0f8676f177b692853b27a02aef2. The preceding render profiling PR #37 was independently accepted at a5edcfaa35ab0f40eb610f1645ce572d3d031c45 after Windows/Linux CI 46754214117. No production runtime policy or default change.

## Method and scope

Use experiments/vendure_concurrency_review.py, native Windows Python 3.14.7 on the operator's 12-logical-CPU, approximately 67.8 GB RAM machine. Cases run sequentially, each in its own fresh SQLite database, with the production serial or concurrent runner and one SQLite owner per invocation. Supported lane counts: 1/2/4/8 for static HTML, 1/2 for isolated JavaScript. Do not bypass the browser-lane cap. Identical saved source responses and captured assets, synthetic robots 404 for offline fixture only, exact local-origin whitelist and no actual network. Configured request interval 5 ms; this is a local fixture setting, not a recommendation for public sites. JavaScript uses the original 1.2 s wait and normal sandboxed browser policy.

The JS input is the verified ten-route pilot and its independent reference; 59 typed public assets from manifest 2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be. Static input is the exact 200-route subset with manifest 2c66929fe4e4b8d4a7ce7c1d4990e89e20214d8defe181560176c526c7a53b4e, all ten route kinds and both locales. Preserve raw body hashes. Recompute page observation projections (excluding transport timing/fetch provenance), render evidence, link and dependency multisets, and professional finding states. Rendering decisions/partial coverage remain explicit. Validate completed tasks, exact fixture request accounting, no unfinished dependency reservations, SQLite quick_check and foreign keys.

Sample host-wide available physical memory every 250 ms. This is not process-tree RSS, and other system activity, prior allocations and allocator retention influence it. Parent CPU includes the Python process but not Chromium children. Each duration is a single sequential trial, not a statistical speed benchmark or public-site throughput promise. No cache in the fixture fetcher; prior cache evidence is a separate experiment.

## Native JavaScript results

| Metric | One lane | Two lanes |
|---|---:|---:|
| Pages | 10 | 10 |
| Elapsed s | 61.791332 | 39.127384 |
| Pages/s | 0.161835 | 0.255575 |
| Parent CPU s | 1.0625 | 1.109375 |
| Maximum sampled host available-memory drop bytes | 360951808 | 819503104 |
| Requests incl. synthetic robots | 261 | 261 |
| Asset observations | 250 | 250 |
| Independent field-family matches | 60/60 | 60/60 |
| Partial DOMs | 10 | 10 |

Two lanes delivered 1.58x throughput, 36.7% less elapsed time in this trial. Identical page, render, link, dependency and rule projections, SHA-256 92004ffaf871003c756a4cf6feee2438b29546ab7d30b87712f662e6cb30e1f3. Valid DBs and zero foreign-key errors; no unfinished reservations. All ten DOM observations remain partial in both modes. Summary SHA-256 79adbd7152a1b057b68005564e620d9929e95eee7e8cc11d801f0aad52600a59. Do not infer unrestricted hydration or general speedup.

## Static HTML: no added fixture delay

| Lanes | Elapsed s | Pages/s | Parent CPU s |
|---:|---:|---:|---:|
| 1 | 21.898296 | 9.133131 | 4.968750 |
| 2 | 14.474122 | 13.817764 | 4.984375 |
| 4 | 14.819658 | 13.495588 | 5.015625 |
| 8 | 14.531541 | 13.763165 | 5.171875 |

Each case: all 200 pages, 201 fixture requests, complete=true, no duplicate page requests, no unfinished reservations, integrity ok, zero FK errors. Exact common observation/link/rule projection digest 410452e1f20a2da3e732de6ca05f9faf7ae3e4b15135d09b255f9ed22295b0a9. No extra parsing or SEO discrepancy. Summary SHA-256 3a08e7fbaf08187aa3e2732d6cb238b989aea5ea1acd2cbc0e7ecbffa5ec622f. Entire initial JS/static command exit 0.

Two lanes yielded 33.9% less elapsed time than serial; four/eight did not materially improve on two for this zero-added-delay workload. Observed host available-memory drops (bytes): 1379713024, 489140224, 103522304, 78180352. These non-monotone figures demonstrate why host-wide measurements should not be used as precise lane memory costs or to infer that eight lanes require less browser memory. Retain the measurement scope.

Two fast evidence-projection/lane-contract tests pass natively. Raw snapshots, databases and machine-specific paths remain outside Git.


## Static HTML: added deterministic 50 ms fixture delay

Identical 200-route inputs, 5 ms configured reservation interval, unchanged database and parser. Sequential 1/2/4/8 runs, an artificial sleep of 50 ms for each fixture response (including robots), not measured real network latency.

| Lanes | Elapsed s | Pages/s | Parent CPU s |
|---:|---:|---:|---:|
| 1 | 32.198984 | 6.211376 | 5.046875 |
| 2 | 13.795160 | 14.497838 | 4.953125 |
| 4 | 13.817111 | 14.474806 | 4.812500 |
| 8 | 13.687008 | 14.612398 | 4.906250 |

All 200 pages and 201 fixture requests in every case, no duplicate page requests or unfinished reservations, valid SQLite and zero FK violations. Same complete page/render/link/dependency/rule projection digest as all four zero-delay runs, 410452e1f20a2da3e732de6ca05f9faf7ae3e4b15135d09b255f9ed22295b0a9. Summary SHA-256 49727db4d79a303bf47a808c10a0299294600e51c969f86d41b49631356305ed. Command exit 0. Parent CPU and wall durations are independently measured; do not add the artificial delay to concurrent wall time or infer a realistic server response distribution. Minor timing variations between the zero-delay and delayed parallel trials preclude precision ranking of 2/4/8.

## Engineering conclusion

On the tested machine, two supported lanes yielded a substantial improvement for both modes. Static 50 ms fixture case: about 2.33x throughput versus one lane, but only about 0.8% further time reduction from two to eight. The plateau is consistent with serial owner-side work and storage/coordination costs; this experiment does not prove the exact causal share. It supports profiling that owner path rather than raising lane limits or changing languages on speculation. Retain the 2-lane JS limit, configured wait semantics, public response reuse restrictions, reservation-before-fetch durability and origin/robots pacing. No global default changed. The tested 5 ms fixture interval is not suitable as a public crawling recommendation.

Next: measure owner-side transaction costs (including prepared observation work and durable render dependency reservation/completion) and evaluate safe consolidation only where pre-fetch persistence, outage gates, leases and crash recovery remain equivalent. Recheck affected results and installed acceptance before promoting a runtime optimization. P2 representative authorized production-site comparisons, remaining coverage limitations, P3 UX and P4 release remain open.
