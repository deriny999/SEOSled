# P2 — IKEA archived HTTP corpus, first 250-response checkpoint

Base: PR #91 merged at 8823ddfe1ee0837255d88e4bde2e89e6a5070f87.
Exact-head CI 47648107371 and integrated main CI 47650047249
passed on Windows and Linux. Engine remains 0.6.0-dev.29.

## Provenance and fixed scope

Input: the exact Common Crawl CC-MAIN-2025-43 IKEA US index
inventory from the previous checkpoint (724 distinct candidates,
606 products, 115 query-free categories and three pagination
addresses). Index metadata is not an observed origin response.
Candidate inventory SHA-256:
50cf22e5f02e635d113c1ee2c0263daf0a2503cb4585a9fd5ecd4c87e56af140.

Select an initial fixed 12-record format control: three plain
categories, all three indexed pagination URLs, six products.
Verify exact public archive Range response, compressed length,
single complete bounded gzip member, WARC target and date,
response record type, block framing and SHA-1 digest, actual
archived HTTP 200/MIME, and WARC/CDXJ payload digest.
Unsupported encodings, truncation and mismatches are unavailable
evidence, never synthetic HTTP success. One lane, at least one
second post-response spacing, no redirect/retry. No original
IKEA request, no new CDX API call, no external browser request.
Preserve original compressed members and immutable receipts.

Pilot: all 12 archived HTML responses verified, 492661 compressed
bytes, 2870906 HTML bytes, 21.298 s collection. Independent
metadata 84/84, content/markup 108/108, 1169/1169 internal
anchors, 12 within-observed graph pairs. Both interpreter reports
and database projections identical. The initial printed inventory
hit a local console encoding exception on a non-ASCII heading;
raw records and the actual Unicode-aware comparisons were intact.

Pilot manifest:
ea382e2c4fb847b7ce5877c286071eef2aaf1f1398236cbd2eb62749ed3179dd.
Pilot review:
95fee0e81ef95a25bce83a5670bcefcfd061a0c030c47a3c7efb1217fd8cb2e4.

Partition the remaining 712 never-attempted candidates deterministically
by sorted stratum, distributing every third member into three
cohorts of 238, 237, 237. Disjoint, complete partition, no
duplicate URL or repeat retrieval. First expanded adapter requires
both independently accepted pilot reviews and only admits cohort
01; max 238 requests, exact compressed byte budget 10866158,
900 s elapsed cap, one lane. Later cohorts require their own
reviewed continuation. Partition SHA-256:
7fabebdad886ab10f3afd6c9df2cb8fd4f8aa1e5d7814ab16c35e893bcae01bc.

Actual cohort 01: 238 archive GETs 206, all 238 independently
verified WARC HTML records, 10866158 compressed bytes, no halt,
402.771 s. Combined pilot and cohort 01: 250 original archived
HTTP 200 HTML responses (206 products, 41 query-free categories,
three pagination pages), 11358819 compressed bytes and 61154104
HTML bytes. All declared UTF-8; 474 indexed candidates remain
never attempted. Neither the retrieval duration nor the fixture
replay is a live crawler speed benchmark.

Cohort capture:
7c47bd56037de90c7da2be123fde0e9efd19105c878f762a5239e58d33889408.
Combined review lineage identity:
ce79d47b5efcbf0d2ef9dad7d7c0c8ea82ed3264dd90c7b857d53709c14f89fe.

## Current production static List and independent comparison

Use a fresh production List database over the actual archived HTML
and header observations; synthetic robots 404 is a fixture only,
not a claim about historical or contemporary IKEA robots. No
unobserved source URL is given a fabricated response. Compare
current direct and stored native metadata against Scrapy/lxml,
all internal anchor multiplicities, observed graph pairs, six
content and three literal markup projections. Direct/stored
native observations equal except transport-specific fetch
evidence. Rule counts below are the current production inventory,
not a blanket independent rule-accuracy claim.

| Projection | Result |
| --- | ---: |
| Observed archived HTML | 250 |
| Seven metadata families, direct/stored each | 1750/1750 |
| Nine content/literal markup families | 2250/2250 |
| Internal anchor occurrences | 18641/18641 |
| Within-observed unique link pairs | 504/504 |
| H2 / images / missing-alt | 2328 / 9459 / 0 |
| Selected text words | 237351 |
| Literal JSON-LD scripts / invalid scripts | 321 / 0 |
| Literal Product / Offer nodes | 206 / 208 |
| Durable task / edge / attempt rows | 251 / 21434 / 251 |
| Comparable differences | 0 |

