# GOV.UK P2 — extended real markup, graph and HTTP error acceptance

2026-12-04. Application dev.27 and engine dev.26 unchanged. PR #61 merged at
740807637d533e44aedf13b233358801c3dceb7c; exact-head Windows/Linux CI
47114405950 and integrated main CI 47223815478 passed.

## Actual cumulative checkpoint

The fixed 1000-URL candidate manifest is unchanged. Four completed bounded
batches (24, 36, 60, 60); fresh robots each, single lane, minimum 2.5 seconds
after each response, no redirects followed, retries, assets or interaction.
184 actual requests including four robots; 180 distinct captured document
addresses, 14,863,488 response-body bytes. No halt, blocked candidate,
unfinished attempt or repeated document acquisition. 176 HTTP 200 HTML
and four HTTP 404 responses; 15 candidates selected per each of the 12
template strata, including 13 successful HTML in each of consultations
and calls for evidence. The other ten strata have 15 HTML each.

Independent Scrapy/lxml and production replay of the sealed bytes:
- All 180 HTTP statuses match. 1236 applicable first-value comparisons
  in direct review; 1232 in saved HTML review. All match.
- 1232/1232 full-value metadata families in each of the direct and saved
  HTML comparisons. First HTTP canonical unavailable on 176 pages;
  jointly empty lists are not evidence of positive directives.
- 1056/1056 stored content fields on strictly decoded UTF-8 HTML (H2,
  images, missing alt, word count, text source and text SHA-256).
- All 176 HTML pages saved; exact same-origin link occurrence multisets
  match on every page, 13396/13396 occurrences. 180 HTML fixture calls
  including four robots; no live replay calls.
- All 117 earlier saved HTML observations and their same-origin link
  occurrence multisets remain unchanged across three prior batches.

## Extended independent markup and graph review

The new offline adapter uses the sealed ledger, read-only saved SQLite
databases and independent Scrapy/lxml markup extraction. It compares
literal JSON-LD script counts, JSON syntax/root kind and per-script type
sets, aggregate literal type inventory, and HTML hreflang occurrence
multisets. No JSON-LD context expansion or schema/rich-results validation.
All 352 literal JSON-LD scripts on 176 pages are valid JSON; per-script
projections and saved aggregate types agree. Each of the four markup
families matches on 176/176 pages (704 comparisons).
No HTML hreflang occurrence was present, so positive real hreflang
coverage remains open. HTTP hreflang not independently compared;
zero such annotations in these saved pages. Controlled positive and
duplicate HTML hreflang fixtures pass.
The union graph over observed HTML sample addresses contains 195
unique directed pairs in both independent and stored evidence, with
zero missing/extra pairs. This is not a full-site discovery/depth claim.

## Terminal HTTP status evidence

Four actual 404 responses were also replayed separately through the
production List scheduler using captured robots and response bytes:
four terminal done/http_response observations with the exact HTTP 404
status, no erroneous HTML link discovery and six fixture calls including
two robots. SQLite integrity and foreign-key checks passed. The direct
HTTP comparisons and separate error replay avoid inventing any uncaptured
redirect destination. The 404s are observed site responses, not failures
of the crawler.

## Tests and receipts

All 17 combined GOV.UK research contracts pass on Python 3.14.7,
including three new tests for literal JSON type/invalid JSON handling,
markup scope and repeated alternate annotations, saved graph and terminal
HTTP error replay. Scrapy 2.20.0 / lxml 6.1.0; HTTPX 0.27.2.
Capture ledger and all applicable replay databases pass integrity/FK checks.

Local SHA-256 receipts (no raw responses or addresses in Git):
- ledger: 76e3b880b6ae1f67427b4b21aafb87d072551f626b110437ddd777fbb1499f9c
- base summary: 9354a616faf995bc9bb4fbd19712d9bf7c14b3e7ed9260cc43b116e03f0fb862
- markup summary: 0778e8584ea511be75307c1d25781bb986d08cabbcfdd0fd93d6e59f48bfe61f
- errors summary: 2b163df1db41372ec9b12863a39894bdf6e8af0d2f8e5303942ace30aee4b440

## Continue

Retain unchanged pacing, authorization and stop policy. 820 of the fixed
candidate URLs remain unobserved. Continue from the existing capture
ledger, rerun base and extended offline comparisons, and reconcile final
strata. Positive hreflang, representative JS and commerce gates remain
open. No production/runtime or operator workspace change.

Reproduce the offline extended review with
`python -B experiments/govuk_markup_replay.py --root <ledger> --replay <base-review> --candidates <manifest> --sha256 <manifest-digest> --output <new-dir> --through-batch 4 --previous-replay <prior-review>`
and terminal HTTP error review with
`python -B experiments/govuk_http_errors_replay.py --root <ledger> --candidates <manifest> --sha256 <manifest-digest> --output <new-dir> --through-batch 4`.
All raw capture inputs stay private. P2/P3/P4 are still open.
