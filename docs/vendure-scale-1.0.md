# P2 commerce scale capture and source-DOM adjudication

**Follow-up:** the full sealed source and durable acceptance was executed successfully. See [verified full results](vendure-scale-acceptance-1.0.md). The earlier blockers below are historical; hydrated JS remains open.

2026-12-01. Engine 0.6.0-dev.11, tested integrated source d0a620e27822c2ffa45866d6f3c692fc4a6b09eb. PR #29 merged after successful Windows/Linux CI 46674451123. The two existing isolated Vendure user services remained active. No production service or operator installation changed.

## Sealed full commerce capture ? complete

Use the verified Shop API inventory (1054 distinct product slugs, 9 collections). Read actual facet IDs from the local search API. Capture only explicit GET routes from the isolated loopback storefront; no browser action, payment/customer mutation, public crawl or follow-on discovery. One lane with 35 ms pause, 25 s request timeout, 600 s overall budget, 2 MiB per body and 768 MiB total. Stop on 429/5xx or exceeded budget. All 2274 planned routes completed in 157.966 s, 367286538 bytes; every HTTP response was 200. No collection halt. Manifest SHA-256 c1486d330170c5bdb58e54f26c127f633f777b60f4641dbf09e411e029c3427a. The raw corpus stays in the lab outside Git.

| Stratum | Responses |
|---|---:|
| Product (all 1054 slugs in each of two locales) | 2108 |
| Locale home | 2 |
| Collection | 18 |
| Collection pagination | 54 |
| Collection sort | 36 |
| Search pagination | 14 |
| Search terms | 8 |
| Facet filters | 24 |
| Combined facet filters | 8 |
| Known missing product | 2 |
| Total | 2274 |

Status 200 does not establish semantic product existence, indexability, fully hydrated DOM or crawl discovery. The manifest contains per-body hashes and kind/locale strata. **No full independent comparison or durable replay has yet run on the 2274 responses.** Remote transfer to the development PC and the proposed on-host comparison invocation were rejected by the remote execution safety system; they were not retried through alternative transfer mechanisms. Preserve the completed corpus and resume with an available authorized execution path. No new collection required. The optional capture of browser dependencies was also rejected, so complete hydration parity remains open.

## Verified independent source-DOM review ? prior 54 response pilot

The original pilot manifest a848f10fa877323ee0921bae44cb4dda8748e5b4e0a688da74a7c29048b65b92 is already locally available. All 54 source documents rendered in independent Chromium with scripts disabled, a dead proxy, service workers blocked, no downloads, exact saved document fulfillment and all subresources denied. Compare the independent HTML5 DOM projection with dev.11 source parsing, then dev.11 parsing the serialized DOM. All 54 succeeded in 10.241 s.

| Field | Source vs independent DOM | Serialized DOM vs independent DOM |
|---|---:|---:|
| Titles | 54/54 | 54/54 |
| H1 arrays | 54/54 | 54/54 |
| Canonical targets and head/body placement | 54/54 | 54/54 |
| Same-origin anchor multisets | 54/54 | 54/54 |

Summary SHA-256 56a1330404c3eb2079e156a357d21b61055392e2b62df6378fa73c48d3598c9b; detail SHA-256 7e8b9744d84ac56883f865af01e80935610d16d26cdb9dc6d10c85944ca6a22f. This is HTML5 source adjudication only, **not execution of the application JavaScript or full DOM coverage**. Existing Scrapy source parity (1439 matching anchors, 276 shared unique link pairs) remains confirmed by the enhanced source comparison; summary SHA-256 592ac6d74f011572520aa6a6ade00f46b3fc06a630a33c617f2bc525b56e38a9. New output includes per-stratum counts and compact summary. No invented outcomes for unavailable fields.

## Actual durable List and professional audit review

Run the production scheduler on the 54 exact same responses with a synthetic robots 404 solely for isolated replay, no live transport. List mode completed, 55 fixture attempts (54 pages + synthetic robots), no stop, SQLite quick_check ok and zero foreign-key errors. Standard audit and findings computed successfully; reproducible CLI result SHA-256 eec60d2b564734ee0b94275cf201a17425145e98741e6e4ec367ea06ce0db75f.

| Rule | Observed findings |
|---|---|
| http.page | 54 PASS (status-only) |
| index.noindex | 10 FAIL, 220 PASS, 40 NOT_APPLICABLE agent-scoped results |
| meta.h1.missing | 2 FAIL, 52 PASS |
| canonical.missing | 52 FAIL, 2 PASS |
| canonical.invalid | 42 FAIL, 12 PASS |
| canonical.conflict | 54 PASS |
| canonical.target | 2 UNKNOWN |

Both explicitly nonexistent products return HTTP 200 and carry noindex. Both have missing H1 and applicable canonical missing. They are correctly excluded by generic noindex; HTTP status rule passes because it measures the observed HTTP status, not semantic existence. A dedicated possible soft-404 classification is not currently present. Do not equate noindex, missing H1, empty search results or matching title words with a confirmed soft 404 without a labeled positive/negative fixture and explicit evidence basis.

42 product/collection responses declare a canonical outside head; this is accurately retained by the source parser, independent lxml and script-disabled Chromium. Current audit flags canonical.invalid and missing applicable canonical. Next.js documentation explains user-agent-dependent blocking vs streaming metadata and HTTP 200/noindex for streamed notFound(). These are application behavior, not proof of actual search-engine error or crawler parsing defect. Before changing findings semantics, compare user-agent variants and complete application hydration with captured dependencies, retain raw placement evidence, and distinguish source-only or incomplete DOM from observed complete DOM. Official references: https://nextjs.org/docs/app/api-reference/functions/generate-metadata , https://nextjs.org/docs/app/api-reference/file-conventions/loading , https://nextjs.org/docs/app/api-reference/config/next-config-js/htmlLimitedBots , https://developers.google.com/search/docs/crawling-indexing/troubleshoot-crawling-errors .

## Reproducible experiments and remaining gate

- experiments/vendure_source_review.py: full source comparison, per-kind/locale evidence and compact counts.
- experiments/vendure_dom_source_review.py: deterministic stratified browser source DOM review (54 actually tested; future 200-500 route sample).
- experiments/vendure_durable_review.py: actual bounded List scheduler and professional audit with no network. Supply --corpus, --manifest-sha256, --output new directory; browser additionally supports --limit.

No runtime version or dependency changes. Full 2274 source comparison, native SiteOne comparison on this corpus, actual hydrated JS (200-500 selected routes), controlled user-agent variation and soft-404 specificity remain open. No P2 or stable 1.0 closure.
