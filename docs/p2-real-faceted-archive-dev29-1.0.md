# P2 ? paired real archived faceted retail source acceptance

Base: e1214da928fb2048e91a637e8860df2f5892b5af (PR #93).
Engine 0.6.0-dev.29. Research/comparison only.

## Purpose and selection

The completed IKEA archive contains genuine product/variant links but
insufficient filtered-route observations. Reuse the already sealed Common
Crawl CC-MAIN-2025-43 static jump index, no new index API or retailer requests.
Home Depot's public faceted URL structure is described at
https://ecommercetuners.com/seo-for-ecommerce-product-listing-pages/ .
Archive indexing/range format: https://www.commoncrawl.org/cdxj-index .
Select ten exact compressed index ranges, 2729225 bytes, 30000 CDXJ rows.
Fixed candidate inventory 13025 distinct URLs: 6259 Home Depot coded
category URLs, 4286 Home Depot products, 2010 REI /f/ routes, 470 REI base
categories. These are archive metadata candidates, not live observations.
The first Home Depot shape buckets are coarse string classifications:
literal uppercase-Z delimiter audit finds 461/2626/3148/24 category
URLs with 2/3/4/5 code components; do not equate a component count with
an observed number of applied filters. Paired selection independently
requires the exact indexed parent and preserves uppercase-Z separators.
203 candidate Home Depot pairs across 99 bases and 377 REI pairs across
184 bases. Deterministically choose 30 distinct base/facet pairs per host,
one facet per base, 120 unique URLs. Exclude tracking/query, account/cart
and unreviewed route shapes. No attempt to defeat retailer access controls.

Pilot: 24 actual WARC records, all verified, 3075317 compressed bytes.
The first positive-only listing gate withheld two Home Depot pages despite
valid HTTP/HTML: source confirms 0 Results, explicit no-products message,
and no-products container. Preserve failed pilot listing receipt. Accept
explicit empty category as a distinct positive observation, not product
link evidence. Both interpreter source and pair comparisons pass; immutable
pilot receipt admits remaining 96. All 96 exact ranges complete, 12527979
compressed bytes, no retries/redirects. All 120 historical HTTP 200 HTML
records verified by original target/date, WARC block and CDXJ payload
digests. Original robots not observed; synthetic fixture robots used
only for offline replay. No scripts/assets fetched, no retailer traffic.

## Full comparison, both interpreters

| Observation | Home Depot | REI | Total |
| --- | ---: | ---: | ---: |
| Observed HTML | 60 | 60 | 120 |
| Metadata families each direct/stored | 420 | 420 | 840 |
| Content/literal markup fields | 540 | 540 | 1080 |
| Internal anchor occurrences | 14864 | 66292 | 81156 |
| Observed graph pairs | 203 | 641 | 844 |
| Durable edges | 15876 | 67012 | 82888 |
| H2 | 570 | 403 | 973 |
| Images / missing alt | 3387 / 519 | 8295 / 70 | 11682 / 589 |
| Literal JSON-LD scripts | 60 | 67 | 127 |
| Comparable differences | 0 | 0 | 0 |

All 120 canonical targets self, generic noindex absent, no invalid JSON-LD.
New independent 27-rule verification: 121598/121598 state
comparisons and 600/600 graph fields, zero omissions/differences.
59059 internal unique pairs, 844 observed targets, 58215 UNKNOWN.
85 pages image-alt FAIL confirmed against independent HTML.
The canonical rule oracle's earlier limited Link grammar withheld all
pilot canonical rules because these pages contain preconnect hints.
Extend research oracle only for explicit reviewed preconnect-only syntax,
including the observed valueless crossorigin flag, not arbitrary Link
parameters. Tests reject canonical/anchor/conflicting rel. Accept the
actual UTF-8 Content-Type whitespace spelling in the research adapters
without rewriting the original captured headers.

Product-anchor witnesses: 4181 occurrences. 104 pages with product
anchors, five confirmed-empty Home Depot facets, eleven Home Depot
pages with literal Product JSON-LD but no ordinary product anchor.
Initial full pair gate withheld these eleven despite perfect static
comparison. Source inspection and independent JSON-LD projection
confirm structured product evidence; preserve initial failed pair
receipt, classify separately, rerun only pair comparison on accepted
Py314 databases. Py311 full replay and final pair acceptance equal.
665 literal Product nodes across Home Depot (not unique SKUs or product
pages), 725 Offer-family nodes. 55/60 pairs differ in literal product
link sets; capture dates may differ, no causal filter-interaction claim.
The source graph does not invent missing product anchors.
All ten origin-specific comparison files, both source SQLite projections
(122 tasks/82888 edges/122 attempts), pair receipt and independent rule
receipts equal across Python 3.14.7 and 3.11.9.

## Evidence and remaining gate

Candidate inventory SHA-256 64d9d7a97460e501997a75a14a0e5225e51014cb915a6f4c35dbc0b856493f36.
Index plan 44d70b626a947aba81b8e64a9b801f3153c9fa1417256f2fdf10498ef11f3752.
Index capture d9d67d69244d7519df97d0c782bc76cc59d3825a5fb632c605ce9aa51ac58cea.
Pilot WARC manifest 3438cec09fad15fd720886fbe53db4295b239f869073609c3ee706e1d0797129.
Continuation WARC manifest f52086eec6ad4ee25e944eabc7deba173a2b6ef3946289fb1f2b3d26ffc326e2.
Full acceptance d77630fc49d308af0dec1af093e653acd36d10a75855ef956663d6e5a89b4148.
Full pair receipt 927c1245f5dae10433ba0e7c5d6396212b7430ef63e7535f4ecbc9a7813b3f66.
Home Depot rule receipt 1e012ec074dcc6a191ed5443bf0ee5f82331cfc44f28b28d01005100dcc77446.
REI rule receipt e2cdc1e2135970993e740102a4dc39e0d946848c6b26f859f3778e738439b362.

Six new focused contracts; 27 related tests pass on each research
interpreter. Research-only changes, no app/engine/network-policy
change. Use the exact sealed archive data and comparison scripts
commoncrawl_faceted_index/pairs/review/rules; review and seal offline.

Decision: do not keep the previously accepted 2274-page local Vendure
archive on the critical path just to rerun static observations. Current
200-route Vendure source/browser acceptance and prior full archive
evidence remain distinct and valid for their recorded scopes. No user
action or access-setting change required. If a concrete new regression
requires that archive, recover it through authorized existing access
or an equivalent validated corpus. No need to delay representative
real-site JS work. Static real facet source comparison now has positive
evidence on two distinct merchant architectures. The remaining
representative live JS and live filtered-route behavior gates are not
closed by archived HTML; use an explicitly permitted bounded target
scope, same-response independent browser checks and current robots.
Prefer completion of the existing reviewed React.dev sample where
authorized, rather than another repetitive static archive. Do not
claim live site acceptance or stable 1.0. Exact-head CI required.
