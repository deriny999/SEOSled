# 0.6.0-dev.9 — explicit SVG data and local dependency failure isolation

Development checkpoint, P2 remains open. Dev.8 PR #21 merged at fdab42aaccda7959beb0b98bd65dfb4d77585ee9 after corrected Windows/Linux CI 46612107732 and separate installed dev.7 -> dev.8 acceptance. Packaged commit a7f861c09c178db5851ec71547190ab973eba764; archive SHA-256 e9c6630dc381fee50c27b8790871417e458c3af434e0b859ec7cf8e203a06bd0. Clean installation, immutable old artifacts and queues, separate new analyses/comparisons, current-engine resume, static/full/adaptive fixtures, six exports and launcher checks passed. Operator's original installed release and workspace unchanged.

## Contract

- New immutable experimental `render_svg_data_urls`, default empty; UI, API, core and repeatable CLI `--render-svg-data-url`. Up to 100 exact same-origin .svg addresses, with query identity preserved; reject fragments, whitespace, control characters, invalid addresses, backslashes, other origins, extensions and overlap with the JSON/JS approvals. Changing approvals requires a new run; legacy profiles default to empty. Comparison/finding resolution and targeted recheck include the field.
- Only observed non-navigation GET fetch/XHR on that allowlist can be mediated by the parent. Existing robots, origin, SSRF, pacing, per-page request/byte/replay/deadline limits apply. MIME must be image/svg+xml. Additional bounded UTF-8 XML sanity gate: at most 4 MiB, SVG namespace root, at most 100000 start elements, depth at most 128, no NUL, DTD, entity declarations, external entities, processing instructions, script/foreignObject or event-handler attributes, obvious javascript: or data:text/html href. Expat event-based validation does not retain a tree or resolve external entities. This is not a general SVG sanitizer; accepted bytes still replay in the existing isolated browser. No automatic approval of arbitrary images/XML/XHR endpoints.
- A trusted offline adapter can explicitly return Response(None,error="dependency_unavailable",retryable=False,failure_stage="local_dependency") when a local archive member is unavailable. This is not a fabricated HTTP 404 or a network outage. RenderBudget records the failure and allows other approved resources. Also isolate known endpoint-local request_timeout at response_wait/response_body. Connection/DNS/TLS/unknown transport failures, exceptions, 429/503, stop/deadline/shared budget and existing durable gates remain conservative. A failed dependency still makes the capture partial. No changes to real HTTP transport policy or browser network isolation.
- Typed SVG and JSON/JS use existing durable render_data request accounting, are not HTTP-response-cache candidates, and carry approval_type in discoveries. No database schema change or additional runtime dependency. Engine identity increments; old snapshots remain immutable.

## Recheck the exact 12 previously differing iframe routes

Same manifest (365 pinned files; 21131445 bytes), revision 566f0e7d964f169b9e5fcd508daaf360fe5c188f, same independent reference SHA-256 a2017c25d58b5943f9a20c0ba197c926db7fa1b521aaa9b65d7ed7a57b97b106 and original dev.8 final result SHA-256 844e76008fea42ffa159b880245b53a5bed0967d2c729914e397fcd685955207. Select all 12 routes whose inline-frame structural list differed; not a cherry-picked subset of those cases. Actual durable two-lane production run, 0.75 s dwell, 12 exact JS approvals, 3 JSON and 7 SVG approvals. Typed experiment adapter explicitly marks missing local dependencies. No live requests.

| Metric | dev.8 same 12 routes | dev.9 targeted |
|---|---:|---:|
| Verified parent DOM addresses | 12 | 12 |
| Complete / partial | 0 / 12 | 5 / 7 |
| Matching parent field observations | 120/120 | 120/120 |
| Matching inline-frame canvas/SVG structural lists | 0/12 | 9/12 |

