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

## Subsequent 480/1000 checkpoint

The ninth actual batch completed normally: 60 additional distinct
addresses, one fresh robots response, 179.803 seconds, no halt. Cumulative
480 captured URLs (469 HTML HTTP 200 and eleven HTTP 404), 489 live
requests including nine robots checks, 42,351,261 response-body bytes,
nine finished batches, no duplicate page acquisition. The ledger passed
SQLite quick_check and foreign_key_check. The 520 remaining candidate
URLs retain their fixed sampling order and original scope.

The independent rule oracle now explicitly checks canonical target
HTTP/robots availability and follows the independently observed
canonical sets per source to distinguish cycles, terminal observations,
and unknown/unobserved destinations. A new focused test exercises
cycles, self references, missing destinations, conflicts, observed
404 and scoped robots restrictions. Runtime and engine unchanged.

Full offline replay of identical captured responses under Python
3.11.9 and 3.14.7 (Scrapy 2.20.0 / lxml 6.1.0):
- 480/480 observed HTTP statuses; 3283/3283 metadata families per
  direct/stored HTML review, 2814/2814 stored content checks.
- Exact link occurrence multisets on 469 HTML pages, 37463/37463
  same-origin occurrences, 552/552 unique directed pairs between
  observed HTML pages. All prior 410 HTML observations unchanged.
- 938 literal JSON-LD scripts and 1876 markup-family comparisons
  agree. Positive real HTML hreflang remains unobserved.
- 58662/58662 selected rule states across 29 rule IDs, 2400/2400
  graph checks. Canonical cycle: 469 PASS and eleven NOT_APPLICABLE;
  canonical target: 447 PASS. No positive real canonical cycle,
  failed canonical target or unobserved canonical target in this
  captured population; controlled fixture covers these semantics.
  All eleven actual terminal 404 responses independently saved.
- The same three sealed sitemap children contain 55218 loc occurrences,
  55211 unique listed addresses. All 276055 membership/status/finding
  comparisons match. 464 technically eligible, eleven HTTP-error
  ineligible, five canonical alternate and 54731 unobserved UNKNOWN.
  Sitemap target findings: 464 PASS, 16 FAIL, 54731 UNKNOWN. Partial
  observed List evidence, not full-site coverage or search indexing.
- Across versions five aggregate summary projections equal; 480 saved
  page tasks, 42264 stored edge rows and 495 attempt projections match
  in 15 checked replay databases per version. Integrity/FK checks pass.
  All 86 focused tests pass on each interpreter. No live replay calls.

Local aggregate SHA-256 receipts:
- capture ledger: 032879cd3d26edd97a71e5411a2ceadd60dd1c2d87d33084150d5bc03ca8377f
- base: 70dc3fb24a63293b5e7604adcdb852b1c4fc41dbb5517d630fd893fd8881a474
- errors: 656cdc71bca3f5df407e1cc0013017e273a0b5b41cca2926a110e20614078129
- markup: 9358f5a65c630417f2dea7fefda43e6c5aa8a4c661cc6e53a16bed609bd60346
- rules: ad59e603a4593aceccc805781adf216d1d20213712c829d2c022bc9adf6da42c
- sitemap findings: 45928981a9a44c6fba4854d96f50002122ddbc038ae027874ca9305329b3f236

PR #64 original exact-head Linux CI passed; Windows attempt 1
reproduced the previously documented blocked-navigation browser_timeout
in test_full_render.py. Failed-job rerun requested without changing
the test. This expanded research checkpoint requires CI for its
updated exact head. Continue the 520 remaining candidate addresses;
P2/P3/P4 remain open. No user installation or release change.

## Subsequent 540/1000 checkpoint

PR #64 merged at 4b7f21c after exact-head Windows/Linux CI 47422040239
passed. The tenth actual batch completed normally: 60 additional unique
addresses, fresh robots check, 175.663 seconds, no halt. Cumulative
540 captured URLs (529 HTML HTTP 200 and eleven HTTP 404), 550 live
requests including ten robots checks, 49,097,269 response-body bytes,
ten completed batches, no duplicate page acquisition. Ledger integrity
and foreign-key checks passed; no collector lock remains.
460 fixed candidate URLs remain.

Full offline replay using the accepted Dev.28 sources, with local
reference and rule script Git blob identities verified against merged
main. Python 3.11.9 and 3.14.7 / Scrapy 2.20.0 / lxml 6.1.0:
- 540/540 observed HTTP statuses; 3703/3703 full metadata families in
  each direct/stored HTML review, 3174/3174 stored content checks.
