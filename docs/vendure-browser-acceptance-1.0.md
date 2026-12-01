# P2 — actual isolated Next.js JavaScript pilot

**Follow-up (2026-12-02):** [full SiteOne commerce source comparison](siteone-scale-1.0.md) completed on all 2274 archived pages. Earlier SiteOne scale-pending statements below are historical. Other declared limitations remain.

2026-12-01. Integrated runtime 0.6.0-dev.13; main 68671d51ec235ae5f43f04dd9ffa8ae3a52be1a2 after PR #34, Windows/Linux CI 46738417102. This is experiment-only evidence, not a new runtime release.

## Execution environment and blocker

The existing Ubuntu commerce services remain active. Created an isolated Python 3.12.3 environment with the pinned Playwright 1.63.0 and Scrapy 2.20.0; downloaded the official Chromium/Headless Shell build. Launch with chromium_sandbox=True failed explicitly: "No usable sandbox". Five real browser test cases therefore fell back to source (the 12 non-browser tests in the same run passed; six browser tests were skipped by their existing capability gate). Independent direct launch reproduced the sandbox failure. No sandbox flag, system AppArmor/user namespace policy or privileged settings changed.

Use Windows for sandboxed offline browser execution instead. Actual Ubuntu HTML source/durable acceptance was already complete. Transfer only newly captured public build resources and a deterministic subset of synthetic lab HTML; the full corpus stays on Ubuntu. The Windows browser uses the existing accepted dev.13 environment, offline contexts, dead proxy, host resolver deny, service workers blocked, exact GET fulfillment and closed WebSockets. No browser action, login, cart, external transport or unrestricted navigation.

## Captured build dependencies

Actual `experiments/vendure_browser_review.py capture --live-local` against the isolated storefront build. Exact public .next/static and public typed file inventory; same-origin GET, no redirects or cookie carry-over. Each HTTP body matched the build file byte-for-byte. Bound: 512 assets, 8 MiB each, 64 MiB total. No server code, environment files, credentials or application database included. Captured 59 assets (44 scripts, 2 stylesheets, 11 fonts, 2 images), 1760481 bytes. Manifest SHA-256 2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be; verified copy on Windows and all body hashes checked on load.

## Verified 10-route actual JS pilot

Experiment commit bde053c51b3279f00942032121cb84cc3ac8dc64. Ten selected pages from the sealed 54-route pilot: home/product/collection/search/known-missing for each locale. Identical original source HTML and exact captured typed static assets. Independent Chromium DOM direct query compared with the actual SEOSled List scheduler and isolated JS worker. 1.2 s dwell, 40 dependency request cap, no fabricated HTTP status for unavailable dependencies, synthetic robots 404 solely for offline replay.

| Metric | Observed |
|---|---:|
| Independent reference / native same-address captures | 10 / 10 |
| Positive React attachment witness in reference | 10/10 |
| Reference JS error pages | 0 |
| Native complete / partial / fallback | 0 / 10 / 0 |
| Title, H1, Description, generic meta robots, canonical target+placement, same-origin anchor multiset | 10/10 each |
| Total compared field families | 60/60 |
| Source canonical head / body / absent | 2 / 4 / 4 |
| Captured DOM canonical head / body / absent | 2 / 4 / 4 |

React client attachment is a positive witness of application JS execution, not a proof of full hydration or all interactions. Both modes blocked image and fetch requests; native 84 image and 78 fetch events, 96 optimizer-parameter denials. Absolute image-optimizer source parameters and unapproved RSC/API fetches are not authorized by the production policy. Do not weaken isolation or mark them harmless just because inspected fields agree. In this pilot all 10 native DOMs remain explicitly partial. Four canonical body declarations retain their placement even after actual JavaScript execution. Combined with the earlier User-Agent variant experiment, this establishes framework behavior on the tested app, not Google index treatment. No blanket canonical rule relaxation.

Reference elapsed 13.917 s; native 61.446 s, 261 fixture attempts (1 synthetic robots, 10 document, 250 asset). Zero attempted unavailable local dependency fetches; no real network from either browser. SQLite quick_check ok and zero foreign-key errors. Summary SHA-256 de060eb82c2de3e404e0c541367e65b93bddc0237e64fb0e451c99b093dc876e. Raw source, dependencies, DOM snapshots and results remain outside Git.

