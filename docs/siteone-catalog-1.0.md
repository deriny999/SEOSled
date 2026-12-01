# P2 independent SiteOne comparison ? real saved catalog

**Follow-up (2026-12-02):** [full SiteOne commerce source comparison](siteone-scale-1.0.md) completed on all 2274 archived pages. Earlier SiteOne scale-pending statements below are historical. Other declared limitations remain.

2026-12-01. Engine 0.6.0-dev.11, integrated main 2578f2470d17cad8b2a51c168b4ce5e4c8fa3f7b. Operator Windows device reconnected; native install/upgrade acceptance completed on Python 3.14.7 (see crawl-delay-06.md).

## Scope

Actual official SiteOne Crawler Windows x64 release v2.5.1 (runtime version 2.5.1.20260627). Verified official release archive SHA-256 6b6758daa866df99d9bd7a020b51eaeca2d5f52f3172ec5270f9f96b964c16db, and checked extracted executable against the ZIP. Release: https://github.com/janreges/siteone-crawler/releases/tag/v2.5.1 .

Use the previously sealed Books to Scrape corpus, manifest SHA-256 722f10c870ee90a1c407d06b3babae29601b419e11f0c54be1b6516058699d4b. Verify all body sizes and hashes before replay. A temporary loopback HTTP server serves original HTML bytes and selected recorded headers/status at a neutral local origin, only the explicit sample and robots.txt. SiteOne uses URL list, single-page, assets disabled, one worker, bounded local rate/queue/visited URL budgets, no cache, SEO analyzers only, local proxy and isolated child process environment without API credentials. Production SEOSled inspects identical recorded bytes at the same local URL identity. No new public corpus collection or browser/AI/API invocation. This experiment compares metadata and observed status against identical inputs; it is not live HTTP transport parity or a whole-site discovery comparison.

The result joins exact local path identities and rejects duplicate rows; missing fields are explicitly unavailable. Compare first Title, first H1, first Description (normalize whitespace) and HTTP status. Empty optional values may legitimately agree. No inferred canonical, robots indexability, link multiplicity, JS or security-audit parity. SiteOne list mode does not enforce robots on explicitly listed URLs; the source catalog already passed its independent robots gate and this replay never expands the public site.

## Verified results

| Criterion | Pilot | Full catalog |
|---|---:|---:|
| Requested URLs | 20 | 1195 |
| Unique sample pages served | 20 | 1195 |
| SiteOne status and SEO rows (each) | 20 | 1195 |
| HTTP status matches | 20 | 1195 |
| Title matches | 20 | 1195 |
| First H1 matches | 20 | 1195 |
| First Description matches | 20 | 1195 |
| Different/unavailable fields | 0 | 0 |
| Local request count including robots | 21 | 1196 |
| Unexpected local request count | 0 | 0 |
| Local SiteOne plus production inspection elapsed s | 2.773 | 39.946 |

Pilot report SHA-256 321334875f1bc6e084358a2d1f10a245a4531e6b5bc85dba7714d62602e9d3c4. Full report SHA-256 ec4397bebe2c522c56c5dfe6cc19055c4d41666272eab29f87a7161c760d5018. All 4780 compared field values agree on the full sample. Timing is descriptive and includes both stages, not competitive throughput. Actual corpus, executable, logs, JSON reports and local application package remain outside Git.

## Reproduction and remaining gate

Run experiments/siteone_catalog_review.py with --corpus pointing to the sealed independent collection directory, --tool to the separately verified Windows release ZIP/extract directory, --output to a new local directory and --sample 20 or 1195. The script runs only its isolated loopback replay. The actual independent SiteOne binary (not a CSV adapter) has now been exercised.

P2 remains open: complex redirect/trap/transport cases, independent graph and remaining metadata fields, representative authorized production-site and JavaScript comparisons. Docker CLI was not detected on the operator host; Spree deployment remains a separate environment prerequisite. No host configuration or existing user installation was changed.