- Exact link occurrence multisets on 529 HTML pages, 42438/42438
  same-origin occurrences, 633/633 unique pairs between observed
  HTML pages. All prior 469 HTML observations unchanged.
- 1058 valid literal JSON-LD script projections and 2116 markup family
  checks agree; no positive real HTML hreflang observed.
- 66631/66631 selected SEO rule-state checks across 29 rule IDs,
  2700/2700 graph checks. Canonical cycle 529 PASS and eleven
  NOT_APPLICABLE; canonical target 504 PASS. Actual terminal eleven
  HTTP 404 responses saved independently. Partial observed List
  evidence; no unobserved URL is reported as successfully fetched.
- 276055/276055 sitemap membership/status/finding checks on the same
  55211 listed addresses (55218 raw loc occurrences). 523 technically
  eligible, eleven HTTP-error ineligible, six canonical alternate,
  54671 unobserved UNKNOWN. Sitemap target rules: PASS 523, FAIL 17,
  UNKNOWN 54671. Not a complete site graph or search indexing claim.
- Across versions five aggregate summary projections equal; 540
  saved page tasks, 49176 stored edges and 556 deterministic attempt
  projections equal in 16 replay databases per version. Integrity
  and FK checks pass. No live replay network calls.

Windows browser reliability: repeated the existing bounded
render_navigation_review.py suite with three fresh workers per case
(30 actual offline browser trials). All completed without error,
maximum observed duration 1.2279 seconds, with six
document_navigation_blocked, fifteen document_url_changed and nine
captured outcomes. No timeout reproduced locally. This is diagnostic
evidence only; the intermittent Windows CI browser_timeout remains
unresolved. No browser, test, timeout or runtime change.

Local aggregate SHA-256 receipts:
- capture ledger: 3feaf505c841d0eff744385329550e5c5065ca2a3d6a0d5abbf8dba0a66793e6
- base: bf24e3af6e6cfdcc3d676d146f3e44b97c87b573bd8985a81cb3d3f1fc9bc8f0
- errors: 46699571f56de775766c0a1fb27184ac8f7783ff1dcd58f5dea5f311b43eda60
- markup: 3af5ca405eea80ce17ebb1b4768b7faf61f358e9e7f8d966913df9101636318c
- rules: e066fb38d2a7ce498c02ed9588b465b3da590f22a8d6294ae9d58bdc795926ac
- sitemap findings: 42e01ba82fae41b947bfc26f590cf2d331fc6c352a2966fa58acd9d7701de881

Continue bounded collection from the existing 540-address ledger with
unchanged network policy. P2/P3/P4 and real positive hreflang/JS/commerce
coverage remain open. No user installation or release change.

## Subsequent 660/1000 checkpoint

Eleventh and twelfth actual batches completed normally: 60 additional
addresses each, 188.114 and 179.759 seconds, fresh robots per batch,
no halt. Cumulative 660 unique captured addresses (645 HTML HTTP 200,
fifteen HTTP 404), 672 live requests including twelve robots checks,
61,278,294 response-body bytes. Ledger quick_check and foreign_key_check
passed; no outstanding attempt or collector lock. 340 candidates remain.

Collector boundary review identified that immediately consecutive process
invocations did not explicitly enforce the minimum gap before fetching
fresh robots. The research-only collector now validates the last
completed batch's stored robots checksum and policy, conservatively
waits at least its prior effective interval before the next robots
request, and then applies the freshly observed policy as before.
No new network permissions, retries, reduced delays or scope change.
A virtual-clock test verifies a prior Crawl-delay of five seconds
followed by the default 2.5 seconds (request times 1000, 1005, 1010,
1012.5). The targeted 17 research tests pass on Python 3.11.9 and 3.14.7.
The two completed batches remain actual observed evidence; no claim
that historical inter-batch timing was instrumented retroactively.

Full offline production Dev.28 replay with the independent
Scrapy/lxml reference under Python 3.11.9 and 3.14.7:
- 660 HTTP statuses, 4515/4515 direct/stored metadata families each,
  3870/3870 content checks, 51801/51801 internal link occurrences
  across 645 HTML pages, 770/770 observed HTML graph pairs. All prior
  529 HTML observations unchanged.
- 1290 valid literal JSON-LD script projections and 2580 markup family
  checks agree; positive real HTML hreflang remains unobserved.
