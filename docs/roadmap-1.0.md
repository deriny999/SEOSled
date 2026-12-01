# SEOSled — final roadmap to 1.0

Approved by the operator on 2026-11-30. This is the controlling acceptance plan. Stop expanding feature scope; close gates in priority order. Do not treat a development checkpoint, successful small fixture, or benchmark as proof of stable production behavior. Preserve old workspaces and sealed observations. Use separate fixture/review directories; never publish client data.

## P0 — publish 0.5.0-rc.1 [DONE]

- PR #9 merged to main (db0b697); packaged source aac2f25884574a1893795b49a53f5a553bc164d4.
- Windows/Linux CI successful. Local clean installation and cross-engine upgrade accepted.
- GitHub prerelease v0.5.0-rc.1 published; archive and checksum downloaded and verified.
- SHA-256 53c0b98454c2d580d6d54e0dfa0505a2034bb5fd3e3253a535d817b42dbace5d.
- Installed locally, separate review shortcut. No change to operator data.

## P1 — operational and scale acceptance [DONE — documented scope]

- P1.1 [DONE] Durable synthetic 100,000-page crawl through actual scheduler/parser/SQLite path, not bulk-loaded projection. Pause, backup, injected crash before commit, resume, exact observation/edge parity against sequential reference, integrity and completed-attempt reconciliation. Retain metrics and frozen snapshot; record wall times, disk and memory. No live network during synthetic load.
- P1.2 [DONE] Full offline deep analysis and all six professional exports from a frozen 100k snapshot; verify counts, immutable source, file validity and resource use. Retain evidence; distinguish analysis/export throughput from crawl throughput.
- P1.3 [DONE — bounded public fixtures] Representative bounded live reviews: ordinary HTML, e-commerce/catalog, JavaScript-heavy/public test sites. Respect robots, existing network isolation, pacing, stop/budget limits; user-authorized sites only when not public test fixtures. Compare matched URL populations and profiles, capture addresses, scope, HTTP outcomes, observed fields and reasons for unknown. Do not claim a full site audit from list sampling.
- P1.4 [DONE] Record acceptance evidence and limitations. A failure remains open with reproduction and severity, not silently converted to pass.

### Scale harness acceptance (0.5.0-rc.1)

Full 100k pipeline completed with both exit codes zero; durable 4698.688 s, analysis acceptance 286.609 s, 3,383,294 rule rows, six valid exports. See [acceptance evidence](scale-acceptance-1.0.md) for exact scope, checksums, live samples and limitations.

- Reproduce with `python -B experiments/scale_acceptance.py --pages 100000 --lanes 4 --output /new/local/fixture-directory`. The harness first proves durable pause/crash/restore parity and writes the actual frozen snapshot, then performs offline deep analysis and validates all exports. It writes atomic `status.json`, stage logs and combined `result.json` only on success. Keep raw evidence out of Git.
- 500-page harness smoke passed: durable stage 21.657 s, analysis stage 4.844 s, 501 completed attempts including robots, 2 abandoned crash reservations, exact evidence parity, six validated exports. These results validate the harness, not the 100k gate. For larger runs the per-stage child deadline is 7,200 s; no durability settings are relaxed. An early 100k preflight was deliberately stopped in the isolated fixture after finding the prior 1,200 s test limit inadequate; it is not a completed acceptance run.

## P2 — SEO accuracy and external comparison [IN PROGRESS]

**Expanded operator requirement (2026-11-30):** [large-comparison-plan-1.0.md](large-comparison-plan-1.0.md). Small samples and the P1 100k durability fixture do not close P2. Require large independent complex content/structure tests and representative real-site collections, including stratified JavaScript checks. Explicitly retain missing/partial observations and investigated discrepancies.

**Real-corpus checkpoint:** [real-corpus-acceptance-1.0.md](real-corpus-acceptance-1.0.md). Catalog 1195/1195 and rich archived HTML 5499/5501; all comparable observations matched. Two documents exceed the current 2 MiB limit. P2 remains open for representative complex real production-site/JS samples. P3 tracks a bounded, versioned large-document option (8 MiB parser-only probe passed; transport/browser not accepted).

**Concrete P3 prerequisite (development):** [large-documents-06.md](large-documents-06.md). Implemented explicit bounded 2/4/8 MiB static profile and validated the two formerly excluded documents through the production worker, raw/gzip mock transport, deep analysis, six exports and backup/restore. Development checkpoint integrated after clean installation/upgrade and cross-platform CI; P2 representative production targets still open.

**WCXB diversity checkpoint:** [wcxb-attribute-06.md](wcxb-attribute-06.md). 2002 real archived observations, 1865 unique URLs, 17 above 2 MiB accepted with 8 MiB limit. Confirmed HTML attribute decoding defect corrected in 0.6.0-dev.2: 47 to 17 raw-anchor discrepancies, 197 to 168 discrepant snapshots; no new differences. Further triage and representative authorized large real-site/JS acceptance required.

