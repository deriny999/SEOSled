# P1 — operational acceptance evidence (0.5.0-rc.1)

Acceptance completed 2026-11-30. This is bounded evidence, not a real-site throughput guarantee. All measurements use the operator's Windows PC. The installed release and working SEO data were not modified.

## P1.1 — actual durable synthetic crawl [PASS]

Source of the test harness: d325a66238e1db9ca2751c6e4fe841c2c9e676da; crawl/analysis engine 0.5.0-rc.1. Reproduction: experiments/scale_acceptance.py --pages 100000 --lanes 4 --output /new/local/fixture. No external HTTP during the scale test. A sequential in-memory reference and actual concurrent scheduler/parser/SQLite write path processed the same deterministic fixture.

| Metric | Result |
|---|---:|
| Requested page tasks | 100000 |
| Completed tasks including robots | 100001 |
| HTTP 200 HTML pages | 92640 |
| HTTP 404 | 4305 |
| HTTP 301 | 3055 |
| Recorded edges | 286350 |
| Pause checkpoint | 25023 attempts |
| Committed attempts at injected crash | 45022 |
| Abandoned reservations | 2 |
| Final committed attempts | 100001 |
| Pending / leased / failed tasks | 0 / 0 / 0 |
| Durable stage wall time including reference and validation | 4698.688 s |
| Final crawl DB | 299098112 bytes |
| Verified pause backup | 107859968 bytes |
| Final snapshot | 266965456 bytes |
| Resume child peak RSS (including report generation) | 1620389888 bytes |

The harness tested a real abrupt child exit before transaction commit, preserved every previously committed task/attempt/edge hash, recovered abandoned leases with different tokens, reconciled dispatch/attempt counts, and passed SQLite quick_check and foreign_key_check. Final digest matched the sequential reference exactly (excluding time-specific fetch evidence): f477e8402ec2371c4750c2cc81d3db805f74b41b715ab521ad8626439203738c. No earlier evidence was lost. The deliberately injected failure is not a production crash. An early preflight was stopped and the fixture-only deadline increased; that attempt is not included in the final measurement.

## P1.2 — deep analysis and exports on the actual frozen result [PASS]

The final source was imported into a new independent analysis workspace. No network requests. Original snapshot SHA-256 preserved throughout: 59a9c899a593113007a23bb45c38f88465eeea0f57ad6d74a67b65ccb1d22bd4. Rule index integrity verified; counts reconciled against all rows.

| Status | Count |
|---|---:|
| PASS | 2334100 |
| FAIL | 196945 |
| UNKNOWN | 37781 |
| NOT_APPLICABLE | 714468 |
| NOT_RUN | 100000 |
| Total | 3383294 |

| Metric | Result |
|---|---:|
| Import | 24.640 s |
| Actual analysis and export work | 214.828 s |
| Entire analysis acceptance stage (including independent artifact validation) | 286.609 s |
| Peak analysis process RSS | 1659760640 bytes |
| Analysis artifacts | 2826419542 bytes |
| Workspace | 3422355239 bytes |
| Finding-index construction | 135.703 s |
| Six professional exports generation | 42.969 s |

All six professional exports were generated and validated; XLSX sheet and finding-row counts verified, PDF signature and share redaction checked. Immutable source hash matched. Finding rows digest: 9cbbb79b514bd7287747d6ca3ee6778b63452f7bc19e1b1c3abebb819ffea33d. The scale pipeline completed with status passed; both subprocess exit codes 0. Combined stage duration 4985.297 s. The tests do not establish an unrestricted whole-site browser graph or large live crawl performance.

## P1.3 — bounded public live sandbox review [PASS for the specified sample]

Reproducible script: experiments/representative_live_review.py --live --output /new/local/live-review. The official sandbox describes both test sites at https://toscrape.com/. Same fixed URL population per site, one lane, same user agent, List mode, robots respected, 1.25 s interval, 40-request and 120 s run limit, 6-dependency-request per-page limit in JS. No interaction, authentication, external dependencies or user-site requests. Stop remaining modes for a host if acquisition fails or rate/outage response is observed.

| Site / mode | Requested HTML | Network attempts | Wall time s | DOM status |
|---|---:|---:|---:|---|
| Books to Scrape static | 4 | 5 | 5.682 | Not run |
| Books to Scrape full JS | 4 | 29 | 37.400 | 4 partial |
| Quotes to Scrape static | 4 | 5 | 5.595 | Not run |
| Quotes to Scrape full JS | 4 | 15 | 18.665 | 4 partial |
| Quotes to Scrape adaptive | 4 | 11 | 13.589 | 2 partial, 2 source-only |

All eight distinct URLs returned HTTP 200 in their respective modes; no extra saved pages, rate-limit/outage stops, or incomplete acquisition. In all three matched comparisons, the five source field families (Title, Description, H1, Canonical, scoped noindex observations) matched: 60/60 observations across comparisons. Observed DOM fields matched source fields in these selected samples. All ten actually captured DOM addresses explicitly verified. Books: source and DOM word/link occurrence counts match for all four selected catalog/product pages; browser captures remain partial (fonts/stylesheet/image blocks, including deliberately low per-page dependency budget). Quotes: JS pages /js/ and /js/page/2/ change observed word count from 4 to 248 and 4 to 575 in both full/adaptive modes. Static pages are intentionally source-only in adaptive mode, with matching source fields. In this single paired observation adaptive used 11 rather than 15 network attempts and 13.589 rather than 18.665 s; not a general speed guarantee. External stylesheet blocks remain explicit; no full-DOM or site-wide completeness inference.

Together with prior bounded crawler-test.com results in docs/hybrid-rendering-05.md, the specified sample covers ordinary HTML, catalog/category/product and JS-generated content. This closes the public-sandbox sample gate, not a claim about every production CMS or unrestricted rendering. No full commercial-site crawl was authorized or run.

## P1.4 — conclusions and next gate

P1 accepted for the documented scope. The current engine demonstrates durable 100k synthetic crawling and real offline analysis/export, and conservative evidence on the bounded public live samples. Bottlenecks measured: durable write throughput, findings index creation and export. Profile them in P3 rather than adding technologies prematurely. The adaptive strategy remains experimental. Full DOM coverage and generalized UNKNOWN reduction are not established. P2 must compare independent crawl outputs with verified collection settings and triage actual discrepancies. Preserve these frozen artifacts locally; raw data are not committed.
