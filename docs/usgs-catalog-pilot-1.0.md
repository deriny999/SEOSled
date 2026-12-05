# P2 - USGS Store bounded real commerce pilot

2026-12-05. Engine 0.6.0-dev.28. Research only.

PR #80 merged at d2ddffb after exact-head Windows/Linux CI 47552116386 PASS.
Previous USGS preflight stopped without page requests because its selected
filter query was disallowed by both robots parsers. This separate reduced
scope is not a retry of the denied query: it contains only two documented
catalog paths and four individually published product URLs. No query URLs,
cart, account, checkout, search, downloads, external assets or interaction.

Fresh robots HTTP 200, 2216 bytes; both Protego and native robots policies
allow all six fixed URLs. Same honest agent and network route, one lane,
minimum five seconds post-response, verified TLS, no redirect following,
cookie carryover, automatic retries or recursive discovery. Strict bounded
collector reused from the public next-intl research; no production policy
change. Seven actual GETs including robots, six HTML 200, 466527 total body
bytes in 38.465 seconds. No halt or Retry-After. Capture stays private.

## Independent static source and durable List comparison

| Metric | Result |
| --- | --- |
| Catalog pages / product pages | 2 / 4 |
| Direct and stored metadata families | 42/42 each |
| Direct and stored applicable first/status checks | 48/48 each |
| Internal link occurrences | 352/352 |
| Pages with equal link multisets | 6/6 |
| Independent differences | 0 |
| Saved HTML tasks / fixture attempts | 6 / 7 |
| SQLite quick_check / FK errors | ok / 0 |

Independent Scrapy/lxml same-response extraction and the actual Dev.28
durable scheduler agree. Both Python 3.11.9 and 3.14.7 reproduce the
same summary byte-for-byte. Capture manifest SHA-256:
686b8c21a4db69478101298f867b0406f8e99fca271799427cfd41938ae422c8.
Summary SHA-256:
ca9aa7229f2f9079648685c9a1c604b00c67e2b67d6d97aad4d846951e12180d.

## Next fixed product candidates

The sealed catalog and related-product anchors disclose 26 previously
unobserved exact same-origin numeric product retrieval URLs. Independent
lxml inventory and durable native link targets agree on the exact set.
Both robots parsers allow all 26 under the captured policy; no query,
fragment-only retrieval or external origin enters the proposed scope.
At this pilot checkpoint no request to these new candidates had been performed. Fresh robots and
a reviewed bounded collection are required for any subsequent live stage.
This inventory is not authorization for an unbounded crawl.

Replay from sealed inputs:
`python -m experiments.usgs_catalog_pilot replay --root <sealed-capture> --output <fresh-review>`.
Live capture requires explicit --live and fresh output directory. Do not
reacquire the pilot for replay.

No full filtered-commerce or representative large site acceptance:
USGS robots restricts filter queries, the six-page sample is small,
product-specific structured data was not present as JSON-LD on these
six pages, and no JavaScript execution was performed. P2 remains open
for representative commerce and complete JavaScript. No runtime,
dependency, installation, user-data or release changes.

## Subsequent fixed extension

The separately bound 26-product collection is now complete. See
[usgs-products26-1.0.md](usgs-products26-1.0.md) for its distinct capture,
strict acceptance and offline content review of the original six pages.
The original pilot receipts and scope remain unchanged.
