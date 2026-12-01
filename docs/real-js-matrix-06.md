# 0.6.0-dev.8 — declared PNG icons and real JavaScript matrix

Development checkpoint; P2 remains open. Dev.7 PR #20 merged at cf19d6635095a348a746fea9c398ff5c237ca0b9 after Windows/Linux CI and separate clean installation/installed dev.6 -> dev.7 acceptance. Source commit 53b727a34e2a1646038959c3b14b82363995acb2, package SHA-256 0fb3ce4221d9ec8ae4f780dc7f01f8bb9b4adc1cf0dd35d7c763c4a0e22bd5a7. Old artifacts/queues, new analysis/comparison, resume, static/full/adaptive fixtures, six exports and launcher checks passed. Original operator workspace and installed 0.5 RC untouched.

## Bounded improvements

- In full crawl, support exact active same-origin PNG URLs explicitly declared via rel=icon in source HTML when Chromium requests them as type other. Query identity preserved; parent checks MIME image/png, PNG signature/first IHDR chunk and positive dimensions <=4096, in addition to existing robots and request/replay/body limits. This is a sanity check, not full image decoding. No wildcard, SVG, arbitrary "other" resource or external-origin authorization. Existing ICO behavior retained.
- Capture optional structural observations for at most eight about:srcdoc child frames: canvas/SVG counts, observed/unavailable state and explicit truncation. The counts are separate from parent SEO observations and are not a general app-readiness oracle. They do not change the completeness classification or merge child text/headings/links into the parent. No new runtime dependency, direct browser network or storage migration. Engine identity changes to dev.8.

Five focused tests include actual Chromium PNG and child-frame observations plus parent-side MIME/body/robots/exact-address rejection. Full local Windows suite before final extra negative test: 372 total, 371 passed, one skipped, zero failures; all five focused tests passed after that test-only change.

## Immutable large archive

Use the same public built ECharts website revision 566f0e7d964f169b9e5fcd508daaf360fe5c188f and 24-file pilot documented in real-js-archive-pilot.md / typed-script-replay-06.md. Pinned Git tree SHA-256 3d13cb61a02887d46a6609fb708908081011c37a2c46622afaad8a630a067349. Sparse checkout of examples/examples/js includes 297 top-level JS files (1386107 bytes), verified Git blob identities. The literal inventory helper selects 47 additional existing assets (16552201 bytes), with a 4 MiB/member cap, deterministic unique path resolution. It reproduces the saved list exactly. Not a full dependency resolver. No upstream scripts, install/build hooks or live target requests. Upstream attribution as in real-js-archive-pilot.md.

Final matrix corpus: 365 distinct files, 21131445 bytes. All byte sizes and Git blob SHA-1 values verified against the pinned inventory, each SHA-256 recorded. Manifest SHA-256 cdb8a0b0f402b28a34a2202ebb160e4e3ae8a448b5b4784b23139e6df624301c. Route queries are distinct, derived from the published inventory; these are not claims of live indexability/discovery. Asset-version query variants map to immutable saved bytes. MIME envelope reconstructed, including font types. No claim about original HTTP headers, network latency, or live robots policy; replay uses an artificial 404 robots response. Missing archive dependencies remain unavailable rather than real HTTP 404.

## Independent reference: all 297 completed

Two offline Chromium lanes, fresh contexts, existing dead proxy, blocked service workers/downloads/WebSockets, only pinned GET responses, fixed 0.75s dwell. Root SEO projection and separate chart readiness in about:srcdoc frames (instance and render node present), no child content merged. Reference SHA-256 a2017c25d58b5943f9a20c0ba197c926db7fa1b521aaa9b65d7ed7a57b97b106.

| Metric | Result |
|---|---:|
| Routes / verified addresses | 297 / 297 |
| Ready chart instances | 276 |
| Ready and no blocked resources/errors | 262 |
| Pages with blocked dependencies | 28 |
| Pages with page errors or reference exceptions | 10 |
| Wall time | 147.078 s |

Populations overlap. Blocked dependency occurrences: 34 scripts and 3 XHR. External maps, unavailable optional plugins, dynamic data and archive gaps remain explicit; don't bypass isolation to make them pass.

## Production paired matrix — first completed batch

Same manifest and fixed dwell, actual durable List scheduler, two production browser lanes, four batches of 75/75/75/72 to respect max 100 typed script and JSON approvals. Only exact observed same-origin GET .js/.mjs and .json URLs present in the pinned archive are approved in each experimental profile. No arbitrary network approval is learned in production. All batches are isolated SQLite databases. The runner stores a snapshot and summary after each completed batch, then an overall comparison.

First batch of 75 routes completed in 214.703 s, 1516 fixture fetch attempts, no stop reason. 75 script and 7 JSON approvals, none truncated. Snapshot SHA-256 e7f13f3bf7d531c01c69ab7baf258f3001f0f557d1b53f3121de7cfbb89db58a.

| Metric | Result |
|---|---:|
| Verified parent captures | 75/75 |
| Complete / partial | 71 / 4 |
| Compared root field families | 750/750 matching |
| Both clean and reference chart-ready, root fields match | 71/71 |
| Comparable inline-frame canvas/SVG structural lists | 75/75 matching |
| Reference-ready pages with production canvas or SVG | 72 |

Four partials: missing archive plugin/script dependencies on three routes (including a cache-busting script retry blocked after a transport failure), and a blocked XHR on the fourth. PNG icon recovered; no complete claim for those partials. Root field families: full title/description/H1 lists, H2 count, generic robots, applicable HTML canonical, raw hyperlink multiset, image/alt counts, text source/count/fingerprint triplet. Matching captured partial fields are not proof of completeness. Inline-frame counts do not assert chart pixel/content equality. 66 pages needed four replay passes and nine needed five; observed requests per page 19–22, median 19. This is an offline replay bottleneck to profile separately, not a competitive network-speed comparison.

**Remaining matrix batches are not accepted at this checkpoint.** Do not count all 297 reference routes as completed paired production comparisons until the final result and per-batch integrity have been checked.

## Reproduction

Retain the verified 24-file pilot corpus and tree.json as documented. In a separate directory, initialize a Git repository with hooks disabled, no LFS smudge and autocrlf=false; fetch the pinned commit at depth 1 with blob:none filtering. Sparse checkout only /examples/examples/js/, verify the commit, and run:

`python -B experiments/echarts_literal_inventory.py --tree /local/tree.json --checkout /local/sparse-source --output /local/literal-assets.json`

Add the 47 exact selected paths to the sparse patterns; do not run any files. Arrange the saved tree, corpus-extended, sparse-source and literal-assets.json under one local base directory. Then run `experiments/echarts_large_matrix.py reference --base ... --output ...` and `experiments/echarts_large_matrix.py production --base ... --reference .../reference.json --output ...`. Use the existing browser environment. Output manifest equality enforced. No original workspace or archives in Git.

P2 stays open for full matrix verification, representative real production-site collections, and five remaining targeted text cases. CI/clean installed dev.8 acceptance pending; no stable release.