Five SVG map routes recovered with no blocked dependencies. Four routes recovered canvas/SVG after a missing plugin no longer prevented already approved JSON; those four remain partial. Remaining three routes use two archived SVG files with DTD/entity declarations (Veins_Medical_Diagram_clip_art.svg and Map_of_Iceland.svg, latter used twice); reject these unchanged original bytes. No relaxation or silent rewriting. Four unavailable plugins, three svg_data_body denials, two out_of_scope denials in this targeted run. All 12 parent SEO projections match. Targeted run 46.750 s, 257 fixture attempts, no stop reason, SQLite quick_check ok. Result SHA-256 dc6bcdb2e4ecbc3b20ac356d01f16cae879f097b04507dc475dc9846842dc359; snapshot SHA-256 f2f4c6b42d285bed145fdecba765909a687c866ef3be526087879c678a1c0446. Frame counts are structural evidence, not chart pixel equality or child SEO content.

Reproduce via experiments/echarts_large_matrix.py production --base ... --reference ... --retry-frame-differences .../matrix-dev8/result.json --typed-svg --output ... . The saved selection contains the baseline SHA-256 and routes. Omit --retry-frame-differences for the full 297-route paired matrix. The original dev.8 evidence stays intact. Full same-input rerun subsequently completed and is recorded below. The first 75-page checkpoint was 71 complete, 4 partial, 750/750 root and 75/75 frame matches.

## Cache opportunity (measurement, not change to production policy)

Previous dev.8 297-route matrix had 5384 render_asset attempts over 31 exact asset addresses. The existing HttpTransport supports lane-local response reuse for explicitly public fresh render_asset responses; 30 s maximum TTL, 2 MiB entry, 16 MiB / 256 entries, exact wire identity, DNS revalidation, no cookie/private/no-cache reuse, render_data excluded. Archived envelopes lack original HTTP Cache-Control/Vary/Age and DNS facts, so do not assert actual live eligibility.

Read-only experiments/replay_cache_opportunity.py verifies the saved audit/snapshot hashes, models one ideal shared cache per batch, keeps original request times, applies 30 s TTL and approximates body/entry caps without header bytes; assumes eligible successful stable-size responses have public freshness and unchanged bytes/DNS. Model predicts 4812 possible reuse events and 845338792 avoided body bytes, versus 5358 eligible-size successful asset observations and 939692635 observed successful asset bytes. All 348 render_data requests excluded. This is a conditional counterfactual, not a measured hit rate or guaranteed speed gain. The actual lane-local cache requires eligibility checks and may differ. The model does not change runtime behavior.

## Actual controlled cache A/B (20 real application routes)

Separate experiment with actual HttpTransport and lane-local caches, injected MockTransport and synthetic public DNS, same verified archived bytes. Deterministically select 20 evenly spaced routes from 254 baseline clean/complete matching captures. Synthetic response envelope: public,max-age=30 for archived assets, no-store for HTML. Original live caching headers unknown. No live network and no policy change. Both modes: 20 complete verified captures, all 200 parent field-family observations equal independent reference; exact same parent and inline-frame projection in the two runs. All 388 dependency reservations retained, 25 render_data requests in each run, none reused.

| Metric | Cache off | Cache on |
|---|---:|---:|
| Mock HTTP requests | 409 | 121 |
| Reused render_asset responses | 0 | 288 |
| Reused body bytes | 0 | 50509632 |
| Wall time | 74.453 s | 70.391 s |

Observed 288 fewer transport calls (70.4% reduction in this controlled envelope). Concurrent matrix activity makes wall time descriptive only. Cache is an existing optional setting; no automatic cache policy change, no claim about live HTTP hit rates. Reproduce experiments/echarts_cache_review.py --base ... --reference ... --baseline .../matrix-dev8/result.json --output ... .

## Verification

Six new focused tests passed with actual Chromium; validate SVG profiles, XML bounds/rejections, approved GET and unapproved variant/POST, MIME/body/robots, endpoint/local failure isolation and retained host backoff, actual browser JSON recovery after unavailable plugin. First test-only naming bug corrected. Full local Windows Python 3.11.15 suite with Chromium enabled: 379 tests, 378 passed, one skipped, zero failures. UI TypeScript/Vite build passed. Runtime commit 75ed680bc2b4529b173d6ef06152aa430f2a9d2a passed Windows/Linux CI 46633803607, clean installation and installed dev.8 -> dev.9 upgrade; package SHA-256 771916b30e8a737d3f0227b956d205e2292f98e6abd10cc9f114da83e044e1bd. Old snapshots and queues unchanged; new analysis/comparison, resume, full/adaptive fixtures, launcher protections, six exports passed. All six focused tests passed again against verified installed modules. Documentation-only follow-up CI remains pending. No stable 1.0 release; full real-production-site comparisons and remaining text/JS coverage cases stay open.

