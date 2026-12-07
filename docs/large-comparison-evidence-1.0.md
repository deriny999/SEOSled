# Expanded P2 evidence — 2026-11-30

Engine 0.5.0-rc.1, separate local fixtures. No production application or workspace changes. P2 remains open pending representative large real-site collections.

## Controlled complex site (passed for the fixture)

Reproduction: use the independent Scrapy 2.20.0/lxml 6.2.1 environment and run `python -B experiments/complex_site_acceptance.py --products 10000 --output /new/local/result`. No live requests. The production crawl uses in-memory SQLite; durable 100k reliability was already tested separately in P1. The same deterministic responses are independently traversed and parsed by Scrapy/Parsel/lxml, Protego and an independent XML/graph walk. Rich generated text is not a substitute for real editorial/product content.

| Metric | Result |
|---|---:|
| Products (leaf tasks) | 10000 |
| Page population, both tools | 11049 |
| Observed HTML pages | 10771 |
| Observed page HTTP statuses, matched | 11041 |
| Blocked URLs, no HTTP code | 8 |
| All robots decisions, matched | 11049 |
| Recorded internal link occurrences, matched | 55192 |
| Redirect Location edges, matched | 90 |
| Redirect chain final-HTTP outcomes, matched | 88 |
| Redirect loops, matched | 2 |
| Sitemap member URLs, matched | 11029 |
| Maximum observed depth | 4 |
| Depth mismatches | 0 |
| Expected rule checks, matched | 204786 |
| Missing expected rule checks | 0 |
| Rule mismatches | 0 |
| Generated independent response payload | 90810216 bytes |

All seven full metadata extraction lists agree on 10771 HTML pages each (75397 list comparisons). H2 count, image count, missing-alt count and defined fixture content-word count each agree on 10771 HTML pages (43084 field comparisons). First generic meta-robots comparison withholds 133 agent-scoped HTML cases rather than claiming equivalent unscoped semantics; scoped rule oracle checks explicitly test all five agents. The 204786 rule evaluations are selected expected outcomes, not exhaustive proof of the entire registry.

Scope refinement from initial pilot: 24 sitemap-only pages were correctly detected as candidates. Because eight pages are robots-blocked, the graph is partial and their orphan rule is UNKNOWN. A separate no-blocked-link pilot verified that all 24 return FAIL under a complete observed graph. The first pilot incorrectly expected FAIL under partial coverage. No production change was necessary.

Content refinement: the initial independent word-count projection inserted whitespace between every adjacent text node, including inline anchor siblings. Actual Chromium innerText after removing the explicitly excluded fixture elements agreed with production counts for five representative cases (25, 14, 750, 456, 10 words). Updated independent lxml tree traversal to use block boundaries and preserve inline adjacency. The extended 10k run then matched all 10771 fixture word counts; this is not an unrestricted CSS/HTML5 layout claim. Retain original pilot evidence. No production parser change.

Extended run: independent traversal 11.187 s; production in-memory crawl/report 61.562 s; deep analysis plus selected oracle comparison 10.172 s; peak process RSS 832409600 bytes. Measurements may include concurrent low-rate test collection and browser tests; not a competitive speed benchmark.

## Browser matrix

Reproduction: `python -B experiments/complex_js_acceptance.py --pages 200 --output /new/local/js-result` with the existing Playwright/Chromium environment. Five template strata: pure static, delayed inline hydration, approved same-origin script, explicitly approved JSON, and a deliberately blocked dependency. Independent direct DOM observations use fresh Chromium contexts and a dead proxy; every request is fulfilled or blocked from fixtures. Same Chromium engine, independent observation path; not a comparison of two browser engines. The 10-page pilot passed both full and adaptive modes: all expected status classifications and captured title/description/H1/canonical/robots/H2/link occurrences matched; two partial pages in each mode and two adaptive source-only pages explicitly excluded from DOM checks. 200-page full mode completed (200 verified captures; 160 complete, 40 partial; all seven fields matched each captured page). Adaptive mode completed: 120 complete, 40 partial, 40 source-only; 160 verified captures, all seven observed fields matched. Both modes matched all 200 expected status classifications. Overall 360 verified captures and 2520 matched field-family observations; 40 adaptive skips not included. Reference 62.985 s, full 115.016 s, adaptive 102.500 s; both production invocations consumed 281 fixture responses, no live network and no stop reason. These timings are descriptive only; concurrent test activity and fixed fixtures preclude general performance claims.

## Large public catalog

`experiments/large_public_catalog.py collect --live --root /new/local/corpus` then `experiments/large_public_catalog.py replay --root /local/corpus --output /new/local/comparison`. Independent Scrapy acquisition and production durable Spider replay of identical hashed response corpus. Fixed Books to Scrape sandbox only, bounded to 1500 ordinary catalog HTML URLs; respect robots and conservative pacing. No external assets. Test is in progress; no full population or parity claim yet.

## Remaining expanded gate

Large genuinely varied real sites (CMS/editorial, commerce filters and JS-heavy applications) require confirmed approved targets or appropriate real archived HTTP corpora. The public sandbox and deterministic fixture are necessary but not sufficient. Compare per-template field and rule outcomes, graph scope and unknown evidence; do not advertise arbitrary all-site accuracy. The independent Scrapy result is not a Screaming Frog comparison.

## Follow-up status

The public catalog collection described above subsequently completed
with all 1195 observed HTML pages; see [real corpus acceptance](real-corpus-acceptance-1.0.md).
The two over-limit archive documents were accepted with the explicit
[8 MiB static profile](large-documents-06.md), not by changing the
default 2 MiB cap. See the [consolidated P2 evidence register](p2-acceptance-register-1.0.md)
for current provenance, accepted scope and remaining gates. The
historical fixture results and timings above are unchanged.
