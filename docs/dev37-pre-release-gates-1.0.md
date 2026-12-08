# Dev.37 - consolidated pre-release gate evidence

2026-12-07. Accepted app 0.6.0-dev.37 / engine 0.6.0-dev.29.
PR #121 integrated 14eadfb269da37ecd68621f78af5ee2ca5ec1988.
PR #122 integrated ad0323d6bdc185ca83aab5873c2dde060d39ea9a.
Public distribution remains 0.5.0-rc.1. No operator installation changed.

## P2: real marketplace category/pagination source scope

Kurodyne terms section 5 permits bounded public automated access
subject to robots and access limits (https://kurodyne.com/terms);
section 6 limits content reuse. The actual robots-only admission
returned HTTP 200, 73 bytes; /api/ denied. Native and Protego agree.
Two bounded batches, 4+5 HTML 200, eleven requests including fresh
robots per batch, minimum 5s spacing, 3,861,667 bytes. First listing,
seven category URLs and actual observed page=2 href. No retry, API,
account, search form, downloads, checkout, asset acquisition or
reverse engineering. Initial bare Python lacked Scrapy; replayed
existing captures in established reference environments only.

| Evidence | SHA-256 |
| --- | --- |
| Robots admission | 75a6913ad57691ed7225f4b62b181b44f720ee98a9d02ea581660a1f842241ec |
| First manifest | b0d88f84cfca5cb704fa007492b4c56ae4bb8fb2c65145f32fe24bd3db2c35b2 |
| First acceptance | 2f33578ba83be44053a5034244d49f95fdd743d86bdc2380da96025609fb5e5a |
| Extension manifest | da9d1f255ba8495d9d0bbc2308d91c26049b06049470c9aba0b0ae748573f5ca |
| Extension acceptance | 982051223d2a3c13dd7be36b512fd1de2dade925fc4ff308957ff69c7c846d9f |
| Combined receipt | 63d84753775a1b3ea44947312f0cc7e0cabdb83c9c4ffecb0102ab3ec20a720e |

Dev.29 durable List replay and independent Scrapy: 63/63 metadata
families and 72/72 applicable first fields per direct/stored mode,
387 internal anchors and 66 product link occurrences match. All nine
HTML tasks stored, SQLite integrity and FK checks pass.
Both Python 3.11.9 and 3.14.7 receipts equal.

Combined offline review verifies manifests, bodies, prior receipts,
policy, exact saved task/edge/attempt projections, content and markup.
First catalog page 24 unique product URLs; page=2 six (12 occurrences).
Category counts 6, 2, 1, 4, 5, 7, 5. Both catalog pages together and
the union of seven categories contain the exact same 30 distinct URLs;
zero overlap between the two pagination pages. 110 internal catalog
navigation occurrences, 54/54 content fields, 27/27 markup checks.
94 H2, 124 images, 0 missing alt, 1553 words, 8 valid JSON-LD scripts,
0 HTML hreflang (absence evidence). Both interpreter executions exit 0,
identical combined receipt. Two observed batches, not atomic inventory.
Reproduction:
`python -B experiments/p2_kurodyne_combined_review.py --root /local/review-root --output /new/receipt.json`.
No network or raw captures published.

Accept category/pagination source sub-scope, not broader P2.
User-visible product-type/filter/sort controls and 52 declared scripts
do not establish multi-parameter filter URL behavior or JS hydration.
No invented query combinations, denied API or speculative collection.
ScrapeBench permissible.csv actually retrieved: 269 rows, 33 retail
labels, SHA-256 a5d342105417741da93c614976742f86465a001de302c4022aa2287ce2628e21.
Historical screening is not permission. Vormod actual robots denies
filter/sort parameters; six policy decisions agree, no HTML capture.
Manifest ad4c632da662e7d9b98deba7fb40d4a798fc37833fa085e43e890e020494bb7d.

## P3: measured quality accepted for documented scope

Dev.35 residual 14 cases: eight exact, six bounded legacy rejections.
Ten additional SQL-plan probes; only sparse explicit non-open workflow
selection justified. Dev.36 28 scenarios/110 calls, 133 synthetic
decisions, exact independent projections, original hashes unchanged.
Medians 1.3-2.0 ms, max 56.75 ms. Ten focused tests per interpreter PASS.
Exact-head CI 47890926076, integrated CI 47893289894 PASS.
Native clean package and same-engine Dev.35 upgrade PASS; old analysis,
comparison, workflow, snapshots, paused crawl and three queued jobs
preserved. Fresh static/JS, six exports and launcher/API guards pass.
Windows ZIP SHA-256 8cbef0b6321d60c2cac3b292a701527e974ddaf8801edce942beec24c6c5b629.
[Dev.36 details](p3-decision-first-dev36-06.md).

Retain bounded dense/open/legacy reads, measured index disk cost,
partial JS, graph and accessibility limits and historical intermittent
Windows browser startup risk. P3 measured scope accepted; reopen for
new demonstrated release-blocking defects. No speculative rewrite,
forced migration or universal performance/accessibility claim.

## P4: platform acceptance

PR #120 diagnostic history superseded by #122: failures 47884015599
(import), 47886362131 (ownership assertion), 47889225363 (untrusted
path), 47889587562 (unavailable configured package). Diagnostic
47890309682 PASS with official signed Chrome on disposable hosted
runner, trusted root/0755 path and unchanged AppArmor restriction.
Ubuntu 26.04 default Playwright Chromium still fails protected launch.

Dev.37 adds Linux-only opt-in SEOSLED_LINUX_CHROME=1 at fixed
/opt/google/chrome/chrome; executable regular file and directory
ancestors root-owned, no group/other write or symlinks. OS administrator
verifies official package; path admission is not signature verification.
No sandbox/AppArmor relaxation, automatic insecure retry, profile,
schema or engine identity change. Native 62 focused executions per
interpreter, 45 PASS and 17 intentional optional-browser skips.

| Platform | Scope | Evidence |
| --- | --- | --- |
| Windows AMD64 | Python 3.14.7, native clean install, Dev.36 same-engine upgrade | PR #122 PASS |
| Ubuntu 26.04 x86_64 | Python 3.14.10, explicit Chrome 158.0.8127.107 | 47894025732 PASS |
| Ubuntu 22.04 x86_64 | Python 3.14.10, Playwright 1.63.0 normal install | 47901099709 PASS |
| macOS 26 ARM64 | Python 3.14.10, Playwright 1.63.0 normal install | 47901099709 PASS |

Dev.37 exact head 7d21c76268f67c37cd23f3da5ee9ab589579d3f8,
core CI 47894025762 PASS. Windows native preserves old work and queues.
Ubuntu 26.04 job 146891617427: protected offline DOM, installed
explicit choice, four static/five JS tasks (two complete/one partial),
six exports, restore two runs/two analyses/one comparison, unchanged
original, launcher/API guards and ten browser/selection tests PASS.
Integrated ad0323d6 preflight jobs 146913880381 and 146913880517:
standard installation fixes missing headless shell; protected capture,
runtime, restore, exports and launcher PASS. Main core CI 47901020265: Linux PASS; Windows one failed timing-dependent
Retry-After test (858 discovered, 97 skipped). See the causal review below.

| Archive | SHA-256 |
| --- | --- |
| Windows candidate | bd98b7d59043150f1aa6e344cf7de5edb8c62d11fc87c00526c30f8b8cd68a75 |
| Ubuntu 26.04 candidate | 773ae2d8d37fdfc2cc55d815521acbbb94a0b9d4d54d97895c7be42aada62fb4 |
| Ubuntu 22.04 integrated | 59c2f74d3717cdfca3e5368ec32a0409c4a383cb942241569ebe9dc4dbacbb4c |
| macOS integrated | 6bb033388452ef418b0b4554d24291d2497c14c8862535996551aeaabdefa61b |

Only the tested configurations qualified. Other Linux/macOS and Mac
Intel unqualified. Stable release still gated by remaining P2 and
any new release-blocking defect, final identity, exact clean release
build, affected platform/upgrade/restore acceptance and verified
publication. No operator installation changed.

## Integrated Windows Retry-After causal review

CI 47901020265, job 146919811966, failed only
test_dependency_retry_after_blocks_main_queue_and_other_lanes (2 vs 1).
Native controlled reproduction on unchanged runtime distinguishes two
dependencies already reserved before the first known 429 from a second
reservation attempted after the committed host backoff. Both observed
orders satisfy existing owner/durability contracts. The old test assumed
wall-clock pacing guaranteed a particular order. Replace that assumption
with explicit page rendezvous, completion event and in-flight barrier.
Four causal cases: 429/503, known completion/preexisting overlap. Check
exact transport and durable reservations, no further dependency, pending
third main task, persisted Retry-After, zero leased/unfinished requests.
15 focused tests pass on each Python 3.14.7 and 3.11.9. Twenty repetitions
of two tests each (80 status/order scenarios per interpreter) pass. An
in-memory mutation deliberately removes the persisted host backoff;
the unchanged exact owner-batch assertion rejects it on both versions.
No runtime, timeout, security, schema, engine or package behavior change.
Retain the historical failure; exact-head CI of the test-only correction
is required before merging the register. No operator data touched.

## Final causal test acceptance

Exact-head CI 47908321943 PASS on both platforms, 859 discovered tests each (Windows 97 intentional skips, Linux 135). PR #123 merged 975a6e4b; integrated-main CI 47911817576 PASS. P3 measured scope accepted. See [supplemental public dynamic practice evidence](p2-shopforge-dynamic-dev29-1.0.md); remaining P2 production scope not waived.

## Real filter URL and package follow-up

[Actual Punctum review](p2-punctum-filter-dom-dev29-1.0.md)
accepts real multi-value URL subject filtering, exact partial DOM
product membership and conservative negative evidence. Status/sort
server dependency remains unverified. PR #124 integrated f21b181e;
exact CI 47913697651 and main CI 47917471702 PASS; 64 verified
archive members including Russian guide, merged build matches the
accepted candidate member-for-member. No stable release or operator
change. Remaining P2 server-dependent scope requires validation or
explicit operator disposition.

## 2026-12-08 final scope disposition

PR #125 integrated 4f6804ac; exact-head CI 47919867388 PASS.
Operator explicitly accepted preserving GET-only protected replay in
1.0, deferring confirmed read-only POST feasibility to 1.1. P2
closed for [agreed scope](release-scope-1.0.md). No further mandatory
production POST/hydration test or unsafe policy relaxation.