**Source recovery checkpoint:** [source-recovery-06.md](source-recovery-06.md). Dev.2 integrated after clean installation and upgrade acceptance. Dev.3 restores malformed HTML body, empty href and heading semantics: 2002 compared snapshots, 168 -> 153 discrepant snapshots, 17 -> 3 anchor disagreements; no match-to-different transitions. All nine remaining H1 differences and two anchor disagreements match Chromium. Open: unsafe control-character reference, canonical placement, content arbitration and representative authorized production-site/JS comparisons.

**Reference-evidence checkpoint:** [reference-evidence-06.md](reference-evidence-06.md). Dev.3 installed acceptance and integration passed. Dev.4 preserves unsafe URL controls without fetching and marks 13 independently verified scripting-mode-dependent canonical cases UNKNOWN. All three residual lxml anchor differences match Chromium. Separate corrected independent text projection resolves 57 double-counted cases; 96 snapshots still differ, 79 have unavailable fields (overlap). CI/packaged acceptance pending; P2 remains open.

**Content recovery checkpoint:** [content-recovery-06.md](content-recovery-06.md). Dev.4 installed acceptance and integration passed. Dev.5 restores four real text projections after omitted-head recovery; corrected full-corpus difference count 96 -> 92, no new differing fields. HTML5 arbitration of 84 text cases: 65 match baseline native; 19 reviewed in Chromium, eight match dev.5 exactly and 11 differ. CI/package acceptance pending. Representative authorized production-site/JS comparisons remain open.

**Content scope checkpoint:** [content-scope-06.md](content-scope-06.md). Dev.5 installed acceptance and integration passed. Dev.6 corrected projection: 92 -> 84 differing snapshots; no new compared discrepancies, 14/19 targeted Chromium text triplets match. Five targeted text cases remain open. [Real JavaScript archive pilot](real-js-archive-pilot.md): pinned published Apache ECharts assets, 297 candidate routes, three exercised with verified but partial DOM captures. Reference application readiness and typed dependency policy investigation required before scaling. No complete JS claim; P2 remains open.

**Typed JavaScript dependency checkpoint:** [typed-script-replay-06.md](typed-script-replay-06.md). Dev.6 installed acceptance and integration passed. Dev.7 adds opt-in exact typed script GET approvals. Pinned ECharts: independent child-frame readiness 3/3, production captures verified 3/3, 3 -> 0 JS errors, still partial due PNG favicon. Large route gate, representative production sites and five targeted text cases remain open. CI/installed acceptance pending.

**Real JavaScript matrix checkpoint:** [real-js-matrix-06.md](real-js-matrix-06.md). Dev.7 installed acceptance and integration passed. Dev.8 supports exact declared PNG icons and separate inline-frame observations. All 297 paired archived ECharts routes completed: 254 complete, 43 partial, 2970/2970 observed root field-family matches, 285/297 frame structural matches, 264/276 independently ready routes have production canvas/SVG. All four SQLite snapshots verified and aggregate cross-checked. Twelve frame differences trace to SVG XHR policy and dependency failure isolation. Profile replay overhead for P3. Initial Windows CI failed optional favicon discovery test; test-only correction passed locally, corrected CI and installed acceptance pending. Representative production-site comparisons and five residual text cases remain open.

**SVG dependency checkpoint:** [svg-dependencies-06.md](svg-dependencies-06.md). Dev.8 installed acceptance/integration passed. Dev.9 full 297 paired routes: 259 complete, 38 partial, 2970/2970 root matches, no parent value changes, all previous complete retained. Frame matches 285 -> 293: nine recovered, three persistent DTD denials and one new non-reproduced partial app-exception difference. All four DBs and paired aggregate verified. Existing cache A/B: 409 -> 121 mock calls, unchanged observations; no cache policy change. Runtime and documentation CI passed; installed upgrade accepted and PR #22 merged at 47a88b4. Profile replay overhead in P3; P2 remains open for representative production-site and dependency coverage.

**Malformed text checkpoint:** [html-text-recovery-06.md](html-text-recovery-06.md). Dev.10: all 2002 archived eligible members compared, five text projections changed and now exactly match Chromium; no other measured field changed. Original lxml 153 -> 154 differing snapshots and corrected projection 84 -> 85 remain visible, with browser arbitration of every changed case. Targeted Chromium 14/19 -> 18/19; last case matches scripting-enabled HTML5 reference, not scripting-disabled mode. Full local suite 386 passed, one skipped. Runtime and documentation Windows/Linux CI and installed acceptance passed; PR #23 merged at 40c06ce7. Representative production-site/JS gate remains open.

**Large external comparison checkpoint:** [external-scale-1.0.md](external-scale-1.0.md). 5,000-URL offline CSV comparator with optional declared strata; 5,000 synthetic known-answer rows and 1,195 captured public catalog URLs pass; dev.10 replay verifies 33,256 link occurrences, 22,690 unique pairs, no depth/metadata disagreements. No new runtime behavior. Representative authorized production targets and actual Screaming Frog collection remain required.