- 81319/81319 selected rule states across 29 rule IDs; 3300/3300 graph
  checks; 645 canonical-cycle PASS and fifteen NOT_APPLICABLE,
  610 canonical-target PASS. All fifteen actual HTTP 404 responses
  independently saved with correct terminal status.
- Same three captured sitemap child files: 276055/276055 checks
  (55211 unique addresses, 55218 loc occurrences). 639 technically
  eligible, fifteen ineligible and six alternate, 54551 UNKNOWN due
  to unobserved responses. Sitemap target rules: PASS 639, FAIL 21,
  UNKNOWN 54551. Partial List evidence, not search index status.
- Across versions five aggregate summary projections equal, 660 page
  tasks, 59681 stored edge rows and 680 deterministic attempt
  projections equal in 20 replay databases per version. Integrity
  and FK checks pass. No live replay network calls.

PR #64 integrated main CI 47422770425 passed. PR #65 original head
CI 47423511328 Windows attempts 1 and 2 both failed only the known
blocked-main-navigation browser_timeout test; Linux passed. Do not
merge on a failed check or substitute a successful retry for a diagnosis.

Test-only browser diagnostics: the existing offline regression test
can opt into a bounded stage/line trace of the same worker source
and a Python stack dump after ten seconds. The Windows CI job enables
this for that test only. The original 15-second deadline, assertions,
job-object isolation, production worker and sandbox remain unchanged.
The trace is written to a temporary file instead of an undrained pipe;
only function names, source line numbers and elapsed times are explicitly
recorded. Failure reads a bounded diagnostic excerpt; no page content
or URL is printed by the trace. Native Windows successful traced
regression passed (152 lines in the separate diagnostic verification).
A controlled infinite-script invocation with a 12-second parent
timeout returned browser_timeout, killed the worker, and preserved a
stack dump and stage trace (521 lines). This validates diagnostic
capture, not a root-cause fix for the intermittent CI failure.
No runtime version or user installation change.

Local aggregate SHA-256 receipts:
- capture ledger: 6821d0022f56b74489c62ec2e7441d4c1f8586beb2d4e8df3b4e7dafbcca24a3
- base: aea24458a51c2634b1beec5d23f6bfe7fe835fcffaf25c65b4f08ebf74ff9ae7
- errors: 7bdd13d42e7b54fa17a8d932e55c0fa3d431dcb1129103c9e696b943bf3c9c64
- markup: bb91bf71681ce89549e0d3ec05525aba352f4d87346a03703cde7cbc0e0d6ceb
- rules: af91d20cf2dfccc43bf3e64c96932c21c7e408e64688303a4b2cd9e2f8cfdfa9
- sitemap findings: 272ad5565103883c1e2a5e5a8cecbc2e7850c546a612c97bafb21a51e46822da

Continue from the 660-address ledger, maintaining the same approved
manifest and conservative pacing. Exact-head CI is required for this
research/test/documentation update. P2/P3/P4 and positive real
hreflang/JS/commerce coverage remain open.

## Windows browser-launch blocker: traced location and CI mitigation

PR #65 diagnostic CI 47428458802 (head 9cfc856) reproduced the
failure on Windows; Linux passed. The trace reached
`_browser_session`, then stopped at `playwright.chromium.launch()`
(render_check.py line 938). At the ten-second stack dump the Playwright
asyncio driver was still waiting. No _worker or navigation/capture
stage had started. This identifies the blocking phase, not a proven
specific defect in Chromium or Playwright. The previous navigation
guard is not the cause indicated by this trace.

Playwright documents that each package release requires matching
browser binaries and warns against assuming compatibility of arbitrary
installed Chrome/Edge versions:
https://playwright.dev/python/docs/browsers and
https://playwright.dev/python/docs/api/class-browsertype.

For the previously failing synthetic blocked-main-navigation test,
Windows CI now installs the browser matching the already-pinned
Playwright 1.63.0 package (Chrome for Testing 153.0.8010.12, revision
1243). The helper requires the real installed executable, resolved
through Playwright, and passes its path explicitly through the existing
payload option. Other tests retain the previous system-browser
selection; ordinary local runs of the target test also retain it.
The test-only diagnostic wrapper additionally enables Playwright
browser launch diagnostics for its isolated synthetic fixture.
No runtime source, production browser selection, test assertions,
sandbox, network isolation or 15-second parent deadline changes.
The CI install step fails if the matching browser cannot be resolved;
it does not skip the test or retry an assertion.

