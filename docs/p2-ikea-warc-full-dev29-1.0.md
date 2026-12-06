# P2 — IKEA full archived-response continuation and independent rule review

Base: PR #92 merged at edd29377938eceb5675b711ba3b8c922c63d7d1e.
Exact-head CI 47651525774 and integrated main CI 47652905390
passed on Windows and Linux. Engine remains 0.6.0-dev.29.

## Fixed continuation

The first 250 actual historical HTML responses are accepted in
[p2-ikea-warc-dev29-1.0.md](p2-ikea-warc-dev29-1.0.md).
No previously captured record is retrieved again. Revalidate the
pinned original 724-candidate inventory, the initial fixed 12
and 238-record manifests, all first paired receipt files, both
database projections and the exact source variant receipt.
The original partition SHA-256 is
7fabebdad886ab10f3afd6c9df2cb8fd4f8aa1e5d7814ab16c35e893bcae01bc.
First paired evidence identity:
6b882009309b5795471cee8548869980ddafbb01c7c9731c2e4fecc57d292ab8.

Two remaining fixed disjoint cohorts of 237 records each, 37
categories and 200 products per cohort. Each has its own fresh
capture directory, exact compressed-range/byte budget, one lane,
one-second minimum post-response spacing, 900 s cap, no retry,
no redirect, no CDX API request and no original merchant access.
Admission of cohort 03 requires complete cohort 02 verified HTML,
both independent source and variant reviews, identical durable
projections and an immutable pair receipt. Any acquisition or
comparison failure blocks subsequent admission. Do not interpret
an unreceived response as HTML, an archive HTTP 206 as the
merchant's original status, or a captured HTML as a live result.

## Independent rule/graph extension on the first 250 pages

Adapt the previously reviewed GOV.UK independent rule oracle
to the exact archived IKEA source population. Use original
HTTP statuses, independent Scrapy/lxml metadata, simple canonical
grammar, per-agent directives, text/image/JSON-LD references and
literal internal link multiplicities. Compare 27 selected rule
families, not all possible SEO rules. No inference of full site
depth, historical robots.txt availability or contemporary network
health. The static fixture's network/redirect outcomes refer
only to the recorded archived responses. Unobserved link or
canonical target remains UNKNOWN.

First 250 pages: 34982/34982 selected rule observations and
1250/1250 graph observations, 13866 unique internal source/target
pairs, of which 504 target observed pages and 13362 target
unobserved pages. Duplicate Title/Description/text and orphan
absence cannot be asserted across the incomplete site.
All checks equal, no oracle omissions. Both interpreter receipts
byte-identical, SHA-256
82093cb76568af342c25cbd60b231664d07a1dcfb1692f1647086d5042c6341d.
A separate two-page synthetic positive control proves the adapter
recognizes intentional duplicates and keeps unobserved targets
UNKNOWN; it is not part of the real archive count.

## Cohort 02: actual 237-record acceptance

237 actual archive GETs 206, all 237 exact complete historical
HTML 200 responses, 10731541 compressed bytes, 57361167 HTML
bytes, 402.542 s capture. No capture failure or repeated range.
Capture receipt:
b3b5594b2dad3c0da9e42066dcd8b8cb6743e84262badd910e966099c95dc6a8.
All 1659/1659 metadata families each direct/stored, 2133/2133
content/literal markup fields, 17079/17079 internal link
occurrences, 457 observed within-cohort graph pairs. 238 tasks,
19727 edges, 238 attempts. Both actual new interpreter databases
equal. 313 JSON-LD scripts, 200 Product nodes, 203 Offer/
AggregateOffer nodes, 220270 selected words. 523 variant
occurrence checks, including 315 exact listing tag-context
occurrences, 208 product lower bounds. All 37 ItemList sizes
and sequences consistent; 585 literal product rows, 562 have
an actual source anchor, 23 on two categories do not. Do not
turn ItemList-only URLs into ordinary HTML anchors.

### Independent reference discrepancy: empty query delimiter

