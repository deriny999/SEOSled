# P2 - Vendure observed listing and facet-pair acceptance

Base PR #106 integrated at 2aff0eaacad27220f01384a0b076fa77c10c4c57,
exact-head Windows/Linux CI 47775560921 PASS. Engine Dev.29,
app Dev.30 unchanged. New read-only research comparison of the
accepted 200-route isolated local Vendure/Next.js sample.
No new requests, new browser executions, interaction, or deployment.

## Evidence and comparison contract

Use the exact 162 already observed collection and search listing
routes among the 200 sealed routes (both locales). Verify the
pinned source sample, current matrix and batch receipts, previous
independent browser observations, separately executed content
reference, and equal saved source projections from Python 3.11/3.14.
For each listing, preserve the exact URL, path, locale and ordered
query pairs. Do not collapse repeated facet parameters, count
card text as a link, or treat empty product-link sets as failures
without an appropriate witness.

Compare exact product-target occurrence multisets in independent
Scrapy extraction and saved native static edges, then saved native
DOM edges and both actual independent browser references. Check
the recorded generic meta robots and HTML canonical declarations
against the independent DOM. Compare each variant's literal
observed product membership and occurrence counts against its
observed base listing in the same locale. No assertion of all
database products matching a filter or a live click transition.

| Listing type | Pages | Product-link occurrences | Base/variant pairs | Changed membership | No product links |
| --- | ---: | ---: | ---: | ---: | ---: |
| collection | 18 | 210 | 0 | 0 | 0 |
| collection_pagination | 54 | 576 | 54 | 54 | 6 |
| collection_sort | 36 | 420 | 36 | 32 | 0 |
| facet | 24 | 92 | 24 | 24 | 0 |
| facet_combination | 8 | 8 | 8 | 8 | 4 |
| search_pagination | 14 | 168 | 12 | 12 | 0 |
| search_term | 8 | 50 | 8 | 8 | 2 |

162/162 listing product-link projections agree on both static and
rendered comparison paths. All 1524 occurrences agree on all those
paths; source and DOM product-link multisets are identical within
this observed population. 142 same-locale base/variant pairs,
138 differing memberships/occurrence sets. All 32 facet variants
differ from their base, including all eight repeated-parameter
combinations (order retained). Four combined facet pages have no
product links. Six collection pagination pages have no product
links. Both explicitly known empty search controls have no product
links in source or DOM. The other empty link sets are literal
observations, not a claim of independently verified zero stock or
an empty backend result. 54 search/facet rows have observed generic
noindex and no HTML canonical; these are application behavior,
not proven Google indexing status or a crawler error.

Both actual independent research interpreter reviews have the
identical SHA-256: 97f37911337f9410af82ec05c57fb954c57f0ccd2f9bef39ff769f80757d2f4a.
Five new focused contracts pass per interpreter.
No private raw responses, per-page records or deployment paths
are committed.

Reproduce with `python -B -m experiments.vendure_listing_pair_review
--root <sealed-root> --output <fresh-receipt>`.
The same current renderer and previous independent browser evidence
are reused read-only; no new browser/network runs. This is a distinct
pair-based analysis of previously accepted pages, not 162 additional
new real-site observations. It strengthens the exact URL-facet
witness but cannot close the live production filter behavior gate.
Do not relax crawler policy, claim full hydration or repeat source
archives to manufacture larger coverage.