Local native Windows Python 3.14.7: pinned Chromium installed in an
isolated research browser directory; 12 independent fresh-process
runs of the exact blocked-main-navigation test PASS (test times
0.898-1.690 seconds). With the explicit browser override removed,
all ten tests in test_full_render also PASS (11.748 seconds).
Exact-head hosted Windows/Linux acceptance remains required.
The hosted launch stall has been located; matching the browser
binary is a controlled CI mitigation, not proof that all system
Chrome/Edge startup hangs are fixed.

## Subsequent 780/1000 checkpoint

PR #65 merged at f2f94199 after exact-head Windows/Linux CI 47431542308
passed with the version-matched Chromium regression. Post-merge main
CI 47432311974 was in progress at this checkpoint. The immediate
integration blocker is cleared; do not infer universal reliability
of arbitrary installed system Chrome/Edge versions from this mitigation.

Thirteenth and fourteenth actual batches completed normally, with
60 additional addresses each, 179.436 and 174.073 seconds. The
accepted research collector preserves the previous effective robots
delay before a fresh robots request between invocations. Cumulative
780 distinct captured addresses (761 HTML HTTP 200 and nineteen HTTP
404), 794 live requests including fourteen robots checks, 71,103,544
response-body bytes. No halt, duplicate acquisition or outstanding
collector. 220 candidates remain.

Read-only independent population reconciliation reconstructs the
fixed manifest round-robin order from its original groups, compares
all ledger rows in batch/row order, validates body and robots SHA-256,
and checks request accounting and SQLite integrity. All 780 addresses
equal the expected manifest prefix, all twelve strata represented.
Observed HTML path segment counts: depth 2 = 66, depth 3 = 534,
depth 4 = 145, depth 5 = 16. These are URL path depths, not crawl
graph depth. Selection quotas are not yet all complete.

Full offline production Dev.28 replay under Python 3.11.9 and 3.14.7
with the accepted independent Scrapy/lxml reference:
- 780 HTTP statuses; 5327/5327 direct/stored metadata families each,
  4566/4566 content checks, 60375/60375 internal link occurrences
  across 761 HTML pages, 900/900 observed HTML graph pairs. All prior
  645 HTML observations unchanged.
- 1522 valid literal JSON-LD script projections and 3044 markup family
  checks agree. No positive real HTML hreflang observed.
- 95056/95056 selected rule states across 29 rule IDs, 3900/3900
  graph checks. Canonical cycle 761 PASS and nineteen NOT_APPLICABLE,
  canonical target 715 PASS. Nineteen actual terminal HTTP 404 responses
  independently persisted with the correct HTTP status.
- Same three captured sitemap child files: 276055/276055 checks
  (55211 unique addresses, 55218 loc occurrences). 755 technically
  eligible, nineteen ineligible, six alternate, 54431 UNKNOWN due to
  unobserved responses. Sitemap target rules: PASS 755, FAIL 25,
  UNKNOWN 54431. Partial List evidence, not search index status.
- All five aggregate summary projections equal across interpreters;
  780 page tasks, 69442 stored edges, 804 deterministic attempt
  projections equal in 24 replay databases per version. Integrity/FK
  checks pass. No live replay network calls.

Local aggregate SHA-256 receipts:
- capture ledger: 6e7a1c89c5918c3c9df4006418571cbca282a75b04febff6b41730cefd9001e9
- base: c4fadd0b7cf95e2aba6ffff19842c1b89da57036e1e3628c3e777c790ecf3a32
- errors: 69a94ac970169da9d41463efb69f02e0b11e7de0334479ee9a15865e396c13b6
- markup: e36156753327edf623cdeb66beb8a8c8bcc468f7d894895b78d91de50d33bc22
- rules: 6d6612db347f110f75ae9a55be846cf12bb1ae219e3f563ef66d9eda26f71aa7
- sitemap findings: b7695253bd061da0786ce063a7aa9a14cf82ce3ec58f1975922c6b606e495ad5

Continue the remaining 220 candidates (60+60+60+40, subject to robots,
time and response budgets) from the existing ledger, then reconcile
the entire fixed sample, strata, all observed outcomes and independent
reviews. P2/P3/P4 and the real JS/commerce/positive-hreflang coverage
remain open. No production runtime, user installation or release change.

## Subsequent 840/1000 accepted checkpoint and terminal transport halt

PR #65 integrated main CI 47432311974 passed. PR #66 merged at b907a3b
after exact-head Windows/Linux CI 47432699337 passed. Post-merge main
CI 47439030708 also passed.

