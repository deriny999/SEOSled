# SEOSled

SEOSled is a standalone local workspace and command-line crawler for technical SEO audits. It saves HTTP observations in SQLite, tracks link evidence, manages immutable crawl history and SEO findings, and builds reports you can compare between runs.

SEOSled 0.6.0-dev.37 is an accepted development checkpoint (engine 0.6.0-dev.29) with bounded large static documents, corrected HTML attribute-state decoding, targeted recovery for malformed source HTML, conservative declared Crawl-delay support, and a narrow evidence-based possible soft-404 rule. See docs/soft404-06.md. Dev.36 adds a bounded decision-first read path for explicit non-open finding workflow states without migrating existing indexes. Dev.13 adds compact redirect-chain findings for direct List and Spider URLs; see docs/redirect-chain-06.md. Dev.14 coalesces serial task completion and next reservation for unattended invocations; see docs/serial-transactions-06.md. Dev.15 groups ready two-lane render dependency writes without weakening durable reservations; see docs/render-owner-batch-06.md. Dev.16 safely coalesces interactive one-lane workspace writes between committed progress publications; see docs/interactive-serial-06.md. Dev.17 improves keyboard navigation without changing engine identity; see docs/keyboard-accessibility-06.md. Dev.18 corrects script-data double-escaped source boundaries with paired real-corpus evidence; see docs/script-data-recovery-06.md. Dev.19 fixes rapid command-palette reopening without changing engine identity; see docs/command-modal-race-06.md. Dev.20 adds bounded UTF-8 text sitemap parsing discovered through the independent IIPC crawler tests; see docs/iipc-text-sitemap-06.md. Dev.21 restores the legacy Python textarea/xmp text contexts; see docs/rawtext-compat-06.md. Dev.22 corrects Windows-1252/Shift_JIS HTML query encoding with independent WHATWG index and Chromium evidence; see docs/legacy-query-encoding-06.md. Dev.23 adds opt-in bounded exact Graph Studio aggregation of recorded relations; see docs/graph-aggregate-06.md. Dev.24 shares HTML tokenization across three source extractors, with full paired observation equality and controlled performance measurements; see docs/shared-html-events-06.md. Dev.25 adds terminal blocked-main navigation capture handling without relaxing isolation; see docs/render-navigation-06.md. Dev.26 shares HTML resource events with bounded deferred URL resolution, preserving complete observations; see docs/shared-resource-events-06.md. Dev.27 improves URL/issue detail focus, page navigation, bounded selection and wide-column reachability; see docs/workspace-detail-access-06.md. Dev.28 accepts valid valueless HTTP Link extension parameters and restores canonical rule coverage; see docs/http-link-flags-06.md. Dev.29 prioritizes newly discovered script/data and stylesheet chains across bounded offline replays without raising resource limits; see docs/render-cross-pass-priority-06.md. Dev.30 improves Compare Studio keyboard navigation and evidence focus without changing engine identity; see docs/compare-studio-access-06.md. Dev.31 through Dev.33 improve graph selection, theme contrast and keyboard regions. Dev.34 accelerates the findings overview using validated saved aggregates. Dev.35 adds covered substring search for new analysis indexes and bounded selected-group aggregation; existing immutable indexes are not migrated. See docs/p3-large-search-groups-dev35-06.md. See docs/crawl-delay-06.md for hosted Windows installation/upgrade acceptance on Python 3.11 and 3.14. See docs/reference-evidence-06.md for unsafe reference and canonical evidence handling and docs/html-text-recovery-06.md for the latest text recovery and independent comparison. See docs/wcxb-attribute-06.md for independent real-corpus evidence. The published 0.5.0-rc.1 remains the release candidate. See docs/large-documents-06.md for the new immutable document limit and acceptance evidence.

SEOSled 0.5.0-rc.1 is the Hybrid Rendering 2.0 release candidate. For that release both application and engine identities are 0.5.0-rc.1. It is not a stable release. See docs/hybrid-rendering-05.md and the installation section below.

SEOSled contains program code and synthetic fixtures only. There are no preconfigured customer sites, prior crawl results, credentials, or dependencies on the maintainer's hosting. Operators choose their own target and local data directory; no account or service on the maintainer's infrastructure is required.

