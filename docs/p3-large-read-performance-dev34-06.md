# P3 - large frozen read performance and findings overview candidate

Base PR #115 integrated 9b14cfba7d1fa3d8039d39af35f30822a0feb0dc,
exact-head Windows/Linux CI 47819487360 and integrated main CI
47821941397 PASS. App Dev.33 / engine Dev.29 installed baseline.
Application-only candidate Dev.34, engine stays Dev.29.

## Historical browser risk

The earlier integrated Dev.33 CI 47818720781 attempt 1 failed
Windows job 146627424645, a different actual browser test
test_blocked_resource_diagnostic_does_not_hide_javascript_errors,
returning browser_timeout from the one-shot diagnostic worker.
Linux passed. Unlike the older traced launch failure, this
failure has no phase trace; do not assert the same root cause.
One unchanged rerun of the failed job passed; preserve the
original failed attempt. PR #115 exact-head and main CI passed.
No test skip, timeout increase, browser security or runtime
workaround; residual intermittent browser-launch/diagnostic
reliability risk remains monitored.

## Current installed graph and explorer

Read only the existing accepted synthetic durable 100k database
(100000 page tasks, 286350 edge records) and actual saved Samsung
2030-page corpus (791738 edge records across relation families).
Source database/WAL SHA-256 unchanged. Historical fixtures are
not new crawls, and historical analysis remains historical.
Independently derive clusters and stream original occurrence
positions, compare all cluster counts, examples, pair counts,
outside-population occurrences and truncation flags. 18 graph
configurations on the synthetic source, 14 on Samsung; three
native repetitions per configuration (96 executions); all
projections exact. Positive redirect on synthetic, canonical
on Samsung. Empty relation populations are not positive evidence.

| Corpus | Mode/depth | Pages | Link occurrences | Outside selected | Median seconds |
| --- | --- | ---: | ---: | ---: | ---: |
| durable100k | sample/2 | 100000 | 191647 | 0 | 0.793839 |
| durable100k | full/2 | 100000 | 191647 | 0 | 0.989831 |
| samsung2030 | sample/2 | 2030 | 50000 | 42705 | 0.079963 |
| samsung2030 | full/2 | 2030 | 642097 | 539775 | 0.669785 |

All 12 URL explorer filter/sort/first+next cases and six
neighborhood selections match independent page/occurrence
references (per corpus six explorer and three neighborhood).
Both full graph edge-cap rejection and recovery controls pass.
No changed thresholds. All timings are current local read-only
query processing, not API round trips, browser latency, or
crawl throughput. Peak process working sets include independent
references, not native-only memory measurements.

durable100k process peak RSS 99143680 bytes.
- first: median 0.009570 s, max 0.013861 s, next median 0.012003 s.
- http404: median 0.130904 s, max 0.135070 s, next median 0.101528 s.
- url_exact_substring: median 0.133784 s, max 0.137830 s.
- url_absent: median 0.131285 s, max 0.136841 s.
- url_sort_desc: median 0.000924 s, max 0.001211 s, next median 0.000947 s.
- http_sort_asc: median 0.110015 s, max 0.112599 s, next median 0.114946 s.
- neighbor_first: median 0.003495 s, max 0.003523 s.
- neighbor_middle: median 0.000069 s, max 0.000166 s.
- neighbor_last: median 0.000061 s, max 0.000124 s.

samsung2030 process peak RSS 42414080 bytes.
- first: median 0.015420 s, max 0.016195 s, next median 0.013794 s.
- http404: median 0.003893 s, max 0.004136 s.
- url_exact_substring: median 0.004486 s, max 0.004621 s.
- url_absent: median 0.004463 s, max 0.004544 s.
- url_sort_desc: median 0.014507 s, max 0.014679 s, next median 0.015077 s.
- http_sort_asc: median 0.019657 s, max 0.020322 s, next median 0.018587 s.
- neighbor_first: median 0.000332 s, max 0.000659 s.
- neighbor_middle: median 0.000319 s, max 0.000457 s.
- neighbor_last: median 0.000367 s, max 0.000479 s.

Graph/explorer receipts:
- durable100k 6e0490c095e079da1e8e9c0c40b924d90ec95be793d8ec3cdf6d9a259f700784
- Samsung 2e74e8b832788e790591b3d5807d63db267ea48697f3b5bd172c20737ddb5829

Retain current graph and explorer implementation. No new graph
engine, database technology, or index rewrite justified here.

## Measured findings overview problem