All 250 archived pages have applicable canonical declarations.
247 observed canonical-target PASS, three UNKNOWN for the
pagination canonical targets, none FAIL. The three query-free
target addresses are absent even from the pinned candidate
inventory; do not synthesize their HTTP status. No positive HTML
hreflang declarations, ProductGroup/hasVariant/isVariantOf nodes
in this sample. Absence-only comparisons are not positive
feature coverage. Four pages lack JSON-LD; their corresponding
rule is NOT_APPLICABLE. Product/Offer node evidence is literal
archive markup, not verification of price, stock or search-engine
eligibility. No current-site indexability claim.

## Positive product/variant evidence

The independent source parser identifies explicit variant anchors
from the category variant link class and product variation/color
ancestors. Match exact absolute product targets against the
durable raw/target anchor occurrence inventory. For the listing
class, additionally check stored tag context exactly; for product
ancestor links, verify a lower bound of explicit occurrence
multiplicity, not a claim of complete container classification.
Count only within-observed graph edges when the target response
is available. Record ItemList URL, position and count consistency,
Product SKU/MPN and path identity, and actual HTML anchor
occurrences for ItemList product targets. An ItemList-only URL is
not silently promoted to an HTML anchor.

The pilot verified 146 explicit variant anchor occurrences, 126
positive listing tag-context occurrences, 114 ItemList product
rows and 228 matching HTML anchor occurrences, six Product
SKU/URL witnesses. All three pagination canonicals point to
their unobserved base category. Filter UI witnesses are distinct
from filter URLs: no live filter execution or full variant
navigation claim. During development the SKU regular expression
was corrected against the real pilot (all six IDs then match);
the test now checks both positive and mismatching SKU cases.
Pilot final variant receipt identical across both interpreters:
b901910dedc653dcabd3f8a4b85f0afe731200bce7145737f35f607a23b15587.

### Complete 250-page product/list/variant acceptance

| Positive source witness | Result |
| --- | ---: |
| Product top-level JSON-LD | 206 pages |
| Product URL / path SKU / MPN agreement | 206/206 each |
| Explicit top-level Product Offer object | 204 pages |
| Top-level ItemList | 40 category pages |
| Consistent list size and sequence | 40/40 |
| ItemList product rows with matching HTML target | 579/579 |
| Verified HTML anchor occurrences for list products | 1175 |
| Pages with explicit variant links | 85 |
| Listing variant tag-context occurrences | 433/433 |
| Product variant anchor occurrences | 220 |
| Total variant occurrence lower bounds verified | 653 |
| Distinct variant target pairs within observed corpus | 14 |
| Variant pairs to unobserved targets | 639 |
| Filter-bar UI witness | 40 pages |
| Filter-bar anchor occurrences | 0 |

Two Product pages do not have a direct Offer object of the selected
shape; do not count these as invalid schema or absent offer evidence.
Four of the 44 category/pagination pages lack a top-level ItemList.
All positive ItemList product targets have HTML anchors. All exact
listing variant tag-context counts and product-variant lower-bound
checks agree with the saved database. No unsupported variation
URL in the reviewed shape. Explicit HTML links are not proof
that their destinations were observed. The 639 outside-sample
pairs remain unobserved. The filter-bar controls require separate
representative JS/filtered-route evidence.

Both complete 250-page static executions used their own fresh
production database on Python 3.14.7 and 3.11.9. Six aggregate/
per-page comparison and lineage files byte-identical. Exact
251 task, 21434 edge (including context/container), and 251
attempt row projections equal. Both independent variant reviews
byte-identical. No additional archive fetch during replay.

Summary SHA-256:
6ec58e43b1c1930ab633d868a05c306043306479db93bb04e679432af1ca5957.
Page receipt:
eb7265c9596250df0daf5ad8a5ce809541bc859bd454edcb14562ef6c8bb998c.
Direct and stored comparison:
4c106c5a3ec83e83a31e6640f4561a061e12dbc4e2d242e73751fefb31036ddc.
Variant receipt:
da6bb9c5abb22cef438200b221c223ed583c0be7997d73cddb9f7a2f7052bd7e.

## Status and reproduction

Six new offline contracts. Thirty related regression tests
passed per research interpreter. Archive input bytes, receipts
and databases remain local. Use the pinned candidate inventory,
commoncrawl_ikea_warc capture/inspect, and the independent
commoncrawl_ikea_warc_review for the initial control;
commoncrawl_ikea_cohort01 prepare/capture/review for the fixed
expanded scope; commoncrawl_ikea_variant_review for positive
literal product/list/variant checks. Capture commands require
explicit archive authorization and a fresh output directory.
Do not re-request sealed records to reproduce review results.

Remaining 474 never-attempted candidates: two cohorts of 237
each (37 categories and 200 products each). A separately
reviewed continuation should bind both accepted current
receipts before collecting them. The archive is real historic
HTTP evidence, not current live crawl, full discovery, actual
JS execution, representative query filtering or search indexing.
P2 remains open. No core/runtime, dependency, installed app,
network policy or public release changes. Exact-head Windows
and Linux CI required before integration.