## What it does

- Resumes interrupted crawls and records DNS, TCP, TLS, response and body timings.
- Checks redirects, broken links, XML sitemaps, canonical URLs, robots directives, hreflang, JSON-LD syntax and page metadata.
- Groups broken links and links to redirects by HTML location, with affected pages and source coordinates.
- Measures the status and size of same-origin CSS, scripts, images and fonts. Image dimensions are available for supported formats.
- Supports a whole-queue isolated JavaScript crawl, with source/DOM evidence and DOM-discovered links. The smaller diagnostic render command is also available.
- Exports JSON, CSV and a standalone HTML dashboard. It also summarizes existing Lighthouse JSON and runs a limited set of DOM accessibility checks.

## Quick start

Use Python 3.11 or later. From this repository’s root, install the dependencies and run the offline demo.

~~~sh
python -m venv .venv
# Activate the environment using your shell's activation command.
python -m pip install -r requirements.txt
python -B crawler_cli.py --version
python -B demo.py
~~~

The offline demo uses prepared responses for fixture.test, not a live site. Replace the example URL with a public site you intend to audit. Keep databases, exports and private research outside the source directory. The examples below use a sibling data directory. The database holds the queue and observations for this run.

~~~sh
python -B crawler_cli.py crawl https://example.com/ --resources --interval 2 --db ../seosled-data/project-001/site.sqlite --output ../seosled-data/project-001/site.json
python -B crawler_cli.py audit ../seosled-data/project-001/site.json --output ../seosled-data/project-001/audit.json
python -B crawler_cli.py dashboard ../seosled-data/project-001/site.json --output ../seosled-data/project-001/dashboard.html
python -B crawler_cli.py export ../seosled-data/project-001/site.json --table link-issues --output ../seosled-data/project-001/link-issues.csv
python -B crawler_cli.py export ../seosled-data/project-001/site.json --table resources --output ../seosled-data/project-001/resources.csv
~~~

Optional discovery settings (same origin only):

- Use --sitemap /custom.xml (repeatable) to add known XML maps.
- Use --probe-sitemap to try /sitemap.xml when neither robots.txt nor the profile declares a map. An absent optional map is not a crawl failure.
- Use --check-canonical-targets to discover applicable same-origin canonical targets. External targets and ignored body canonicals remain evidence, not requests.

Run the crawl command again with the same database and settings to continue a bounded or interrupted run. For a separate snapshot, use a new database and compare the exported JSON.

~~~sh
python -B crawler_cli.py compare ../seosled-data/project-001/site-before.json ../seosled-data/project-001/site-after.json --output ../seosled-data/project-001/changes.json
~~~

## Browser mode

~~~sh
python -m pip install -r requirements-render.txt
python -m playwright install chromium
python -B crawler_cli.py render https://example.com/ --mode browser --accessibility --url / --output ../seosled-data/project-001/dom.json
python -B crawler_cli.py lighthouse ../seosled-data/project-001/lighthouse.json --output ../seosled-data/project-001/lighthouse-summary.json
~~~

On Linux only, an administrator-installed official Google Chrome can be
selected for the application and its browser workers by starting it with
`SEOSLED_LINUX_CHROME=1` (for example, `SEOSLED_LINUX_CHROME=1 ./start-seosled.sh`).
The fixed `/opt/google/chrome/chrome` executable and its path components must
be root-owned and not group/other-writable; symlinks are not accepted.
Install and verify the official OS package using the supported distribution
procedure. If the fixed path is not trusted, the protected Playwright default
remains in use. This is an optional host browser preference, not a change to
crawl profiles or saved data. Never disable the Chromium sandbox to make
rendering work.

The browser session replays eligible same-origin resources within request and time limits. The report marks partial coverage and records blocked requests. The Lighthouse command reads a report produced by an existing Lighthouse run.

## Scope and data

SEOSled crawls public HTTP(S) URLs on the starting origin and follows robots.txt. External links are recorded as observations. Keep crawl databases and reports in a private local output directory outside the source tree. Do not commit or distribute them with the program. These files can contain URLs, query parameters and content from the audited site.

Audit findings describe observed responses and markup. Search engine indexing and accessibility conformance require separate evidence.

## Reliability and report semantics