Initial Python 3.11 review showed 27 missing/extra occurrence
pairs on two exact source URLs ending in a bare question mark
(the 3.14 review matched). Both native database projections
were already identical. The Python 3.11 independent reference
lost the terminal query separator when urljoin/urldefrag
processed fragment-only hrefs. Python 3.14 preserves it.

Actual isolated Chromium 158.0.8127.108, JavaScript disabled,
all subrequests aborted, reproduced all 27 raw fragment
occurrences from the two saved native pages and twelve extra
URL controls. Chromium preserved the empty query, and confirmed
that explicit empty query overrides a nonempty base query.
The independent reference now explicitly preserves fragment
inheritance and an empty query delimiter without importing the
production resolver. This is research comparator correction
only; no native core, normalization or transport policy change.
New tests cover fragment-only, empty anchor, explicit empty
query and root URL construction. Both interpreters pass.
The failed Py311 candidate is retained under a separate
before-query-reference-fix directory, summary SHA-256
e4a6154e2d6bdeaf6f87ac5d3ba05514e6f564799a76661481080f10761446d7,
differences
05e5c83211ee3a520833d8562e9cae57ac0e6db715c8583a2a9ae2442b60a004.
Fresh offline Py311 rerun exactly matches the accepted Py314
files and DB; no new archive requests. Recomputed prior 250-page
rule receipt stays identical after the comparator correction.

Second final summary SHA-256
4efa1b8313eeeaebeb8d21ca26a269ad287bdb039f38fdbd4bc033ee3046d047.
Variant receipt
483dd99b439e6a202f894f657f87847e04cba23cc0003d9d2e96955c70dc218b.

### Literal source observations, not crawler defects

200 products: 197 exact Product URL/SKU identities, two bare
query-separator URLs whose Product URL and canonical omit only
the question mark, one page whose Product URL, canonical and
SKU identify a different product address. Do not infer a current
redirect or business reason from this old HTTP 200. All 200
SKU/MPN pairs equal. 197 direct Offer objects, three direct
AggregateOffer objects. The 23 missing HTML anchor rows in
ItemList remain an observed source property, not lost links.

All 237 source pages declare scripts. 8430 script src occurrences,
8024 same-origin, 124 distinct script URLs across four origins,
121 distinct same-origin URLs. These are literal declarations,
not observed script fetches or permission to acquire them.
No assets fetched or executed. External dependencies and
anti-bot-related declarations remain outside the source review.

## Complete 724-response archive and independent acceptance

Cohort 03: 237 actual archive GETs 206, 237 verified historic
HTML 200 responses, 10845273 compressed bytes, 416.539 s.
Capture SHA-256 d043896ce5666873d9529ba2f5d9e01f555a94751548788316b7da5adb9d41b8.
All four collection phases account for exactly 724 of 724 fixed
candidates, 32935633 compressed bytes and 176494495 verified UTF-8
HTML bytes. No never-attempted, unresolved or unavailable records,
no repeated archive ranges, no IKEA origin requests. The capture
dates are historical, October 2025.

Both full-union static List executions used fresh databases on
Python 3.14.7 and 3.11.9. All six comparison/lineage files and
the independent variant receipt agree byte-for-byte. Exact 725
task, 60855 edge (including context/container) and 725 attempt
projections agree. Original robots not observed; synthetic
fixture robots 404 is not a merchant robots observation.

| Projection | Result per interpreter |
| --- | ---: |
| Archived HTTP responses | 724/724 |
| Seven metadata families, direct/stored each | 5068/5068 |
| Eight applicable first/status fields | 5792/5792 |
| Nine content/markup families | 6516/6516 |
| Internal anchor occurrences | 52773/52773 |
| Within-observed unique graph pairs | 3282/3282 |
| H2 / images / missing alt | 6679 / 26857 / 0 |
| Selected words | 687695 |
| JSON-LD scripts / invalid scripts | 950 / 0 |
| Product / Offer-family nodes | 606 / 614 |
| Variant occurrence checks | 1663 |
| Durable task/edge/attempt rows | 725 / 60855 / 725 |

