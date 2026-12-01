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

The first-batch checkpoint above is retained for chronology; all four batches subsequently completed and were independently checked as recorded below.

## Reproduction

Retain the verified 24-file pilot corpus and tree.json as documented. In a separate directory, initialize a Git repository with hooks disabled, no LFS smudge and autocrlf=false; fetch the pinned commit at depth 1 with blob:none filtering. Sparse checkout only /examples/examples/js/, verify the commit, and run:

`python -B experiments/echarts_literal_inventory.py --tree /local/tree.json --checkout /local/sparse-source --output /local/literal-assets.json`

Add the 47 exact selected paths to the sparse patterns; do not run any files. Arrange the saved tree, corpus-extended, sparse-source and literal-assets.json under one local base directory. Then run `experiments/echarts_large_matrix.py reference --base ... --output ...` and `experiments/echarts_large_matrix.py production --base ... --reference .../reference.json --output ...`. Use the existing browser environment. Output manifest equality enforced. No original workspace or archives in Git.

P2 stays open for unresolved dependency coverage, representative real production-site collections, and five remaining targeted text cases. No stable release.

## Final paired matrix ? all 297 routes completed

The production run finished normally in 859.250 s (two lanes, four independent durable batches). Read-only experiments/echarts_matrix_audit.py independently reconstructs root field and frame comparisons from all four sealed snapshots, verifies exact expected URL populations, checks each SQLite database with PRAGMA quick_check, confirms no pending/leased tasks and cross-checks the final aggregate. All checks passed; final result SHA-256 844e76008fea42ffa159b880245b53a5bed0967d2c729914e397fcd685955207.

| Batch | Pages | Complete | Partial | Root field matches | Frame structural matches | Attempts | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 75 | 71 | 4 | 750/750 | 75/75 | 1516 | 214.703 |
| 2 | 75 | 58 | 17 | 750/750 | 67/75 | 1520 | 216.703 |
| 3 | 75 | 66 | 9 | 750/750 | 73/75 | 1524 | 215.032 |
| 4 | 72 | 59 | 13 | 720/720 | 70/72 | 1473 | 212.812 |
| Total | 297 | 254 | 43 | 2970/2970 | 285/297 | 6033 | 859.250 |

All 297 parent capture addresses verified, all 297 route-specific approved JS GET dependencies fetched. All 254 production-complete observations also have independent chart-ready, clean references, with exact matching parent SEO field families. 264 of 276 independently ready charts have a canvas or SVG in the production inline-frame observations; 12 structural differences remain. These counts do not establish child application-instance or pixel equality. Partial DOM matches do not prove completeness. The 12 differing frame observations are eight SVG-via-XHR map routes (pinned SVG is present but not approved by the JSON/JS policy), plus four routes where an unavailable archived plugin results in render_transport_failure for later already-approved JSON requests (two map routes and two nutrient scatter routes). Preserve those partials. No unrestricted network access or broad URL approvals.

43 partial pages, 23 pages with observed JS errors, 34 blocked script and 19 blocked XHR occurrences. Denials: 26 archive_dependency_unavailable, 13 render_transport_failure, 7 out_of_scope. Multiple events can occur per page. Reference itself has 28 blocked-dependency and 10 error pages; do not claim all routes are clean or live-production acceptance. All four sealed snapshot hashes:

- batch 1 e7f13f3bf7d531c01c69ab7baf258f3001f0f557d1b53f3121de7cfbb89db58a
- batch 2 be14189a4a5dfb8a08f7b182b05fc333200e046bf260c6f9109d3ffe009613ea
- batch 3 f23dd6dbebbd413c76781c05f33c3a6a8c3d5ff14a855d4f8b64e47ac1daa89a
- batch 4 705b67beeb9f88abde6276d0dd51cde3bfdf2a714ac69f99d6087ba6b06ba6bd

Performance evidence: 5384 render_asset requests over 31 exact unique asset addresses (5353 repeated occurrences), 348 render_data requests, 939692635 and 9470042 recorded response body bytes respectively; 297 page and four synthetic robots requests. 243 pages needed four replay passes, 53 five, one six. Median 19 dependencies, four replay passes and 34245 captured DOM bytes. This deliberately uncached archive replay exposes repetition and context replay overhead. It is not a claim of live traffic or competitive browser speed; any production optimization must preserve freshness, robots, budgets, isolation and exact observed evidence.

Re-run the saved-output audit with experiments/echarts_matrix_audit.py --reference .../reference.json --matrix ... --output .../new-audit.json.

## CI follow-up

Initial GitHub CI 46610752381: Linux passed, Windows failed only test_png_icon_is_allowed_only_as_declared_exact_url because that Chromium did not initiate the optional favicon request. The deterministic parent-policy test independently requires acceptance of the declared exact PNG and rejects wrong MIME/body/robots/other addresses. Refine the browser regression to always assert blocking the unapproved fetch and to check exact favicon handling if the browser actually discovers it. Five focused tests passed locally after test-only correction; no runtime change since the full matrix. Corrected CI and installed dev.8 acceptance remain pending. P2 real application matrix completed within its archived scope, but coverage limitations, remaining text cases and representative authorized production sites remain open.
