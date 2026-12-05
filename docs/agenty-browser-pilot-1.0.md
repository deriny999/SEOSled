# P2 — permitted public Next.js browser pilot (Agenty)

Date: 2026-12-05. Engine 0.6.0-dev.28. Research/test/documentation only.
PR #74 merged at 3ea35fe after exact-head Windows/Linux CI 47506502188;
post-merge main CI 47508519199 also passed.

## Source and permission

Public web scraping practice site https://scrapingsandbox.com/ .
Source reviewed at:
https://github.com/Agenty/scrapingsandbox/tree/db031e8d9f3560b8391e48e5df8321cd9194c692 .
Published README invites browser/scraping tests and specifies a ceiling
of 60 requests per ten seconds. The pilot uses a single lane with
three seconds minimum between completed responses and next requests,
actual robots and dual Protego/native policy agreement, bounded bytes
and time. No retries, redirect following, cookie carry-over, external
origins, authentication, form submission, rate-test route or interaction.
This is a publicly hosted real Next.js application with a generated
catalogue of 500 sample products; not a live commercial merchant.

## Sealed acquisition

Actual four-page selection from home HTML: 24 observed product links;
first, middle-index and last routes chosen deterministically (1,13,24)
plus the homepage. Capture robots.txt, sitemap.xml and only declared
same-origin typed Next.js build dependencies under /_next/static/.
Validate exact URL/MIME, body hashes, request history and declared scope.
All 24 HTTP responses status 200, 1,253,770 body bytes, 76.702 seconds,
no halt. 4 HTML + 1 robots + 1 sitemap + 14 scripts + 2 CSS + 2 fonts.
No other network requests; source and dependency bytes stay private.
The captured header scope is deliberately bounded, not a full response
header inventory. Preserve supported captured CSP when replaying.

Manifest SHA-256:
bef649b5e6dc72ac3d248c5cd56db32733db1a71db942dd702dc35f2ef151380.

## Actual isolated Chromium vs production browser

Reference uses the same installed Chrome 158.0.8127.108 as the native
worker, with sandbox enabled, dead proxy, offline contexts, closed
websockets, blocked service workers, no downloads, exact sealed response
fulfillment and no external requests. Fresh context per page; declared
script/style/font allowlist by URL and resource type, same user-agent
and 1.2-second post-DOMContentLoaded wait. No runtime policy relaxation.
Native uses actual Dev.28 full-render List scheduler with its ordinary
dependency discovery/checks and a fixture fetcher; absent dependencies
fail closed as local unavailable. Both capture address and document
identity verified on all four pages.

| Result | Count |
|---|---:|
| Verified reference DOM | 4/4 |
| Verified native DOM | 4/4 |
| Positive reference React attachment witnesses | 4/4 |
| Title/H1/description/generic robots/canonical/internal anchor multiset | 24/24 |
| Independent field differences | 0 |
| Source-to-reference changes across the six compared families | 0 pages |
| Native partial DOM | 4 |
| Reference JavaScript error pages | 3 |
| Reference blocked-resource pages | 4 |

The source-to-DOM result is restricted to six families, not equality
of the complete page text or DOM. Reference blocked events: 30 image,
14 other, 4 fetch; images are external placeholder assets, other events
are favicon requests, fetches are same-origin root requests. Native
denied reasons: 27 out-of-scope images, eight unavailable favicon
dependencies. Blocked-event multiplicity may vary with replay timing.
Do not infer that denied requests are harmless or approve new URLs.
All four native DOMs are explicitly partial, not complete/indexable.

Actual durable SQLite: five done tasks (four HTML, one robots), 68 edge
rows, five document/robots attempts and 72 dependency reservations
(64 successful sealed responses, eight dependency_unavailable).
77 total fixture attempts, no unfinished reservations, quick_check
and FK pass. The read-only receipt recomputes all comparisons and
verifies task identities and attempt totals. Professional selected
findings: render.incomplete FAIL=4; meta.title.missing,
meta.h1.missing, canonical.missing, canonical.invalid,
markup.jsonld, markup.hreflang.conflict each UNKNOWN=4;
index.noindex UNKNOWN=20 (per-agent rows).
No false complete-DOM absence assertion.

## Environment-sensitive hydration witness

Default isolated host browser locale ru and timezone Europe/Moscow.
Three product pages emit React error #418 on both native and
independent browsers. Public source ProductDetail uses
new Date(product.createdAt).toLocaleDateString(); product data
generator also derives dates from the local Date constructor.
An independently measured 12-context offline matrix on those
same three sealed documents separates locale and timezone effects:

| Context | Pages with JS error | Displayed date equals source |
|---|---:|---:|
| Default ru / Europe/Moscow | 3 | 0 |
| en-US / Europe/Moscow | 3 | 3 |
| ru / UTC | 3 | 0 |
| en-US / UTC | 0 | 3 |

Source date e.g. 8/29/2022 vs Russian formatted 29.08.2022.
Only combined en-US+UTC removed observed hydration errors in this
sample; a matching displayed date alone does not prove full hydration.
The exact internal mismatch cause beyond this environmental
dependency is not established. All network/resource restrictions
unchanged; even error-free diagnostic contexts still block resources.
Do not suppress errors by silently selecting en-US+UTC in production.
Record host/browser locale/timezone as a reproducibility limitation
for future controlled comparison/profile design.

## Tests and reproduction

Five new targeted contracts pass under Python 3.11.9 and 3.14.7;
minimal app environment three pass/two optional research skips.
Read-only acceptance receipt reproduced exactly in both interpreters
on the same saved pilot. This is not an independent second full
browser run or byte-identical browser event claim.

Private aggregate receipt identities:
- browser summary df1e727022742632514d4a374653abb9e4718dddf165d85a4605e58eb66f5184
- row receipt bbb6cef20e535514edd83cf091e7d90bdba6df0a46e9070d9362e81ab047359d
- locale matrix 38eb9c71f04d3c0560372028c248ecbf9dcb5cf8071ba8dd5402b5b9703a9c80

Reproduce with existing sealed private capture:
`python -B experiments/agenty_browser_review.py --root <sealed-pilot> --output <fresh-review>`
`python -B experiments/agenty_hydration_diagnostic.py --root <sealed-pilot> --output <fresh-matrix.json>`
`python -B experiments/agenty_browser_receipt.py --root <sealed-pilot> --review <review> --hydration <matrix.json> --output <fresh-receipt.json>`
Only repeat acquisition if a new bounded collection is needed, using
explicit --live and fresh destination. No raw content or private
paths committed.

The feature pilot passes its isolated comparison and conservative
classification contract; does not meet representative JS scale.
Next bounded public sandbox expansion: predeclare a deterministic
200-product sample across the published 500-route inventory, retain
per-batch fresh robots and build-dependency identity, collect one
lane and stop on any transport/access/rate failure. Compare actual
observed categories/variants and independent browser projections;
do not assume source inventory equals live population. Reuse sealed
build assets only when exact declared identities remain in scope.
Preserve partial/complete/failed denominators and locale/timezone
context. This proposed continuation requires its own actual receipts;
do not count planned pages as tested. Public production merchant
coverage remains open and requires confirmed authorized target.
No runtime, operator installation, dependency or release change.