**Public SEO sandbox checkpoint:** [web-scraping-dev-pilot-1.0.md](web-scraping-dev-pilot-1.0.md). PR #24 integrated at 39531de. Dev.10 bounded real capture and offline replay: 35 observed pages, 25 HTML, 10 redirects, 36 robots decisions, 240 matching same-origin anchor occurrences, 50 matching sitemap index entries, two malformed maps rejected by both parsers. Actual durable pacing probe exposed missing support for declared Crawl-delay (site declares 2 s; configured 1 s reservation allowed). Fixed in dev.11: [crawl-delay evidence](crawl-delay-06.md). Windows/Linux CI and hosted clean install/cross-engine upgrade on Python 3.11.9 and 3.14.10 passed; 10 packaged pacing tests and two independent sandbox mock tests passed on each. Operator installation untouched. Large sitemap traversal, traps, timeout and JS gates remain open; Spree local deployment awaits available isolated host. No production-site or Screaming Frog parity claim.

**Public sitemap inventory checkpoint:** [web-scraping-dev-sitemaps-1.0.md](web-scraping-dev-sitemaps-1.0.md). Full captured 50-child index: 5,001 distinct listed page URLs, all 5,051 sitemap edges agree with strict independent XML parsing. Actual durable dev.11 Spider replay under one-page cap retains 5,011 deferred pages; zero missing sitemap page candidates, zero lost discovery, valid SQLite, incomplete coverage reported correctly and virtual declared 2 s reservation gap enforced. No full network page crawl claim. Next P2 tasks: complex URL traps and transport evidence, independent SiteOne comparison and representative production/JS validation.

**Independent SiteOne checkpoint:** [siteone-catalog-1.0.md](siteone-catalog-1.0.md). Official Windows SiteOne 2.5.1 binary, verified release SHA-256, 20-page pilot and full sealed 1,195-page public catalog served over bounded loopback List replay. All 1,195 status, Title, first H1 and Description values per field agree with dev.11 production parsing of the identical bytes; no missing/different values. Native dev.11 installed upgrade on Python 3.14.7 also passed. No live throughput or whole-site discovery/JS equivalence claim. Remaining: complex trap/transport evidence, independent graph/other-field checks and representative production/JS validation.

**Isolated commerce lab checkpoint:** [vendure-lab-1.0.md](vendure-lab-1.0.md). Operator approved choice of host and commerce stack. Native unprivileged Vendure 3.8.2 + official Next.js 16.3.0 storefront deployed on a separate local test host, loopback-only user services with CPU/RAM limits; no system Docker permission changes. Actual Shop API confirms 1054 products, 3088 variants, 9 collections, 2108 localized product-route candidates. First 54 captured source HTML responses replayed with dev.11 and independent Scrapy/lxml; 1439 internal link occurrences match, 42 body canonical declarations explicitly withheld from first-value agreement, agent-scoped robots withheld, two known missing product routes return HTTP 200/noindex. Next: stratified large source/Chromium comparison and semantic triage, not a production-site gate closure.

- Preparation: [external comparison protocol](external-comparison.md), fixed 24-URL sample and offline comparison module validated by five regression tests. Installed Screaming Frog 23.0 CLI help verified; independent crawl remains open pending an explicitly verified separate profile and licence availability.
- Matched URL samples and compatible settings against Screaming Frog (or another genuinely available independent crawler), plus deterministic fixtures with known expected results.
- Audit HTTP, title/description/H1, canonical, indexing directives, redirects, internal links, depth and sitemap where applicable. Report denominators, evidence basis and real mismatches; distinguish unknown/not-run from PASS and compare identical source/DOM settings. Never assume an unavailable comparator has been executed.
- Triage reproducible discrepancies; maintain versioned rule/engine identity; preserve earlier reports and decisions.

## P3 — final optimization and quality [OPEN]

- Resolve P1/P2 release-blocking defects. Profile measured hotspots, then optimize; Rust, async transport, DuckDB/Polars and other dependencies are optional only on measured benefit.
- Practical UX review, component/style consolidation where it improves consistency, keyboard and manual accessibility review (automated axe is not full WCAG conformance).
- Recheck graph budgets and render behavior, separate scope/evidence from arbitrary health scores. No blanket exemption for blocked resources. Keep adaptive mode experimental until representative evidence supports a broader claim.
- Repeat affected tests and acceptance, keep changelog and technical documentation synchronized.

## P4 — stable 1.0 [OPEN]

- Acceptance report with remaining limitations and explicit release criteria. Clean builds, Windows/Linux CI, browser smoke, backup/restore and cross-engine upgrade tests. Validate any additionally advertised platform; otherwise disclose unverified platforms.
- Version consistency, release notes, user installation/upgrade guide, verified package, published release. Do not release as stable while unresolved release-blocking correctness/data-loss/safety problems remain.
- No automatic replacement of the user's existing working instance or data. Use verified backup/rollback procedure.

## Working rules

P0 through P4 are ordered gates, not a date estimate. Parallel independent checks are allowed only if they do not affect measurements. Synthetic and live results must remain clearly separated. Keep evidence in the repository as anonymized aggregates and reproducible scripts; raw captures, logs and private workspace paths stay local. Update the status and evidence at each completed gate.