Batch 15 completed normally (60 additional addresses, 61 requests,
168.215 seconds). Batch 16 halted after 59 requests including robots
(167.206 seconds) because a ReadError / WinError 10054 reset interrupted
the response. This is an observed transport failure, not proof of
a rate-limit or deliberate access denial. The collector stopped
without retry, redirect following or additional live requests.

Original ledger retains all 898 recorded addresses: 897 observed
responses (878 HTTP 200, nineteen HTTP 404) and one uncertain attempted
request with no response. The first fifteen completed batches account
for 840 observed URLs (821 HTML 200 and nineteen HTTP 404), 855 requests
including robots. Halted batch 16 retains 57 HTTP 200 responses, one
uncertain attempt, and 4,789,559 observed response-body bytes. There
are 102 manifest addresses not yet attempted. The 57 responses from
the halted batch have not been included in the completed-prefix
acceptance denominator. Preserve the original halt; do not resume
automatically or treat the derived snapshot as a live acquisition
ledger. All source SQLite integrity/FK checks passed and no collector
lock remains.

The offline-only derivation copies the original database via SQLite
backup, then removes only the incomplete suffix from the copy. It
checks the original and derived integrity, hashes and completed
population; verifies the halted response and robots body hashes and
request accounting; and leaves the original ledger byte-identical.
The OFFLINE_ONLY marker is written before creating the derived copy.
Live collection explicitly rejects both this marker and derivation.json.
No network authorization, runtime or durability change. The source
ledger remains halted and no reset is attempted. New reproducible
population and cross-version receipts independently verify fixed
round-robin prefix, quotas, response and robots hashes, request
accounting, stored URL/status/reason identity and complete
task/edge/attempt projection equality. All 28 targeted research
tests pass on Python 3.11.9 and 3.14.7.

Full offline Dev.28 replay of the separate 840-address completed
prefix, using identical sealed responses on both interpreters:
- 840 observed HTTP statuses; 5747/5747 stored metadata families,
  4926/4926 content checks, 64836/64836 internal link occurrences
  across 821 HTML pages, 962/962 observed HTML graph pairs. All prior
  761 HTML observations unchanged.
- 1642 valid literal JSON-LD script projections and 3284 markup
  family checks agree. Positive real HTML hreflang remains unobserved.
- 102061/102061 selected SEO rule-state checks across 29 rule IDs
  and 4200/4200 graph checks. All nineteen terminal HTTP 404 responses
  independently persisted.
- 276055/276055 sitemap membership/status/finding checks over the
  same three captured child maps (55211 unique addresses, 55218 raw
  occurrences). 815 technically eligible, nineteen HTTP-error
  ineligible, six alternate, 54371 unobserved UNKNOWN. Partial List
  evidence, not complete discovery or actual search index status.
- All five aggregate summaries equal between interpreters; 840
  saved page tasks, 74558 stored edge rows and 865 deterministic
  attempt projections match in 25 replay databases per version.
  Original ledger remained byte-identical throughout derivation
  and replay. No live replay requests.

Private aggregate SHA-256 receipts:
- original halted ledger: 5dc7e1d766788f2420a9b13d4d6b0978684270de16e8c6b39caba30b0eea3057
- offline derived prefix at creation: af1acbdafcf01d3d1fc9d798eafa0d8bbc4380120973d184acd2cdfacf3a8492
- base: f87e3ca82f7af320301c8385bdee705db9d92cb841ad2ceb5b9f89c042666cdc
- errors: 05fdb1927636fd496a5aa44929d50b2aaca9031ac7d300785072d6c5d5e894fe
- markup: 6380b7614d35ed8d9ff37231105071088225758e5839928d5d60fdc15043af83
- rules: 3d09b840a795db1750e5de4d46fd82602f14f555bd400c639874b2cb268d19d3
- sitemap findings: c29676f41a6670d7e4364985b4b6b8b6d949d8b7a461b41549324646577ce381

Reproduce the completed-prefix derivation with
`python -B experiments/govuk_completed_prefix.py --root <original-ledger> --candidates <manifest> --sha256 <digest> --output <new-private-offline-dir>`.
Use the existing five replay adapters with that derived root and
--through-batch 15 where applicable. Reconcile the population with
`experiments/govuk_population_receipt.py`; verify the five replay
directories per interpreter with `experiments/govuk_crossversion_receipt.py`.
Use --require-complete only once the original fixed manifest is
fully reconciled; do not use it for this incomplete checkpoint.

