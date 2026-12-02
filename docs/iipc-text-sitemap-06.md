# P2 — independent IIPC crawler tests and text sitemap candidate

2026-12-02. Base main 40ea89b39df2d37d3d26d10a9d244c8b4ca047a9:
application dev.19, engine dev.18, PR #44 exact-head Windows/Linux CI
46843473079 passed and installed same-engine acceptance completed.
Candidate application and engine dev.20; no public release.

## Independent benchmark

IIPC crawlertests: https://github.com/iipc/crawlertests (Apache-2.0),
pinned revision ad6590ec8bb58d47b880b583b714e474201e6218.
The published matrix https://iipc.github.io/crawlertests/ compares archiving
crawlers such as Heritrix, Browsertrix and Zeno. It is not a technical SEO
accuracy leaderboard: their WARC capture and interaction policies differ.

New experiments/iipc_fixture_review.py uses the upstream response builder
without starting sockets, actual SEOSled HttpTransport with a MockTransport
and synthetic DNS, production Spider scheduler with disk SQLite, independent
expected/forbidden URL, method and status assertions. One case per same-origin
profile; bounded 160 invocations, 120s per case, 120 page and resource caps,
one lane, no optional typed JS data approvals or external network. Browser
mode uses the existing sandbox/replay, no weakening of its policy. TLS and
actual network throughput are not tested. No WARC archive-completeness claim.

Initial Windows checkout had CRLF conversion of the hand-authored PDF;
57/58 cases completed, PDF builder failed. The exact-byte checkout with
core.autocrlf=false corrected the harness, not the crawler. Verify Git blob
hashes for upstream fixtures and response-builder sources, not just clean
git status. Combined fixture/source SHA-256:
14daf3c0b14f7b37c58534df9fdb0079d9ab82051040b8c9b6f98110b1a703a9.

| Same 58 static cases | dev.18 | dev.20 candidate |
|---|---:|---:|
| Completed / execution errors | 58 / 0 | 58 / 0 |
| Expected URL observations | 316 | 316 |
| Expected observed | 98 | 99 |
| Expected missing | 218 | 217 |
| Forbidden expectations / observed | 70 / 4 | 70 / 4 |
| Mock HTTP requests | 276 | 277 |

Nine cases meet every upstream expectation in the static baseline. These raw
denominators remain visible; absence of POST, cookies, cross-origin fetching,
streaming-media segments, speculative JS URL extraction, etc. must not be
treated automatically as defects in a noninteractive same-origin SEO crawler.
An HTTP observation is not a WARC capture. Pre-HTTP failures are counted
separately from actual mock requests (one unsafe_url in html-anchors).
The candidate changes only the sitemap case result. All 57 other cases have
identical saved tasks, links, sitemap gaps, counts and coverage after excluding
only observed_at timestamps; all disk DB quick checks pass, zero FK errors.

Actual isolated Chromium pilot (dev.18, five cases: js-dom-insert,
js-rendered-links, js-false-positives, html-not-links, html-template):
7/10 expected observed, 2/18 forbidden observed, 21 mock requests,
zero experiment errors. DOM insertion and template cases meet their
expectations; js-rendered-links remains partial. Do not equate complete
label with unrestricted DOM coverage or equate static-only metrics with JS.

## Confirmed SEO gap: text sitemap

The upstream robots.txt advertises a plain-text sitemap in addition to
XML and gzip XML. Dev.18 failed the text file as invalid_sitemap and did
not discover its one page. Text URL lists are supported by the Sitemaps
protocol and Google Search Central:
https://www.sitemaps.org/protocol.html
https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap

Dev.20 accepts bounded strict UTF-8 text (optional BOM, LF/CRLF, surrounding
ASCII space/tab and blank lines tolerated), only with plain-text MIME or
.txt/.txt.gz suffix and compatible binary/missing MIME. XML-looking input
continues the existing XML path, and HTML/JSON MIME alone cannot authorize
a text list. Existing compressed/uncompressed size, entry limits and XML
DTD/NUL protections remain. Fully qualified HTTP(S) URLs only; controls,
embedded whitespace, credentials, fragments, backslash and relative or
invalid URLs are not scheduled. Invalid and duplicate diagnostics retained.
Mixed lists preserve valid entries with limited coverage; no valid entry
or invalid UTF-8 fails closed. Use existing urlset graph/coverage contract,
with format=text diagnostic only for text. Existing robots, origin,
pacing, queue and URL identity policy unchanged. No new runtime dependency
or DB migration.

