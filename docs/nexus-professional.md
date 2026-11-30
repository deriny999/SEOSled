# Nexus Professional — 0.4.0-dev.2

Status: developer preview, built from dev.1; base engine remains 0.3.0-rc.1. This checkpoint changes the read-only workspace query API, not crawler behavior, migrations, or SEO rule semantics. It is not a stable or installable 0.4 release.

## Implemented
- Separate snapshot views: crawl, SEO Health, Issue Center, URL explorer, Site Graph, reports, session history. Lazy first mount; visited views preserve local working state while switching within the snapshot. Common snapshot/analysis selector. Health rule navigation opens the corresponding filtered findings.
- Browser-local light/dark/system themes, compact/comfortable densities, Ctrl/Cmd+K keyboard command palette and local SVG icons. No new production dependencies or external assets. The new stylesheet is a compatibility layer; consolidation of legacy CSS into one token/component system is still pending.
- Data grid: read-only whole-filtered-selection sorting by task ID, URL, HTTP, state or attempts; stable keyset paging with ID tie-breaker, explicit null handling, allowlisted sort parameters and query deadline. For mutable live data the order can change. Only 100 rows loaded per page. Column visibility, URL width and inspector width are adjustable and persisted locally. One explicitly saved filter (including any query entered), built-in presets, selection up to 500 URL and clipboard copy. This is not a mass edit or a replacement for findings' targeted recheck.
- Split URL inspector on desktop, stacked on narrow windows. Existing raw evidence and direct-neighbour graph kept intact.
- Graph Studio: deterministic sample of first 250/1,000/2,000 saved page tasks by ID, maximum 10,000 recorded same-origin relation occurrences, first one or two URL path segments, 18 largest clusters plus remainder, disclosure of truncation and missing target/index. Zoom, cluster search, edge threshold/type and examples leading to URL Inspector. Clusters are not physical directories or proof of full site coverage; graph is not an unrestricted all-site force layout.
- axe-core is a development-only dependency. No Figma or editable mockups.

## Verification on Windows
- TypeScript/Vite production build passed.
- Full regression: 294 tests, 1 skipped, no failures (browser enabled).
- Integrated Chromium workflow passed, including theme persistence, Ctrl+K, filter/column controls, server sort, switching views, graph keyboard selection/drilldown, workflow decisions, downloads and backup.
- Code-first layout review: 12 views at 1440/1024/390 CSS px (36 combinations), no document horizontal overflow or page JS errors. Nine automated axe-core states (7 light snapshot views and 2 dark views) had no violations under the selected WCAG tags after correcting contrast and scroll focus. This is not full WCAG 2.2 AA certification.
- Synthetic read model of 100,000 page tasks, 300,000 edges (not an actual crawl): five measurements per query. Median/max milliseconds: URL sort 0.24/0.42; descending HTTP 18.47/18.71; 404 sorted by URL 0.37/0.65; 2,000-page graph 39.81/54.99. SQL/read-model timing excludes API and browser rendering. Reproduce via experiments/professional_bench.py.

## Remaining release gates
- User visual review; verify more real workflows, keyboard/screen-reader and contrast coverage across themes; performance profiling of API/browser with large snapshots and real-site data.
- Consolidate CSS tokens and components; evaluate framework dependencies only where measurable value exceeds cost. More saved views, drag resizing/reordering of arbitrary columns, deeper analytics, larger graph layouts and component-level visual regression remain refinements.
- Build/install/upgrade acceptance and cross-platform CI before 0.4 release candidate. No automatic mutation of operator workspace. Demo uses separate directory/port; do not open a second server on the same workspace.
