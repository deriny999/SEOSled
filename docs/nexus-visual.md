# Nexus Visual — 0.4.0-dev.1 (frontend preview)

Status: implemented developer preview on the 0.3.0-rc.1 engine. Visual identity/version is separate from the engine version; do not rewrite existing run engine metadata or publish a stable release from this checkpoint.

## Decisions
- Code first, no editable mockups or external design service; locally served React/TypeScript/CSS, inline SVG icon set and graphics.
- Indigo/ink/navy design language, light analytical canvas, high-contrast statuses, keyboard focus and reduced-motion support. New overview, grouped navigation, project/site search, current context, result snapshot picker, unified tables, forms, cards and feedback.
- Overview counts use catalog and queue data. Recent history is scoped to the selected site; a decorative network motif is not a data visualization.
- SEO Health distribution rings use stored counts and interactive legends with exact counts and proportions. No synthetic health score.
- Interactive direct-neighbour graph uses the existing bounded graph endpoint and preserves the complete returned list and coverage qualifications. It is not a global graph or proof of site coverage. Nodes with no saved task are non-navigable.
- Do not introduce a new CSS framework, chart runtime or graph library without demonstrated benefit. No new runtime dependencies, CDN requests, schema or engine changes.
- Keep one local server per workspace. Visual verification uses synthetic temporary data and a separate port; do not attach the preview to an active operator workspace.

## Acceptance
- TypeScript + Vite build, real Chromium integrated workflow (project/site creation, jobs, analysis, workflow decisions, URL evidence and graph keyboard navigation, chart legend selection, comparison, exports, backup).
- Code-first layout review: overview, projects, jobs, results, comparison and settings at 1440/1024/390 CSS px, check document overflow and browser errors; screenshots are private synthetic review artifacts.
- Remaining gates before a distributable 0.4 candidate: user visual review, further table/workflow UX refinements as needed, release build, cross-platform CI and clean installation/upgrade verification. Unrestricted browser rendering and global site graph remain outside the scope of this visual checkpoint.
