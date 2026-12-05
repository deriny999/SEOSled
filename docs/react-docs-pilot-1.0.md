# P2 - React.dev source and bounded documentation DOM pilot

Engine 0.6.0-dev.28. Research only. PR #82 is integrated at
297603a4891ca17173286a98e093e034884f6d81 after exact-head Windows/Linux
CI [47555418076](https://github.com/deriny999/SEOSled/actions/runs/47555418076)
and main CI [47555879802](https://github.com/deriny999/SEOSled/actions/runs/47555879802)
both passed.

## Target and fixed source sample

The public [React application source](https://github.com/reactjs/react.dev/tree/db4c455c987537e4f28a0ac10aa79f81e7756f05)
provides prerendered Markdown and a client React tree. Its catch-all page
deserializes content into React components, while the published robots source
permits all paths. These repository observations guided selection; actual
deployed robots, HTML and dependencies were independently captured below.
The repository commit is not asserted to be the deployed build commit.

Three exact public pages cover tutorial, hook API and DOM-component API:

- https://react.dev/learn/your-first-component
- https://react.dev/reference/react/useState
- https://react.dev/reference/react-dom/components/common

A complete repository tree at the linked commit contains 227 Markdown files.
Applying its actual production route rules excludes three error templates
and one development-only page, leaving 223 Markdown routes: 51 learn,
130 reference, 25 blog and 17 other routes. Learn/reference/blog therefore
provide 206 source candidates for a future stratified sample. These are
source-derived candidates, not 206 observed eligible HTTP responses.

## Actual bounded acquisitions

| Stage | Actual GETs | Captured content | Body bytes | Seconds |
| --- | ---: | --- | ---: | ---: |
| Source | 4 | Three HTML documents and robots | 1409519 | 18.933 |
| HTML-declared static assets | 12 | Ten scripts, one stylesheet and fresh robots | 941437 | 62.197 |
| Fixed runtime-script extension | 9 | Eight additional scripts and fresh robots | 665984 | 46.643 |
| Total | 25 | Three HTML, nineteen assets, three robots responses | 3016940 | Separate stages |

All responses were HTTP 200, with no collection halt, redirect, retry or
Retry-After. The same honest crawler identity, one lane, verified TLS and
at least five seconds after each response were used throughout. No HTML
page or previously captured asset was requested again.

The source stage is fixed to three documents, 2 MiB/body, 8 MiB total and
120 seconds. The initial asset stage allows at most 32 exact declared
same-origin Next static resources, 2 MiB/body, 32 MiB total and 600 seconds.
The extension permits exactly eight new scripts, 16 MiB total and 240 seconds.
Each asset stage validates fresh robots under both Protego and the native
policy before fetching assets; the extension checks all three document URLs
and all nineteen old/new assets. Requests have a 12-second timeout.

Manifests bind original bytes, exact URL/type populations, hashes and fixed
plans. Asset receipts also record attempt and response timing and reject
insufficient spacing. Failed headers or interrupted bodies remain incomplete
observations. CSP and report-only CSP multiplicities are preserved. Query
URLs, external origins, authentication, interaction and recursive discovery
are outside collection scope. Raw bodies and page-level evidence stay private.

## Independent source acceptance

Independent Scrapy/lxml and actual durable native List replay agree on both
Python 3.11.9 and 3.14.7:

| Metric | Result per interpreter |
| --- | ---: |
| Observed HTML pages | 3/3 |
| Direct and stored metadata families | 21/21 each |
| Applicable first/status fields | 24/24 each |
| Internal anchor occurrences | 828/828 |
| Equal per-page internal link multisets | 3/3 |
| Saved tasks / edge rows / attempt projections | 4 / 1198 / 4 |
| SQLite quick_check / foreign-key errors | ok / 0 |
| Network requests during replay | 0 |

All three source receipts and the full source task/edge/attempt projections
are equal across interpreters. The HTML inventory contains 111 script/link/frame
declarations, 36 eligible occurrences and eleven distinct initial resources.
Other declarations retain explicit exclusion reasons. Dynamic resources were
not inferred from source declarations.

## Rejected initial DOM and fixed extension

The isolated reference and actual durable renderer initially received only
the eleven HTML-declared assets. Both encountered missing runtime chunk 809.
All three observed DOMs lost Title, H1 and internal links. The six SEO field
families matched on all three pages, but that agreement was an agreement on
empty output. The positive documentation-attachment guard rejected the pilot;
no successful acceptance receipt was written.

The original failed browser reference and snapshots remain unchanged. Its
blocked-request ledger identifies eight distinct, previously unfetched
same-origin static script URLs. The separate extension binds that reference
hash and both parent capture hashes, verifies disjointness, and requests only
those eight scripts plus fresh robots. This is a fixed reviewed extension,
not automatic recursive dependency fetching or a retry of an access failure.

The failed native snapshot also validates incomplete-render rule behavior.
Deep audit and findings evaluation on both Python versions produce the same
96 findings: **3 FAIL, 12 PASS, 81 UNKNOWN**. The only failures are
`render.incomplete`; missing/empty Title, H1 and canonical findings stay
UNKNOWN. No link failures are inferred from the absent link list. This is
correct uncertainty handling, not a demonstrated rule-engine defect.

## Accepted, limited DOM comparison

With the nineteen sealed resources, both Python 3.14.7 and 3.11.9 pass the
declared comparison using Chromium 158.0.8127.108. Each run verifies the
document address, compares actual durable native observations with the
independent browser, and sends no live network requests.

| Metric | Python 3.14.7 | Python 3.11.9 |
| --- | ---: | ---: |
| Reference main/H1/content-link React attachment | 3/3 | 3/3 |
| Reference nonempty Title, H1 and anchor population | 3/3 | 3/3 |
| Native and reference verified document addresses | 3/3 | 3/3 |
| Matching DOM SEO field families | 18/18 | 18/18 |
| Internal anchor occurrences | 828/828 | 828/828 |
| Pages with compared source-to-final-DOM field changes | 0 | 0 |
| Native rendering state | 3 partial | 3 partial |
| Native fixture invocations | 101 | 102 |
| Missing sealed dependency invocations | 43 | 44 |
| Actual online replay requests | 0 | 0 |

The six field families are titles, H1, descriptions, meta robots, canonical
annotations and internal anchor multisets. The reference attachment witness
requires React-owned properties on `main`, its H1 and at least one content
link. Presence of prerendered text or an embedded Next data script alone does
not satisfy it. Empty DOM agreement, missing observations or any compared
difference prevents acceptance.

**Native client attachment is not directly measured.** The accepted claim is
stored SEO-projection parity with a client-attached reference under the
declared dependencies. The final compared fields equal their source values;
this does not establish newly generated native SEO content or full-document
hydration. Adding the eight scripts did restore the formerly empty native
and reference projections for the same source bytes.

Browser dependency traces are not byte-identical: reference font requests
and native missing-dependency counts differ by one. The difference is retained;
full database/observation identity is not claimed for browser runs. All 1198
stored link rows and all native observation fields outside rendering and
fetch-evidence metadata are equal. The extra native request is an unavailable
Cyrillic regular font on the DOM API page; a blocked-script occurrence also
shifts between reference pages. The cause of trace variation is not established.
Remaining
scripts, fonts, images, fetches and other requests are explicit limitations.
All three native captures remain partial. Embedded Sandpack examples and
unrestricted application execution are not accepted.

The initial Python 3.11 source-review environment lacked Playwright, so its
first browser attempt stopped before browser execution. The completed repeat
uses a fresh research environment with the repository's pinned rendering
requirements, lxml 6.1.0 and Protego 0.7.0. Existing environments and original
failed capture receipts were preserved.

## Contracts and receipt identities

Sixteen new offline contracts cover source scope/CSP/inventory, immutable
typed assets, source/reference/scope tampering, exact runtime disjointness,
fresh robots over all old/new resources, HTTP/MIME/rate failures and rejection
of identical empty DOM. **35 focused tests pass on each Python version**,
including preceding research contracts. Exact-head Windows/Linux CI is
required for integration.

| Receipt | SHA-256 |
| --- | --- |
| Source capture | `5c20fb0874eb938777ce7f4e747855238716ed6b94c65e87d1bb5fb791973a70` |
| Source comparison | `21a5261d449b73d3280dd6ff91e95e8196c8ebe949aa177cb7955ea14d5c3cfe` |
| Source dependency inventory | `cff7a580748ee1d93ad1209bd667ada026846701f3b9ab48e73b32f3c774bbf5` |
| Initial asset capture | `43cdb1894b38d97d413f9057145305bd15fc038e2c39c1951b73f8290eb42542` |
| Original failed browser reference | `322edc8b7fcb9a5f485fd2feb661b3041b2ee740760371779f4037cbf7cea418` |
| Runtime asset capture | `7ced5d46b71b729b335e631aaea390e47978e4d1f31baeb5a4ee53c18fa0f0ec` |
| Failed-capture rule review, both versions | `15bd92bfc90613d12cee2b816eb3084b0451851bcd722277ee83e974f5018b57` |
| Final DOM summary, Python 3.14.7 | `4c1137e1952e4ff60261cb7ac9cc3467900ab43a2cc0259d9b020475135d6c93` |
| Final DOM summary, Python 3.11.9 | `36d88d43b89156e8d8a5a35d9e5ac2f8c9e42e700469ef6cf4c8d2838273260e` |

Offline source replay uses `experiments.react_docs_pilot replay`.
Offline browser replay uses `experiments.react_docs_browser` with source,
primary-assets and runtime-assets roots and their explicit manifest hashes,
plus the original reference path/hash. Each output directory must be fresh.
The three live capture entry points require explicit `--live`; reproducing
accepted comparisons does not require reacquiring any public content.

## Gate decision

This accepts three-page source evidence and the specified limited DOM/SEO
comparison, and preserves a useful real incomplete-render negative case.
It does not close the representative 200-500 URL JS requirement, establish
working embedded examples, or close representative filtered commerce.
The source inventory supports planning a larger stratified candidate set;
production URL coverage and dependency limitations still need measured review.
P2 remains open. Runtime, network policy and the user application version are
unchanged.
