# 0.6.0-dev.18 candidate — HTML script-data double-escaped recovery

P2 accuracy candidate, not an accepted or published release. Application and
engine identity advance to dev.18 after the application-only dev.17 (engine
dev.16). Candidate is stacked on the read-only dev.17 PR head; no change to the
operator installation, private workspaces or that branch.

## New independent evidence

Expand the original WCXB arbitration from the 19 targeted non-native HTML5
cases to all 84 residual text members from the saved dev.4 HTML5 triage, union
with the five dev.10 changed members (85 distinct documents). Use the pinned
archive, fresh script-disabled Chromium contexts, dead proxy and blocked
subrequests. This checks the declared selected text region, word count and
normalized SHA-256, not unrestricted DOM or rendered visibility.

| Same 85 documents | dev.16 | candidate |
|---|---:|---:|
| Exact triplet matches | 83 | 84 |
| Different | 2 | 1 |
| Errors | 0 | 0 |

Newly discovered forum member dev/html/0533.html.gz has 3576 words in dev.16
versus 3561 in the browser. The HTML script starts with a legacy comment escape
and enters script-data double-escaped state at an embedded script opener. Its
first literal closing script token returns to escaped state rather than
terminating the element. The standard source parser ended the element early;
remaining JavaScript characters were included in the text observation.

Keep the standard-library raw-text closer and fast path for ordinary scripts.
The shared source parser tracks the bounded escaped/double-escaped markers
before a candidate closer, skips only a closer in double-escaped state, and
preserves the original payload and source positions. Do not execute script,
rewrite the HTML, add dependencies or broaden network policy. XML and explicitly
open foreign roots retain their prior matcher. This is not a general HTML5
tree builder or JavaScript parser.

The corrected forum member has 3561 words and the exact browser fingerprint.
The sole remaining selected mismatch is the previously documented scripting
mode limitation on dev/html/0193.html.gz (597 vs 635 words); the independent
scripting-enabled HTML5 tree matches the source policy. Retain the discrepancy.

## Whole-corpus same-input regression

All 2008 archived members and pinned saved dev.10 per-member hashes verified;
2002 accepted HTML documents, six invalid/missing source URL annotations
excluded. Candidate current production parser executed with resource discovery
enabled. 24024 field comparisons: only one member and two fields changed
(word count and text fingerprint). On that member an isolated paired run
restoring the standard script matcher reproduces all 12 saved baseline field
digests. The complete observation differs only in content.text, with exactly
identical canonical/link/resource references (1/374/124). Four parser calls
observe the altered script boundary. No other member has an altered matcher
boundary in this audited pipeline. The comparison against lxml retains the
original independent values; the newly corrected result is adjudicated by
Chromium, not silently counted as an lxml match.

## Reproduction and verification

- Use the union of dev.4 residual triage and dev.10 changed selection, with all
  rows explicitly selected, and experiments/wcxb_text_browser_review.py for
  both engines. The experiment is offline.
- Run experiments/script_source_corpus_review.py --archive /local/corpus.zip
  --baseline /local/review-dev10-final/pages.jsonl --output /new/delta.json.
  It verifies the pinned archive and baseline hashes and retains aggregate
  comparison data, not raw HTML or URLs.
- Six new focused static contracts pass on Windows Python 3.11.15 and 3.14.7.
  The seventh optional real Chromium test compares 70 script-state combinations
  with no differences, scripts disabled and network blocked. Related suite:
  156 tests passed in the full 3.11 browser environment before adding the
  optional matrix; the seven focused tests then passed including the matrix.
  System Python 3.14 lacks ReportLab, FastAPI and Playwright; one export test
  fails equally on unmodified dev.16, browser tests are skipped there. Do not
  present that incomplete environment as full package acceptance.

Evidence SHA-256 (raw files remain local):
- Selection: 56ec0bb041a82527e3442f35fe36c355d3bc1abc47b08b8f0a6ac0bd6dcab7eb
- Baseline Chromium: 709ce565d843d38aa82cbc5081719869bad4b88b247a9fc6c44ac6bf986b7fb3
- Candidate Chromium: 5b516a10e667e1b486ab1759efab769f67598a18baa848522abc6f07d7dcc326
- Paired corpus delta: 1eed890edc9ebd79816f097011d9f4e047fc07ba49338b6b184489822fe0e2a3

Clean build and native installed acceptance passed on Windows Python 3.14.7
for runtime commit `bf93d4cb9f3fa3e6fa525decc5e565b5248c47d4` (63 archive files;
SHA-256 `d7accd7883ac410e901bd12e0e1edf2ab47ab7708e9b945ef6180fe75df4633e`).
The dev.17 application / dev.16 engine to dev.18 upgrade fixture preserved old
artifacts and queues, blocked incompatible old-engine jobs, and passed new
analysis, comparison, pause/resume, six exports, launcher and API protection,
static/JS/adaptive crawl checks with zero browser errors. All seven installed
focused tests passed including Chromium. A further 157 related tests in the
complete Python 3.14 environment ran with 133 passes, 24 intentional skips and
zero failures.

## Windows CI compatibility correction

The initial runtime and documentation runs 46840021635 and 46840673118 both
passed Linux but failed Windows in the same six new EOF assertions. Hosted
Windows used Python 3.11.9, which leaves an unclosed raw-text buffer at EOF;
the local 3.11.15 and 3.14.7 implementations emit it. This was not a flaky
test. Reproduced the exact interpreter in an isolated native Windows venv.
After the base parser closes, flush only the remaining buffer of the HTML
script context managed by the new matcher, at its existing source position,
without synthesizing an end tag or treating script as page markup. Added
chunked-input, repeated-close, ordinary unclosed-script and false-link/text
contracts; no assertion removed. Eight focused tests including the 70-case
Chromium matrix pass on 3.11.9, 3.11.15 and 3.14.7. Corrected runtime
f120b85e31816abb2828b0f20cda8a92a4428aad passed clean package and native
installed cross-engine upgrade on Python 3.11.9 (63 files; SHA-256
6aa83680c7546fdf334429c91090152d529916dd5d8ff7be2bb3be8e523e4b37),
all eight installed focused tests, and exact-head Windows/Linux CI
46842181160. The complete repeated 2002-document/24024-field audit has
identical aggregate and per-member evidence to the initial candidate
except elapsed time (SHA-256 cb6a34904396d6c743d21da8ff8a498c329c9c878b186f641bc5142b37cd2fdb).
Repeated 85-document isolated Chromium arbitration on 3.11.9 and 3.11.15
produces identical native/reference triplets, 84 exact matches and the
same one scripting-mode limitation, zero errors. Result hashes:
8518e6483466460cf0ba21dffee267e1ddaa79cbfc8997b5a7b470e3b0281086 (3.11.9);
aa32afa5fd01f8ce1ae39d4520a8cfc81618e91fffb2bc73afd2cdbb3cc62ded (3.11.15).
PR #43 integrated at c7d13488dbb443a7b73872da4b8ddfbb74d4dd54.

PR #42 independently passed a repeated same-engine upgrade test and its
exact-head CI 46816084251; merged at f099c26ddba1e45835bafabbdb7c0e0ef3abeecd.
PR #43 was retargeted to main. No change to user snapshots, data or crawl
queues. P2 representative authorized real production sites and broader JS
coverage remain open.