Paired IIPC sitemap case: 3/6 -> 4/6 expected observations; the text-only
page becomes HTTP 200, invalid_sitemap failure disappears, one additional
mock GET. Remaining two expectations are image sitemap URL and hreflang
alternate discovery; alternate evidence and archive fetch policy need
separate review. Do not automatically schedule every alternate or image.
Six focused new tests plus existing crawler/reliability/site-audit/findings
suite (67 total) passed on Windows Python 3.11.9, 3.11.15 and 3.14.7.
Three offline adapter contracts passed. The first test assertion used an
incorrect relative count of three; corrected to two actual relative or
network-path entries (the comment is invalid, not a relative URL).

Other prioritized investigations: html-not-links actually fetches textarea
and xmp false links on 3.11.9; both are avoided on 3.11.15 with the same
fixtures. Confirmed interpreter-dependent parser gap, not corrected here.
Legacy encoded query variants (url-encoding) require byte-identity and
browser adjudication; do not normalize away differences. Anchor whitespace,
area links, iframe/resource relations and metadata refresh need explicit
SEO policy review. No blanket archive feature expansion.

## Reproduce

Use a separate clone of IIPC with core.autocrlf=false and exact pinned
revision. Experiment-only Brotli 1.1.0 and zstandard 0.23.0 are used to
generate the upstream fixture encodings; not added to SEOSled requirements.
Run python -B experiments/iipc_fixture_review.py --upstream /local/iipc
--output /new/result --disk (all static cases); optional --mode javascript
and repeatable --case. Keep all raw corpora and snapshots outside Git.

Evidence SHA-256:
- dev.18 exact static summary: cafa741c8e8fbc7d7b7a4aa2f43e11b8d6963b8d9339d21662e11061e5a1daa9
- dev.18 five-case JS summary: c68d980652b0ed97c692a1a605e97e400d50e77092c98d902be3b3d333d96766
- dev.20 full static summary: 14fb0cc27cb15c7955b6846e2bb7c6ac174bb907167708ef9097d3427594a09c

## Representative site acquisition — still open

Operator chooses independently sourced complex projects, not own client sites.
WebArena-Verified Magento storefront is a priority full application
(https://servicenow.github.io/webarena-verified/dev/environments/).
The optimized shopping image is documented at 13.3 GB versus original
117 GB. Do not pull/run until an authorized isolated container engine and
resource budget are verified; no public port, privileged container, host
mount, automatic restart or production changes. Home Ubuntu SSH preflight
currently fails; Windows WSL Ubuntu-24.04 has resources but its configured
Docker socket denies access for the existing user. No Docker permissions
or system service configuration changed. No Magento image pulled or site run.

Archive fallback: Common Crawl CC-MAIN-2026-47 (November 2026) and
Open Food Facts catalog as a candidate rich multilingual product corpus.
Only the public archive/index, not the production catalog, was queried.
A bounded index pagination request returned HTTP 200 with one block/page,
but the request for matching HTML product index records returned 502.
No bodies downloaded, no sample size claimed. A later successful index
inventory, deterministic strata, bounded WARC range acquisition and verified
same-response comparison are required. Respect archive limits and the
source's data licenses (https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/tutorials/license-be-on-the-legal-side/).
No inference of real-site JS or unrestricted graph completeness from IIPC.

Native clean package and cross-engine acceptance passed on Python 3.14.7 for
e1770be1aa46a2e6ac77f9dd13c1be446e0da743 (63 files; SHA-256
69b3e93b5493d9cb18323b5741cdb0ed4c48ab58a7ee6ddf0b411603f953aa58).
The initial Windows CI failure was fixture-only root comparison, corrected
in aac7f53; path escape and exact-byte validation retained. Exact-head
Windows/Linux CI 46868746084 passed; PR #45 integrated at eb3ae411.
See rawtext-compat-06.md for the next parser correction. P2 representative
real-site gate remains open.
