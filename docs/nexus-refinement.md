# Nexus Professional — 0.4.0-dev.3

Developer checkpoint, built on dev.2. The crawler, rule semantics, immutable snapshots and storage schema remain unchanged. Read-only workspace query API is extended. This is not yet an installable 0.4 release candidate.

## Implemented
- Single semantic theme-token source `ui/src/visual/tokens.css`. Legacy variable names are aliases to the same values. Existing component-specific CSS and compatibility layers remain; this is token consolidation, not a full CSS rewrite.
- Compact shared snapshot/analysis selector. Collapsible desktop sidebar; browser-local preference. Reanalysis action resides on SEO Health. Existing separate snapshot views, themes, density and command palette retained.
- Site Explorer: configurable visibility, order, width for all optional columns; fixed URL/selection columns on wide windows; page size 50/100/200; keyboard Home/End/Up/Down among URL links; restored focus on closing inspector. Named saved views (up to 20) contain filters, search text, sort, visible columns, widths and page size; localStorage validation and migration from the older single saved filter. Preferences are local to this browser and server origin; saved queries may contain private text.
- Server sort across the entire filtered task selection, including Title, rendering, kind and reason, with deterministic ID tiebreaker; null strings sort as empty strings, missing numeric values as -1; displayed title projection is limited to 512 characters. Unicode casefold search over URL, projected Title or both; read-only query deadline and validated sort/filter parameters. For a changing live crawl the sort order can change.
- Page selection (indeterminate checkbox, up to 500 selected tasks), copy URLs, TXT export. Selection cleared by filtering/sort changes; no automatic crawl or external action.
- SEO Health HTTP and DOM distribution drilldown opens corresponding task filter, and rule result distribution opens filtered findings. Task population may differ from analysis population; the UI explicitly distinguishes them.
- Abort superseded explorer/health requests; pause periodic polling when document is hidden, fetch fresh on visibility, keep job polling, reduce idle sealed-run/info/comparison fetches to about 15 seconds rather than 2.2 seconds. Active work remains responsive. No claim of cancelling an already-running server SQL query.

## Verification
- Production TypeScript/Vite build passed on Windows.
- Full regression suite: 295 tests, no failures, one skipped, browser enabled. Extended real Chromium workflow verifies multiple saved views across reload, column layout, unicode search at backend, keyboard row focus, chart drilldown and actual TXT download.
- 36 layout combinations across 12 views at 1440/1024/390 CSS px; no document horizontal overflow or JavaScript page errors. Nine tested automated axe-core states have zero violations under selected WCAG tags. This is not complete WCAG 2.2 AA certification.
- `experiments/browser_scale.py`: existing production-generated synthetic historical snapshot of 100,000 page tasks imported into a temporary workspace via normal import. No live requests. Import 28.937 s. Actual Chromium action to API response plus rendered table and two animation frames: first 100 rows 237.27 ms (one sample); change to 200 rows 93.39 ms (one); next 200 rows 200.68 ms (one); HTTP descending 262.31 ms median (3; max 265.48); projected Title descending 722.26 ms median (3; max 728.51); one Title search 655.59 ms. Idle 9 s: 4 /api/jobs requests, no run, info or task reads in measured window. No page errors or overflow. Original fixture and imported snapshot SHA-256 unchanged. Historical import lacks link-edge index: this benchmark covers table, API, and browser, not full analysis/graph. Timings are machine/fixture-specific. Title operations scan saved JSON fields and are measured slower; derived index can be evaluated if real workload warrants it.

## Release gates remaining
- Review actual operator workflows; more accessibility states/manual screen-reader review; broader component consolidation and visual regression if needed.
- Cross-platform CI for the full combined branch; installer/release version separation from the unchanged crawler identity, clean package/install and upgrade against backup copies before 0.4.0-rc.1.
- Graph Studio remains bounded at 2,000 observed page tasks and 10,000 edge occurrences. A complete-site graph is not implied. No additional production UI-library runtime dependency.
