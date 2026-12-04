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

## Subsequent 240/1000 checkpoint — same day

The fifth actual batch completed normally: 60 new addresses, one fresh
robots response, 182.295 seconds, no halt. Cumulative 245 actual requests
including five robots; 240 unique captured addresses, 19,709,617 response-body
bytes, 233 HTTP 200 HTML and seven HTTP 404. Five completed batches and no
collector lock or outstanding attempt. All 12 template strata are represented;
the 15 service-manual candidates are exhausted as planned. 760 candidates
remain. The original 180-address receipt remains preserved above.

Repeated full offline base, markup and terminal-error review on Python
3.14.7 and separately Python 3.11.9, with Scrapy 2.20.0, lxml 6.1.0,
Protego 0.7.0 and HTTPX 0.27.2 in isolated research environments.
All 17 combined tests pass on each Python version. No production dependency
or operator installation changes.

- 240/240 HTTP statuses; 1638/1638 applicable direct first-value checks,
  1631/1631 saved HTML first-value checks.
- 1631/1631 full metadata-family comparisons in direct and saved
  HTML reviews; 1398/1398 saved content checks.
- 17875/17875 same-origin link occurrences, exact multisets on 233 pages.
  257/257 unique directed pairs between observed HTML pages.
- 466 literal JSON-LD script projections (all valid JSON) and
  932/932 markup family checks. No positive real hreflang in this corpus;
  first HTTP-canonical comparisons unavailable on 233 pages.
- Seven terminal HTTP 404 responses independently saved; 238 HTML fixture
  calls and ten separate error fixture calls (robots included).
- All 176 previously saved HTML observations and their same-origin link
  multisets unchanged across four earlier batches. Capture ledger and
  replay databases valid, foreign-key checks empty.
- Cross-version independent SQL check: three aggregate summaries exactly
  equal as parsed JSON; 240/240 saved page tasks with complete observation
  values, 20,027 stored edge rows (all relations, resolved context and
  container values) and 248 attempt projections (URL, kind, attempt number,
  HTTP status, reason, error and failure stage) equal. Excludes timing
  measurements. No live replay network calls.

Local SHA-256 receipts:
- ledger: d6f9b23a796b2e4571caed9d08bc43b97fcea7223c98a81ab3cee07a36658979
- base summary: 9deb5226ab62073b0f828ff1de2af40de8afe0c508b1f69b543bc0402ce5b3d5
- markup summary: 37faa0a2642c922c8d3be9c923ea0fc454ef70e2726cee0b225d3c9070002bdd
- errors summary: 5090efc6cc743b1583d6c522d2a90147669b3f61a9ef96b7d8ef5d1177037221

Use the same commands with --through-batch 5 and a new private output,
and repeat the base replay under each interpreter. This checkpoint
supersedes the 180-address progress count, not the earlier evidence.
No full-site discovery, search-index, unrestricted DOM or P2 closure
claim. Continue from the existing 240-address ledger.
