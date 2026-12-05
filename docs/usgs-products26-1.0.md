# P2 - USGS Store fixed product extension

Engine 0.6.0-dev.28. Research only.

The six-page pilot in [usgs-catalog-pilot-1.0.md](usgs-catalog-pilot-1.0.md)
was accepted in PR #81 at 02c477586ab9c04c476508b514de034e2605966a.
Exact-head Windows/Linux CI [47553634641](https://github.com/deriny999/SEOSled/actions/runs/47553634641)
and post-merge main CI [47554419496](https://github.com/deriny999/SEOSled/actions/runs/47554419496)
both passed.

## Frozen scope and actual collection

This extension contains exactly the 26 previously unobserved numeric product
URLs independently discovered in the sealed pilot. Preparation verifies the
original manifest hash, original candidate-receipt bytes, accepted source
summary and exact agreement with the durable native link targets. The plan
preserves the original Windows JSON line endings; reserializing a receipt
must not silently change its identity.

The exact scope and budgets are saved before the first request. Fresh robots
HTTP 200 permits every product under both Protego and the native policy.
The collector retains the same honest identity, one lane, at least five
seconds after each response, verified TLS, 12-second request timeout,
2 MiB per body, 64 MiB total and 600-second total budget. It makes no query,
cart, account, checkout, search or asset requests, follows no redirects and
has no automatic retry or recursive expansion.

Actual result: **27 GETs / 27 responses, 26 HTML 200, 1479252 body bytes,
164.960 seconds, no halt or Retry-After**. None of the six prior HTML pages
was requested again. Raw captures and page-level receipts remain private.

## Independent acceptance

The same captured bytes were independently extracted with Scrapy/lxml and
processed by the actual durable SEOSled List scheduler on Python 3.11.9
and 3.14.7. Offline replay sends no network requests.

| Comparison | New 26 pages | Both accepted stages, 32 pages |
| --- | ---: | ---: |
| Metadata families, direct and stored separately | 182/182 each | 224/224 each |
| Applicable first values and HTTP status, each mode | 208/208 each | 256/256 each |
| Internal anchor occurrences | 1280/1280 | 1632/1632 |
| Pages with identical internal link multisets | 26/26 | 32/32 |
| Stored content-field comparisons | 156/156 | 192/192 |
| Literal markup projections | 78/78 | 96/96 |
| Reproducible comparison differences | 0 | 0 |

Six independent content fields cover H2 count, image count, missing alt
attribute count, selected text source, word count and normalized text
fingerprint. The new pages contain 78 H2 elements, 315 images and 5970 words.
An additional offline review of the original six stored pages contributes
46 H2 elements, 97 images and 2212 words, without modifying their database
or capture. Combined: **124 H2 elements, 412 images, 8182 words**, zero missing
alt attributes, positive H2/image/text observations on all 32 pages.

Three markup projections compare literal JSON-LD script summaries, their
type inventories, and HTML hreflang occurrences. **Both markup kinds are
absent on all 32 pages.** These results establish matching absence, not
positive real product structured-data or language-annotation coverage.
Canonical rules, price/variant semantics, the full site graph and JavaScript
execution are outside this extension.

The new durable review saves 26 HTML pages with 27 fixture invocations,
SQLite quick_check `ok`, zero foreign-key errors and no stop reason.
Both interpreters produce byte-identical source summary, content review,
catalog inventory and acceptance receipt. All **27 saved task projections,
2035 edge rows and 27 attempt projections** are equal across interpreters.

## Strict acceptance and tests

The extension writes an acceptance receipt only after all required metadata,
content and markup comparisons, page/link populations, attempt counts and
integrity checks pass. A process exit from the older reusable replay alone
does not constitute acceptance. Missing or unavailable required comparisons,
non-null stop reasons and any difference now reject this extension.

Eight new offline tests cover frozen scope and budgets, exact receipt bytes
including CRLF, disagreement and missing-evidence rejection, actual durable
replay with network construction forbidden, fresh robots denial, rate-response
halt without retry, a known-answer positive content/markup fixture, unchanged
database bytes, and explicit absent-text fingerprint handling. **19 related
tests pass on each interpreter**, including the prior USGS, HTTP Link and
OWID adapters. Integration requires exact-head Windows and Linux CI.

## Receipt identities

| Receipt | SHA-256 |
| --- | --- |
| Original pilot manifest | `686b8c21a4db69478101298f867b0406f8e99fca271799427cfd41938ae422c8` |
| Original candidate inventory | `17c9af2ddda7e7a7efe10af292fa64262eaacd25922820f79702ab5eedd5849c` |
| Frozen extension plan | `90c1a1115f6fb290224e2807cf60a2ae48158c7fff3bc52a19e83c93c6cd486a` |
| Extension capture manifest | `bdd5e7c53c91654bd6f7b3f8d543d6df91f291d43deb5e524af0439f6de0c251` |
| Extension comparison summary | `6487fb47d6a166abd6a4a5e69108a0edda96572bac009944a4e730b0ca90122b` |
| Extension content review | `fd5367f113d5dbd742b8d13096cffd0f922b2b862f0ac041e604f868395244cd` |
| Extension acceptance | `0c8a3d366c87df9c32365d11f9e5b1a098166afbdef634776e6841981392059d` |
| Original six-page content review | `f55a31f1919008390a9b8422936736a2482fa4670fe71ae13dbae774676b92f0` |

Offline reproduction:

```text
python -m experiments.usgs_products26 prepare --pilot <sealed-pilot> --review <accepted-pilot-review> --plan <new-plan>
python -m experiments.usgs_products26 replay --root <sealed-extension> --output <fresh-review>
```

The separate capture command requires the frozen plan, a fresh destination
and explicit `--live`. Reproduction of accepted evidence uses existing bytes;
do not reacquire pages for replay.

## Gate decision

This completes the fixed 26-product extension. The accepted source population
is now 30 product pages and two catalog pages. It remains a small, largely
single-product-template sample; robots-restricted filter queries are not
tested, and no product-variation interaction was performed. Increasing this
same template count alone would not satisfy the representative filtered
commerce requirement. P2 remains open; the next target must address the
missing strata or the representative JS requirement under its declared policy.
No runtime, dependency, user installation, user-data or release change.
