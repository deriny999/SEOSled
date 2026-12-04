# P2 — Vendure multilingual HTML and HTTP Link reciprocity

Date: 2026-12-05. Engine 0.6.0-dev.28. Research/test/documentation only.
PR #69 merged at 24122c2 after exact-head Windows/Linux CI 47449133217
passed; post-merge CI 47449885044 passed.

## Fixed evidence and scope

The prior WCXB positive extraction review found two non-self links
between positive archive page identities, but no actual reciprocal
pair. The preserved Vendure/Next.js commerce lab has actual multilingual
HTTP source responses and repeated Link headers. Reuse the verified
200-route sample from the prior browser acceptance, not a new crawl.

- Original 2,274-response manifest SHA-256:
  c1486d330170c5bdb58e54f26c127f633f777b60f4641dbf09e411e029c3427a.
- Existing sample SHA-256:
  2c66929fe4e4b8d4a7ce7c1d4990e89e20214d8defe181560176c526c7a53b4e.
- 200 distinct HTTP 200 source responses, 100 en and 100 de,
  35,365,152 source body bytes, all ten route kinds. Verify every
  selected identity and body hash against the existing pinned source
  manifest and deterministic selection.
- These are actual captured responses of the isolated local commerce
  application with a synthetic catalogue. Not a real public production
  storefront, not unrestricted live rendering or search-index evidence.
  No live requests or executed archived code in this review.

## Independent extraction and durable graph

Use lxml for active HTML alternate link attributes and tree placement.
Use a separate strict full-field Link grammar supporting the observed
fixture's parameter and quoted-value syntax, repeated header fields,
multiple comma-separated values and preload entries. Unsupported
contexts, malformed fields, non-fixture origins or unsupported URL
forms fail closed rather than becoming matches. Preserve repeated
annotations. Compare language, raw href, resolved target, source method
and region flags on every saved annotation. Locale scope is en, de
and x-default; no general BCP47 registry validation.

Actual Dev.28 List scheduler with resources, canonical-target and
sitemap acquisition disabled for the bounded sample. Serve only
the 200 exact captured responses and one synthetic robots 404.
The fetch adapter rejects every other task. 201 fixture attempts,
200 saved HTML page tasks, no live requests, SQLite integrity and
FK checks pass.

The first adapter run required a correction to the independent Link
regex's capture groups. A second attempt saved all 200 pages and
201 attempts correctly but failed the harness completion predicate
at an exact request budget. The final adapter uses a small budget
headroom and still requires the exact request multiset and complete
List state. No production runtime change or additional observed pages
counted from these diagnostic runs.

| Criterion | Final result |
|---|---:|
| HTML extraction page-family checks | 200/200 |
| HTTP Link extraction page-family checks | 200/200 |
| HTML alternate occurrences | 396/396 |
| Positive HTML pages | 198 |
| HTTP Link alternate occurrences | 1179/1179 |
| Positive HTTP Link pages | 200 |
| All annotation tuples | 1575/1575 |
| Self/duplicate/conflict/reciprocity projection-family checks | 1200/1200 |
| Observed/unobserved target HTTP status checks | 1575/1575 |
| Selected professional rule-state identities | 1476/1476 |
| Discrepancies | 0 |

An independent graph oracle derives effective annotations, combined
and same-method self/return states, exact occurrence multiplicities,
conflicts, target observation state and professional rule outcomes
without using the production audit to derive its expectations.
All 396 HTML alternate occurrences are in the body in both the
source evidence and lxml tree, so they are inapplicable under the
existing policy. Do not silently use them as valid return evidence.
The HTTP Link declarations provide actual positive reciprocity.

## Findings within the saved sample (not crawler defects)

| Graph observation | Count |
|---|---:|
| Reciprocal undirected distinct-page pairs | 29 |
| Directed reciprocal pairs | 58 |
| Positive reciprocal occurrences | 59 |
| Self occurrences | 59 |
| No observed return, comparable target | 668 |
| Return unavailable | 393 |
| Invalid body annotations | 396 |
| Pages with self-reference | 58 |
| Pages without observed self-reference | 142 |
| Duplicate language-target groups | 189 |
| Pages with duplicate groups | 63 |
| Conflict groups | 390 |
| Pages with conflicts | 130 |

All 390 conflicts are between different target paths, not merely
different query strings. Example: a computers collection response
contains alternate HTTP Link destinations for both the camera-photo
and computers collections, in all three declared locale keys.
This is a real inconsistency in the retained lab response, not a
claimed universal Next.js defect. Of 668 missing-return occurrences,
568 are from query-bearing source URLs to queryless targets, and
100 have queryless source and target. Preserve each exact identity;
do not discard query variants or invent return links to make the
audit pass. These observations are recommendations within the
sample, not proof of search-engine rejection.

| Finding | PASS | FAIL | UNKNOWN |
|---|---:|---:|---:|
| markup.hreflang.return | 58 | 544 | 674 |
| markup.hreflang.conflict | 70 | 130 | 0 |

Repeated finding identities are merged independently with FAIL
dominating UNKNOWN and PASS. Occurrence and finding denominators
differ intentionally. Unobserved targets retain null status and
non_200, not fabricated HTTP errors. No XML sitemap alternate evidence
in this experiment. Google Search Central's method/return-link
guidance is documented at
https://developers.google.com/search/docs/specialty/international/localized-versions.
The checks measure observed technical consistency, not ranking or
indexing.

## Cross-version acceptance and reproduction

Python 3.11.9 and 3.14.7: byte-identical summary and differences
receipts; exact same 200 page task observations, 6340 saved edge
rows and 201 deterministic attempt projections. Four new focused
tests pass on each interpreter, covering repeated headers, quoted
commas, unsupported context/syntax rejection, mixed-method body and
reciprocity evidence, unknown targets and duplicate finding precedence.
Minimal application environment: three tests pass, one optional
lxml-dependent integration contract skipped. No dependency change.

Private aggregate receipt SHA-256:
- final summary: ec7e19fe3b963ed3786038cb3c19e0cbb8c5b2f564ef169586a37df28acb8742
- empty differences: 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945

Run:
`python -B experiments/vendure_hreflang_review.py --sample <verified-200-route-sample> --output <new-private-output>`.
Use the existing read-only SQLite projection for cross-version
reconciliation. Do not commit raw responses, per-page observations
or private paths.

The previously open positive distinct-page reciprocity and HTTP Link
test now have passing actual multilingual application evidence in
the declared controlled lab scope. Independent real public multilingual
site clusters and real XML sitemap alternates remain open, as do
representative authorized public commerce/JS gates. P2 not closed.
No runtime, operator installation or release change. Exact-head CI
required for this checkpoint.
