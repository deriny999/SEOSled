# P3 — cumulative installed-engine performance, dev.22 to dev.26

2026-12-03. Runtime unchanged in this research change. Application and
engine dev.26 accepted at 1bac184be079f6085793a4c3ab55cd136d5bcca4
(PR #56). Exact-head CI 46996563300 and integrated main CI 46997297681
passed Windows/Linux. Clean native cross-engine upgrade and installed
tests accepted; see shared-resource-events-06.md.

## Method and scope

Compare actual clean installed engines, not the experimental
monkeypatched parsing branches:

- dev.22 exact package runtime bd31304a59dfefc88a3be7a96a1ac7ed42ae398d;
- dev.26 exact package runtime 1179abd4f6d6c68640548ffca7c8648d37537e63.

Both Python 3.14.7 on the same Windows host. Validate installation
manifest identity and module locations before each trial. Prepare
a fixed sealed fixture manifest with hashes of every body. Samsung:
93 deterministic category/layout/size-stratified documents from
the 2,030 normalized retrieval captures. WooCommerce: 128 actual
previously captured synthetic-shop product responses, 112 simple and
16 variable spread over product sequence. 221 distinct page inputs,
166,323,572 HTML bytes. No requests to the original sites or even
the live local shop during the benchmark.

Actual serial List scheduler, fresh durable SQLite database and
fresh child process per trial, ABBA order dev.22/dev.26/dev.26/dev.22
for each corpus. Resources enabled, existing 4 MiB document option,
maximum 128 asset tasks, no artificial request delay. Samsung uses
production HttpTransport with MockTransport and synthetic DNS, strict
authority/path verification. WooCommerce uses a sealed-response
adapter for its loopback URL population, not a production private-IP
exemption. Both use synthetic robots and asset 404 responses, so the
experiment is a fixed scheduling/parsing/persistence workload rather
than an actual resource acquisition or full public site crawl.
Time only run_crawl, including its durable transactions, excluding
fixture staging, DB construction and final evidence comparison.

## Results

| Corpus | Dev.22 trials s | Dev.26 trials s | Dev.22 median s | Dev.26 median s | Reduction |
|---|---|---|---:|---:|---:|
| Samsung (93 pages) | 51.842406 / 56.764953 | 41.726544 / 38.538642 | 54.303680 | 40.132593 | 26.10% |
| WooCommerce (128 pages) | 15.882716 / 14.449229 | 15.869479 / 13.142787 | 15.165973 | 14.506133 | 4.35% |

Samsung process CPU median 36.843750 -> 23.757813 s (35.52% less);
WooCommerce 5.312500 -> 4.437500 s (16.47% less). Small sample
of two trials per version, not a statistical guarantee. The Samsung
wall-time intervals do not overlap; WooCommerce intervals overlap,
so its smaller wall-time gain is not strong evidence of consistent
throughput improvement. SQLite and OS timing variability remain
material. Do not extrapolate these figures to real network latency,
JavaScript-heavy pages, other profiles or general hardware.

All eight completed trials retain identical complete evidence
within each corpus: task observations, ordered references and
contexts, counts, coverage, completion, attempt records, deferred
inventory and exact request multiset. Exclude only fetch observed_at
and request timing measurements. Every database passes quick_check
and foreign_key_check. Zero failed/pending/leased/deferred tasks.

| Per trial | Samsung | WooCommerce |
|---|---:|---:|
| Page tasks | 93 | 128 |
| Robots tasks | 1 | 1 |
| Asset tasks (synthetic 404) | 93 | 45 |
| Total fixture invocations | 187 | 174 |
| Link occurrences | 36,409 | 5,536 |
| Resource occurrences | 8,130 | 7,744 |
| Canonical occurrences | 93 | 128 |

884 page processing instances and 1,444 fixture invocations across
eight trials. Full 221-page comparison preserves 58,040 reference
occurrences per combined population. Report completeness refers
only to the declared sealed List scope. A done asset with HTTP 404
is not an assertion that the underlying resource is available.

Fixture manifest SHA256
2693dcfd62b8c2638b03cf8017d22faf7b0dc52d171c909ea0ec5a25d73aa452.
Summary SHA256
b5e7d66b170d02fe5a25b130952bf2101911cac751e610bf2f0a92c3bebb96f1.
Samsung complete evidence SHA256
7427699f82647edb83105f6c1a33c83d9d8ce3aae40f0e4b0356fdc936492925;
WooCommerce a5eebdee8d49b46c6e20a19fbbe93b2bdba826aa722a0bf2d8d2dca52f487712.
Raw bodies, individual receipts and DBs remain private.

## Decision and remaining release work

The cumulative resource-enabled static pipeline gain is established
for the tested larger-document Samsung workload, without loss of
saved evidence. Retain the accepted optimizations, current concurrency
defaults and SQLite durability. No need to introduce an additional
language, engine or resource cache merely on speculation.

Reproduction: experiments/cumulative_crawl_bench.py --root <private
fixture root> --old-install <accepted dev.22> --new-install <accepted
dev.26> --output <fresh directory>. Requires pinned fixture inventories
and accepted Windows installations, Python 3.14.7. No live acquisition.

Next P3: practical UX/keyboard accessibility and targeted hosted
browser-timeout diagnosis (intermittent failure remains disclosed).
Do not claim stable 1.0 until the remaining P2 representative
authorized public-site gate and P4 acceptance criteria are resolved.
No public release or user installation change.
