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

`experiments/redirect_trap_matrix.py` runs two isolated disk SQLite fixtures using the actual crawl runner and exact known-answer responses. Finite redirect graph includes a thousand-hop chain, a 79-member cycle, 120 feeders, shared error targets, invalid and outside-scope redirects, and a robots-denied target. Pause at a bounded request budget, reopen with approved larger operational caps, verify original requests are not repeated and compare all outcomes/rule rows independently. Separate ever-growing query branches exercise page/discovery limits and preserved deferred queue across a cap increase. Distinct query order, repeated parameter order, empty query vs absent query and escaped path separator vs literal path are explicit controls. No network or live crawl. Results and native/CI acceptance to be appended after verification.

Full sealed Vendure 2274-response comparison remains blocked at the authorized server-execution prerequisite; do not recollect or transfer the raw corpus. Actual hydrated browser comparison and representative production-site validation remain separate P2 gates.