## Final exact-input matrix: 297 paired routes

All four durable batches finished without a stop reason. The read-only matrix audit verified SQLite quick_check and empty pending/leased queues for all four, manifest equality, exact URL sets, and independently cross-checked the aggregate. The paired delta helper verifies both audited snapshot hashes and compares actual parent field values. Original dev.8 result retained. New final result SHA-256 82a25f1c50834275e0ce337e28188f3dbd5f90f66ef1c5a33474f32bb969c77f.

| Batch | Pages | Complete | Partial | Root field matches | Frame matches | Fixture attempts | Seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 75 | 71 | 4 | 750/750 | 75/75 | 1517 | 220.531 |
| 2 | 75 | 63 | 12 | 750/750 | 72/75 | 1531 | 246.094 |
| 3 | 75 | 66 | 9 | 750/750 | 75/75 | 1531 | 247.469 |
| 4 | 72 | 59 | 13 | 720/720 | 71/72 | 1475 | 209.328 |
| Total | 297 | 259 | 38 | 2970/2970 | 293/297 | 6054 | 923.422 |

All 297 verified parent captures and route-specific JS approvals; all 254 previous complete captures remain complete, five partial become complete and 38 remain partial. No actual parent field value changed. All 259 complete captures match clean ready references. 272 of 276 independently ready routes have observed production canvas/SVG. Frame transitions: 284 match->match, nine mismatch->match, three mismatch->mismatch, one match->mismatch. Three persistent mismatches are deliberate DTD SVG denials. The new scatter-weibo difference occurred on a previously partial route: both full runs recorded the same app exception (Cannot read properties of undefined (reading regions)), no blocked/denied dependencies, five replay passes and 20 dependency requests; old one canvas vs new zero. On two repeat trials per verified installed runtime with the same archived route/profile, both versions observed one canvas and the same exception, no blocked/denied dependencies, partial classification. The initial diagnostic harness imported modules from the wrong checkout; it failed and is excluded. Corrected harness verifies installed module paths before replay. The one new full-matrix structural discrepancy was not reproduced; retain it in statistics, do not infer deterministic engine regression or claim it resolved. No frame pixel equality claim.

26 pages have JS errors (including app exceptions); 34 blocked script and six blocked XHR occurrences. Denial counts: dependency_unavailable 31, out_of_scope 7, svg_data_body 3. No broadening of browser network. Full replay time includes concurrent tests/cache experiment/install and different dependency work; not a competitive throughput comparison. All raw data retained outside Git. Snapshot hashes:

- batch 1 42348f2f1b561244404709c61b4386422a604d8c5ed0edffa9ae8c1e8721a9c1
- batch 2 4adb955f8bdcb3c092fd4f14b1387dc35d836560cdfb414d64466c742fc98e47
- batch 3 7a8a56893776f444dd06b3de40ba2c9d2caa87aa2e8ff70cd1ced7d2a222666b
- batch 4 0b0217a5273ca973d251ec72e9b30d70751f181ed2b74b92083894d449efefaf

Reproduce paired delta: experiments/echarts_matrix_delta.py --before .../matrix-dev8 --after .../matrix-dev9 --before-audit .../matrix-dev8-audit-final.json --after-audit .../matrix-dev9-audit-final.json --output .../delta.json.

Cache A/B saved result SHA-256 874f1e8b22e91664e0ef5c2edc9a102f36696cba47b9b43f37034c851145a69a. Both SQLite quick_check pass; 363 asset reservations in each, 288 reused with cache on, 25 render_data reservations each, zero reused. Existing cache reduces mock requests under the explicit public freshness envelope, not necessarily live wall time. Next P3 measurement: prior dev.8 recorded 1243 replay passes; nominal 0.75s fixed dwell totals 932.25 lane-seconds (not measured phase wall time). Profile dwell, context creation, serialization and parser costs before changing replay scheduling. P2 representative production-site gate remains open, including outstanding text and dependency coverage limitations.
