# P2 — diverse real commerce snapshot extraction and durable replay

Date: 2026-12-05. Engine 0.6.0-dev.28. Research/test/documentation only.
PR #72 merged at fd8e5c4 after exact-head Windows/Linux CI 47462152809
passed; post-merge main CI 47504217757 passed.

## Corpus choice and rights

Zyte Product Extraction Benchmark, pinned revision
cba97d7a8d42aeefd4021bc15d482f297faceaa3:
https://github.com/scrapinghub/product-extraction-benchmark/tree/cba97d7a8d42aeefd4021bc15d482f297faceaa3 .
Upstream repository MIT notice, Copyright (c) 2021 Zyte, retained
with the private archive. Original third-party page content is not
redistributed. Use as a local parser/replay benchmark; upstream
product price/SKU/availability labels are not assertions about
SEOSled's supported SEO fields.

This 140-page corpus complements the previously accepted large
Samsung SpecsQA product corpus (2030 retrieval addresses) and the
controlled 2274-page Vendure and 1050-product WooCommerce lab
comparisons. It adds diversity across actual merchant templates,
including query/fragment variants. It is NOT a representative
1000-page sample of one public merchant, a current live site crawl,
or a live JavaScript acceptance. No bulk merchant-origin collection
was initiated without confirmed scope/permission. Klarna's larger
published product corpus has a noncommercial license; do not assume
it is appropriate for commercial tool development without resolving
rights. The actual public-commerce/JS scale gates remain open.

## Sealed acquisition and inventory

One HTTPS archive acquisition from the upstream pinned Git revision;
independent Git tree inventory verifies all 140 compressed HTML blobs
and three ancillary blobs (README, LICENSE, labels) against the exact
Git blob SHA-1 and size. No upstream code execution, arbitrary
archive-path extraction, merchant requests or collection of assets.
All raw archive and page-level receipts remain local.

Archive 14,911,395 bytes, SHA-256:
e4452d04827d7db7d019d698221ce7d37e71439c79c0a5f2136b239a12546562.
Verified staged manifest SHA-256:
c18570112cfc2906932768c003584678ecebfd1a19fb6243925808903b92be37.

All 140 data members are strict UTF-8, within 2 MiB per document;
83,843,685 total uncompressed HTML bytes. 140 unique original URL
labels and 140 unique normalized retrieval URLs, 62 origins/hosts,
138 HTTPS and two HTTP, 26 query-bearing and six fragment-bearing
original labels. Largest per-origin sample seven pages. Distinct
snapshot identities retained; no merging or additional requests
to variant or canonical addresses.

## Independent extraction and actual SQLite replay

Use the same established twelve-field Scrapy/lxml WCXB projection:
full title/description/H1/generic robots/applicable raw canonical
lists, H2/image/missing-alt counts, word count, text scope, normalized
text SHA-256 and raw anchor occurrence multisets. Extend with two
independent projections: literal JSON-LD script validity/root/types
and exact raw HTML alternate hreflang occurrences. No JSON-LD context
expansion, price, availability, product schema validity, language
registry, search indexing or browser hydration claim.

Production Dev.28 static parser reads the original stored bytes
under synthetic HTTP 200 and UTF-8 MIME envelopes. For durable
acceptance, group all 140 unique retrieval addresses by exact
origin and run the actual List scheduler into 62 fresh SQLite
databases per interpreter. Each group uses one synthetic robots
404 and a fetch adapter accepting only exact sealed addresses.
No redirects, new network requests, assets or canonical-target
probes; no actual server-status or robots-policy claim. Reconcile
each exact request multiset, complete state, SQLite quick_check and
foreign keys. Compare saved observations directly against the
independent per-member field hashes.

| Criterion | Result |
|---|---:|
| Distinct original / retrieval addresses | 140 / 140 |
| Field families | 14 |
| Direct field comparisons | 1960/1960 |
| Durable field comparisons | 1960/1960 |
| Anchor occurrences | 71377 |
| Same-origin anchor occurrences | 62903 |
| JSON-LD scripts | 142 |
| Invalid JSON-LD scripts | 2 |
| Positive literal Product type pages | 57 |
| Positive literal Offer/AggregateOffer type pages | 68 |
| HTML hreflang occurrences | 294 |
| Pages with applicable HTML canonical | 111 |
| Pages with generic robots meta | 50 |
| Pages with multiple H1 | 56 |
| Independent differences | 0 |

Agreement on invalid JSON or absent markup is not a claim that the
sites are error-free. The literal Product/Offer inventory does not
assert product entity association, full schema validity or extraction
of the upstream benchmark's labelled values.

Python 3.11.9 and 3.14.7: source summary/per-member receipts and
durable summary/differences byte-identical. All 62 corresponding
SQLite projections equal: 140 page tasks, 71492 edge rows, 202
deterministic attempts (140 synthetic document + 62 synthetic robots).
Four focused tests pass on each interpreter; three pass in minimal
application environment, one independent lxml/Scrapy case skipped.
No production runtime, version, dependency or operator install change.

Private aggregate receipt SHA-256:
- direct summary: 617ec0a5e108644576f582e3e02879eb22685f9baf636d901085e7d832f1825f
- direct per-member receipt: 14f1afbd4e98fa1aa3d61c78298aba7c2d1c31e3e7f72b63e7a3ff4e3f2328a6
- durable summary: c2942bf7562e2647a6b5551062e9390a7ce04d24cb6b99233447692878e5fe90

Reproduce from the exact verified archive:
`python -B experiments/zyte_product_snapshot_review.py --archive <pinned-archive.tar.gz> --output <fresh-review>`
then
`python -B experiments/zyte_product_durable_review.py --archive <pinned-archive.tar.gz> --review <review-dir> --output <fresh-durable-dir>`.
Use the existing read-only SQLite projection to verify interpreter
equality; do not request merchant origins.

## Extended large commerce regression (prepared, acceptance pending)

The new SpecsQA extended verifier uses the already sealed 2030
distinct retrieval DOMs, exact prior independent twelve-field
receipts and previous durable database read-only. Reparse on Dev.28,
compare prior field digests, independently compare literal JSON-LD,
raw hreflang and anchor multiplicity, and compare common simple
same-origin resolved-link occurrences using the bounded independent
URL oracle. Report other/unsupported raw occurrences separately,
do not count them as resolved-link matches. Also compare full
current raw/target occurrence multiset to the accepted earlier
stored projection. No archive scripts or origin requests.
Run:
`python -B experiments/specsqa_extended_markup_review.py --root <private-research-root> --output <fresh-dir> --workers 4`.
The original full corpus acceptance remains valid in its declared
scope. The new complete-run receipt is required before claiming
extended coverage or accepting this regression; do not count
console progress as completed acceptance.

P2 remains open for the complete extended regression, representative
authorized public commerce and JS/DOM scale coverage and unobserved
public positive HTTP Link cases. No release or production change.
