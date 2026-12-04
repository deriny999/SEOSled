# GOV.UK P2 — real 420-URL and sitemap findings checkpoint

Date: 2026-12-04. Application and engine dev.28 integrated in PR #63
at 7efaaee6807298b6368e2af2b7399e2d2db420da. Exact-head and post-merge
Windows/Linux CI passed. See [Dev.28 acceptance](http-link-flags-06.md).
This checkpoint changes research/reference code and documentation only.

## Actual cumulative capture

Eighth batch: 60 new addresses, one fresh robots response, 184.433
seconds, no halt. Eight completed batches, 420 unique actual captured
addresses, 428 live requests including eight robots checks, 36,741,963
response-body bytes. 410 HTTP 200 HTML and ten HTTP 404. Same authorized
manifest and single-lane 2.5-second pacing; no repeated document
acquisition, outstanding attempt or unfinished collector. All 12 strata
represented. The 25 calls-for-evidence and 15 service-manual candidates
are exhausted as planned. 580 fixed candidates remain.

## Independent-reference discrepancy adjudication

First exact Dev.28 replay found one extra same-origin occurrence on
one HTML document, with a corresponding difference in inbound and
outbound occurrence counts. Unique link pairs, all metadata and
content fields agreed. The actual source contained an explicit empty
anchor href. Production records this as a reference to the effective
document base; the independent Scrapy/lxml helper erroneously returned
an empty string and omitted the occurrence.

A separate native Chromium test used intercepted in-memory responses
only, JavaScript disabled, service workers blocked, all other requests
aborted. Three cases passed: explicit empty and space-only href with
no base, with a different base, and the actual sealed discrepant page.
Chromium resolved the explicit empty href to the effective base; an
anchor without href was not a hyperlink. No live requests during
adjudication. The reference correction is limited to explicit blank
hyperlink attributes. Blank canonical and redirect Location handling
are unchanged; C0/DEL-only blank hyperlinks remain withheld by the
crawler's conservative control-character policy. No production parser
or storage change is required. The initial discrepancy receipts remain
private and retained.

## Final paired replay

Full replay of the same captured bytes with the corrected reference
on Python 3.14.7 and separately Python 3.11.9, Scrapy 2.20.0 / lxml 6.1.0:
- 420 HTTP statuses, 2870/2870 full metadata families in each direct
  and stored HTML review, 2460/2460 stored content fields.
- 32812/32812 same-origin link occurrences, exact multisets on all
  410 HTML pages; 473/473 unique directed pairs between observed HTML
  pages. All 820 literal JSON-LD script projections and 1640 markup
  family comparisons agree. No positive real hreflang in this corpus.
- 50422/50422 selected SEO-rule state checks across 27 rule IDs,
  2100/2100 graph checks. Partial List scope; NOT_RUN, UNKNOWN and
  NOT_APPLICABLE remain distinct from PASS.
- All ten actual 404s separately saved with correct terminal status.
- Before/after reference correction and cross-version SQL comparison:
  all 420 page task projections, 37035 stored edge rows and 433
  attempt projections unchanged/equal. Five aggregate summaries
  equal across Python versions. Timings excluded; all checked SQLite
  databases pass integrity and FK checks.
- 27 targeted tests passed on each Python version, including three
  new independent reference/sitemap comparison contracts.

## Sitemap and finding coverage

New offline adapter combines actual saved page task/edge observations
with the three previously captured and checksum-verified GOV.UK child
sitemaps (1, 18, 36 of the 36 declared children). Sitemap and page
collection windows differ. Independent strict lxml loc extraction,
shared declared retrieval identity, actual production sitemap parsing,
and production site analysis plus finding registry are compared.

55,218 raw loc occurrences, 55,211 unique normalized listed addresses.
Five comparisons per unique address (source maps, occurrence count,
observed HTTP status, technical eligibility and sitemap.target rule)
give 276,055/276,055 matching checks. The independent technical status
oracle is limited to the reviewed HTML canonical and robots forms;
unsupported observations are not silently classified. Actual 420
page observations: 406 technically eligible, ten HTTP-error
ineligible and four alternate canonical targets. The other 54,791
listed addresses have no captured page response and remain UNKNOWN.
Rule counts: PASS 406, FAIL 14, UNKNOWN 54,791. Graph status partial.
This is not a full-site discovery or search-engine index status claim.

Private aggregate receipt SHA-256:
- capture ledger: e1c9a41347bc36c0e43c01b92dc607bf53bd0940017b310326d52c532dd8cb7e
- base: b93e56b06aa14d2b14c8319e5298bba3a9a8eabc2fcc8c154918425a14b06935
- markup: c79bff0a4c8338d2a44794d3e69232397d358677195ca8c59d24c19533407bbf
- errors: 8697a7d3f4b4a9bb280d8a033a96706552a70db3f1925ade0f28dca2b5e7e062
- rules: 19368d43074bbcd08ac96148bcfc1d5277ed1f7ae59b5ff598c3fcf44ae28c2b
- sitemap findings: 403cd03e64348496936ec39bc37ae1f32e76d7d505cd0e53dd9e823ede6697db

Reproduce the existing base, markup, error and rule commands for
--through-batch 8 with new private output folders. Then use
`python -B experiments/govuk_sitemap_findings.py --root <ledger> --base-review <base> --error-review <errors> --index-root <sealed-index> --child-root <sealed-children> --candidates <manifest> --sha256 <manifest-digest> --output <new-private-dir> --through-batch 8`.
No raw responses, candidate addresses or private paths committed.

Continue the same bounded ledger to the end of the fixed manifest.
The remaining representative commerce/JS and positive real hreflang
checks, Windows browser reliability, P2/P3/P4 and public release
acceptance stay open.
