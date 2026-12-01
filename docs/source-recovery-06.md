# 0.6.0-dev.3 — recover real malformed source HTML

Development checkpoint; P2 remains open. Application and engine identity 0.6.0-dev.3. PR #15 merged at 39c07a48168e80f56a002b9c4195bc0a37fd7aa6 after Windows/Linux CI and clean runtime acceptance. Dev.2 packaged commit 137d5739181205189a06dca5e7421b04461a2871, archive SHA-256 1a811ec8da658afabc001ac5b85fc7f07978dd06172dd8693d056caa5e1eb32a. Separate clean installation and installed dev.1 -> dev.2 synthetic upgrade passed: old ready artifacts, workflow/queues, engine guard, new analysis/comparison, current-engine resume, static/full/adaptive browser fixtures, six exports and launcher protections. No replacement of operator's working 0.5.0-rc.1.

## Verified defects and bounded corrections

- Three real forum documents contained CDATA-looking markup in HTML body content. The standard source parser swallowed most of the body through the closing CDATA marker. The HTML tokenizer instead consumes an HTML-context CDATA opener as a bogus comment ending at the first '>'. See https://html.spec.whatwg.org/multipage/parsing.html#markup-declaration-open-state. The shared SourceHTMLParser uses that recovery in text/html, preserving the existing CDATA behavior inside explicitly open SVG/MathML roots and XML-media documents. It does not implement a full HTML5 tree builder, integration-point or malformed foreign-scope recovery.
- A present valueless href has an empty string value (https://html.spec.whatwg.org/dev/syntax.html#attributes-2). Links resolve against the effective base exactly like href=""; an empty canonical remains an invalid-target declaration, not a missing annotation. Missing href remains distinct. Hreflang evidence retains the same distinction. No expansion of automatic resource requests for empty addresses.
- Heading recovery: a new heading directly under the current heading closes that heading; do not close an enclosing heading just because an intervening nested block contains a subheading. A mismatched closing heading tag closes the nearest heading in the bounded scope. Existing template/table scope guards retained. These targeted rules are not complete HTML5 tree construction.

All source extractors use shared recovery; the text/html flag is explicitly passed for page, content, markup, resource and source-script extraction. No new runtime dependency. Existing isolation, transport and resource limits unchanged. Engine version incremented to protect prior snapshots and unfinished work.

## WCXB paired full-corpus results

Same archived bytes and independent reference hashes, same valid 2002 observations out of 2008 snapshots, 1865 unique source URLs, all 17 formerly oversized members accepted in the extended static mode. Six excluded due missing/invalid source URLs; no extraction exceptions on accepted observations. WCXB identity, attribution and scope as recorded in wcxb-attribute-06.md. Not a fresh HTTP, whole-site graph or live JS comparison.

| Field (differing observations) | dev.1 | dev.2 | dev.3 |
|---|---:|---:|---:|
| Title, description, generic meta robots, H2 (each) | 0 | 0 | 0 |
| Raw anchor occurrence multiset | 47 | 17 | 3 |
| H1 list | 15 | 15 | 9 |
| Applicable HTML canonical raw values | 1 | 1 | 0 |
| Image count | 3 | 3 | 0 |
| Missing alt count | 3 | 3 | 0 |
| Content word count | 133 | 133 | 132 |
| Content-source selection | 35 | 35 | 32 |
| Normalized text fingerprint | 117 | 117 | 119 |
| Any differing compared field | 197 | 168 | 153 |

Text fingerprint unavailable 69 -> 66: three restored forum documents move from unavailable to different; one previous fingerprint difference becomes match. This explains the net increase of two differences without a previously matching field becoming different. Paired delta: 14 anchor, 6 H1, 1 canonical, 3 image, 3 missing-alt, 3 content-source, 1 word-count and 1 text-fingerprint fields changed from different to match. Fifteen snapshots no longer differ on any compared field; no new discrepant snapshots, no match-to-different transitions. Keep unknowns and methodological differences explicit.

## Independent static Chromium arbitration

Eight targeted archived pages examined using a fresh context with JavaScript disabled, dead proxy, all subrequests blocked. No archived script execution and no live website requests. See experiments/source_recovery_browser_review.py. All eight matched Chromium H1, image/missing-alt counts and applicable head canonical raw values. Seven matched all raw anchor occurrences. The other intentionally includes three source-template anchors which the DOM query excludes; the source parser marks those anchors as template observations.

The three formerly swallowed forum pages now record 258, 238, 231 hyperlinks (727 total), 109, 96, 28 images (233 total), and one H1 each, all matching both independent trees and Chromium. The previously valueless canonical now appears as a present empty declaration. The three corrected malformed-heading examples match Chromium H1 values.

All nine residual H1 differences versus lxml match both HTML5 arbitration and Chromium; no remaining H1 defect identified in these observations. Two of three residual anchor-multiset differences also match Chromium and html5lib rather than lxml. The last anchor case (dev/html/0121.html.gz) has two href values containing decoded backspace U+0008 in Chromium; SEOSled drops that character (Python text-state numeric character-reference semantics) and lxml's reference differs. Do not declare this case resolved. Need preserve unsafe-reference evidence without normalizing into a fetchable different address and test XML/XLSX/CSV/report safety. Additional case dev/html/0402.html.gz: source/lxml canonical declared as head, Chromium puts it in body. Investigate parser placement in malformed head/noscript before classifying it as applicable. No canonical parity claim against all browser DOMs.

## All residual differences: HTML5 arbitration

html5lib 1.1 independent tree traversal, no script execution, all 153 differing snapshots selected. 151 processed, two tree/extraction exceptions remain explicit.

| Field | SEOSled matches HTML5 | lxml matches HTML5 | All three differ |
|---|---:|---:|---:|
| Word count | 59 | 66 | 7 |
| Text fingerprint | 46 | 64 | 8 |
| Content-source selection | 30 | 2 | 0 |
| H1 | 9 | 0 | 0 |
| Raw anchors | 2 | 0 | 0 |

This is evidence about parsing/projection differences, not an exhaustive correctness oracle. Remaining content comparisons must distinguish parser recovery, source-selection policy, text boundaries/hidden elements and actual defects. Keep the intentional source-only evidence (including inactive markup) separate from rendered DOM facts.

## Tests / next gate

Local Windows Python 3.11.15 full suite with Chromium enabled: 347 tests, 346 passed, one skipped. Six new targeted recovery tests and 45 related regression tests passed. Complete corpus rerun and targeted 20-document static Chromium arbitration completed. No new production release or replacement of existing installation. CI and clean package acceptance for dev.3 pending.

Reproduce: WCXB review as in previous checkpoint, `experiments/wcxb_html5_triage.py --archive ... --review ... --output ... --all-differences`; targeted Chromium script supports --members numeric IDs (up to 32). Logs/corpus stay outside the repository. Remaining P2: unsafe/control reference case, canonical placement, content arbitration and representative authorized multi-thousand-URL production sites and real JS collections. No stable 1.0 release while gate remains open.
