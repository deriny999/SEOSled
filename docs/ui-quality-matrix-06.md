# P3 - application Dev.32 theme/readability and session keyboard candidate

Base PR #112 integrated 08c1af76e442204e1dc0e2ac0542fbf23733d2b1
after exact-head Windows/Linux CI 47812915787 PASS.
Application candidate 0.6.0-dev.32; engine remains 0.6.0-dev.29.

## Reproduction and comparison scope

Actual installed Dev.31, actual local Chromium and pinned axe-core
4.14.1, served by the real local application and real APIs.
Two immutable synthetic mixed-catalogue snapshots: 38 saved
page tasks including a robots-denied address per run, mixed
HTTP outcomes, redirects, noindex, metadata and links, ready
analyses and indexed comparison. No external origin network
requests, operator workspace or production-site collection.
The fixture and all snapshot/comparison/index checksums remain
unchanged through all audit runs.

Initial 48-state matrix: 12 screens x 2 themes x 2 viewports
(1440x900, 390x844). Confirmed actual theme foreground and
surface mismatches, low-contrast target URL labels and a non-
keyboard-scrollable session table. Initial dark-mobile settings
contrast observations were during a finite color transition;
the settled-state matrix retains the original receipt but does
not count that transient as a stable color defect. Extend both
baseline and candidate to 56 states, including opened finding
and URL comparison details. Wait for finite CSS transitions
before measuring; no infinite animation wait or hidden node
suppression. Record all axe violations and incomplete counts.

| Measured result | Installed Dev.31 | Compiled Dev.32 |
| --- | ---: | ---: |
| Exact states audited | 56 | 56 |
| States with color-contrast violations | 16 | 0 |
| Color-contrast violating node occurrences | 807 | 0 |
| Scrollable-region-focusable violating states | 2 | 0 |
| Horizontal document overflow states | 0 | 0 |
| Browser page errors | 0 | 0 |
| Named/focusable session table | 0/4 | 4/4 |
| Real keyboard horizontal scroll, narrow viewport | 0/2 | 2/2 |

The node occurrences are across audit states, not unique DOM
elements or WCAG failures counted across the entire application.

## Corrections

Use existing semantic theme tokens in target URL labels, overview
kicker/live/privacy text, comparison scope, delta tiles, panels,
summary metrics, count controls, selected/hovered surfaces and
selected result rows. The first compiled candidate resolved the
major surface issues; 16 occurrences remained in four dark
detail states due to a fixed light selected-row background.
Correct that actual shared selected-row style and repeat all
56 states. No layout redesign or SEO computation changes.

Name the session-history table scroll region and give it a
visible keyboard focus indication and tabindex=0. Real ArrowRight
scroll at narrow viewport passes both themes. No graph aggregation,
API/schema, snapshots, policy or dependency change.

Initial baseline receipt bed890074cfecbf792659a565c5bae0773ba63564dd099fdc0cad857d952006e.
Extended settled baseline 1c1e6c0e53f9141a0295bcdbbe98ac19ea5586d2780dfe1c0db2fdae25245bbd.
Intermediate candidate (16 remaining occurrences) 02c328c0e3b37c0ae7fb3b7a633a56b0c207cfb9f7d422b10a7965b7c50f3b71.
Final 56-state candidate 4ccaafa9aea907e9680bd15399b306a39b8d770cb0acc11ad05dc16bde1d6d30.
Axe library SHA-256 29348999450cdf2849a8e70b7912fc2da85a849da39c0d0d5394f51d4a9ed95c.

## Limits and gates

Zero axe-detected violations is not a WCAG conformance claim.
Final matrix retains axe incomplete node occurrences: 1586
color-contrast and 16 aria-prohibited-attr across the 56 states.
They require manual adjudication, not a successful automatic
check. No screen-reader certification. The initial script-edit
attempt stopped on an unmatched escaped-string anchor after
writing the CSS edits; corrected the research-only matrix
anchors, preserved all actual receipts and reran.

Reproduce experiments/ui_quality_matrix.py --source <installed
app or compiled checkout> --workspace <fresh synthetic data>
--prepare once, then --axe <pinned axe.min.js> --output
<fresh receipt> --require-clean for candidate acceptance.
New optional test_ui_quality_matrix.py exercises the exact
56-state matrix in gated browser CI. Actual local eight-test
related suite passed with browser tests enabled, including
SEO Health (four), Graph Studio, Compare Studio, complete
workspace workflow and a fresh 56-state matrix. Runtime 93.271s;
new fixture matrix also reported zero detected violations. No private raw fixture
or audit rows in Git. Exact-head CI, clean package and isolated same-engine upgrade remain gates.
P2 live permitted filtered-commerce remains open.

## Final native Dev.32 acceptance (2026-12-07)

Exact candidate 92570670ae9f8f280537290fa67c2583f64a3644 passed
Windows/Linux CI 47815766314. Clean Windows ZIP SHA-256
2d1267bd14a48a5d5c34efa28a02bcf3a06a2c00480c6b47562031aee0da1cfb.
Native isolated installation and same-engine upgrade from accepted
Dev.31 completed with exit 0: analysis and comparison identities,
sealed snapshots and workflow retained; paused crawl and three
saved queued jobs completed; original fixture workspace unchanged.
Fresh four static tasks, five JS tasks (two complete/one partial),
six exports, launcher auto-port, conflict and duplicate-workspace
guards, authenticated API and cross-origin blocking passed.
Installed 56-state matrix matches the compiled candidate receipt
byte for byte: 4ccaafa9aea907e9680bd15399b306a39b8d770cb0acc11ad05dc16bde1d6d30.
PR #113 integrated d28af2d21eb032ae57ded3313648c932b674a6f2.
No operator installation, engine or stable-release change.

Supplemental incomplete-state detail and the follow-up semantic
candidate are recorded separately in ui-semantic-contrast-06.md.