## Larger stratified sample and reconciliation

Experiment commit 4410bf09698ff6f009c36d56a5dce6e7af60c28b. Deterministic 200 unique routes from the exact original 2274-response manifest: all 166 non-product routes and 17 evenly spaced product identities in each language (34 total). 100 per locale, all ten route kinds, round-robin first batch covers all 20 kind/locale strata. All original body hashes checked before exporting; selected source bodies plus original manifest and exact subset manifest verified after transfer. 35365152 bytes, subset SHA-256 2c66929fe4e4b8d4a7ce7c1d4990e89e20214d8defe181560176c526c7a53b4e.

The browser runner supports ten disjoint 20-route batches, each with a new output directory and its own durable SQLite. Aggregate only completed batches with exact selected URL identities, sample/asset hashes, per-row states and reconciled field counts. `experiments/vendure_browser_batch_summary.py` records missing batches and unavailable observations explicitly. Four focused input/receipt tests passed on Windows; three input tests also passed on Ubuntu. No runtime changes.

Reproduce on the approved Windows browser host, using the verified local synthetic subset and captured dependencies:
- `python -B experiments/vendure_browser_review.py review --case scale --batch 0 --corpus /local/browser-sample-200-dev13 --sample-sha256 2c66929fe4e4b8d4a7ce7c1d4990e89e20214d8defe181560176c526c7a53b4e --assets /local/capture-build-assets-dev13 --asset-sha256 2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be --output /local/browser-scale-dev13-batch-00`
- Repeat for each batch 0..9 in separate named directories; run the batch summary against the parent directory and exact subset/asset hashes.
- Full P2 closure still requires complete representative authorized production-site evidence. A completed set of partial isolated DOMs must never be represented as fully rendered site coverage.


## First two scale batches ? verified checkpoint

Actual 20-route batches 0 and 1 finished, both exit 0. Reconciled aggregate receipt SHA-256 c554cb6e66516d6fc590e44575f0e3330a34ad240f1d230c8272526520142797.

| Metric | Batch 0 | Batch 1 | Combined |
|---|---:|---:|---:|
| Same-address reference and native captures | 20 | 20 | 40 |
| Reference React attachment witnesses | 20 | 20 | 40 |
| Reference JS error pages | 0 | 0 | 0 |
| Native partial observations | 20 | 20 | 40 |
| Matching compared field families | 120 | 120 | 240 |
| Different/unavailable compared families | 0 | 0 | 0 |
| Source and DOM canonical body pages | 8 | 11 | 19 |
| Source and DOM canonical head pages | 2 | 0 | 2 |
| Source and DOM canonical absent pages | 10 | 9 | 19 |

Batch summary SHA-256s: 9fccfa6338a1a37a41e664e3580ee0dde5bafc7910157b50d8fab070b9bbdc32 and 645f3e4fc4ac916854448f97b0205a37cb43cfa56cb318c20b0f99b99c0b2967. Native 521 offline fixture attempts per batch, including 500 asset observations, 20 documents and synthetic robots. Both databases passed integrity and FK checks. Total native blocked image/fetch events 252/320, optimizer parameter denials 270. No unavailable local dependency fetch. No security relaxation. Same placement across source and actual DOM for all 40 routes, not a general framework guarantee.

The aggregate has 40/200 completed, eight missing batches (2..9). Includes every route kind and both locales. Do not add the separate 10-route pilot to the scale denominator: it can overlap. Full browser scale comparison and review of persistent blocked resources remain open. Prior full 2274-route source acceptance remains closed. No current operator application or data overwritten.


## All ten scale batches ? verified completion

The exact 200-route browser sample is fully compared on native Windows. Final aggregate receipt SHA-256 3367122262f4f4d362d6368bc66dfd47a9fd05a40561bcbd907461676f290c2c. Every selected URL occurs exactly once across the ten 20-route batches; no missing batch, no different or unavailable comparison among the six tested field families. The separate ten-route pilot is not added to this denominator.

