# Dev.28 — valid valueless HTTP Link extension parameters

Date: 2026-12-04. Application and engine candidate 0.6.0-dev.28.
PR #62 (research-only) integrated at e0883d935dcfdf7f2938c8f4cae0814f75ce8983
after exact-head Windows/Linux CI 47329653985 passed. Post-merge main CI
47412682012 first attempt: Linux passed, Windows reproduced the existing
`test_blocked_main_navigation_keeps_source_and_records_target`
`browser_timeout`; unchanged failed-job rerun passed (attempt 2). That unrelated
browser reliability issue remains open.

## Reproduced defect and correction

A new independent selected-rule review combines only saved page tasks
and page edges from the actual isolated per-batch List replay databases.
The aggregate is deliberately a partial List sample, not a complete site
crawl. Independent expectations use captured statuses, Scrapy/lxml,
literal markup and content projections, and documented rule semantics.
Unobserved destinations stay UNKNOWN; depth is unavailable in List mode.
Canonical expectation is restricted to HTML canonical declarations with
valid resolved targets, no outside-head declaration, no header canonical,
and the reviewed asset-hint header syntax (or no Link header). Arbitrary
malformed, context-dependent or unsupported header forms are withheld.

The actual GOV.UK HTTP Link fields contain six preload/modulepreload
values per successful HTML response with the valid bare extension
parameter `nopush`. Baseline Dev.26 rejects these as malformed parameters,
causing all three canonical rules to return UNKNOWN despite the absence
of ambiguous canonical evidence. Initial 240-URL checkpoint reproduced
699 rule mismatches on 233 HTML pages. RFC 8288 section 3 explicitly
permits an optional parameter value (https://www.rfc-editor.org/rfc/rfc8288.html#section-3).
The candidate accepts syntactically valid valueless extension tokens,
but continues to reject missing explicit values for `rel`, `anchor`
and `hreflang` in the SEO evidence model. Invalid names, malformed
quoted values and invalid explicit values remain rejected. No changes
to redirect, transport, resource/network authorization, crawl scope,
durability, schema or default limits. Existing sealed workspaces are
not rewritten; new engine identity is required for new observations.

## Actual cumulative 360-URL checkpoint

Two further completed 60-address batches, 172.378 and 171.984 seconds,
using the existing private ledger, fixed candidate identity and unchanged
single-lane 2.5-second pacing. Seven completed batches, 367 live requests
including seven fresh robots checks, 360 distinct addresses, 30,180,888
response bytes; 351 HTTP 200 HTML and nine HTTP 404. No halt, duplicate
document acquisition or unfinished attempt. All 12 strata represented.
640 candidate addresses remain.

Same sealed responses, baseline dev.26 and candidate dev.28, production
List replay and independent Scrapy/lxml:
- 2457/2457 full metadata families in each direct and stored HTML review,
  2106/2106 content fields, 27123/27123 same-origin link occurrences,
  405/405 observed HTML graph pairs. Nine terminal 404 responses also
  durably saved. All 233 prior baseline HTML observations unchanged.
- 702 valid JSON-LD script projections and 1404/1404 markup-family checks
  match; no positive real HTML hreflang, no unrestricted DOM claim.
- Baseline 351 first HTTP canonical observations unavailable; candidate
  recovers all 351 comparable empty-header-canonical results. Empty
  header canonical is not a positive canonical declaration.
- Independent 27 selected rule IDs, 42,755 status checks (PASS/FAIL/
  UNKNOWN/NOT_APPLICABLE/NOT_RUN), 1800/1800 graph count/depth checks,
  16,333 source-target link pairs. Baseline 1053 rule differences,
  all three canonical checks on 351 pages. Candidate zero differences.
  Missing canonical changes UNKNOWN to FAIL on 16 pages and to PASS
  on 335; invalid/conflict each UNKNOWN to PASS on 351. This means
  missing explicit canonical is identified as the existing review rule,
  not proof of an indexing defect.
- Paired SQLite delta: precisely the two warning arrays removed from
  351 HTML observations (2106 false canonical-header warnings and
  2106 false markup warnings); all other task fields, all 30,302 stored
  edge rows (including context) and 371 attempt projections equal.
  Nine HTTP error observations unchanged. All databases pass integrity
  and foreign key checks.
- Full candidate offline replay independently repeated on Python 3.11.9
  and 3.14.7. Four summary projections, all 360 page tasks with complete
  observation values, 30,302 edges and 371 deterministic attempt rows
  equal (timing not compared). No live requests during replay.
- 82 focused tests pass on each Python version, including five new
  parser/durable-rule contracts and two new independent rule-adapter
  contracts. Final restricted oracle reproduces the same 1053 baseline
  versus zero candidate differences. Scrapy 2.20.0 / lxml 6.1.0.
  Raw captures, URLs, detailed differences and local paths stay private.

Local SHA-256 receipts:
- capture ledger: f0434800d047bf9b596cd40d2dab0b4a0bff60ad22da7670119174a2d418d297
- paired delta summary: 7cd1228a8bc87eab432b4629915b0882cf462654e1a754af1c2ab741f06dee10

Reproduce the existing sealed base/markup/error replay for each engine,
then use `experiments/govuk_rule_review.py` with the respective private
base/error directories, manifest/digest and --through-batch 7.
Use `experiments/govuk_link_flag_delta.py` to verify the exact bounded
change between the two replay populations. The delta adapter is specific
to this sealed reviewed corpus, not a general claim that every optional
Link parameter changes only warnings.

## Acceptance and next step

Accepted in PR #63. See the native installed and CI receipt below. Continue the 640 remaining authorized
candidate addresses from the existing capture ledger with unchanged
network policy. Representative commerce, JS, positive real hreflang
and remaining P2/P3/P4 gates stay open. No user installation or public
release change.

## Integrated native acceptance

PR #63 exact head `2ace57554991bcdd76a1451817571048283d2183` passed
Windows/Linux CI 47415197258; merged at
`7efaaee6807298b6368e2af2b7399e2d2db420da`. Integrated main CI
47415928801 passed on both platforms. Clean 63-file package SHA-256:
`05b9183d27cf1ef580ffbf72ae2910b3ccf86fd60d43451c267b4a9a46b30bc6`.
Native Windows Python 3.14.7 installation and cross-engine acceptance
from app dev.27/engine dev.26 (e0883d9) to app/engine dev.28:
old artifacts and queue unchanged, old crawl correctly blocked on
engine change, new analysis/comparison and resume passed, workflow
retained, all six exports ready. Fresh static/JS and adaptive fixtures,
installed launcher/API authentication, auto-port and duplicate workspace
protection passed; zero UI browser errors. Five installed Link flag tests
passed. The duplicate acceptance invocation correctly refused an existing
restore destination; the original acceptance passed. No operator data or
installation changed. The unrelated intermittent Windows browser_timeout
is not declared fixed. The next 420-address checkpoint is recorded in
[govuk-p2-sitemap-findings-1.0.md](govuk-p2-sitemap-findings-1.0.md).
