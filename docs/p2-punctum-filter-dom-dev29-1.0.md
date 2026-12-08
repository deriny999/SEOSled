# P2 - permitted real publisher filter URL and isolated DOM evidence

2026-12-07. App Dev.37 / engine Dev.29. Punctum Books is a real
nonprofit publisher with paid paperback editions, not a training shop.
Website text CC BY 4.0, metadata CC0 1.0:
https://punctumbooks.com/accessibility
Catalog https://punctumbooks.com/ and actual paperback example:
https://punctumbooks.com/catalog/10.53288/0408.1.00 .
No book files, covers, personal/seller data or raw corpus published.

## Admission and frozen source population

Three bounded batches, 13 total HTTP 200 responses: three fresh
identical robots responses, four HTML and six same-origin declared
script/CSS assets. Eight-second minimum interval, both Protego and
native policy agree; no retry, redirects, account, purchase, PDF,
external asset, server-function or POST collection. Distinct filter
URLs originate from actual public UI controls, not parameter guesses.
The source has 50 observed distinct book links. All four direct HTML
responses contain the same 50 identities; filter-specific data cannot
be inferred from static HTML alone.

| Receipt | SHA-256 |
| --- | --- |
| Catalog source manifest | 0ae8f5704e7b105399fe6930a0a8f3c895a7affb6ca67b4482a5a56538bc0608 |
| Declared assets manifest | 80ef25ed5d8ad621921a61a1deee595a0c9119f57b649c24c45d80eb46247de0 |
| Observed facet source manifest | 3e82c2b0fa77180e818a569e13f7773dd6f45a07f090a97ea24f507951c768dd |
| Actual UI URL witness | 907851921f538eb8a449325cdabc4e293ebb4f5d265c19720ad3c0c123759e18 |
| Dual-interpreter source receipt | 08523fc3fb1312426a8113eb5b06e3de57499aa23af8e577cb3d57583956b63d |
| Matched native/browser DOM summary | b5996fdf5599b395835f2049fef5f8bdbbd64fa9fa27015e0e73f4e131ec1fbc |
| Empty-vs-error diagnostic | 87da66b95761905643e93b7b181d3b06dc9be14cf39c81a6dba023dc5fcd4a43 |
| Partial rule receipt | e2499bf7cddb312a2189d281d5b0a8cbaa3b3f7f262bd64e5254b4b761b7c3d3 |
| Additional sort URL witness | 7883d43cb1fb6a9cec835eef25aebcdc49480a11c82c62fb1e18e2022c538998 |

## Independent filter UI and actual direct URLs

The published React application runs from six sealed same-origin
assets in an independent protected Chromium 158.0.8127.108.
Browser network fully offline/deny-by-default. Client attachment
verified. Click observed History then Philosophy controls: actual
URL states with one and two subject values and distinct book sets.
Subsequent Forthcoming selection emits a second query key; its
visible prior nine-book set is not accepted as the status result.
All three exact UI-emitted variants fetched once as ordinary public
HTML GETs under fresh identical robots, HTTP 200. No server
function or non-GET requests admitted. A separate local UI witness
also observes subject array + orderField=TITLE + direction=ASC;
its order did not change before blocked dependency, so only the URL
transition is recorded, not successful sorting. That extra URL was
not collected live.

| Actual direct URL query (decoded for display) | Source distinct books | Independent DOM | Native DOM | Membership parity |
| --- | ---: | ---: | ---: | --- |
| none | 50 | 50 | 50 | exact |
| subjects=["History"] | 50 | 4 | 4 | exact, UI verified |
| subjects=["History","Philosophy"] | 50 | 9 | 9 | exact, UI verified |
| subjects=["History","Philosophy"]&status=FORTHCOMING | 50 | 0 observed | 0 observed | exact partial; not accepted as empty |

Independent Scrapy and native durable List replay (actual Python
3.11.9 and 3.14.7) produce identical receipts, zero direct/stored
metadata differences; 28/28 metadata-family and 32/32 first-field
comparisons per mode, 212/212 internal anchor occurrences, 200/200
product occurrences, 24/24 content fields and 12/12 literal markup
checks. SQLite and FK checks pass. Missing H1/canonical in source
is an observation, not universal SEO judgment. Separate batches
are not an atomic or complete inventory.

Native full-render List replay uses accepted Dev.29 runtime files
byte-identical to installed Dev.37; independent browser uses same
sealed HTML/assets and 1.5s wait, no external requests. Four actual
address-verified captures, 24/24 SEO field-family comparisons match,
all four exact product occurrence multisets match, React attachment
positive on reference four. Native fixture requests: one robots,
four pages, 24 assets. All captures partial. No new live network
during replay and no native interactive filter automation.

## Negative-evidence control

The status=FORTHCOMING direct URL yields no books at 1.5s and an
empty main region. At 4.5s the independent offline UI explicitly
reports failed fetch. Three POST fetch and three GET fetch calls
were blocked; their semantics were not inferred and none executed.
The zero-book observation is NOT a real empty result. Correctly
retain partial rendering. Actual native deep audit of that URL:
28 page-level rule results, 23 UNKNOWN, four PASS, one FAIL
(render.incomplete). http.page PASS, http.soft404_candidate UNKNOWN;
canonical, title/description/H1, duplicates, orphan, noindex and
literal markup absence remain UNKNOWN. No false empty/soft404
conclusion. User-visible error is a local replay dependency limit,
not proof of failure on the live site.

## Gate disposition

Accept real public URL identity, encoded multi-value subject
filtering, positive distinct product membership (50 -> 4 -> 9),
source/DOM distinction and fail-closed partial negative evidence
within the observed scope. This directly supplements large archived
merchant facets, local Vendure repeated-parameter cases, Kurodyne
live category/pagination, and ShopForge independently verified
positive/empty interactive states. No claim of complete server-side
status/sort functionality, full production hydration, real empty
result, universal crawler equivalence or full site inventory.

The remaining server-dependent filter/JS completeness scope must
either be validated by an explicitly permitted suitable additional
target or explicitly accepted as a documented product limitation
by the operator. Do not weaken the GET-only/offline browser policy,
expand to POST or silently waive the remaining release requirement.

Offline reproduction scripts:
- experiments/punctum_observed_facets_review.py: existing sealed
  source and facet manifests, dual native/independent comparison.
- experiments/punctum_native_facets_browser_review.py: matched
  isolated browser/native DOM comparison; supply the fixture root,
  accepted installed app path, fresh output, compatible reference
  dependencies as needed. No acquisition commands included.

## Package checkpoint

PR #124 integrated f21b181e63cc6884b4e47dbbf342c332634d8845.
Exact-head CI 47913697651 PASS (861 tests discovered each, Windows
97 skips, Linux 135); integrated-main 47917471702 PASS. Native
clean candidate install verified all 64 files including Russian
guide. Exact merged head rebuilt, all 64 member sizes and hashes
equal to the accepted candidate, only manifest commit differs.
Merged archive SHA-256 f6c2146b1d66a2065deb60cb9b026f274bbd25e03e3f8548dda97a2e076bbfa4.
No stable publication or operator installation replacement.

## Reproducer verification

Repository-form offline source replay passed on both Python versions,
identical source acceptance receipt. Browser reproducer exit 0: same
four membership multisets and all 24 SEO-family comparisons. Summary
SHA-256 48fd8c13c745fb16a0d037f7564be22bb3807e5cae0e0c87f552474d665554b9.
Incidental blocked image count varied (267 -> 271); no field, scope
or membership discrepancy. No new site requests.
