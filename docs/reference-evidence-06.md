# 0.6.0-dev.4 — unsafe references and uncertain canonical evidence

Development checkpoint; P2 remains open. Application and engine identity 0.6.0-dev.4. PR #16 merged at e26f1ee47ba3d57ae7cf8873b90cd3b00c62395e after Windows/Linux CI and installed dev.2 -> dev.3 acceptance. Dev.3 packaged commit e13ddd99c5eba0c5c16e7ec1445df03c4a8f68d6, archive SHA-256 5a67d461c9f237d8b9648acdd797b026c33b989e07cf6d583bb32e3db4bc31ca. Clean local installation, old snapshot/queue preservation, reanalysis/comparison, current-engine resume, static/full/adaptive browser fixtures, exports and launcher passed. No operator installation or original workspace changed.

## Defect corrections

- HTML numeric references for non-NUL C0 controls and DEL are preserved as decoded source evidence, rather than silently dropped by Python's text-state entity decoding. Existing named-reference correction stays intact. URL resolver/normalizer retain literal controls as unresolved evidence; origin rejects them before urllib can strip them. Unsafe hyperlink/canonical edges remain in the report with control-character evidence and out-of-scope status, never become crawl requests. Resource and browser URL candidates, hreflang and workspace seed validation reject literal controls before trimming/normalization. Explicit percent-encoded URL sequences are not silently decoded by this change. The change is deliberately bounded to the observed numeric control case, not a full HTML5 entity rewrite.
- Tabular exports render non-printable/XML-unsafe characters with visible escapes; original raw evidence stays in JSON/SQLite. Formula protection retained. Unsafe canonical references remain invalid, rather than disappearing or becoming a different valid URL.
- Head noscript containing disallowed markup/text can move later canonical declarations out of head under HTML parsing with scripting disabled, while scripting-enabled parsing retains them in head. Preserve the original declaration and mark placement head_uncertain, issue canonical_head_placement_depends_on_scripting, relation canonical_uncertain; do not treat as confirmed applicable or schedule its target. Canonical-specific findings, audit/compare fields and technical indexability use UNKNOWN when placement is ambiguous; observed independent HTTP conflicts can still provide positive evidence. Explicit body canonicals retain their existing outside-head semantics. This is a conservative targeted source parser rule, not a complete DOM tree builder or a universal claim about search-engine processing. A serialized DOM can still be ambiguous to the source parser.

## Exact-input WCXB rerun and independent adjudication

Same 2008 archived snapshots; 2002 accepted observations, 1865 unique URL identities, six invalid/missing original URLs excluded. All 17 over-default-size members parsed at 8 MiB. No exceptions on accepted population. Archive/source identity unchanged from wcxb-attribute-06.md.

With the original lxml reference and original field projection, dev.4 has 165 snapshots with at least one different field (dev.3: 153). The only match-to-different transitions are 13 canonical fields whose previously asserted applicability has been explicitly withheld. This is a deliberate evidence-coverage change, not 13 newly missing tags. All 13 confirmed mode-dependent by independent html5lib parsing with scripting disabled and enabled (no script execution). No other field comparison state changed. Remaining three raw-anchor multiset differences against lxml and nine H1 differences are retained in the original metric. Targeted isolated Chromium rerun of members 0121, 0400, 0402: all three anchor multisets match (213, 242, 396 occurrences respectively), including both unsafe backspace-containing hrefs in 0121; no archived scripts executed, all subrequests blocked. All nine remaining H1 differences previously agreed with Chromium.

## Independent text projection correction

The earlier independent lxml text extractor concatenated every selected main or article subtree. Nested roots caused double counting even though SEOSled counts each observed source text node once. A diagnostic on 141 previously discrepant text snapshots identified 57 cases where excluding nested duplicate roots produces exact matching content source, word count and normalized text fingerprint. This is an error in the independent test projection, not a production engine defect.

Recomputed that corrected projection on **all 2002 accepted observations**, verified original reference hashes and exact input identity first. Original results remain unchanged. Exactly 57 reference projections changed and all 57 now match SEOSled on all three text fields. No new comparison mismatch from the corrected text projection. Explicitly uncertain canonical placement is marked unavailable rather than a missing value. Under this separate adjusted projection:

| Field | Match | Different | Unavailable |
|---|---:|---:|---:|
| Title / description / generic robots / H2 (each) | 2002 | 0 | 0 |
| H1 | 1993 | 9 | 0 |
| Applicable HTML canonical | 1989 | 0 | 13 |
| Images / missing alt (each) | 2002 | 0 | 0 |
| Raw anchor multiset | 1999 | 3 | 0 |
| Word count | 1927 | 75 | 0 |
| Selected text source | 1970 | 32 | 0 |
| Normalized text fingerprint | 1874 | 62 | 66 |

96 snapshots have at least one differing field under the separate corrected reference; 79 have at least one unavailable field (these populations can overlap). Do not compare the adjusted 96 directly to earlier 153 as an engine-only improvement. The remaining H1 and anchor disagreements have separate Chromium agreement; they are still lxml differences, not proven defects. Text-source/fingerprint semantics and malformed-tree recovery remain under review.

Reproduction: run the historical WCXB comparison at both engine checkpoints, then `python -B experiments/wcxb_reference_evidence.py --archive /local/corpus.zip --before /local/dev3 --after /local/dev4 --output /new/result.json` using independent Scrapy/lxml and html5lib. The corrected projection is separate from the original experimental helper, which is intentionally preserved for historical reproduction.

## Verification and next gate

Four new focused tests: numeric/control identity, raw evidence with safe scheduling, mode-dependent canonical UNKNOWN and no target scheduling, full workspace/SQLite/JSON and all six exports. 94 related tests (one skipped), full Windows suite 351 tests, 350 passed and one skipped, Chromium enabled. Full corpus rerun and reference arbitration completed. No new runtime dependency. Dev.4 CI and clean package acceptance pending. Original historical reports remain immutable. Remaining P2: adjudicate residual text differences (75 word-count, 32 source-selection, 62 text-fingerprint observations, with overlap); representative authorized complex production-site and large real JS comparisons remain open. No stable release.
