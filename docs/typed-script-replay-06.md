# 0.6.0-dev.7 — explicit typed JavaScript GET dependencies

Development checkpoint; P2 remains open. App and engine version 0.6.0-dev.7. Dev.6 PR #19 merged at 7fc533e5cc5aafe18f495c49d887ba9d6af68244 after Windows/Linux CI and separate installed dev.5 -> dev.6 acceptance. Packaged commit b8cb4a260bb58393c9c42ba18d40cc5461810c1f; archive SHA-256 950cc301b855bddf7aaf326753c104b00b4197994c45d528236f3de94f81fad5. Clean installation, immutable prior artifacts/queues, new analysis/comparison, resume, static/full/adaptive fixtures, six exports and launcher checks passed. Operator's installed 0.5.0-rc.1 and original workspace unchanged.

## Contract

- New experimental immutable run setting `render_script_data_urls`, empty by default. Separate from existing JSON `render_data_urls`. UI text field, CLI repeatable `--render-script-data-url`, API and core config. Up to 100 exact same-origin .js/.mjs URLs, including exact query parameters. No wildcard expansion; reject fragments, controls, whitespace, backslashes, invalid URLs, foreign origins and overlap with JSON approvals. Relative entries in CLI/workspace are resolved to the selected origin. A legacy profile without the field has the empty default. Change requires a new run. Comparison and finding resolution guards and targeted recheck include the setting.
- Worker discovers only non-navigation GET fetch/XHR requests on the explicit allowlist. Parent rechecks script file extension, origin, robots and durable request/body/time/replay budgets. Existing `render_data` durable request accounting is reused (no storage schema migration); discovery records distinguish `approval_type: script_data` from JSON. The parent never executes the response. A 200 response must have an accepted JS MIME and a nonempty UTF-8 body without NUL or leading HTML-like '<'. This is a conservative body sanity gate, not a JavaScript syntax/security validator. Approved code executes only in existing isolated Chromium, just like normal scripts.
- No direct browser network, external origin expansion, authorization, POST, form submissions or new endpoint discovery. Only explicitly approved public static file addresses should be configured. Do not approve state-changing endpoints. Existing render-data requests remain uncached; existing robots, pacing, SSRF, transport and resource caps unchanged. Unknown/blocked dependencies remain explicit partial evidence. No new runtime dependency.

## Actual archived ECharts replay

Same 24 hash-verified official build files and three original route queries from real-js-archive-pilot.md. Pinned asf-site revision 566f0e7d964f169b9e5fcd508daaf360fe5c188f. No live echarts.apache.org requests. Reconstructed archive font content types as font/ttf and font/woff, rather than the Windows mimetypes fallback application/octet-stream; this does not assert actual HTTP header observations. Raw bytes unchanged.

Corrected the independent readiness observation: ECharts renders inside an inline iframe with URL about:srcdoc, not the parent document. A fresh offline independent Chromium context with only the archived allowlist, blocked WebSockets, dead proxy, sandbox and a fixed three-second dwell verified an ECharts instance, chart render node and canvas inside the iframe on all three routes. No missing resources or page errors in this reference. Do not mix child-frame content with the parent URL's SEO metadata.

Same dev.7 engine and three routes with default empty approvals versus exact typed approvals:

| Metric | Default | Typed |
|---|---:|---:|
| Verified parent capture addresses | 3/3 | 3/3 |
| Partial DOMs | 3 | 3 |
| Complete DOMs | 0 | 0 |
| Accepted route-specific JS XHR dependencies | 0 | 3 |
| Observed JS errors | 3 | 0 |
| Final blocked resource occurrences | 6 | 3 |
| Missing archive dependency fetches | 0 | 0 |
| Parent title/description/H1/link-count agreement with independent reference | 3/3 | 3/3 |
| Fixture fetch attempts (including robots) | 46 | 58 |
| Wall time (seconds) | 33.203 | 45.437 |
| DOM bytes per page | 6170–6171 | 34233–34236 |

Each typed run recorded the route-specific code as fetched and subsequently fetched the ECharts library. The remaining blocked dependency is a declared PNG favicon requested as resource type other; current policy only permits certain exact ICO requests in that category. Preserve partial classification. The independent browser proves frame readiness; production evidence proves verified larger parent DOM and dependency recovery, not a separately validated child chart instance. The parent metadata agreement alone does not demonstrate rendering success (default agrees too). Timings are descriptive archive replay, not competitive throughput.

Reproduce: `python -B experiments/echarts_typed_replay.py --corpus /local/extended-corpus --output /new/result` using the existing SEOSled browser environment. The experiment reconstructs font MIME envelopes in memory and leaves the pinned manifest unchanged. Raw corpora, SQLite and outputs remain outside Git.

## Tests / remaining gate

Six new focused tests passed with actual Chromium: immutable typed approvals, invalid/overlapping URL rejection, MIME/body gates, approved exact GET, unapproved variant/foreign origin/POST blocks and robots. Full local Windows Python 3.11.15 suite (Chromium enabled): 368 total, 367 passed, one skipped, zero failures. TypeScript/Vite build passed. Dev.7 CI and clean installed acceptance pending.

The 297 candidate ECharts routes are an inventory, not tested URLs or verified indexability. Next: bound a larger route corpus with verified reference readiness, approved exact dependency batches, per-route coverage and runtime diagnostics. Investigate the declared PNG favicon policy separately, retaining conservative coverage. Real production site and large real JS comparison remain open. The five residual targeted text cases remain open; this version does not modify the static content extraction algorithm. No stable 1.0 release.
