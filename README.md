# SEOSled

SEOSled is a command-line crawler for technical SEO audits. It saves HTTP observations in SQLite, tracks where links were found, and builds reports you can compare between runs.

The first standalone release is 0.1.0. The current development CLI identifies itself as 0.2.0-dev.2.

SEOSled contains program code and synthetic fixtures only. There are no preconfigured customer sites, prior crawl results, credentials, or dependencies on the maintainer's hosting. Operators choose their own target and local data directory; no account or service on the maintainer's infrastructure is required.

## What it does

- Resumes interrupted crawls and records DNS, TCP, TLS, response and body timings.
- Checks redirects, broken links, XML sitemaps, canonical URLs, robots directives, hreflang, JSON-LD syntax and page metadata.
- Groups broken links and links to redirects by HTML location, with affected pages and source coordinates.
- Measures the status and size of same-origin CSS, scripts, images and fonts. Image dimensions are available for supported formats.
- Compares initial HTML with the DOM produced by an isolated Chromium session. Links introduced by JavaScript can be imported into a later crawl.
- Exports JSON, CSV and a standalone HTML dashboard. It also summarizes existing Lighthouse JSON and runs a limited set of DOM accessibility checks.

## Quick start

Use Python 3.10 or later. From this repository’s root, install the dependencies and run the offline demo.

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

See CHANGELOG.md for the change history. Multi-origin crawling, independently capped page/resource budgets, a project workspace and GUI are not yet implemented.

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


## Engine controls (development build)

All data paths below are user-chosen, outside the source tree. Existing crawl and report commands remain supported.

- Spider mode discovers linked pages; list mode fetches explicit entries, follows in-scope redirects and records other links without recursively spidering them. Optional resource and canonical-target discovery adds those dependencies. List mode does not discover XML sitemaps and is not evidence of whole-site coverage.
- Repeat --entry or supply --url-file (UTF-8 TXT, one URL per line, or CSV with URL/Address column). A list file is bounded to 8 MiB. The seed establishes the single origin; list mode does not automatically request the seed.
- Pages take precedence over resources among eligible tasks. --resources-first restores the old ordering. On upgrade, old profiles without an order adopt the new default unless explicitly opened with an adjusted setting.
- The discovery budget counts all task kinds. Excess unique tasks are retained in a bounded deferred queue (up to 50,000); --adjust-run-limits explicitly permits increasing --max-discovered and adjusting interval/lease/order with no active lease. Previously discarded or excess-over-retention discoveries remain coverage gaps. Changes are recorded; semantic scope/settings and retry budget cannot be changed to resume an existing snapshot.
- HTTP connections are reused within an entered, single-origin transport with up to four pooled connections. Each target is still validated and DNS is resolved for each logical fetch; cookies are cleared before and after requests. --fresh-connections disables reuse. Cold TCP/TLS timing samples remain distinct from reused connections.
- The CLI can reuse a complete 200 response for distinct task identities with the same validated wire target (including some page/asset or explicit-default-port aliases) for up to 30 seconds, at most 256 entries and 16 MiB of bodies/selected headers. It rejects unsuitable cache directives, cookies, incompatible body limits, changed DNS address and failures. --no-response-reuse disables this. Reused observations retain source identity/time and are excluded from network attempt timing summaries. Network attempts are logical transport calls, not an exact count of TCP connections or HTTP wire requests.
- The runner supports cooperative pause/cancel between committed tasks; interruption during an active fetch may leave a recoverable lease. --progress-json prints periodic JSON progress events to stderr. Estimated time covers the currently known queue only, not undiscovered URLs. The status command reads a database without migration; tasks uses bounded keyset pagination. No GUI yet.
- Audit and dashboard accept --analysis-profile quick/standard/deep. Quick calculates core link, SEO and site observations without link rank, content, markup, URL and resource analyses. Standard includes those modules except near-duplicate pair comparisons; deep is the legacy full analysis default. Skipped modules are explicitly not_run/null. These are analysis profiles, not separate HTML extraction modes.
- The bundle command calculates one analysis and writes audit.json, dashboard.html, CSV tables and a SHA-256 source manifest into a new directory. It does not overwrite an existing bundle. Resource CSV is not generated if the module was not run. The bundle is not a new crawl; reports may contain private site data.

~~~sh
python -B crawler_cli.py crawl https://example.com/ --mode list --url-file ../seosled-data/urls.txt --db ../seosled-data/list.sqlite --output ../seosled-data/list.json
python -B crawler_cli.py status --db ../seosled-data/list.sqlite
python -B crawler_cli.py tasks --db ../seosled-data/list.sqlite --kind page --limit 100
python -B crawler_cli.py bundle ../seosled-data/list.json --directory ../seosled-data/list-exports --analysis-profile standard
~~~

The SQLite schema migrates on open (back up first); repeated link container strings use a dictionary while legacy edge context remains readable. JSON report generation still materializes the full snapshot. No global response cache or cross-project data is used. No mandatory cloud, server, browser service or telemetry is required. Full-site browser crawling, independent task-kind budgets, a durable multi-project scheduler, persistent analysis versions, and installer remain future work.
