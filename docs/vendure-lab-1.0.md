# P2 ? isolated full-stack commerce acceptance lab

2026-12-01. Engine 0.6.0-dev.11, main aa25820d6c4ee2d336529ed324a6754d258a8568. PR #28 accepted after Windows/Linux CI 46670303637.

## Environment decision

The operator authorized choosing a dedicated test deployment on the existing Ubuntu or Windows host. Ubuntu has 16 CPU cores, approximately 41 GiB available memory and 193 GiB free disk at preflight. Existing shared Docker daemon access is denied and the rootless runtime is not configured. Do not change Docker groups/socket, sudo rules, AppArmor, firewall, public DNS, existing services or production workspaces. Instead use an isolated native commerce application. Spree remains an optional separate Docker environment, not this deployment.

Actual Vendure Core 3.8.2 and AssetServerPlugin 3.8.2, Node.js 22.22.2, better-sqlite3 13.2.0, re2 1.27.2; official Next.js starter pinned at 7d06ae00e09684512ad13ef45077f06de838dc3d, Next.js 16.3.0. Upstream documentation: https://docs.vendure.io/current/framework/developer-guide/importing-data and https://github.com/vendurehq/nextjs-starter-vendure. The scaffold's official sample data and local image assets were obtained from the pinned @vendure/create@3.8.2 npm package. The upstream storefront lock failed npm ci because @swc/helpers was missing; repaired only the lab lock with npm install --package-lock-only, then clean npm ci passed (681 packages). Original and repaired hashes retained privately. Backend is an actual Vendure application using documented populate()/importer, not a simulated API. Added 1000 synthetic products, three variants per added product, two translation columns, nested category facets, brand/series, HTML technical descriptions/tables, known out-of-stock cases. No customer data, real payment or email integrations.

Backend and production-built storefront listen on loopback only. Two transient user services each have 2 CPU-equivalent quota and 3 GiB memory cap; build used 2 CPU-equivalent quota and 6 GiB cap, finished 26.831 s, 1.7 GiB peak. No privileged Docker or global runtime/package changes. Backend uses a separate SQLite file and random local-only credentials; no credentials or private host identifiers are committed. CSRF prevention enabled before normal runtime. SQLite is intentionally a test DB; no transaction/concurrent stock guarantees or production readiness claim. Services survive SSH sessions but are not configured to autostart after reboot. Use operator-authorized local capture then immutable offline replay; do not weaken SEOSled SSRF rules to allow private IP network crawling.

## Verified inventory and health

Actual Shop API pagination confirms 1054 distinct product slugs, 3088 variants, 9 collections. English/German frontend routes: 2108 candidate localized product URLs, not yet individually fetched. Twelve startup smoke requests returned 200, including both locale home pages, product and collection routes, search and pagination. The official Next.js production build succeeded. Two known missing products (en/de) deliberately included in the comparison return HTTP 200 rather than 404.

## First source comparison

Actual bounded local capture of 54 distinct routes (24 product, 18 collection, 2 locale home, 8 search/pagination/filter and 2 known missing product routes). One lane, no redirects, no auth/cookies, no external requests, max 2 MiB per body/32 MiB corpus. All 54 HTTP responses 200; 9391002 bytes, capture 7.576 s. Sealed manifest SHA-256 a848f10fa877323ee0921bae44cb4dda8748e5b4e0a688da74a7c29048b65b92. Transferred only the synthetic captured responses to the development machine, checked manifest and every response hash. Production inspect_response vs independent Scrapy/Parsel/lxml on identical source bytes, no network by SEOSled.

| Criterion | Result |
|---|---:|
| HTTP, Title, Description, first H1 (each) | 54/54 |
| HTTP canonical, X-Robots-Tag (each) | 54/54 |
| Applicable first HTML canonical | 12 match, 42 unavailable |
| First generic meta robots | 54 unavailable (scoped googlebot directives present) |
| Full-value list families compared | 7 x 54 matches |
| Internal anchor occurrences | 1439/1439, all 54 pages |
| Unique link pairs in requested shared sample | 276/276 |

No differing comparable first values or full-value lists; unavailability is not a match. Both parsers independently exclude invalid/non-head canonicals from applicable full canonical lists. Source inspection confirms 42 canonical declarations outside head; all 54 pages include generic and googlebot-scoped meta robots. This is characteristic of the streamed source and requires actual browser DOM and rule-semantics comparison, not blanket canonical repair. The two deliberately missing product pages have 200 status, localized Product Not Found titles, empty H1, no applicable canonical and generic noindex plus index/follow declarations; SEOSled reports noindex true. Potential soft-404 classification candidate, not a verified Google indexing determination and not yet a crawler defect. The explicit product fixture is the ground truth for missingness.

Comparison artifact SHA-256 be9f687c27a156d6542b0a8234a97f02430b5090fad03c2681d32b62187d5d71. Raw data and local deployment files remain outside Git. Reproduce the offline part with experiments/vendure_source_review.py --corpus /local/capture --manifest-sha256 <verified SHA-256> --output /new/local/review using independent Scrapy 2.20.0 environment.

## Next acceptance

Collect a bounded large stratified inventory of actual storefront responses (both locales, categories, pagination, faceted queries); verify graph/discovery and field applicability, then a 200-500 route browser sample with captured dependency policy and source/DOM distinctions. Compare with SiteOne and independent parser on exact comparable fields. Add redirect/trap/transport fixtures separately. Validate possible soft-404 and streamed canonical rule behavior against explicit fixtures; do not silently treat 200 as semantic content or a partial DOM as complete. Spree and representative authorized production-site comparison remain separate; this seeded commerce lab does not close P2 or stable 1.0.
