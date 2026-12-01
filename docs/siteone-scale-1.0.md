# P2 — full independent SiteOne comparison on the sealed commerce corpus

2026-12-02. Runtime SEOSled 0.6.0-dev.13. Integrated base 672ec2beb8c1bc4c73c513816afefef1646f4261 (PR #35 accepted after Windows/Linux CI 46743569335).

## Verified platform release and scope

The existing Windows adapter was extended to Linux x64. Official release v2.5.1 (runtime 2.5.1.20260627) from https://github.com/janreges/siteone-crawler/releases/tag/v2.5.1 . Linux archive siteone-crawler-v2.5.1-linux-x64.tar.gz, 10876162 bytes, published SHA-256 09278d958d4a087fa46093805cd33b085b96618001dd31d45c448ad724c9024e; both downloaded archive and extracted regular executable checked against the exact release member. Windows archive retains SHA-256 6b6758daa866df99d9bd7a020b51eaeca2d5f52f3172ec5270f9f96b964c16db. Unsupported platform, tampered archive or changed executable fail closed. No privileged installation, system proxy or TLS policy changes.

Actual full comparison code bdb74735cac7b9b0392ea39027c62231c67d05cd ran directly on the authorized Ubuntu lab host (Python 3.12.3) alongside the sealed 2274-response Vendure archive. Verify every body size and hash, the complete manifest c1486d330170c5bdb58e54f26c127f633f777b60f4641dbf09e411e029c3427a and exact path/query identities. A temporary loopback HTTP server serves only the recorded URL list and synthetic robots 404. SiteOne uses one worker, bounded local rate (50 requests/s), no cache/assets, SEO analyzers only and a local proxy that rejects outside authorities and CONNECT. Child environment excludes API credentials and existing user config. No raw capture transfer, new public crawl, storefront network collection, browser hydration or comparison with an unavailable Screaming Frog binary.

The full corpus is actual HTML from the isolated Vendure application, populated with synthetic products. Identical recorded bytes and HTTP status are used by both tools. No independent live transport, full Spider graph, indexability or speed equivalence is inferred.

## Verified full comparison

| Criterion | Result |
|---|---:|
| Shared status rows | 2274/2274 |
| Shared SEO rows | 2274/2274 |
| Unique selected URLs served | 2274/2274 |
| HTTP status | 2274/2274 |
| First Title | 2274/2274 |
| First Description | 2274/2274 |
| First H1 | 2274/2274 |
| Total matching comparable fields | 9096 |
| Different / unavailable values | 0 / 0 |
| Total loopback requests including robots | 2275 |
| Duplicate sample requests | 0 |
| Unexpected local / rejected proxy requests | 0 / 0 |

Elapsed 109.067 s (SiteOne execution and native inspection; not a competitive network benchmark), command exit 0. Report SHA-256 62a064cbce52350fae720e304c2439bd7c7a250ea679936673aaab916293590d; summary cfc2089629f24be30181b7e0cbd0943e848644fdcfc069cda389a6e9e3cd1ea9; differences (empty array) 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945; request log 7c4db945d4380b67cd814984b068e6ebb6ac80a2212bfff5db11529ab3bd3ff2. Both commerce services active after completion.

Real Windows regression against original 54-route pilot: all 216 values agree, 55 local requests, zero duplicates, unexpected or rejected proxy requests. Report SHA-256 bd82c890d8f01736718435775662e795313303fd7ca0ccebb4ba272a23ad9159, elapsed 4.454 s. Eleven initial targeted contracts passed on each platform.

The actual independent SiteOne scale gate for this corpus is complete. Full P2 still requires representative authorized production-site comparisons and explicit unresolved dependency/coverage limitations.

## Extended saved-report comparison

Code 673a0a6c7640422e4e843187479f737c4098d78c adds offline comparison of first meta keywords, OG Title/Description, Twitter Title/Description, H2 count/values and generic noindex projections. SiteOne emits a display tree of headings (up to H3), and its v2.5.1 Rust source uses the first matching meta robots element and substring matching. Compare this first-only observation separately from SEOSled's aggregate generic noindex. Do not equate this with indexability, scope-specific rules or header interpretation. Heading text with ambiguous appended SiteOne [#id] notation and native truncated values is explicitly unavailable rather than a match. First optional values may both be blank; populated-page denominators reported separately. Source references: https://github.com/janreges/siteone-crawler/blob/v2.5.1/src/analysis/seo_opengraph_analyzer.rs and https://github.com/janreges/siteone-crawler/blob/v2.5.1/src/analysis/result/heading_tree_item.rs . Three new contracts (14 combined) passed on Windows and Ubuntu.


## Verified extended results

The sealed report and every archived body were validated again. All 2274 exact route identities are present in each SEO, Open Graph and heading table. Actual Ubuntu invocation finished with exit 0 in 60.83 s, comparison elapsed 59.110 s. Extended summary SHA-256 b01057aaf5347d31ff1d2c880b27c1974244bd348db0363e995309d7a399d76d.

| Projection | Match | Different | Unavailable | Nonblank or positive pages |
|---|---:|---:|---:|---:|
| First meta keywords | 2274 | 0 | 0 | 0 |
| First OG Title | 2274 | 0 | 0 | 2274 |
| First OG Description | 2274 | 0 | 0 | 2274 |
| First Twitter Title | 2274 | 0 | 0 | 2274 |
| First Twitter Description | 2274 | 0 | 0 | 2274 |
| H2 count | 2274 | 0 | 0 | 2266 |
| Ordered normalized H2 values | 2274 | 0 | 0 | 2266 |
| First-only meta robots noindex projection | 2274 | 0 | 0 | 56 |
| Native generic noindex vs SiteOne robotsIndex | 2274 | 0 | 0 | 56 |

20466 extended comparisons and 9096 base comparisons, 29562 matching observations in total, no different or unavailable comparisons in these defined projections. These are comparison counts, not independent unique SEO properties: the two robots projections overlap intentionally. Meta keywords are absent in the whole fixture, so this is not a test of nonempty keywords extraction. H2 values with ambiguous heading-ID presentation and truncated native values would have been withheld; no such case occurred. The actual corpus has matching first-only and aggregate generic noindex results, but the control test demonstrates why these rules are not equivalent in general: a later noindex declaration may change the native effective observation without changing the SiteOne first-only result. No Google index state inferred. Canonical and full robots semantics were verified separately with the earlier Scrapy and isolated Chromium experiments, not asserted from these SiteOne fields.

Reproduce the full base run with experiments/siteone_catalog_review.py --vendure-case scale --corpus /local/capture-scale-1 --tool /local/verified-siteone-release --output /new/local/review . The extended reviewer experiments/siteone_extended_review.py requires the exact recorded SiteOne report SHA-256 and same sealed source manifest; it does not fetch any event-log URL or perform another SiteOne crawl. No raw HTML, third-party binaries, report bodies or host credentials committed. No production code, runtime policy or application version changed.