- A final HTTP response (including a terminal 5xx) is recorded independently of task success. A body or parsing failure is not proof of missing metadata. Pending/leased retries are not final observations.
- Generic robots directives and observed agent-specific directives are separate. Repeated X-Robots-Tag fields retain their scopes. Older snapshots have no agent-specific evidence: re-crawl to establish it, especially before exporting a search-oriented sitemap.
- HTML canonical outside the head is retained as ignored evidence; HTTP Link canonical is supported. A different valid canonical is an alternate preference, not a noindex directive. Conflicts and insufficient evidence are distinct. Target checks depend on actual observations; optional target discovery is same-origin.
- Link issues separate 404, 410, access/rate limits, other 4xx, 5xx, network failures and redirects. A network failure is not proof of a broken link.
- Sitemap XML has its own 50 MiB bound (including gzip expansion), 50,000-entry limit and diagnostics; invalid entries cannot imply complete coverage. Relative locations are reported as nonconforming but resolved for compatibility. XML DTDs are rejected. HTML and asset limits remain separate.
- A crawl with remaining work refreshes robots.txt when the saved policy is 24 hours old or has no retrieval timestamp. Previous policy evidence and request attempts remain available. This does not relax request pacing, Retry-After or single-origin scope. Complete runs do not automatically refresh.
- Requests use at most four verified addresses on connection failures, within the original time limit; HTTP responses are not replayed for fallback. TLS, pinning and public-address validation remain in force.
- The analysis and comparison JSON schemas are version 2. New snapshots include fetch evidence and agent-specific observations; old JSON snapshots remain readable but may lack these fields. The new status values alternate and conditional distinguish canonical preference and agent-specific restrictions from universal exclusion. Existing databases migrate on open; keep a copy before upgrading. Do not reopen an upgraded active database with an older program.
- Retrieval URLs longer than 8,192 characters are not followed. Original references are retained with a coverage limit, not truncated into another address.

See CHANGELOG.md for the change history. Multi-origin crawling and unrestricted live browser rendering are not implemented.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development and testing, [SECURITY.md](SECURITY.md) for vulnerability reporting, and [THIRD-PARTY.md](THIRD-PARTY.md) for direct dependencies.

## License

SEOSled 0.1.0 is available under the Business Source License 1.1
(BUSL-1.1). See [LICENSE](LICENSE) for the full terms.

- Individuals, including freelancers and sole proprietors, may audit projects they
  own or operate for their own account, including projects that earn revenue.
- Production use for client audits, providing access to an auditing service,
  or offering an auditing feature in a product requires a commercial license.

