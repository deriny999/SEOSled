# 0.6.0-dev.5 — content recovery after an omitted HTML head end

Development checkpoint, P2 remains open. Application and engine identity 0.6.0-dev.5. PR #17 (dev.4) merged at 096d727c89ef4a6be7a83d9a29b08d4762609e6c after Windows/Linux CI and separate installed dev.3 -> dev.4 acceptance. Packaged source commit 07171ef7a7d58ac01370b3e9f3c83281c3a9dd8f; archive SHA-256 197fa22f5b3a3575563df97c532d8418e75eda14ac14185a8fffd10fa5a0ee87. Clean installation, immutable old artifacts/queues, new analysis/comparison, current-engine resume, static/full/adaptive fixtures, exports, and launcher protections passed. Operator installation and original workspace untouched.

## Confirmed defect and bounded change

The source content extractor retained an explicitly open head frame when malformed HTML omitted its closing tag. Its inherited suppression flag could exclude the entire body or a substantial portion of text. Close an open head at a non-head start element in text/html, respecting template, noscript, title, raw-text and foreign-markup boundaries. Do not apply this recovery to XHTML. This is a targeted recovery rule, not a general HTML5 tree builder. Existing main/article/body preference, hidden-element policy, normalization and shingle limits remain unchanged.

Separately, the content/media evidence projection rejects literal unsafe URL controls before urlsplit or empty-value classification. This prevents reporting a silently changed image/social URL or effective base. No additional network requests, dependency or runtime storage migration. Engine identity changes; old snapshots remain immutable and unfinished old-engine runs cannot silently resume.

Five new focused tests cover omitted head end with and without explicit body, inactive/raw markup, XHTML distinction, unsafe media/social/base evidence.

## Independent arbitration

Reproduced the 0.6.0-dev.4 corrected non-overlapping text-root projection for all 2002 accepted WCXB observations. Verified original archived byte hashes and reference hashes. 84 snapshots have at least one residual comparable text-field difference. Independent HTML5 tree construction (html5lib 1.1, scripting disabled, no execution) agrees with the saved SEOSled text triplet on 65, with lxml on 11, all three differ on seven, and one independent tree construction fails. The source-policy text triplet is selected area, word count and normalized text fingerprint. Neither a tree projection nor the WCXB editorial annotation is an unrestricted rendered visibility or content-quality oracle.

The 19 non-native-agreement cases were examined in independent Chromium (scripts disabled, dead proxy, all subrequests blocked), implementing the same non-overlapping source-text policy over the constructed DOM. Eight match dev.5 exactly on all three fields; 11 still differ, no errors. This includes four corrected HTML documents:

| Member | Type | Dev.4 words | Dev.5 words | Chromium/lxml words |
|---|---|---:|---:|---:|
| dev/html/1222.html.gz | article | 0 | 4807 | 4807 |
| test/html/5456.html.gz | documentation | 0 | 460 | 460 |
| dev/html/0596.html.gz | product | 2325 | 2339 | 2339 |
| dev/html/4917.html.gz | service | 1332 | 1371 | 1371 |

All four corrected text fingerprints match both independent projections. The two previously absent fingerprints become available. Other Chromium differences remain explicit; examples include malformed table tree recovery and a main-content count of 635 versus 1845 on member dev/html/4025.html.gz. Do not declare every remaining difference a proven engine error or claim full HTML5 equivalence.

## Full same-input comparison

WCXB archive identity and attribution as in wcxb-attribute-06.md. 2008 snapshots, 2002 accepted, six invalid/missing URL annotations excluded, 1865 unique source URLs; all 17 above default size parsed at 8 MiB. No parser exceptions. Original lxml metrics retained; exact dev.4 -> dev.5 per-member inputs and independent field hashes verified unchanged. Four word-count and two source-selection fields move from different to match; two fingerprint differences and two unavailable fingerprints move to match. Only these ten field values change in the compared projection. Four previously differing snapshots now match all comparable fields; zero new differing snapshots and no match-to-different transitions.

Original lxml projection: 165 -> 161 snapshots with discrepancies. Separately corrected projection (nested roots counted once, 13 mode-dependent canonical placements unavailable):

| Field | Match | Different | Unavailable |
|---|---:|---:|---:|
| Title / description / generic robots / H2 (each) | 2002 | 0 | 0 |
| H1 | 1993 | 9 | 0 |
| Applicable HTML canonical | 1989 | 0 | 13 |
| Images / missing alt (each) | 2002 | 0 | 0 |
| Raw anchor multiset | 1999 | 3 | 0 |
| Word count | 1931 | 71 | 0 |
| Selected text source | 1972 | 30 | 0 |
| Text fingerprint | 1878 | 60 | 64 |

92 snapshots differ under the corrected projection (dev.4: 96), 77 have an unavailable field (dev.4: 79), populations can overlap. Previously arbitrated nine H1 and three anchor differences versus lxml agree with Chromium. The 13 canonical uncertainties remain confirmed mode-dependent. This is static archived parser evidence, not live HTTP or large real JS completeness. Comparison wall time 126.625 s and whole-process peak RSS 99717120 bytes; concurrent test activity makes timing descriptive only.

## Reproduction and verification

- `experiments/wcxb_text_triage.py --archive /local/corpus.zip --review /local/dev4-review --output /new/triage.json` in the independent Scrapy/lxml/html5lib environment selects residual text fields from immutable saved hashes, reproducing the 84-case arbitration. This committed helper reproduced the original diagnostic counts.
- `experiments/wcxb_text_browser_review.py --archive /local/corpus.zip --triage /local/triage.json --output /new/browser-review.json` with the SEOSled browser environment selects the 19 non-native-agreement cases. No execution of archived scripts. Earlier 19-case run uses identical selected members from the original diagnostic.
- Full WCXB review and separate corrected reference evidence as in reference-evidence-06.md (use original dev.3 reference to account for canonical applicability transition). Raw archives and outputs stay outside Git.

Local full Windows suite with Chromium enabled: 356 tests, 355 passed, one skipped; five new focused tests and 23 related regression tests passed. Full corpus rerun and corrected projection complete. Dev.5 CI and clean package acceptance pending. Remaining P2: triage the 11 material/ambiguous text cases against the documented policy, and large representative real production-site/JS collections; no stable 1.0 release while acceptance remains open.