Next: inspect retained partial observations offline and review
the terminal transport halt before any further live requests to
this target. The remaining P2 commerce/JS and positive-hreflang
work may proceed separately within its authorized scope.
840 accepted, 57 observed but outside the accepted completed
prefix, one uncertain and 102 unattempted. P2/P3/P4 remain open.
No production, operator installation or public release change.

## 897 observed responses independently accepted; reviewed continuation

Original PR #67 CI 47440820776 failed on both platforms because the
SQLite-only cross-version receipt imported the optional Scrapy
research extractor indirectly through the link-flag projection.
No browser timeout occurred in that run. The projection now uses a
standard-library-only read-only SQLite connection, with identical
projection semantics. Twelve focused receipt tests pass in the
installed application environment without Scrapy. No new application
dependency, runtime or CI dependency installation is required.

The original terminal ReadError / WinError 10054 ledger remains
byte-identical at the previously recorded hash. The 57 fully observed
HTTP 200 responses from the halted batch were independently validated
and retained in a second, explicitly offline-only derived population.
Only the single uncertain attempted request is omitted. Batch 16 is
represented as a virtual replay batch for compatibility with the
offline adapters, not as a completed real acquisition batch. The
derivation receipt retains the actual halted state, actual 914 source
requests (897 responses + one uncertain attempt + 16 robots), and
913 represented requests in the offline copy. The persistent
offline_only metadata guard and directory marker both prevent live
collection from the derived copy; older collectors also reject the
additional identity metadata. The original source is unchanged.

Full offline Dev.28 replay on Python 3.11.9 and 3.14.7 using all 897
actually observed responses (878 HTML HTTP 200, nineteen HTTP 404):
- 6146/6146 stored metadata-family checks, 5268/5268 content checks,
  69066/69066 exact same-origin link occurrences on 878 HTML pages.
- 1025/1025 observed HTML graph pairs, 1756 valid literal JSON-LD script
  projections and 3512 markup-family checks. Prior 821 HTML observations
  unchanged. No positive real HTML hreflang.
- 108686/108686 selected rule states across 29 rule IDs; 4485/4485
  graph checks; all nineteen terminal HTTP errors saved separately.
- 276055/276055 sitemap checks: 872 eligible, nineteen ineligible,
  six alternate, 54314 unobserved UNKNOWN. Partial List scope, not
  complete site discovery or actual search index status.
- Five identical aggregate summary projections, 897 page tasks,
  79288 edge rows and 923 deterministic attempt projections across
  26 checked replay databases per interpreter. No live replay calls.

Recovery review: all previously observed statuses were HTTP 200 or
404, no Retry-After in any retained page/robots response, and one
identical robots body hash across sixteen source batches. The reset
reason is still unknown; no claim that an access block was diagnosed
or bypassed. After more than 17 minutes of elapsed cooldown, an explicit
reviewed continuation of only previously unattempted addresses was
permitted under unchanged site/agent/network identity and stricter
five-second minimum pacing. A new segment is bound to the original
source digest and exact remaining manifest scope, with fresh robots,
no redirect following/retry and the original response/time bounds.
The uncertain address is never retried. The original halt remains
recorded; a new rate/access/transport failure stops the segment.
The first continuation is bounded to twelve addresses, subsequent
batches to at most 36 with the five-second minimum interval.

Actual continuation pilot: twelve new HTTP 200 HTML addresses,
thirteen requests including robots, 68.119 seconds, no halt or
duplicate source address. Independent separate durable replay on
both interpreters matches all 84 metadata-family, 72 content and
1161 link-occurrence checks; twelve saved page tasks, 1309 edges
and thirteen attempt projections equal. The pilot is separately
accepted in the base comparison, not yet included in the global
897-address graph/rule/sitemap population. Total now 909 observed
responses; ninety never attempted, one uncertain not retried.
All 34 targeted research tests pass on each interpreter, including
source immutability, scope, cooldown, rate-stop and offline guards.
No production runtime, operator installation or public release change.

