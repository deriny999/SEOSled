# P2 - actual local Agenty listing interaction and native scope

Base PR #118 integrated 72316ed38f68053d92d1c4854af64ad9d4bae110,
exact-head Windows/Linux CI 47860358505 and integrated main CI
47862463251 PASS. Accepted app Dev.35, engine Dev.29 unchanged.

## Pinned actual application, not a rewritten faceted fixture

Agenty explicitly publishes the scraping-practice application:
https://github.com/Agenty/scrapingsandbox/tree/db031e8d9f3560b8391e48e5df8321cd9194c692
and https://scrapingsandbox.com/ . Clone the exact public commit
db031e8d9f3560b8391e48e5df8321cd9194c692 into an isolated local
Windows lab. Retain original locked dependencies, listing/card/
filter/pagination components and generated product data. Only
next.config.ts and src/app/layout.tsx differ: remove Cloudflare
development initialization and external Google font download.
Both files verified byte-for-byte against the explicit local
transformation of the pinned upstream contents after the run.
Node 24.21.0, Next.js 16.1.5. Actual npm ci and production
Turbopack build completed, 508 static pages generated including
500 product detail routes. Do not count unvisited product pages
as observed SEO pages. Initial whitespace check stopped before
npm execution, corrected one trailing blank line. No dependency
version changes or npm script-approval relaxation.

The original deterministic upstream generator yields 500 sample
products, 15 categories. Independent Python selection oracle
uses exported raw product data and a separate Node en-US
collation witness; all other search/filter/order checks are
computed independently of the actual React component. The
actual app is served only on a fresh loopback port. Browser
runs with the production protected launch helper, en-US/UTC,
routes fulfilled from bounded local GET responses. External
images and uncontrolled requests are blocked; no public
sandbox requests, credentials, checkout, forms, rate-limit
testing or external assets. No production crawler policy change.

## Actual interaction matrix

| Stratum | Executed states | Product occurrences |
| --- | ---: | ---: |
| all_default | 21 | 500 |
| all_name | 21 | 500 |
| all_price-asc | 21 | 500 |
| all_price-desc | 21 | 500 |
| all_rating | 21 | 500 |
| category | 29 | 500 |
| clear | 1 | 24 |
| combined | 1 | 6 |
| combined_empty | 1 | 0 |
| search | 5 | 35 |

All 142 states completed in 26.3888s actual browser interaction.
All five full sorting sequences traverse exactly 500 distinct
IDs each (2500 order witnesses). Category states cover all 15
categories with actual page buttons. SKU/title/vendor/tag search,
combination, explicit empty and clear controls all match.
Compare exact ordered href, title, vendor, SKU, category,
price and rating for 3065 card occurrences (21455 value checks).
No page errors. Both empty states have the positive empty
message and zero product cards. All states retain the exact
same retrieval URL, not 142 independent crawlable URLs.
15 local document/asset GETs (one root plus 14 actual assets),
770175 asset bytes. External image requests blocked (3127);
one unapproved same-origin fetch blocked. Preserve counts;
not an unrestricted or complete network-hydration claim.

## Actual saved DOM / native parser comparison

Seal original SSR HTML and all 142 serialized browser DOMs
(19515177 DOM bytes), source, data, plan and manifest hashes.
Independent Scrapy/lxml extraction and actual Dev.29
inspect_response: seven metadata families match per state,
1001 checks including the initial source; exact internal
anchor multiset and product link order. 3775 DOM internal
anchor occurrences, 3065 product anchor occurrences, plus
29 initial source links including 24 product targets. Matching
empty metadata lists are not positive canonical evidence.
All 142 DOMs and source use the one actual retrieval address.
Do not insert states into a durable crawl queue as different URLs.
Both actual Python 3.14.7 and 3.11.9 offline reviews equal.
Repeat both read-only after adding saved card value/order
validation; all four receipts byte-identical:
c980037b1d3fa30524133d21d15ac7ae4dfbbb90e5cf1ea5c6b9e903fa6fe00d.

Manifest: ee9ee0b10b5522852dddbcaf372df990fb3b2405c04d512a60ce66323e2c50ab.
Source: 46e5fbac5e18f3d452e7c480ad8a1fd7f35606215a75ab820a8c966aad0b12db.
Data: 62bb7ad28f66c46657e31a13a6b2b18aeef732c7f039c2d931b811a5c6d907f0.
Plan: 4638628ea34d5965ff85591c0c884c580e07c62866668266ec99def8ed8600b7.
DOM projection: 47b123936ddbb87be409a14934d3fe93b1f6bd91cf175115e65fa20c7465f1b7.

## Native browser no-interaction control

Use original observed root body and all 14 asset bodies from
the actual same build, verify every body against capture
hash, reconstruct appropriate MIME headers for the isolated
worker. Actual production ReplayBrowser (Dev.29, Python 3.14)
with current protected browser policy captures the original
root address. Exactly product IDs 1-24 present, same as
independent default state and source. 476 further products
are interaction-only within this listing; none inferred as
observed root links. 38 network_disabled events retained,
zero worker errors. This preloaded worker control is not a
durable scheduler dependency/discovery trial. The native
renderer does not execute user clicks; direct parser review
of captured interaction DOMs does not add such a feature.
Root replay receipt d4cbe05404e2f60dc5751213b29f9553423a43a1c4b9b65d67d2d81b95912a89.
Original receipt field manifest_sha256 stores source-body hash;
new reproduction script names it source_sha256. Original bytes
preserved.

## Tests, decisions and limits

Five focused contracts each on Python 3.11/3.14 PASS. Initial
post-capture preparation helper had an escaped-backtick anchor;
corrected only research helper, added explicit layout contract,
reverified actual local config and all sealed results.
No new confirmed production defect; retain current retrieval
identity, renderer and network policy. This is a new actual
interaction experiment on a public open-source *test*
application using generated sample products. It complements
the earlier 199 actual public product source/partial DOM
acceptance, the local Vendure URL-facet evidence and historical
real merchant facets. It is not a new live real merchant crawl.
Do not close P2 permitted live merchant gate or claim stable
release. No user installation change.

Reproduce with fresh exact upstream checkout:
- python -B -m experiments.agenty_interaction_review prepare --source <checkout>
- npm ci and npm run build in that local checkout (TZ=UTC, telemetry disabled)
- python -B -m experiments.agenty_interaction_review capture --source <built-checkout> --root <fresh-capture>
- python -B -m experiments.agenty_interaction_review review --root <capture> --output <fresh-receipt>
- python -B -m experiments.agenty_interaction_native_root --source <same-build> --root <original-sealed-capture> --output <fresh-receipt>

The native root script is explicitly pinned to the actual
original manifest, not a new recapture. All raw bodies, build,
product dataset and detailed private receipts stay outside Git.