Original historical analysis: 100000 indexed pages, 3383294
rule-result rows, 196945 FAIL. Current Dev.33 native read test
validates stored rule populations, HTTP denominator and SEO
Health (median 0.538383 s, max
3.903159 s), then the issue-overview query
exceeds the production five-second local read budget.
Original test stops there, source bytes unchanged. Remaining
finding-search/group/page-detail/export-retrieval cases in that
harness are not claimed as passed.
Stopped receipt a41af667298d5959b3ee38c4560cc88ed52a6de4733d0cadb6d74224b984e8d3.

Actual read-only EXPLAIN: result_status_rule index scans all FAIL
rows, table lookups for severity and rule version, left join
workflow and GROUP BY temporary B-tree. Native-like baseline
interrupted at 5.450746 s and simple severity count at 6.725588 s
under observed I/O. This is not solely a join bottleneck: both
query shapes read row data not covered by the existing index.
No new persistent index or relaxed query budget.

Independent bounded sequential table scan in separate research
oracle: high 100258, medium 992, low 3055, info 92640, matches
published/index metadata exactly (24.442464 s). The oracle's
30 s research-only ceiling is not a production change. Warm
baseline SQL subsequently completed in 1.644897 s. Prototype
validates saved index identity, source and published summary,
then starts with all FAIL severity counts as open and applies
only current matching non-open decisions. Exact current site,
finding ID, rule version and FAIL status; read transaction.
On unchanged historical index and original empty workflow,
five prototype repeats median 0.000068 s. Separate scratch
workflow with eight synthetic decisions (three effective,
explicit open, stale rule, wrong site, PASS, absent) gives
196942 open, one each in progress/accepted/excluded,
median 0.000083 s. Inconsistent summary is rejected by prototype.
All original hashes unchanged, receipt dd43e3f65187739870660b1453b075ed552855668fcadd45cbf411966d7aaf02.

## Application candidate

Change only findings_store.issue_overview: use the already
published immutable index summary when source hash, ruleset
identity, published summary and nonnegative exact severity
partition agree. Open a single read transaction; overlay sparse
matching decisions. Keep old exact bounded row query as fallback
for missing, malformed, legacy or inconsistent aggregate
metadata; do not substitute zero counts. Nonmatching workflow
decisions remain ignored. Guard impossible negative/open
counts, preserve existing response and 5 s query budget.
No schema or finding/analysis identity change. The app version
increments independently.

Actual candidate function (compiled source not installed Dev.34)
tested on the same historical index: full native call includes
catalog lookups and metadata validation, five repetitions each.
Original empty workflow median 0.003127 s;
scratch decisions median 0.003010 s.
Exact same results as independently verified prototype; legacy
full-row path explicitly forbidden in the measured fast-path
test. Source index/catalog hashes unchanged.
Receipt a62959564571c7c85e0833c775dbbc2c9ba0aa364ff2cbf80ab2cceb839a42b2.
Do not compare prototype SQL-only timing to end-user browser
latency, or infer a uniform speedup for dense workflow tables.
A genuine dense workflow overlay still has the existing
bounded-query behavior.

26 related native tests PASS (three new overview contracts,
four SEO Health tests and workspace integration). New actual
fixture tests compare old exact/faster results, real workflow,
stale rule versions and legacy/inconsistent metadata fallback.
Initial Windows test cleanup failed because the temporary
sqlite3 connection was not explicitly closed; corrected the
test fixture connection lifecycle, reran all 26 successfully.
No production patch for that test cleanup issue.

Research reproductions are the three experiments/p3_* review
scripts (module invocation from checkout; isolated source
and fresh output). Exact-head Windows/Linux CI, clean package
and isolated same-engine upgrade remain required before
integration. Remaining large finding/search/groups and
historical export retrieval are not yet accepted. P2 real
permitted filtered merchant gate remains open. No operator
installation or stable-release change.

## Final native Dev.34 acceptance

PR #116 integrated 16329c0faed12fa0b9e9de831bd12bc6904f0a4a.
Exact-head CI 47823716161 and integrated main CI 47848159710
passed Windows/Linux. Clean installed archive 05ccd06ce2c317804f060a66f0f06a188e937aa2c02447166969e2ad1467f218.
Same-engine upgrade preserved original snapshots, analyses,
comparison and workflow; paused job resumed and three queued
jobs finished. Fresh static and JavaScript fixture, six exports,
launcher and local API safety checks passed. Installed large
overview results matched the independent prototype; median
3.037 ms with the original workflow, 3.106 ms with scratch
decisions. Installed receipt d5838c9cfa45fce033dc1a5f00713315a81a0d245956f40497d724bd6b56b0f3.
See [completed large read investigation and Dev.35 candidate](p3-large-search-groups-dev35-06.md).