Private aggregate receipt SHA-256:
- source halted ledger: 5dc7e1d766788f2420a9b13d4d6b0978684270de16e8c6b39caba30b0eea3057
- derived observed population: a2cc3aae3bfbdbe2be734bba81fad0ef59ae26fb670606ae02b2d944fc986b9c
- base: 9ca5d6ed162a9d539678231d413a16fd0341d787aed343b85191baa9bd57dee1
- errors: e12e09084abcd04f8a667bcfe3d42a2d2c6281c2d0d571e36076d7af8b8fc1fb
- markup: 2de568ac72f98ea486edc7c22f5454b3b059581b31d98e497b97ffad960d5953
- rules: e49c82a4ae8bd2e4458b8a3b8bbfd7a9558f7ac4302322b1420f6daa5ee638ae
- sitemap findings: 58d5a895701693bdc1cad31ca07d23b5356e62d883198d8dbdb76685fd1d4209
- recovery segment: 400d1b33f8e3f1fb2aed7ccc55a76ee87254607f3ae050b5efd54176536cc38e
- continuation scope binding: 67ae409d012e2ffeb63656c2dbf8ad22fdf560cf83eb4d04b72da76a5456705f

Reproduce observed-only derivation with the prior completed-prefix
command plus --include-observed, then use all five replay adapters
and cross-version receipt with --through-batch 16. Review continuation
scope using `experiments/govuk_transport_recovery.py --root <original-ledger> --candidates <manifest> --sha256 <manifest-digest> --source-sha256 <original-ledger-digest>`.
Only after reviewed authorization use --live --limit 12 for the pilot;
later bounded batches use the same command and exact original digest.
The segment's ordered remaining scope and binding are returned by
the review function and may be passed to the existing offline replay.
Next: finish the ninety never-attempted addresses under the stricter
pacing and reconcile both immutable acquisition segments and the
explicit unresolved response, then complete the remaining P2 gates.
Exact-head CI for this research update is required.

## Final fixed GOV.UK sample — 999 observed responses, one unresolved

PR #67 merged at 4e4c2dd after exact-head Windows/Linux CI 47443332833
passed; post-merge main CI 47445192983 also passed. The remaining
authorized continuation addresses were collected in three bounded
batches (36, 36, 18 new addresses; 216.041, 217.108, 107.335 seconds).
The four continuation batches including the original 12-URL pilot
contain 102 distinct HTTP 200 HTML responses and 106 actual requests
including fresh robots. The reviewed five-second minimum interval,
same source/agent/route, scope and all stop conditions were retained.
No new halt, retry of the uncertain request, or repeated acquisition.
The original halted ledger remains byte-identical.

The fixed 1,000-address manifest is exhausted: 999 actual observed
responses (980 HTML HTTP 200, nineteen HTTP 404), one attempted
request with no response (position 898, guidance stratum), and zero
unattempted candidates. All 12 strata are represented. Eleven strata
have their full response quota; guidance has 149/150 observed HTML.
The 404s are actual HTTP outcomes, not crawler failures: seventeen
consultations and two calls-for-evidence. The collection made 1,020
actual requests (1,000 page attempts and twenty robots responses).
The 91,361,521 captured body bytes and checksums remain private.

| Stratum | Candidate quota | HTML 200 | HTTP 404 | Unresolved |
|---|---:|---:|---:|---:|
| Publications | 210 | 210 | 0 | 0 |
| News | 120 | 120 | 0 | 0 |
| Guidance | 150 | 149 | 0 | 1 |
| Statistics | 100 | 100 | 0 | 0 |
| Consultations | 100 | 83 | 17 | 0 |
| Collections | 80 | 80 | 0 | 0 |
| Case studies | 50 | 50 | 0 | 0 |
| Organisations | 50 | 50 | 0 | 0 |
| Statistical data sets | 50 | 50 | 0 | 0 |
| Foreign travel advice | 50 | 50 | 0 | 0 |
| Calls for evidence | 25 | 23 | 2 | 0 |
| Service manual | 15 | 15 | 0 | 0 |
| **Total** | **1000** | **980** | **19** | **1** |

The independently reconstructed manifest order and exact identity
are reconciled across both immutable acquisition segments. The
combined projection is strictly offline-only: it retains the real
completed prefix and the fully observed portion of the original
halted batch as a virtual replay batch, appends the four actual
continuation batches, and leaves the uncertain response absent.
It checks the original source and observed-projection identity,
body/robots hashes, segment request accounting, disjoint URL
populations, fixed order, and pre/post source hashes. The derivation
receipt binds the combined ledger, its reviewed gap and both
acquisition sources. Its 1,019 represented requests exclude the
single unresolved attempt, which remains counted in the actual
source requests. Neither the virtual batch nor a missing response
is classified as a successful live acquisition. The persistent
offline-only identity and marker prohibit live collection.
The population receipt reports all candidate outcomes accounted for
but refuses strict complete HTTP response coverage. HTML path
segment counts: depth 2 = 96, depth 3 = 656, depth 4 = 212,
depth 5 = 16; these are URL path depths, not crawl graph depth.

