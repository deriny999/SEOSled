# SEOSled

SEOSled is a command-line crawler for technical SEO audits. It saves HTTP observations in SQLite, tracks where links were found, and builds reports you can compare between runs.

The first standalone version is 0.1.0.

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

Replace the example URL with a public site you intend to audit. The database holds the queue and observations for this run.

~~~sh
python -B crawler_cli.py crawl https://example.com/ --resources --interval 2 --db runs/site.sqlite --output runs/site.json
python -B crawler_cli.py audit runs/site.json --output runs/audit.json
python -B crawler_cli.py dashboard runs/site.json --output runs/dashboard.html
python -B crawler_cli.py export runs/site.json --table link-issues --output runs/link-issues.csv
python -B crawler_cli.py export runs/site.json --table resources --output runs/resources.csv
~~~

Run the crawl command again with the same database and settings to continue a bounded or interrupted run. For a separate snapshot, use a new database and compare the exported JSON.

~~~sh
python -B crawler_cli.py compare runs/site-before.json runs/site-after.json --output runs/changes.json
~~~

## Browser mode

~~~sh
python -m pip install -r requirements-render.txt
python -m playwright install chromium
python -B crawler_cli.py render https://example.com/ --mode browser --accessibility --url / --output runs/dom.json
python -B crawler_cli.py lighthouse runs/lighthouse.json --output runs/lighthouse-summary.json
~~~

The browser session replays eligible same-origin resources within request and time limits. The report marks partial coverage and records blocked requests. The Lighthouse command reads a report produced by an existing Lighthouse run.

## Scope and data

SEOSled crawls public HTTP(S) URLs on the starting origin and follows robots.txt. External links are recorded as observations. Keep crawl databases and reports in a local output directory. These files can contain URLs, query parameters and content from the audited site.

Audit findings describe observed responses and markup. Search engine indexing and accessibility conformance require separate evidence.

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
