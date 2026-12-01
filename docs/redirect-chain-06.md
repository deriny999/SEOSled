# 0.6.0-dev.13 candidate — direct redirect-chain findings

2026-12-01. P2. Base a6c534a678bda53d1ca486da01703caa38027522 after PR #32; both Windows/Linux CI jobs passed (46722323705).

## Confirmed defect

An actual dev.12 durable List replay of three direct entries produced four saved redirect edges: A -> B -> A, C -> 404 and D -> an external destination. No HTML page linked to these entries. The legacy inbound-link report therefore contained zero redirect groups. The rule registry produced no FAIL for A/B and no redirect-specific finding for C. HTTP status checks alone mark 3xx as not applicable. This was a reporting/analysis coverage defect, not an infinite-request failure: the crawler deduplicated the loop and never fetched the external target.

## Corrected rule

Add `http.redirect_chain` (rule v1, registry v4; engine/application/UI dev.13). Evaluate every observed page redirect in both List and Spider scope, independent of incoming HTML anchors. Traverse only saved final HTTP evidence and page redirect edges. Confirmed cycles, invalid or ambiguous Location, and observed terminal 4xx/5xx yield FAIL. A chain ending in observed 2xx yields PASS for this rule; direct observed 2xx can also resolve a former chain finding. Unobserved targets, outside-origin scope, pending/denied targets, missing legacy Location evidence and terminal status outside the declared success/error classes remain UNKNOWN. Direct non-2xx/nonredirect responses are NOT_APPLICABLE to this redirect-specific rule; HTTP status and indexing rules remain independent.

The new projection memoizes a functional graph, counts every distinct observed redirect exactly, records the first saved target, terminal URL/status or cycle entry/length, and groups all cycle members and upstream feeders by a deterministic cycle representative. No full suffix chain is duplicated per source. The projection is linear in vertices and saved edges, apart from bounded URL parsing and serialization. This does not optimize the existing inbound-link chain report, whose long-chain output remains a separate P3 profiling target.

No transport, security, scheduler, network access or database schema changes. Registry and engine identities are versioned. Old artifacts remain immutable; the new rule can be calculated from existing complete saved HTTP observations without recrawling. UI labels clarify stored evidence and unknown results. No conclusion about search index or live response changes.

## Targeted verification

23 focused tests passed on native Windows/Python 3.14.7 (six new redirect tests, existing audit and findings/workspace tests). Actual direct List cases cover cycles, observed 404 terminal, external unknown, successful final 200 and historical rechecks. Independent non-memoized known-answer graph walk agrees on all 300 mixed nodes; 5000-node chain retains exact length and final code with compact evidence. Self-loop, upstream cycle entry, invalid/ambiguous/legacy Location, pending and scope-excluded targets are exercised. This is not a full production-site comparison.

## Durable stress fixture

`experiments/redirect_trap_matrix.py` runs two isolated disk SQLite fixtures using the actual crawl runner and exact known-answer responses. Finite redirect graph includes a thousand-hop chain, a 79-member cycle, 120 feeders, shared error targets, invalid and outside-scope redirects, and a robots-denied target. Pause at a bounded request budget, reopen with approved larger operational caps, verify original requests are not repeated and compare all outcomes/rule rows independently. Separate ever-growing query branches exercise page/discovery limits and preserved deferred queue across a cap increase. Distinct query order, repeated parameter order, empty query vs absent query and escaped path separator vs literal path are explicit controls. No network or live crawl. Verified results and native package acceptance follow.

Full sealed Vendure 2274-response comparison remains blocked at the authorized server-execution prerequisite; do not recollect or transfer the raw corpus. Actual hydrated browser comparison and representative production-site validation remain separate P2 gates.


## Verified durable matrix and native acceptance

Runtime commit fe6aa0d7f126f5ebe401777b1185e1f8f527e0d0. Final offline matrix completed in 126.50 s. Summary SHA-256 d42f95b7cb153ca72ee1ed0789b26b207cfa13262710199fc009f99084a5c122.

| Redirect fixture | Result |
|---|---:|
| Page tasks | 1236 |
| Observed redirect outcomes | 1233 |
| Initial and resumed fixture attempts | 100 + 1136 |
| Repeated requests | 0 |
| Missing discovered pages | 0 |
| Longest successful observed chain | 1000 |
| Cycle members / upstream feeders | 79 / 120 |
| Independent graph-outcome discrepancies | 0 |
| New rule PASS / FAIL / UNKNOWN / NOT_APPLICABLE | 1001 / 231 / 3 / 1 |
| Deferred / pending / leased | 0 / 0 / 0 |
| Expected failed invalid redirect / robots-skipped task | 1 / 1 |

Both database integrity and foreign-key checks passed. Queue exhausted but report complete=false because the intentionally invalid Location is a failed task. Initial fixture assertion incorrectly expected complete=true; fixed only that oracle, retained the failed run separately and repeated the full matrix in a new directory. The engine's incomplete-coverage semantics were not weakened.

| Unbounded URL fixture | First cap | Resumed cap |
|---|---:|---:|
| Page tasks | 80 | 240 |
| Deferred frontier | 60 | 60 |
| Lost discovery | false | false |
| Report complete | false | false |
| Unique fixture attempts including robots | 80 | 240 |

Eight distinct query/path identity controls passed. No duplicate requests; SQLite quick_check ok; zero FK errors. No live website requests. Redirect fixture elapsed 95.833 s, trap fixture elapsed 30.188 s.

Native Python 3.14.7 full suite: 427 discovered, 422 passed, five optional tests skipped (four Scrapy/mock sandbox contracts and TLS/SNI integration). The five skipped tests all passed in the existing separate complete optional environment. Compiled UI built successfully.

Clean data-free dev.13 ZIP SHA-256 35bafdb478aa8d72cc235773bbb2e52508fd2af879b2d3f339864212dc530bb4. Installed upgrade from accepted dev.12 package at f5f23ebf1cb49bc682a7da4601f533ce0ae1c2ca on actual Windows Python 3.14.7: previous artifacts/queue immutable, prior-engine execution blocked, new analysis/comparison and retained workflow, resumed new-engine crawl, all six exports, static/full/adaptive browser fixtures, launcher and security checks passed. All six redirect tests ran successfully against the installed package. Runtime/engine/app identity verified. No existing operator installation or workspace was overwritten. No new public release. PR #33 final integration requires exact-head CI.