Full production Dev.28 offline replay and independent Scrapy 2.20.0 /
lxml 6.1.0 comparison, repeated under Python 3.11.9 and 3.14.7:
- 999 observed HTTP statuses; 6860/6860 metadata families in each
  direct/stored HTML review, 5880/5880 stored content checks.
- 77155/77155 exact same-origin link occurrences, exact multisets
  on all 980 HTML pages; 1130/1130 observed HTML graph pairs.
  All prior 878 HTML observations unchanged.
- 1960 valid literal JSON-LD scripts and 3920 markup-family checks
  agree. No positive real HTML hreflang observed. No schema validation
  or JSON-LD context expansion claim.
- 120685/120685 selected rule states across 29 rule IDs; 4995/4995
  graph checks. All nineteen actual terminal HTTP 404 responses
  independently persisted. No full Spider discovery/depth claim.
- 276055/276055 sitemap membership/status/finding checks over the
  same three child maps (55218 raw loc occurrences, 55211 unique
  listed addresses). 974 technically eligible, nineteen HTTP-error
  ineligible, six canonical alternate, 54212 unobserved UNKNOWN.
  Sitemap target findings: 974 PASS, 25 FAIL, 54212 UNKNOWN.
  Partial observed List evidence, not search indexing or full-site
  coverage. Source pages and sitemap collection windows differ.
- Five aggregate summaries byte-identical across interpreters.
  All 999 page tasks, 88406 stored edge rows and 1029 deterministic
  attempt projections equal in 30 checked replay databases per
  interpreter. All SQLite integrity/FK checks pass; zero independent
  discrepancies and zero live replay network calls.
- All 36 targeted research tests pass on each Python version.
  New union tests verify gap identity, immutable originals,
  rejection of tampering and refusal to authorize live collection.
  Minimal application environment: 12 receipt tests pass,
  two research-only union tests explicitly skipped without optional
  Scrapy. No application dependency or runtime change.

Private aggregate SHA-256 receipts:
- original halted ledger: 5dc7e1d766788f2420a9b13d4d6b0978684270de16e8c6b39caba30b0eea3057
- observed original projection: a2cc3aae3bfbdbe2be734bba81fad0ef59ae26fb670606ae02b2d944fc986b9c
- completed continuation: f469e7bc23fc368cec1815be4a971048ba21c5e5db1dff92bb2af34eeaeaf30b
- combined offline projection: ddd9bd3a385a9106ccd9d266f3a2e9a0a7c4aee5f217474092d8e30cf70c7cae
- base: da192af0b90d452357f6c637bb9b595f73ec5304dcee35312778b6ed1d6fcf9f
- errors: 031a44dd5d3ecd46f09d7495d400135c75c8cec986cd5440627265aa98e06322
- markup: f881e6fddb7402222bb89c188ad9cd9b011b11ad842c15b84eaf4edc4cb31683
- rules: 3423a8fb5fb6e11bf2ccca0d4b1a5e8b2b06446d37929d6ce59be09622395425
- sitemap findings: c7d86f6ca79b3c670dbeadf31cdb2fec8ec580d62cdc935e8131298095b67700

Reproduce offline union using
`python -B experiments/govuk_join_recovery.py --root <original-ledger> --candidates <manifest> --sha256 <manifest-digest> --source-sha256 <original-ledger-digest> --observed <observed-projection> --output <new-private-offline-root>`.
Use the existing five offline replay adapters and the cross-version
receipt with --through-batch 20. Do not use --require-complete:
one HTTP response remains unavailable by design and is reported
separately.

Acceptance conclusion: the fixed stratified editorial/service/CMS
sample is complete in acquisition accounting and all 999 observed
responses passed the defined independent static List comparisons.
The 980 observed HTML documents constitute a justified stratified
sample, not 1,000 successful HTML pages. Do not schedule further
GOV.UK requests to fill the uncertain outcome solely for a metric.
P2 remains open for the outstanding representative real commerce,
JavaScript/DOM and positive hreflang coverage and any discovery/depth
or redirect coverage not established by this List sample. Continue
in the previously approved roadmap order; P3/P4 remain gated.
No production runtime, operator installation or public release change.
Exact-head CI required for this research checkpoint.
