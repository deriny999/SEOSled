# Dev.21 — legacy Python textarea/xmp source context

2026-12-02. P2 accuracy correction. Dev.20 (application and engine) was
accepted through PR #45 at eb3ae4112fe9166a67ba0f82af140f15b08390bd.
Runtime e1770be passed native clean package/cross-engine acceptance on
Python 3.14.7; the initial CI failure was in the experiment's path test.
Adapter-only aac7f53 canonicalizes the fixture root before comparing it
with resolved file parents; preserves path escape rejection and exact byte
verification. Ten focused tests passed; exact-head Windows/Linux CI
46868746084 passed. The installed runtime code is unchanged by that fix.

## Confirmed independent failure

Pinned IIPC ad6590ec8bb58d47b880b583b714e474201e6218, case html-not-links.
Python 3.11.9 HTMLParser recognizes script/style as raw text but lacks
native RCDATA and xmp handling. It incorrectly emits anchors inside textarea
and xmp as HTML events. Two invented link targets were actually requested
by the production Spider scheduler in static and JS modes. Python 3.11.15
and 3.14.7 already have the native text contexts.

Add the two missing legacy contexts only when the standard parser lacks
RCDATA support; apply them only to HTML outside explicit foreign scope.
Textarea text is character-reference decoded once when requested by the
parser; xmp payload remains literal. Appropriate closing tokens require
the name delimiter and complete end-tag boundary (including quoted
attributes). False closing prefixes, incomplete input and EOF never
promote buffered text to markup. Preserve existing script matcher,
positions, source evidence, XML/foreign handling and the current modern
Python path. This is not a full HTML5 DOM tree-builder or a comprehensive
legacy tokenizer backport. The encoding preflight also avoids fake meta
charset from these contexts. No network or URL-resolution change.

## Tests and measured results

16 focused tests including the existing eight script-source tests pass
on 3.11.9 with actual Chromium. On 3.11.15 and 3.14.7, 15 pass with one
intentional skip of the legacy-only XML/foreign assertion. The new browser
matrix checks 30 raw/RCDATA payload/end-delimiter combinations using
offline Chromium with scripts disabled. Tests also verify incremental
feed text equivalence, repeated close, false links/canonical/metadata,
image counts, false charset, and actual durable Spider request inventory.
The initial incremental test compared text callback segmentation; corrected
the test to coalesce adjacent data events without discarding text or
changing event order.

| IIPC same-input static cases | Dev.20 | Candidate |
|---|---:|---:|
| Completed / errors | 58 / 0 | 58 / 0 |
| Expected observed / total | 99 / 316 | 99 / 316 |
| Forbidden observed / total | 4 / 70 | 2 / 70 |
| Mock HTTP requests | 277 | 275 |

Only html-not-links changes in the per-case summaries, excluding elapsed
time. Its real URL is retained, all 11 forbidden expectations avoided.
The remaining two static forbidden observations are the separately
documented legacy URL encoding case; do not hide them or redefine the
benchmark's score.

Five actual isolated JS scenarios (same pinned selection as dev.18):
7/10 expected observed unchanged, forbidden observations 2 -> 0 of 18,
21 -> 19 mock requests, zero execution errors. Existing partial
js-rendered-links coverage remains explicit. These are observations with
mock-backed transport, not unrestricted archival crawling.

## Real archived HTML paired review

New experiments/rawtext_compat_corpus_review.py reads the pinned WCXB
archive without executing archived code or network. Verify the full
2008-member inventory, select all 341 documents with matching textarea/xmp
opening tokens, and compare on Python 3.11.9 with and without the two
added legacy CDATA names. All 341 compare successfully, 335 actually enter
the new context; 4,092 field comparisons and full observation/reference
equality, zero changed documents. This is a targeted real-document
regression, not a new full production crawl or a universal HTML5 claim.

Evidence SHA-256:
- paired WCXB report: 0ed19b55bcd2e032fe179b359ae6d47e80b9f06af11daa66069d7a64533e3b92
- IIPC 58-case candidate static: e6488aea907703c96fea8ab2f700cedae71f1e971ca6c8361794d28a817868bf
- IIPC five-case candidate JS: 92c9022d77839839e5c78316aa622427fae77ab6f8a3d82501da60bfc535f2de

The IIPC pilot receipts were produced with the dev.20 version label in the
uncommitted runtime candidate; the actual tested code includes the new
compatibility path. Candidate version advances to dev.21 to distinguish
engine semantics. No raw corpus, user data or host paths included in Git.
Clean package/cross-engine acceptance on Python 3.14.7 passed for runtime
f8029f17499cef8a63e1776f2934ebfd4dd91753; all 16 installed focused tests
on 3.11.9 passed. Exact-head Windows/Linux CI 46870276274 passed;
PR #46 integrated at 42484278d65f363b800b78e7db634c45a683ff78.
See legacy-query-encoding-06.md for the subsequent URL-encoding correction.

Remaining P2: separate URL encoding/browser arbitration, other SEO-relevant
IIPC differences, and representative large production-like site acceptance.
Magento deployment still requires an authorized isolated container runtime;
do not bypass the observed host permission constraints.