This version transitions to Apache-2.0 on the date specified in LICENSE.
For commercial licensing, contact the maintainer. [GitHub profile](https://github.com/deriny999)
Please keep client details private.


## Engine controls

All data paths below are user-chosen, outside the source tree. Existing crawl and report commands remain supported.

- Spider mode discovers linked pages; list mode fetches explicit entries, follows in-scope redirects and records other links without recursively spidering them. Optional resource and canonical-target discovery adds those dependencies. List mode does not discover XML sitemaps and is not evidence of whole-site coverage.
- Repeat --entry or supply --url-file (UTF-8 TXT, one URL per line, or CSV with URL/Address column). A list file is bounded to 8 MiB. The seed establishes the single origin; list mode does not automatically request the seed.
- Pages take precedence over resources among eligible tasks. --resources-first restores the old ordering. On upgrade, old profiles without an order adopt the new default unless explicitly opened with an adjusted setting.
- The discovery budget counts all task kinds. Optional --max-pages and --max-assets cap those task kinds separately. Excess unique tasks are retained in a bounded deferred queue (up to 50,000); --adjust-run-limits explicitly permits increasing --max-discovered / --max-pages / --max-assets (or removing a separate cap) and adjusting interval/lease/order with no active lease. Previously discarded or excess-over-retention discoveries remain coverage gaps. Changes are recorded; semantic scope/settings and retry budget cannot be changed to resume an existing snapshot.
- HTTP connections are reused within an entered, single-origin transport with up to four pooled connections. Each target is still validated and DNS is resolved for each logical fetch; cookies are cleared before and after requests. --fresh-connections disables reuse. Cold TCP/TLS timing samples remain distinct from reused connections.
- The CLI can reuse a complete 200 response for distinct task identities with the same validated wire target (including some page/asset or explicit-default-port aliases) for up to 30 seconds, at most 256 entries and 16 MiB of bodies/selected headers. It rejects unsuitable cache directives, cookies, incompatible body limits, changed DNS address and failures. --no-response-reuse disables this. Reused observations retain source identity/time and are excluded from network attempt timing summaries. Network attempts are logical transport calls, not an exact count of TCP connections or HTTP wire requests.
- The runner supports cooperative pause/cancel between committed tasks; interruption during an active fetch may leave a recoverable lease. --progress-json prints periodic JSON progress events to stderr. Estimated time covers the currently known queue only, not undiscovered URLs. The status command reads a database without migration; tasks uses bounded keyset pagination. The local workspace UI uses this runner.
- Audit and dashboard accept --analysis-profile quick/standard/deep. Quick calculates core link, SEO and site observations without link rank, content, markup, URL and resource analyses. Standard includes those modules except near-duplicate pair comparisons; deep is the legacy full analysis default. Skipped modules are explicitly not_run/null. These are analysis profiles, not separate HTML extraction modes.
- The bundle command calculates one analysis and writes audit.json, dashboard.html, CSV tables and a SHA-256 source manifest into a new directory. It does not overwrite an existing bundle. Resource CSV is not generated if the module was not run. The bundle is not a new crawl; reports may contain private site data.

~~~sh
python -B crawler_cli.py crawl https://example.com/ --mode list --url-file ../seosled-data/urls.txt --db ../seosled-data/list.sqlite --output ../seosled-data/list.json
python -B crawler_cli.py status --db ../seosled-data/list.sqlite
python -B crawler_cli.py tasks --db ../seosled-data/list.sqlite --kind page --limit 100
python -B crawler_cli.py bundle ../seosled-data/list.json --directory ../seosled-data/list-exports --analysis-profile standard
~~~

The SQLite schema migrates on open (back up first); repeated link container strings use a dictionary while legacy edge context remains readable. JSON report generation still materializes the full snapshot. No global response cache or cross-project data is used. No mandatory cloud, server, browser service or telemetry is required. Full snapshot streaming and unrestricted live browser rendering remain future work.


## Local workspace application — Nexus

The optional local application provides the Russian-language Nexus graphical workspace. The CLI remains supported. No external account, hosting, telemetry or cloud service is required. A new workspace is empty.

### Build and start

Use Python 3.11+ and the optional UI dependencies. Node is only needed to build the frontend, not to serve the built application.

~~~sh
python -m pip install -r requirements-ui.txt
cd ui
npm ci
npm run build
cd ..
python -m workspace_app
~~~

The application opens a local browser at 127.0.0.1:8765. Use --workspace /path/to/local-data to choose a separate directory, --port to choose another local port (or --port 0 to allocate an available loopback port), or --no-browser to print a private session URL. Default data directory follows the OS (LocalAppData on Windows, Application Support on macOS, XDG_DATA_HOME or ~/.local/share on Linux). Do not store the live workspace inside the source tree, on a network share or in a sync folder. Keep the terminal running while the application works. Closing a browser tab does not stop jobs; normal server shutdown requests a cooperative pause. A subsequent startup recovers interrupted jobs without re-running sealed snapshots. Only one workspace job worker executes at a time; inside a crawl it may use bounded concurrent HTTP/browser lanes.

### What is available

- Projects, multiple sites per project, archive/restore project, site-level defaults and separate run settings.
- Spider and explicit URL-list mode, TXT/CSV URL selection, page/resource discovery caps, request and session budgets.
- Durable queue, priority, cooperative pause/resume, operator finish with partial snapshot, live progress and estimated time for the known queue only.
- Every run has a separate SQLite crawl DB and session log. Finished snapshots are sealed in the catalog and never resumed by the app; repeat creates a new ID. Do not edit or open managed crawl DBs for writing via CLI.
- Historical JSON import (read-only observation, not resumable; selected site seed must match). Historical comparison of any two loaded same-site snapshots, versioned analysis profiles, summary, paginated task table with filters and saved observation detail, downloadable HTML/CSV/JSON.
- A generated analysis has its own source digest and version key. Reanalysis does not fetch the site again. Old results remain accessible; comparison describes observed changes, not proof of indexing or all fixes.
- Backup to ZIP with checksums and SQLite Backup API. A backup needs an idle worker; pause active crawling first. Restore into a new directory only; previously queued network work is held on restore until explicit resume. The current workspace is not overwritten. Restore local copies via Settings or from a trusted archive through CLI:

~~~sh
python -m workspace_app --restore /path/to/backup.zip --workspace /path/to/new-workspace
python -m workspace_app --workspace /path/to/new-workspace
~~~

### Nexus results workspace

- Mission Control: task counts, observed rate, known-queue ETA, recovery and rendering diagnostics.
- Site Explorer and URL Inspector: paginated URL filters, separate source/DOM evidence, bounded observed link neighborhoods, and on-demand JavaScript diagnostics.
- Issue Center: severity and workflow filters, observed findings, remediation and acceptance criteria, targeted List rechecks.
- SEO Health: measured coverage, HTTP, technical indexability, observed depth and five-state rule summaries; no synthetic health score.
- Compare Studio: selected snapshot pair, profile/coverage diagnostics, indexed URL and graph differences, and before/after finding evidence. Older comparisons can be recomputed without crawling to get the new URL index.

### Storage and security

workspace.sqlite is the catalog. Each run is under projects/<project-id>/sites/<site-id>/runs/<run-id> with crawl.sqlite, a sealed snapshot.json, optional analysis.sqlite, versioned analysis bundles and comparisons. The snapshot JSON is retained alongside the raw database for the existing analysis contract; future streaming work can remove this duplication. Artifacts are not regenerated on polling. A legacy import stores a separate read-only task index. Full result generation still requires memory proportional to the saved snapshot.

Loopback binding, exact Host/Origin validation and an ephemeral bearer token protect local API access; the token is supplied in a URL fragment and then removed from the address bar. Do not share the local session URL. No cross-origin API, CDN assets or public server mode is provided. Reports are downloads, and observations are displayed as text, never executed. Keep full reports and backups private; backups are not encrypted or signed. Only import/restore archives you trust. The workspace is not a sandbox against other processes running as the same OS user.

The workspace supports static HTML and whole-queue isolated JavaScript. The installable release archive includes the built UI; see the release instructions below. No guarantee of real search index presence or crawl completeness outside the declared scope.

### Tests

The core test suite works without UI dependencies; API tests are skipped when unavailable. To run browser integration tests, install requirements-ui.txt and requirements-render.txt, build ui/dist, and set SEO_CRAWLER_BROWSER_TESTS=1. Tests use synthetic responses and a local UI server; no customer website is required.


## Professional findings and reports

The local workspace stores the versioned findings registry in each analysis directory (findings.sqlite). Existing audit.json and observation fields are retained. Older ready analyses are not rewritten; use Recalculate without crawl to obtain the current ruleset. Catalog schema 1 migrates to schema 2. Back up first; restore accepts earlier trusted workspace archives and migrates on opening.

Each rule has a stable ID/version, severity, confidence, remediation and acceptance criterion. Results are PASS, FAIL (observed finding or review recommendation), UNKNOWN, NOT_APPLICABLE and NOT_RUN. Counts describe evaluated subjects, not a universal SEO score or proof of search indexing. Conditional issues (noindex, multiple H1, missing canonical, similar content, etc.) require intent-aware review. Near-duplicate search remains a bounded sample, not a site-wide uniqueness proof. Resource/markup analysis may be skipped by profile; zero rows does not establish PASS.

The Results screen offers a paginated registry, search by URL/target, severity/rule/result filters, task groups, evidence and workflow decisions. Groups are by rule and target or duplicate value, not proof of a shared code template. Evidence examples are bounded; the original snapshot and detailed existing modules retain their observations. An accepted/excluded finding requires a reason. Decisions are scoped to site and rule version, with an event log, and do not suppress observed facts or alter the sealed snapshot. Export files are immutable analysis artifacts: later workflow decisions are not embedded in them.

Select findings or groups to create a separate List recheck. Includes source and target URL, all observed duplicate-group members, and selected same-origin dependencies; no cross-origin expansion. Sitemap membership and global graph rules require a new Spider crawl. A list recheck cannot certify global uniqueness. Compare the recheck with its original snapshot in Comparison; the original is unchanged. Comparisons track first-detected, persists, resolved, not_rechecked and regressions when an earlier recorded failure, intervening PASS and current failure are evidenced. A missing URL is not a fix. Changed crawler agent/rendering/seed prevents negative resolution claims. Global conclusions require comparable complete coverage. Regression recognition depends on earlier stored current-version ready analyses; imported history is not assumed chronologically comparable.

Available analysis exports:
- Existing full JSON, HTML and CSV reports.
- findings.csv with observed failures and bounded evidence, developer.csv with grouped remediation and acceptance criteria.
- analysis.xlsx: summary, rule coverage, developer groups, findings; Excel's cell and row limits are disclosed or produce an unavailable status (use CSV/full snapshot).
- client.pdf, share.xlsx and share.json: aggregate-only exports with fixed rule descriptions and numeric counts. They exclude all target URLs, page text, IDs, paths and operator notes. They still disclose site-level aggregate metrics, which may be sensitive; review before sharing. They are not a cryptographic anonymization guarantee.
- PDF uses an installed Arial/DejaVu-compatible Cyrillic font; no font is redistributed. Optional export errors do not invalidate the analysis. requirements-ui.txt includes requirements-reports.txt; CLI core can operate without these dependencies.

Comparison details are indexed separately; the JSON remains the original offline result. Backups include rule indexes, comparison indexes and report artifacts. Full source snapshots and existing analysis still consume memory; the rule index itself is streamed into SQLite, and full XLSX uses write-only output. Historical comparison selects failure identities and their counterpart evidence from SQLite indexes, rather than loading both complete registries. Full source snapshots and legacy audit modules are still materialized; large snapshots require sufficient RAM and disk.


## Install the release candidate

Download the ZIP and its SHA-256 checksum from the project's Releases page. Verify the archive checksum and extract to a new directory. This archive includes source, a compiled local UI, a manifest of file hashes, and required bundled frontend license notices. It contains no databases, history, targets, browser profiles or operator settings.

Install Python 3.11+; Python 3.14 is recommended for the current development checkpoint. The published RC and internal development packages are distinct. In the extracted directory run:

~~~sh
python install_release.py
~~~

The installer verifies the release manifest (including separate application and engine versions), copies only its listed files into a new versioned app directory, creates a private venv and installs the pinned application dependencies from the public package index. Internet access is needed during installation. Node.js is **not** required to run the compiled UI. Use --destination to choose a new local installation directory. On Windows use --download-browser if no supported Chrome/Edge is installed. On macOS/Linux use --download-browser to install the full matching Playwright Chromium, including its default headless shell, if absent. On Linux system browser libraries may need to be installed by the OS administrator. No elevated permissions are requested by the installer. The installer refuses to overwrite an existing directory.

Open Start-SEOSled.cmd on Windows (or start-seosled.sh on macOS/Linux). On first use, a new default workspace is empty; if a default workspace already exists, it will be opened by the new version. For an isolated trial, explicitly select a new --workspace directory. Prefer a verified backup restored into a new directory when testing an upgrade. To use a different existing workspace, start with --workspace /path/to/data. Back up before upgrading. This is an installable ZIP/venv distribution, not a signed native installer or self-contained executable. Dev.35 preflight passed Windows AMD64/Python 3.14.7 locally and Ubuntu 22.04.5 x86-64/macOS 26 ARM64/Python 3.14.10 on hosted runners. Ubuntu 26.04.1 protected JS launch failed in the tested hosted environment. Other Linux/macOS versions and Mac Intel are not established by this evidence. Browser sandbox protections are never disabled to make a launch succeed. See docs/release-readiness-1.0.md and docs/installation-upgrade-ru-1.0.md in the repository. This checkpoint is not a published stable release.

The professional workspace has independent snapshot views, light/dark/system themes, compact/comfortable density, Ctrl/Cmd+K, collapsible navigation, configurable server-sorted URL tables, named saved views, URL/Title search, a side inspector and chart-to-filter navigation. Saved views/preferences are browser-local; a different port is a different browser origin. Graph Studio supports bounded samples of up to 100,000 recorded page tasks. Prefix mode can truncate link occurrences; opt-in full selected-population aggregation is bounded to one million matching occurrences, 15 seconds and one full-query slot. Neither mode proves unrestricted complete-site coverage.

If the chosen port is occupied, close the existing instance or use its existing browser tab. For a different workspace choose another port (or --port 0). A second process cannot own the same workspace even on a different port. An occupied port is checked before opening the workspace; the program never kills the process holding it.

The engine identity changes in 0.5. Existing sealed snapshots and ready analyses/comparisons remain readable and immutable; reanalysis and recomparison create separate current-engine artifacts. Unfinished jobs from a different engine are not automatically executed. Complete older work with the matching previous application on a restored backup copy, or explicitly start a new crawl with the previous settings. Use `python -B -m workspace_app --version` to print both identities. The command-line crawler's --version still reports the engine identity.

Maintainers: from a clean Git checkout with Python dependencies and Node 24, run:

~~~sh
python release_build.py --output ../SEOSled-0.5.0-rc.1.zip
~~~

The release builder recompiles the UI using npm ci, includes only whitelisted source and required assets/licenses, and emits commit and SHA-256. Do not distribute an entire development directory. CI checks on public standard GitHub runners use synthetic fixtures, never customer sites.

## Hybrid rendering (development)

The opt-in experimental `--rendering javascript --render-strategy adaptive` skips Chromium only when the bounded source heuristic finds no execution signal. Those pages retain source HTML with an explicit DOM-not-run status; this is not a full JavaScript audit. Full rendering remains the default JS strategy. See [Hybrid Rendering 2.0](docs/hybrid-rendering-05.md).

## Whole-queue JavaScript mode

Choose JavaScript in the crawl form, or use --rendering javascript with the crawl command. Each successfully fetched HTML page is replayed in a fresh offline Chromium context. The parent transport discovers and retrieves bounded typed same-origin dependencies; the browser has no direct network route. The initial title, headings, directives and selected content/markup observations are preserved separately, and rendered HTML is parsed with the same extractors. DOM-only links are queued; initial-only links remain separate discovery evidence. DOM coordinates refer to serialized DOM, not original source line numbers. Raw HTML bodies are not persisted.

The crawler defaults to one browser worker per invocation; experimental concurrency allows at most two isolated browser lanes. Each owns a persistent browser process, recreates contexts on every replay, and periodically recycles its process. Timeouts terminate its process tree; repeated failures open a circuit and fall back to static HTML. The source HTTP code is preserved. Rendered observations are complete, partial or fallback **within this isolated mode**. Blocked resources, JavaScript errors and exhausted replay/dependency/body budgets are recorded. Partial DOM/fallback does not prove that an element is absent or that a previous finding is resolved. The registry includes a rendering completeness rule, and reports distinguish rendering coverage.

Same-origin static assets are type/extension checked. External origins, service workers, WebSockets, POST, forms and other uncontrolled network requests are blocked. Optionally approve exact same-origin JSON GET addresses via --render-data-url or the UI; only JSON media types are replayed. Do not approve endpoints that perform changes, authentication or other actions. Arbitrary XHR/fetch and third-party CDN access are not supported. No browser clicks, scrolling, login or unrestricted live JS crawling are performed.

Per-page render deadline (--render-timeout), DOM wait (--render-wait), dependency cap (--render-max-requests), existing total request/time budget, same-origin DNS pinning, robots and host pacing all apply. Dependency reservations are recorded separately and counted in the shared invocation request budget; a lost worker can leave an unfinished reservation. Public explicitly fresh assets may be reused for a bounded interval with DNS revalidation; JSON data responses are not reused. Recovery after a partial result requires a new recheck/run; a sealed snapshot is never overwritten.

For example:

~~~sh
python -B crawler_cli.py crawl https://example.com/ --rendering javascript --render-wait 1 --max-requests 1000 --db ../seosled-data/js.sqlite --output ../seosled-data/js.json
~~~

This release candidate has been exercised with controlled synthetic fixtures and a matched-profile external diagnostic comparison with partial coverage. It is not a claim of parity with unrestricted browsers, Screaming Frog or Googlebot. Third-party resources remain blocked. Captured partial DOM and source observations do not establish complete rendering; a changed document address is not attributed to the original URL. Compare like-for-like profiles and report coverage limits. The licensing terms in LICENSE remain unchanged.

### Hybrid Engine and measured limits

Use --concurrency 2..8 for experimental static HTTP scheduling or --concurrency 2 for JavaScript (default 1). Per-origin request pacing, robots, retries, deadlines and shared request budgets remain enforced. The SQLite owner commits completions and reservations atomically; an interrupted request may need to be sent again if its response was never committed. Concurrency is part of a run's frozen profile: select it when starting a new run, not while resuming an old one.

Controlled acceptance exercised the crawler up to 100,000 synthetic page URLs with SQLite in memory, full offline deep analysis and professional export at 100,000 URLs, and durable disk crawl plus real process-crash recovery at 10,000 URLs. The 100,000-page offline analysis peaked at approximately 1.55 GiB process RSS and required about 3.19 GiB of workspace storage on its fixture. These are measured fixture results, not resource ceilings or live-site speed promises. Durable 100,000-page ingestion and unrestricted JS coverage are not certified. SQLite is the only mandatory store; no DuckDB, Polars, Rust extension or cloud service is needed.

### Upgrade and rollback

Create a verified workspace ZIP while the worker is idle. Install into a new app directory; restore the backup into a separate workspace and test there. Older sealed snapshots and ready artifacts stay immutable; recalculate analysis or comparison when you need current-version features. A paused crawl can resume with its original semantic profile only when its engine identity matches the running application. Across different engines, unfinished work is preserved but blocked from continuation/finish in the new engine. Queued analyses/comparisons of the older engine are preserved and not automatically executed; enqueue current-engine calculations explicitly. Reconciliation of abandoned running jobs follows normal recovery; an already published valid snapshot can be sealed without network requests. Newer schema structures may be created on writable open. Never use an older executable to write a workspace that a newer version has migrated. Roll back by selecting the old application and the original untouched data or restoring the pre-upgrade backup to a new directory. An imported snapshot is historical and cannot be resumed.

### Endpoint timeout isolation (0.2.0-rc.2)

The configured request deadline applies to DNS, connection, response and body together. The connection phase may use a smaller timeout; the HTTP read wait is no longer silently capped at five seconds by the workspace/CLI. Transport failures retain their observed phase separately from the HTTP status. A response-header wait or local read timeout on an ordinary URL uses its bounded per-URL retries, not the host-wide network recovery circuit. A robots.txt failure remains fail-closed. Genuine pre-response connection/DNS failures can still activate bounded recovery; receiving an HTTP 429/503 still honors the origin-wide Retry-After. After at most two consecutive sitemap claims, other ready work gets a turn. An old paused crawl retains its recorded cooldown and attempt history; when its next probe reports an endpoint-local timeout, the recovery circuit closes without losing the queue. A response wait does not prove a healthy origin, and a missing response is never reported as HTTP 404. The workspace shows the last observed transport failure and control URL when available.

### Large static documents (0.6 development)

Use the static crawl form's document limit (2, 4, or 8 MiB) or CLI `--document-limit-mib 8` on a new crawl. Default is 2 MiB; larger values permit only static rendering and at most two concurrent lanes. The separate page response wire/decompressed-body and decoded HTML character limits change; robots, resource, sitemap and Chromium limits do not. Existing runs retain their original profile.

### Explicit typed JS dependencies (0.6 development)

For an authorized public same-origin JS file requested via fetch/XHR GET, the experimental UI field or repeatable CLI `--render-script-data-url` approves an exact .js/.mjs URL, distinct from JSON approvals. The default list is empty. Robots, request budgets and browser isolation remain enforced. Changing the list requires a new crawl. See [typed-script-replay-06.md](docs/typed-script-replay-06.md).

The dev.8 real JavaScript matrix and separate inline-frame / declared PNG icon evidence are documented in [real-js-matrix-06.md](docs/real-js-matrix-06.md).

The dev.9 typed SVG dependency approvals and endpoint-local failure isolation are documented in [svg-dependencies-06.md](docs/svg-dependencies-06.md). Existing opt-in public response caching is measured separately, not relaxed.
