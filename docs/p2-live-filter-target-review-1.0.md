# P2 - candidate review for the remaining filtered-commerce gate

Read-only source/documentation review, 2026-12-07. No new automated
origin collection, no production engine/policy changes. The accepted
historical merchant facet corpus remains valuable source evidence;
it does not establish live filter behavior.

## Agenty: supplemental client-side interaction witness

The existing approved Scraping Sandbox is explicitly designed for
scraping/browser testing (https://scrapingsandbox.com/).
Pinned public source commit db031e8d9f3560b8391e48e5df8321cd9194c692:
https://github.com/Agenty/scrapingsandbox/blob/db031e8d9f3560b8391e48e5df8321cd9194c692/src/components/ProductList.tsx
and
https://github.com/Agenty/scrapingsandbox/blob/db031e8d9f3560b8391e48e5df8321cd9194c692/src/components/Pagination.tsx .
The listing uses a local product array, useState/useMemo, category
and search predicates, sort order and 24-item pagination. State
changes are not retrieval URL changes. This is a useful independent
interaction/visible-link control, not a set of separate crawlable
facet URLs. Do not inflate URL counts by counting UI states as pages.
The published source README sets a shared-service request-rate limit:
https://github.com/Agenty/scrapingsandbox/blob/db031e8d9f3560b8391e48e5df8321cd9194c692/README.md .
Respect the existing slower pacing and fresh robots before any
new approved capture. Do not test rate-limit/form/checkout flows.

## Spree: candidate for URL-state and modern storefront architecture

The earlier operator-approved isolated local Spree environment
remains a potential complementary fixture. Official storefront
source commit 510a4935666cbfb8c775d51c6c705e65ca363a02:
https://github.com/spree/storefront/blob/510a4935666cbfb8c775d51c6c705e65ca363a02/src/lib/utils/listing-search-params.ts
describes URL-based query/filter/sort state (including repeated
options) and ephemeral infinite-scroll pagination.
https://github.com/spree/storefront/blob/510a4935666cbfb8c775d51c6c705e65ca363a02/src/app/robots.ts
defines public source robots rules restricting certain query
patterns and account/cart/checkout routes. This source review is
not a verified deployed robots response, and it is not permission
to fetch alternative query spellings around those restrictions.
Live demo robots could not be verified through the research browser.
No live facet request was admitted. Prefer the already authorized
isolated local setup or a separately verified permitted read-only
target; do not relax the crawler's SSRF or origin policy.

## Admission criteria

Review fresh effective robots and published access terms, identify
actual ordinary category/product URL identities and explicit
supported filter states, and verify nonempty and empty-listing
witnesses in bounded same-response source and independent DOM
comparisons. Include canonical/directive behavior, ordered repeated
parameters, product-link occurrence sets, navigation depth and
unobserved targets. Separate URL-based facets from ephemeral UI
states. No unbounded expansion, account/cart/search acquisition,
payments, external assets or automated live capture without its
own approved scope. Retain the original archive/JS evidence.
This checkpoint does not satisfy the remaining real production
filtered-commerce gate.

## Additional published policy and fixture screening (2026-12-07)

The next gate is still a real, permitted filtered merchant scope,
not another arbitrary large static corpus. First-party Shopware
demo material describes a working test shop but requires account
and business details; the documentation describes password-
protected storefronts. Do not create an account or pretend that
these are public authorized production shops.
https://www.shopware.com/en/products/shopware-demo/universal/
https://docs.shopware.com/en/shopware-account/faqs/shopware-demo/

Open Food Facts publishes an actual product-data search API and
request limits, but is a data catalogue rather than a merchant.
The research web tool could not retrieve the robots file and
reported category-path access blocked by robots. Do not retry that
denied scope through another access path or treat the API permission
as permission for bulk HTML collection. For bulk use its official
data exports instead; this does not close the HTML merchant gate.
https://openfoodfacts.github.io/documentation/docs/Product-Opener/api/
https://openfoodfacts.github.io/documentation/docs/Product-Opener/v2/search/get-search/

TestingURL.dev explicitly documents crawler practice and offers
query-normalization, canonical and pagination cases, but its
catalogue is synthetic and its documented listing is not a
representative merchant facet population. The research web tool
could not retrieve its robots file. Not admitted for new automated
collection in this checkpoint. Existing controlled tests already
cover the main advertised cases.
https://testingurl.dev/

ScrapeBench is a potentially useful independent candidate discovery
index: its public dataset card describes February 2026 policy
snapshots, 1626 explicitly prohibited and 269 not explicitly
prohibited sites, with category and policy source fields. The latter
label is not an authorization or a current route-specific robots
decision. The CSV/viewer data could not be retrieved through the
research web tool; do not claim an extracted merchant shortlist.
Use the official published data only for candidate selection and
revalidate first-party current conditions before any bounded live
scope. No candidate admitted solely from this dataset.
https://huggingface.co/datasets/josephimperial/ScrapeBench

Decision: the existing Vendure observed listing-pair acceptance
and real archived merchant pairs remain valid, complementary
evidence. No new origin requests from SEOSled, no policy relaxation,
no invented real merchant acceptance. Explicitly retain the live
filtered-commerce gate and proceed with targeted permitted candidate
selection rather than more redundant diagnostic corpus replays.

## Pixi Beauty candidate disposition

A genuine merchant candidate was identified from a public
third-party policy survey, then checked against first-party pages.
The public listing and a tagged listing show a relevant complex
catalogue with filters, variants and incremental loading:
https://www.pixibeauty.com/collections/all
https://www.pixibeauty.com/collections/all/complexion
The published robots snapshot allows ordinary public storefront
HTML but restricts sorting, combined tags and multi-filter
parameters. The current first-party Terms & Conditions sections
12-14 restrict use beyond personal access without written consent
and address liability from automated collection. Reject this
candidate for project crawling unless the merchant authorizes
the exact research scope. The third-party screening label and
robots permission alone are insufficient. No SEOSled requests
or user accounts, shopping actions or contact messages initiated.
https://www.pixibeauty.com/robots.txt
https://www.pixibeauty.com/pages/terms-conditions

## Open Book Publishers rate-halt disposition

A real open-metadata book publisher was identified with a
multi-dimensional catalogue and sale of printed editions.
Published website license and robots observation supported
a small fixed seven-page preflight. The first actual honest-agent
robots request returned HTTP 429; stopped before all seven pages,
no retry or bypass. The actual preserved response also passes
the native one-attempt fail-closed durable regression on both
interpreters. [Evidence and limitations](p2-obp-catalog-rate-halt-dev29-1.0.md).
Punctum Books is a separate candidate but its current robots and
crawlable facet URL scope were not verified. Do not substitute
either research-screening result for real filtered-page acceptance.

## Pololu observed denial disposition

The operator authorized bounded merchant candidate selection.
Pololu's public product/category and comparison pages provide
a relevant technical catalogue. Fresh actual robots HTTP 200
explicitly denies /search; both policy implementations agree
that two fixed comparison URLs are denied and four ordinary
addresses allowed. Stop before any HTML acquisition, no bypass.
[Actual policy and native denial review](p2-pololu-catalog-denial-dev29-1.0.md)
passes on both interpreters with all 18 selected findings UNKNOWN
for the two unobserved URLs. This does not establish live
filtered-commerce acceptance. Continue independent P3 quality
work in parallel, without declaring the P2 gate closed.

## GPO Bookstore observed access halt

First-party public-information copyright notice (with exceptions)
and actual catalogue format/sort/page-size controls:
https://bookstore.gpo.gov/site-policies
https://bookstore.gpo.gov/searching-browsing
https://bookstore.gpo.gov/bestsellers
https://bookstore.gpo.gov/catalog/education-libraries
https://bookstore.gpo.gov/catalog/award-winners-features
https://bookstore.gpo.gov/ebooks

The copyright notice is not blanket automated-access authorization.
The research browser could not retrieve robots. Actual bounded
honest-agent fresh robots preflight returned HTTP 403, text/html,
5386 bytes. Only one request, all four selected listings unattempted.
Body SHA-256 2124104bef7660d969e4d76d08c634fe531f5bdac0fc6d25275196e5129ec395;
manifest de3bb5970c8b2ad46f1f61fa41f40f5a3b335387d653de75a52b31682759cc0f.
No retry, alternate access, form submission, or query enumeration.
No catalogue admission or new P2 coverage. PR #117 comment 7487616462.

## Completed local interaction witness and narrowed next gate

[Actual pinned Agenty interaction](p2-agenty-local-interaction-dev29-1.0.md):
142 browser states, 3065 product occurrences and 3775 DOM internal
anchors, all exact. Five complete 500-product sort populations,
all 15 categories, search, combination and empty controls.
Same retrieval URL throughout; native no-click root exposes only
24 products. No public-origin requests or live merchant claim.

Additional candidate screen: Blackwell's and National Academies
published terms expressly prohibit the relevant automated access
without permission. Exclude from automated collection.
https://blackwells.zendesk.com/hc/en-gb/articles/30579170096796-Blackwell-s-Website-Terms
https://www.nationalacademies.org/terms-of-use
Pressbooks Directory documents rich real multi-facet and shared
query behavior but is a free-book metadata directory, not a
merchant. Robots could not be verified by the research browser.
No automated project request admitted.
https://pressbooks.pub/guide/chapter/find-books-on-the-pressbooks-directory/
https://pressbooks.directory/
Heliaco is an actual print merchant; first-party visible collections
and multilingual catalogue are promising, but crawlable live
filter variants and current robots not verified. Do not turn
distinct curated collections into observed filter interactions.
https://heliaco.es/en/policies/terms-of-service
https://heliaco.es/en/collections/all
The Windows host has Node 24 but no Docker executable; avoid
bootstrapping an additional full Spree stack solely to repeat
already accepted lab scope. No new production target admitted in
this checkpoint. The remaining merchant gate needs an actually
authorized representative live facet scope, or an explicit
operator-approved revision to the acceptance criterion.
