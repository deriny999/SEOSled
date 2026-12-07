# P2 - Supplemental public ShopForge dynamic catalog acceptance

2026-12-07. SEOSled app Dev.37 / engine Dev.29. Explicitly invited
public practice lab, not a production merchant:
https://scrapifydatalabs.com/
https://scrapifydatalabs.com/use-cases
https://scrapifydatalabs.com/playground/ecommerce/

## Admission and actual capture

Itch.io was screened as a possible real filtered marketplace. Its
published browse and RSS documentation and robots snapshot describe
multi-tag, price and sort routes. Actual honest-agent robots admission
returned HTTP 403, 5,308 bytes. Six fixed listing routes unattempted;
no retry or bypass. Manifest:
5e5ea1320a57779e716cc85cb2aae6548498f8ccfe3954d8afdeaa68b333226e.

Scrapify practice lab explicitly invites scraping within polite limits.
Actual robots HTTP 200, 965 bytes; Protego/native agree. Admission:
c62743b265e9b93d0f6369f416934982b519864cc25aafba1432103aaa777310.
Fresh identical robots before each collection. Five public HTML
pages, six literal unversioned script/style assets, then three
observed additional dependencies: versioned filter script, versioned
CSS and JSON referenced by the published dynamic practice script.
16 requests across the two complete batches (including two robots);
separate initial robots admission. Minimum five-second interval,
no retry, redirect, account, form, cart, checkout or live browser
network. All responses HTTP 200. Two manifest SHA-256:
58069bf0b8f65723c8028401e3d36fccf07e0a56960225ee8942c4f785bb8648
2fdad92c9083466d66208e40539613bef02d4bd1f774d95f2cba7037c0690e78

## Offline native vs independent Chromium

Source runtime files crawler.py, crawl_render.py, render_check.py,
crawl_runner.py match accepted installed Dev.37 package byte for byte.
Explicit local fixture transport only, engine Dev.29. Actual browser
independent context with sandbox, offline routing and deny-by-default,
same sealed responses as native replay, wait 4.2s for documented
3s delayed content. Five captured DOMs each; 30/30 exact matches in
title/H1/description/robots/canonical/link families, zero differing
pages. Sixteen dynamically created product IDs exactly match the
sealed JSON and independent browser; five delayed metric IDs match.
Native rendering partial on all five pages, retain blocked external
resource evidence; no full hydration claim. Reference no page errors,
five stylesheet and five other blocked requests. Native fixture
calls: one robots, five page, sixteen render_asset, one render_data.
SQLite integrity and FK checks pass. Zero external origin requests.

Nine independent browser client-side filter states checked against
the initial 24 unique SKU attributes (OR within a group, AND across
groups): counts 24,5,3,3,11,1,0,1,24. All exact SKU sets match,
including empty result and reset; all same retrieval URL. Crawler
does not execute interactive filtering. Independent UI evidence is
not nine additional crawled URLs. Summary SHA-256:
b438056a42f4e67f9864a71e8aab13efa8b3706ae1220cea076b1b3c69f69331.
Initial offline reference launch failed before execution because
lxml was not present in the installed environment; reused its
existing compatible Python 3.14 reference package directory for
independent comparison, no installed dependencies modified.
Complete actual offline review exit 0; no raw captures distributed.

## Gate decision

Accept this additional bounded dynamic content/interaction witness.
It complements the accepted nine-page Kurodyne source scope,
archived real merchant facet pairs, and extensive local commerce/JS
corpora. It does not establish the remaining permitted representative
production merchant multi-facet URL or broader real-site JS
completeness. Do not waive that gate silently or claim universal
complete rendering. No engine, profile, network or operator change.

Offline reproducer: experiments/scrapify_offline_browser_review.py.
Supply the isolated fixture root, installed Dev.37 app directory and a
new output directory. Use a Python environment with Playwright and lxml,
or pass a compatible reference site-packages path. No live acquisition.
