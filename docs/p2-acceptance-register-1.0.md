# P2 - evidence register and remaining release gates

Consolidation of existing verified evidence. The operator's 2026-12-08
[1.0 scope decision](release-scope-1.0.md) closes P2 for the documented
protected GET-only scope; the historical notes below retain their
original checkpoint dispositions. At this checkpoint PR #105 is integrated
at fd1853dccbf91c57cb446451c913e69d1207b8f6; post-merge Windows/Linux
CI 47700095910 PASS. Current accepted app Dev.37, engine Dev.29 (PR #122 integrated ad0323d6). The approved
[roadmap](roadmap-1.0.md) and [expanded plan](large-comparison-plan-1.0.md)
remain controlling. Counts below identify distinct comparison
populations, not an additive count of unique production URLs across
all tests. Scope, provenance and unknown evidence are retained.

## Accepted large and representative comparison evidence

| Population | Provenance and measured scope | Key comparison evidence | Canonical record |
| --- | --- | --- | --- |
| 11049 controlled URLs, 10771 observed HTML | Generated complex topology, in-memory actual parser/scheduler | 204786 selected rule outcomes, 55192 anchors; redirects, sitemap, depth and robots verified | [Controlled site](large-comparison-evidence-1.0.md) |
| 200 controlled JS pages | Isolated known-answer matrix, full and adaptive | 360 verified captures across modes, 2520 field checks; 40 adaptive skips excluded | [Controlled JS](large-comparison-evidence-1.0.md) |
| 1195 Books to Scrape HTML | Actual complete bounded public sandbox | 33256 anchors, 22690 graph pairs, all URL/status/robots checks; SiteOne 4780 comparable fields | [Catalog](real-corpus-acceptance-1.0.md), [SiteOne](siteone-catalog-1.0.md) |
| 5499 parsed real documentation members of 5501 | Historical publisher/distribution HTML archives | 60489 field checks, 561639 links; two excluded at 2 MiB separately accepted at explicit 8 MiB | [Archive](real-corpus-acceptance-1.0.md), [large documents](large-documents-06.md) |
| 999 GOV.UK actual responses of 1000 fixed URLs | Real editorial/CMS; 980 HTML 200, 19 HTTP 404, one unresolved response | 120685 selected rules, 4995 graph and 276055 sitemap checks, 77155 anchors, 1960 JSON-LD scripts | [Editorial sample](govuk-p2-sitemap-findings-1.0.md) |
| 2030 Samsung SpecsQA DOMs | Real archived Selenium DOM, not original HTTP | 24360 field digests, 639411 comparable resolved anchors; Py311 93-page subset, not full second replay | [Dev.29 commerce](p2-commerce-dev29-1.0.md) |
| 1050 WooCommerce products | Sealed isolated lab HTTP; 945 simple, 105 variable, 315 variation IDs | 12600 fields, 43260 anchors, 1050 identity/type checks; both actual interpreter replays | [Dev.29 commerce](p2-commerce-dev29-1.0.md) |
| 2274 Vendure lab pages, 200 current selected routes | Historical full lab acceptance and SiteOne, separate Dev.29 stratified en/de sample | 9096 base + 20466 extended SiteOne matches; current 200-route source and 1200+1200 DOM/content comparisons, all 200 partial | [SiteOne full](siteone-scale-1.0.md), [Dev.29 commerce](p2-commerce-dev29-1.0.md), [Vendure browser](vendure-browser-dev29-1.0.md), [listing pairs](p2-vendure-listing-pairs-dev29-1.0.md) |
| 724 IKEA historical HTTP pages | Actual Common Crawl WARC, 606 products, 115 categories, 3 pagination | 99604 selected rule checks, 3620 graph checks, 52773 anchors, 1663 variation links | [IKEA archive](p2-ikea-warc-full-dev29-1.0.md) |
| 120 Home Depot/REI historical HTML | 60 category/facet pairs; archived not live | 121598 rules, 600 graph checks, 81156 anchors; 55/60 differing literal product link sets, no causal interaction inference | [Faceted archive](p2-real-faceted-archive-dev29-1.0.md) |
| 32 USGS Store live HTML | 30 products, two catalog pages; query-free scope | 1632 anchors, 224 metadata and 192 content checks; filter queries denied in prior preflight | [USGS fixed extension](usgs-products26-1.0.md) |
| 297 ECharts example routes | Pinned real JS archive, native Dev.29 vs independent reference | 2970/2970 parent fields, 259 complete/38 partial; 294/297 matching frame counts, three prior frame differences retained | [ECharts regression](p2-broad-regression-dev29-1.0.md) |
| 199 Agenty observed sandbox product pages of 200 | Actual sealed product HTML; one original unresolved response | 1194+1194 basic/content checks, all partial, 27 locale/timezone controls remove observed React errors | [Agenty regression](p2-agenty-archive-dev29-1.0.md) |
| React.dev 206/206 fixed HTML pages across nine strata | Real published documentation, same-response offline native/reference browser | 51400 rule, 1030 graph, 1236+1236 rendered controls; all partial; known-chunk diagnostic 101/101 accepted (19 prior + 82 new), 593 original errors reconciled to zero in expanded diagnostic references | [Final fixed scope](p2-react-final17-23-dev29-1.0.md), [strata receipt](react-docs-stratified-acceptance-1.0.md) |

The two interpreters and independent Scrapy/lxml/Chromium paths
validate specific extraction and rule observations. SiteOne was
actually run on two sealed catalogs. The Screaming Frog adapter and
CLI preflight are not a completed independent Screaming Frog crawl;
do not claim that comparison. No license bypass or user action is
required to continue the accepted independent comparison path.
See [external comparator](external-comparison.md).

## Gate reconciliation and next decisions

1. **Closed for recorded scope:** P0 prerelease, P1 durable 100k and
   six exports, controlled large-site/JS fixtures, public catalog,
   varied archived HTML, large static document coverage at explicit
   8 MiB (default 2 MiB retained), fixed editorial response accounting.
   Earlier progress statements and limits in historical records
   are superseded only by their linked accepted follow-ups.
2. **React fixed scope and known-chunk diagnostic closed:** 206/206
   source and partial DOM acceptance complete; 101/101 affected
   pages diagnosed using 21 sealed resources. Final paired
   [diagnostic receipt](react-docs-chunk-cohort-execution-1.0.md)
   reconciles all 593 original known chunk errors. Remaining
   partial resource coverage is not complete hydration.
   No new network requests or re-capture of accepted pages.
3. **P2 closed for operator-approved 1.0 scope:** Kurodyne live
   category/pagination, Punctum actual multi-value subject URL and
   matched partial DOM evidence, and ShopForge supplemental interaction
   controls complete the bounded scope. Server-dependent POST/GET
   data outside the approved replay and full unrestricted hydration
   remain documented limitations, not successful observations.
   Read-only POST feasibility is deferred to [roadmap 1.1](roadmap-1.1.md).
   No extra repeated corpus or relaxation of denied routes.
4. **P3 accepted for documented measured scope:** [Dev.37 consolidated evidence](dev37-pre-release-gates-1.0.md). Reopen for newly demonstrated release-blocking defects; retain bounded reads and browser limitations.
5. **P4 remains gated:** no stable release until acceptance report,
   release-blocking correctness/safety/data preservation, clean
   builds, verified packaging, upgrade/restore and advertised
   platform evidence have been reconciled.

This register is a navigation and decision aid. It does not replace
the original immutable receipts or their explicit limitations.

[Next filtered-commerce target review](p2-live-filter-target-review-1.0.md):
Agenty's client-only states are supplemental, not distinct facet
URLs; Spree source documents URL-state filtering but deployed
access/robots and an admissible actual scope still require review.
No additional automated origin collection in this checkpoint.

[Vendure observed listing-pair review](p2-vendure-listing-pairs-dev29-1.0.md):
162 already observed local listing routes, 142 base/variant pairs,
138 differing product memberships, 1524 matching product-link
occurrences, all 32 facets including eight repeated-parameter
combinations. Both receipts identical. This is offline observed
local lab evidence, not a new live public-site comparison.

[Open Book Publishers rate-halt](p2-obp-catalog-rate-halt-dev29-1.0.md):
one actual robots HTTP 429, zero catalogue responses; original
capture preserved. Native one-attempt offline regression passes
on both interpreters: seven unobserved pending pages, no ready
or complete report, equal durable projections. The candidate
is not admitted for further collection; live merchant gate open.

[Pololu robots denial](p2-pololu-catalog-denial-dev29-1.0.md):
one actual robots HTTP 200, four allowed and two denied fixed
candidate URLs, no catalogue requests. Both actual native
replays retain skipped/robots and all 18 selected findings
UNKNOWN. Queue terminal, not ready for analysis. Live merchant
gate stays open; independent P3 checks may continue.

[GPO Bookstore candidate](p2-live-filter-target-review-1.0.md#gpo-bookstore-observed-access-halt):
actual first robots HTTP 403; four reviewed ordinary listings
unattempted. No live catalogue acceptance, retry or bypass.

## Kurodyne live category/pagination scope

[Consolidated evidence](dev37-pre-release-gates-1.0.md): nine actual
HTML 200, seven categories/two pagination pages, same 30 distinct
product URLs, 63 metadata-family and 72 first-field checks per mode,
387 anchor, 66 product and 110 catalog navigation occurrences,
54 content fields and 27 markup checks, identical interpreter receipts.
Small bounded source-only marketplace scope; broader multi-facet
and representative JS gate remains open.

[Supplemental ShopForge dynamic practice acceptance](p2-shopforge-dynamic-dev29-1.0.md): five actual public practice pages, nine sealed typed dependencies, 30/30 SEO-family checks, 16 JSON-rendered product IDs and five delayed metric IDs match. Nine independent UI filter states match, all the same URL. Partial native captures retained; no real merchant multi-facet URL or broader real-site hydration gate closure.

## Punctum real filter URL and matched DOM scope

[Evidence](p2-punctum-filter-dom-dev29-1.0.md): four actual HTML
200, six declared same-origin assets, positive React attachment;
native and independent exact product sets 50/4/9/0 observed and
24/24 rendered SEO-family checks. Dual static interpreter receipts
match; 212 internal anchors, 200 product occurrences, 24 content
and 12 markup checks. The 0-product server-status state is explicitly
a failed-fetch partial observation, not proof of an empty listing.
Actual audit: 23 UNKNOWN, four PASS, one render.incomplete FAIL.
Positive multi-value subject filtering accepted. Server-dependent
status/sort and complete production hydration still withheld; no
POST or security-policy expansion. Resolve remaining scope or obtain
explicit operator disposition before stable publication.

## Final disposition (2026-12-08)

Operator explicitly agreed to retain blocked POST requests in 1.0,
accept documented partial JavaScript results and investigate confirmed
read-only POST for 1.1. [Final scope decision](release-scope-1.0.md)
supersedes prior open gate statements. This does not assert additional
positive evidence, complete hydration, actual empty server result or
Screaming Frog parity.