No new comparable discrepancy. Full independent review of 27
selected rules: 99604/99604 states, 3620/3620 graph parameters,
both interpreter receipts byte-identical. 39304 exact internal
source/target pairs; 3282 observed targets PASS and 36022
unobserved pairs UNKNOWN for each link-target/network rule.
716 canonical-target PASS and eight UNKNOWN. Four duplicate
Title pages (FAIL); duplicate Description/text absence and
orphan status UNKNOWN due to partial site coverage. No oracle
omissions. No claims of live HTTP/network health, actual
historical robots access, full depth or index state.

### Positive product/list witnesses and source discrepancies

606 product pages, 606 top-level Product records, 605 path SKU
matches and all 606 SKU/MPN pairs match. 602 exact requested
URL/SKU identities, three trailing empty-query canonical aliases,
one historical page whose canonical and Product URL/SKU identify
another product address. 598 direct Offer and eight direct
AggregateOffer objects. No product-value extraction feature
or current price/stock claim.

112 top-level ItemList category pages, all sizes and sequences
consistent, 1673 listed product URLs; 1614 have actual HTML
anchors, 59 on five categories do not. 3260 matching HTML
anchor occurrences. 246 variant-positive pages, 1014 exact
listing variant tag-context occurrences and 649 product
ancestor occurrence lower bounds, 1663 total. 181 variant
pairs target observed pages and 1482 remain unobserved.
Three pagination addresses have canonical to unobserved base
categories. 112 filter UI witnesses, zero filter-bar anchor
occurrences; no actual filtered-route corpus. No positive HTML
hreflang or ProductGroup/hasVariant/isVariantOf evidence.

Source-only dependency inventory across all 724 pages: 25740
script src declarations, 24514 same-origin occurrences,
135 distinct script addresses across four origins, 132 same-origin
addresses, 770 query-bearing declarations, 11055 module
declarations. All pages have cross-origin script declarations.
These are not fetched dependencies or runtime completeness
evidence. No assets fetched or scripts executed; no anti-bot
interaction. The previously fetched index blocks contain no
eligible filter-query records beyond the three pagination rows.

Final summary SHA-256 ae34cbb01e7f30b84127bf8d7933faa5d1b398cf635650d0cd13e9538997259e.
Page receipt b735351e75ca35df92c659b9a60de61ff419336b3afb62d711ebcd7d0bee67a4.
Direct/stored comparison 270d1170f1eec03ad1c541ee51dd997331af118d08a4e26a05538d1cc975185d.
Final lineage f67983b6ef80d4ccf1a5989be88cd4ddaccbba6cc08b25d250ea9e89f238a39b.
Variant receipt df4a233993b19de05b9e149af83a50d5f7a4dede6b92d264e1367d15ae04ea1c.
Independent rule/graph receipt deb29c8a5929cfd7062b21062fedd09968970ce101feb2c5706a758569666add.

## Tests, reproduction, scope and next gate

Nine new research controls: five cohort admission/identity
contracts, one actual synthetic duplicate/unknown-target
oracle control, two independent empty-query tests and one
literal source identity test. Broader focused suite: 122
cases per research interpreter, 121 passed and one expected
browser skip. The separate six-export integration test
initially failed in the research environment because openpyxl
and reportlab are not installed there; the same test passes
in the existing complete CI reproduction environment. No
application dependency change. The initial PowerShell stderr
wrapper failure and failed independent Py311 comparison were
retained, not represented as passed executions.

Reproduce using commoncrawl_ikea_full prepare/capture/review/seal
for the two fixed cohorts, followed by commoncrawl_ikea_rule_review
and commoncrawl_ikea_source_consistency. Capture is explicitly
separate from offline review and must never be repeated to
reproduce receipts. Raw source and local receipts remain private.

This completes the full fixed historical IKEA population,
not a crawl of the entire live merchant. P2 remains open for
representative production JS and complex filtered routes.
The Ubuntu full Vendure archive access remains unresolved;
no access settings changed. No core/runtime, package,
installed instance, release or network-policy changes.
Exact-head Windows/Linux CI required before merge.