| Criterion | Result |
|---|---:|
| Distinct selected / verified reference / verified native URLs | 200 / 200 / 200 |
| Locale balance (English / German) | 100 / 100 |
| Reference React attachment witnesses | 200 |
| Reference JS error pages | 0 |
| Native complete / partial / fallback | 0 / 200 / 0 |
| Title / Description / H1 matches (each) | 200 |
| Generic meta robots / canonical targets and placement / same-origin anchor multiset matches (each) | 200 |
| Total matching field-family checks | 1200 |
| Different / unavailable comparable field-family checks | 0 / 0 |
| Source canonical head / body / absent | 2 / 142 / 56 |
| Observed partial DOM canonical head / body / absent | 2 / 142 / 56 |
| Source-to-DOM canonical target and placement unchanged | 200/200 |
| Verified SQLite databases / FK violations | 10 / 0 |
| Total offline fixture attempts / asset observations | 5210 / 5000 |

All ten route kinds and both locales covered: 34 products, 18 collections, 54 collection pagination, 36 collection sort, 24 facet, 8 facet combination, 2 home, 2 known missing, 14 search pagination and 8 search term routes. All samples derive from the previously sealed corpus. Native attempts also include 200 page observations and 10 synthetic robots observations. No additional collection or live website/browser traffic.

The four-process PowerShell wrapper for batches 2..5 could not obtain the child exit codes and returned an erroneous aggregate failure. All four child summary/row files were present, stderr files empty, and the subsequent content verification passed. Batches 6..9 executed in separate tracked processes with exit code 0. The wrapper issue does not substitute for browser evidence: the added independent receipt reviewer recomputed all comparisons from saved reference and production snapshots, checked every database read-only against its snapshot tasks, verified quick_check and foreign keys, and reconciled main/asset request counts and all finished reservations. No unfinished page or render reservation remained. No previous batch output was overwritten.

## Blocked-resource and professional audit evidence

The offline reviewer experiments/vendure_blocked_resource_review.py checks completed batch identities, recomputes field comparisons, verifies SQLite and derives descriptive blocked-request categories. It never requests event-log URLs or changes authorization. Three new classification contracts plus four existing input/receipt contracts passed. The final independent review SHA-256 is 73c81aeaf053a85673fd5ac350585da286947ea4f1ddd57822bb26a016287f5d.

| Reference blocked-request shape | Observed events |
|---|---:|
| Next.js image optimizer with absolute cross-origin source | 1686 |
| Fetch with RSC query on other local routes | 1280 |
| Fetch with RSC query on commerce/account routes | 276 |
| Total | 3242 |

186 pages had cross-origin optimizer sources; all 200 had RSC-query events in both route categories. Native diagnostics separately retain 1686 blocked image and 1556 blocked fetch events, 1794 optimizer-parameter denials (different diagnostic denominator, not additional reference requests). A URL shape does not prove prefetch intent, harmlessness or permission. Do not authorize arbitrary image-optimizer targets or commerce/account/RSC fetches. Captured static build files suffice for all six observed field families, but not complete unrestricted hydration.

Recomputed actual professional rules over the 200 saved partial observations: HTTP page 200 PASS; render.incomplete 200 FAIL (explicit limited coverage, not site failure); canonical.missing/invalid/conflict and possible soft404 each 200 UNKNOWN. Agent-specific noindex states: 56 FAIL (observed restrictions), 720 UNKNOWN, 224 NOT_APPLICABLE. Prior source-only acceptance on 2274 pages and its two labeled missing products remain separate valid evidence, not erased by unknown partial DOM.

The observed 142 body canonical declarations remain outside head after execution. Next.js documentation describes UA-dependent streaming metadata, but Google Search Central explicitly specifies head placement for HTML rel=canonical. Preserve source and DOM evidence and the existing canonical applicability policy. Neither framework detection nor partial DOM agreement proves actual Google acceptance. References: https://nextjs.org/docs/app/api-reference/functions/generate-metadata and https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls . No runtime policy change.

The planned 200-route isolated browser comparison is now complete within its declared scope. Full unrestricted rendering was deliberately not claimed. Remaining P2 work: independent SiteOne scale on the complete commerce source corpus, additional representative authorized production-site coverage, and defensible handling of legitimate missing browser dependencies without weakening the existing security boundary. P3 performance profiling remains separate. No operator installation or production service changed.
