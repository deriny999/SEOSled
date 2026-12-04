# P2 — real archived hreflang extraction and source consistency

Date: 2026-12-05. Engine 0.6.0-dev.28. Research/test/documentation only.
The GOV.UK fixed-sample PR #68 merged at f4d301c after exact-head
Windows/Linux CI 47447251527 passed; integrated main CI 47448067222
also passed. No further GOV.UK collection.

## Corpus and independent extraction

Use the previously pinned WCXB archive, SHA-256
eedb0ea21f0d024b212a972ba9441a8edbe49a71114c51a1c2e03427355ca06d.
The existing verified archive iterator reads 2,008 data members
without extracting arbitrary paths or running archived code.
2,002 members have eligible URL identity and size under the existing
8 MiB research cap; six excluded. An exhaustive case-insensitive
literal hreflang prefilter selects 352 members; 1,650 lack the literal
attribute-name token and are not passed to the extraction comparison.
Archived UTF-8 HTML uses a synthetic parser envelope, not original
HTTP, robots, response headers, rendering, or live-index observations.

Independent lxml tree projection records active alternate link
attribute occurrences, excluding template, SVG, MathML and the
declared inactive HTML scopes. Compare exact raw language/href
multisets against actual Dev.28 inspect_response output. An independent
narrow ASCII HTTP URL oracle resolves simple comparable targets; it
withholds complex/encoded, control-character, credentialed or other
unsupported forms. Language comparison checks only the existing
syntactic shape and normalization, not ISO/BCP47 registry membership
or support by a particular search engine.

| Observation | Result |
|---|---:|
| Prefilter-selected HTML snapshots | 352 |
| Positive snapshots (not unique URLs) | 303 |
| Exact original URL labels among positive snapshots | 280 |
| Distinct positive hosts | 222 |
| Exact raw occurrence multisets | 352/352 |
| Raw hreflang occurrences | 5491/5491 |
| Normalized language shape/value | 5491/5491 |
| Independently comparable targets | 5438/5438 |
| Target oracle withheld | 53 |
| Raw/language/comparable-target discrepancies | 0 |

The other 49 prefilter-selected snapshots have no matching active
alternate annotations. Raw occurrence agreement includes invalid
declarations; it is not a correctness score for the sites themselves.
Do not treat the 53 withheld targets as matches.

## Actual browser adjudication of placement

Five snapshots have 204 differences between source explicit region
flags and lxml's reconstructed tree. Use matching Playwright 1.63.0
Chromium 153.0.8010.12 with the existing sandbox/dead-proxy browser
session, offline contexts, disabled page scripting, blocked service
workers, a synthetic document address and intercepted original bytes.
All other requests aborted. Each of the five documents is fulfilled
exactly once; 448 attempted fixture subrequests are blocked. No live
origin requests or archived script execution.

All 204 raw occurrences agree in Chromium, lxml and native source
extraction. Chromium placement agrees with lxml on all five snapshots:
- Two snapshots, each with 100 alternate links before the literal
  head/body regions: Chromium/lxml place them in the reconstructed head.
- Three snapshots with four alternate links lexically within the
  explicit source head: Chromium/lxml place them in the body.

A restricted source-position witness confirms these original lexical
regions in the saved bytes. It is not a general HTML5 parser.
Production fields describe explicit source regions, not reconstructed
DOM ancestry; no source-extraction defect was established by this
comparison. The four reconstructed-body occurrences highlight a real
placement/applicability limitation: do not claim that a source-head
annotation necessarily appears in the browser head or is accepted
by a search engine. Do not change existing runtime policy solely from
this comparison; the source consistency graph withholds ambiguous
placements.

## Independent source consistency graph

Select only unambiguous literal normalized page identities, fully
comparable target sets and matching source/tree placement evidence.
Archive snapshots with repeated retrieval identities are not collapsed.
Of 303 positive snapshots, 247 unique page observations qualify.
56 withheld in mutually exclusive priority order: three nonliteral
simple identities, 46 repeated archive identities, six target-oracle
limitations, one remaining placement/value disagreement.
The repeated identities include some placement/complex-target cases,
so these counts are not additional to the extraction-level counts.

Run production audit_markup over the retained archived source
annotation data under its synthetic HTML envelopes. Independently
derive self-reference sets, per-method state, duplicate/conflict
groups and per-occurrence reciprocity and target observation states
from lxml projections. Do not compare fabricated HTTP/canonical/robots
facts. This is an observed subset, not an entire site graph.

- 1,482/1,482 projection-family checks (six per unique page).
- 4,348 exact compared annotation tuples, including per-occurrence
  states. 194 pages have a self-reference, 53 do not.
- Two duplicate groups, 36 language-target conflict groups.
- Reciprocity: 321 self, two invalid annotations, 4,025 unavailable.
  No observed distinct-page reciprocal or missing-return example
  qualifies in this retained archive subset.
- Target states: 323 observed (including invalid self-target
  annotations), 3,089 same-origin unobserved, 936 external unobserved.
  Unobserved targets are not classified as broken or missing returns.
- Zero independent consistency discrepancies.

Four new focused contracts pass on Python 3.11.9 and 3.14.7,
including independent controlled reciprocal/missing/invalid/conflict
and duplicate cases, target grammar/withholding, and source region
witness. Minimal application environment: three tests pass and the
lxml-only integration contract is explicitly skipped.

## Cross-version and reproduction

Full extraction and graph summaries and per-member extraction receipts
are byte-identical on both interpreter versions. Private aggregate
SHA-256 receipts:
- extraction summary: b5ad143926eeffb6edc602ee150365794724e9bd66096622f55abaa617702a32
- positive member receipt: a8631a963124b6166c49b6c04dcbae41a2dd64ebb59586d284b186ec5c46827d
- graph summary: 181785d7d94d864c8b0348a50b1e348ff05ce3884728df88d940628548f94fd4
- Chromium placement: e1b1efef3bf49d98076cb8c13d8164cef64a354b8fa972741a97e2d5c4ced16e

Run `experiments/wcxb_hreflang_review.py --archive <verified-corpus> --output <new-review-dir>`,
then `experiments/wcxb_hreflang_graph.py --archive <verified-corpus> --review <review-dir> --output <new-graph-dir>`.
For the placement arbitration run `experiments/wcxb_hreflang_placement.py --archive <verified-corpus> --positive <review-dir>/positive.json --output <new-receipt.json> --browser-executable <approved-local-chromium>`.
No raw HTML, member URLs or private paths committed.

The previously missing positive real archived HTML hreflang extraction
gate now has bounded passing evidence. Actual reciprocal multilingual
clusters and positive real HTTP Link/XML sitemap alternate evidence
remain open, alongside representative authorized real commerce/JS
collection. Controlled reciprocal fixtures do not substitute for
real cluster coverage. Do not close P2 or claim live indexability.
No runtime, version, user installation or release change.
