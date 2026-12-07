# P3 - consolidated large read paths and release preflight (Dev.35)

Accepted Dev.34 / engine Dev.29, PR #116 integrated 16329c0.
Both CI and actual isolated Windows install/upgrade passed.
No release or operator installation replacement.

## Complete large historical read investigation

Same sealed synthetic 100000-page historical workspace, original
3383294 rule rows, 196945 FAIL. Read only. First Dev.34 run
accepted eight operations including SEO Health, issue overview,
and first/next FAIL, link.target and UNKNOWN result pages.
The independent random-read URL reference then exceeded its
120 s research budget; preserve the stopped receipt. Continue
only the remaining operations using one sequential independent
table scan (29.742 s), no repeated accepted eight operations.
All rows, 7364 groups, two URL matches and absent-search
population reconciled. Ten more operations accepted, including
two page-detail reads, absent page, unknown-target review (empty
population, not positive unknown-target evidence), and all six
actual authenticated loopback API report downloads with exact
source byte/hash equality. Unauthenticated/cross-origin and
private index download denied. CSV 133991830 bytes.
Four native operations reached the unchanged 5 s read budget:
FAIL positive URL substring, FAIL absent substring, all-status
absent substring, unfiltered first group page. No false empty
or truncated successful result. The original DB, catalog,
snapshot, analysis index and report hashes were unchanged.

## Measured research

Copied only the immutable 2411413504-byte finding index into
scratch; source checksum verified, no operator data modified.
The independent sequential reference on this copy passed.
For unfiltered groups, existing covering result_group index
selects the first limit+1 distinct group IDs, then aggregates
all FAIL rows of those groups. Both first and next page match
the reference (about 11 ms median); no new group index.

For substring search, a covering index on
(status,id,url,target,rule_id,severity,group_id) allows bounded
ID selection without loading large JSON payloads for every row.
Actual prototype build 11.594 s, 703721472 additional bytes
(29.18% of original index size). First/warm measured queries
for FAIL positive/absent and all-status absent passed exact
references, approximately 59 ms and 0.99 s respectively.
This is a deliberate analysis-time/disk-space tradeoff. Retain
existing immutable older indices without automatic migration,
rewrite or additional storage. New analysis construction includes
the covering index; existing index search keeps the old exact
bounded path. Historical analysis with another engine can be
reanalyzed from the sealed snapshot, without a new crawl.
For same-engine ready indexes, no automatic reanalysis or forced
duplicate analysis is introduced. The historical legacy search
performance limitation is explicitly retained.

## Dev.35 application implementation and actual verification

One candidate includes both search and group changes. Select IDs
in one materialized CTE before fetching full evidence/workflow;
keep all filters, including workflow state before LIMIT. Validate
internal index presence/shape. Legacy index fallback unchanged.
Unfiltered groups only use the optimized distinct-group selection;
filtered rule/category group semantics retain the old query.
No schema version, findings identity, SEO calculation, crawler,
network-policy, timeout or engine change. New indexes remain
built atomically as part of the existing derived index publication.

Actual candidate function read test on the scratch indexed copy
and original immutable legacy group index, independent sequential
scan of all 3383294 rows. Ten configurations, three repeats each,
all exact ID/order/page-boundary and group-count comparisons pass.

| Operation | Median seconds | Max seconds | Returned rows |
| --- | ---: | ---: | ---: |
| fail_url | 0.058256 | 0.135883 | 2 |
| all_url | 0.976411 | 1.677571 | 34 |
| fail_broad | 0.003236 | 0.168680 | 100 |
| fail_broad_next | 0.003206 | 0.233731 | 100 |
| all_broad | 0.904424 | 0.907724 | 100 |
| all_broad_next | 0.900637 | 0.918400 | 100 |
| fail_absent | 0.058377 | 0.059181 | 0 |
| all_absent | 0.979235 | 0.989749 | 0 |
| legacy_original_groups | 0.015157 | 1.149315 | 100 |
| legacy_original_groups_next | 0.014845 | 0.833613 | 100 |

The original/scratch/catalog hashes are unchanged across the
candidate measurements. These are local read-function measurements,
not a universal cold-cache or browser latency guarantee.
Actual ordinary FAIL first/next, all-status first/next, positives
and negatives passed on indexed copy; actual group first/next on
the original old index passed without a new index. Large workflow
filter and filtered groups still subject to bounded query.
Small real workspace tests cover those filters, pagination,
legacy compatibility, stale rule versions and workflow decisions.
32 executed test cases passed (29 distinct, three imported
overview tests repeated by unittest discovery). No skipped failure.

## Evidence and remaining gates
- analytics100k-dev34-complete.json: 3312dcea9ade659919327e86d82879bc5e7e111cb9faa95311be37a3e5b98e0f
- analytics-dev34-continuation.json: e13f8784b4715682c523e75a3c22147bb76425a399a784f6d25e76834212f4a0
- search-group-prototype.json: f977cd5669815d7f60843f1cff3ec629c809a098e381535b140c927d3261dbbe
- dev35-large-read-native.json: 3c093692c0518c3a4fdecb53e847e857a711a8802fc7bc7bb69f4eeb234a0ebb

Reproduction scripts under experiments/p3_* and the new
large-read review scripts use the isolated accepted historical
workspace. Raw captures, large scratch DB, receipts and machine
paths remain local. The combined release platform preflight
workflow verifies actual clean Linux/macOS packages and
installed runtime, backup/restore and launcher on the exact
candidate head. It is not platform acceptance until executed
successfully. Windows package, same-engine and older published
cross-engine upgrade acceptance required; stable publication
remains gated by P2, P3 limitations, P4, and explicit platform
scope. Keep the historical intermittent browser timeout risk.

## Final platform acceptance (2026-12-07)

PR #117 integrated 1c22f8fd7e66cc1d8c415e36c52ad89dcef6ed7c.
Exact head 8bc1ffdebb9ba27eb1e7296d4ca0da47d0de5134,
core CI 47857782188 and platform preflight 47857782182 PASS.
Native Windows package 01f433b passed three upgrade paths
(Dev.34, Dev.28, public RC05), runtime/restore/launcher. Current
head archive 5dfe13469b389a67e3ccd2cbdbf70875568a45dccb8a816cbf927958450a7ad9
has all 63 packaged files byte-identical to the accepted package.
Actual installed ten large-read cases and four fresh/restored
index checks PASS; original/copy/catalog unchanged. Receipt
e80aa562cb70043cd6c64d56e4502a39371789d1bc396d413496ad99d0c8e181.
Both non-Windows probes reproduce missing headless shell in
--no-shell install. Standard installation resolves it on Ubuntu
22.04.5 and macOS 26 ARM64; protected launch, runtime, six exports,
backup/restore and launcher pass. Ubuntu latest (26.04.1) still
fails sandbox launch after complete browser install. No security
relaxation. See [release readiness](release-readiness-1.0.md).
