# Independent crawler comparison — preparation

Status: offline comparator and public static sample prepared; no independent crawl has been performed by this checkpoint. Do not close roadmap P1/P2 on the basis of synthetic comparison tests.

## Scope and collection protocol

- The fixed 24-URL List sample in experiments/public_static_sample.txt includes public crawler-test.com HTML, canonical, robots, status-code, redirect, encoding and dynamic-markup test cases. It is not a full site audit and does not represent ordinary commercial sites.
- Execute only after the durable scale pipeline has finished, so external requests and other crawl processes do not contaminate the scale measurements. The SEOSled reference is explicitly opt-in: `python -B experiments/public_static_reference.py --live --output /new/local/reference`. It records the actual profile, fixed user agent, 1.25-second pacing, bounded 80-request/180-second run, response evidence and hashes. Stop on 429/503; incomplete acquisition is not acceptance.
- Use the installed Screaming Frog SEO Spider 23.0 as the independent comparator. Verify legitimate license/feature availability; do not bypass license restrictions. A GUI export is an alternative if supported CLI automation is unavailable.
- Configure a separate saved profile in the UI: HTML/source rendering, same user agent (`SeoAuditCrawler/1.0-evaluation`), one crawler thread with conservative pacing, respect robots.txt, List scope, no external resource crawling, no optional APIs, no sitemap discovery, no unbounded redirects or follow-on crawling. Verify the actual settings and save the profile and collection timestamps locally; if settings differ, explicitly record differences. Do not overwrite the operator's usual config or existing crawls.
- The official CLI can use `--crawl-list`, `--config`, `--headless`, `--output-folder`, and `--export-tabs "Internal:All"` when available. Verify actual supported arguments in the installed CLI before execution. See https://www.screamingfrog.co.uk/seo-spider/user-guide/general/ and https://www.screamingfrog.co.uk/seo-spider/user-guide/tabs/.
- Export the complete Internal:All CSV in UTF-8, not a filtered subset. Optional complete All Inlinks CSV for hyperlink pairs; verify it contains the applicable source/destination columns and collection scope. Metadata and redirect fields absent from the export will be marked unavailable, not blank matches. If necessary obtain additional tab exports for fields not present in Internal:All; those require a documented verified join, not guesses.
- Preserve raw independent CSV and collection config, and frozen SEOSled snapshot in a separate local directory.

## Offline comparison

```sh
python -B experiments/compare_external.py --snapshot /local/reference/snapshot.json --internal /local/internal_all.csv --sample experiments/public_static_sample.txt --output /local/comparison.json
```

Optionally provide `--inlinks /local/all_inlinks.csv` only with a verified full applicable export. The comparator does not invoke either crawler, mutate a snapshot, write to user workspace, or decide the live-site ground truth. It refuses a JavaScript snapshot for a source-only comparison, limits the declared sample to 5,000 unique URLs on one origin, uses conservative URL normalization, excludes duplicate/ambiguous rows, and records input SHA-256s. Distinct default ports, path case and query ordering remain distinct. It reports sample membership and field-specific match/different/unavailable/not-applicable counts. Compare HTTP, first extracted Title/Description/H1, separate HTML and HTTP canonical targets, first generic meta robots and header text, and redirect target where available. Whitespace is collapsed for text values; a blank external first field cannot distinguish a missing tag from an empty tag. Scoped directives and invalid/inapplicable canonical declarations need manual review. Never equate raw robots text with final indexability.

For stratified comparison, optionally pass --strata /local/strata.csv with exactly one Address,Stratum row per requested URL. Labels are operator-defined; at most 100 strata, no duplicate or missing URLs. Results report requested/shared/ambiguous/missing populations, comparable HTML counts and per-field states within each stratum. The default snapshot/CSV size budget remains 128 MiB per file; explicit --input-limit-mib 256 or 512 allows larger local inputs at additional RAM cost. No claim of acceptance at those maximum byte limits.

Optional link comparison compares observed unique source-target hyperlink pairs only in the shared requested sample; it is not a link-count or completeness verdict. Differences are investigation candidates, not confirmed crawler errors. Depth, full-site sitemap coverage, all metadata occurrences, agent-scoped directives and JavaScript behavior need separate matched tests.

## Verification

Five offline regression tests pass, covering matched/mismatched fields, missing and unobserved values, duplicate URL identities, explicit source rendering, canonical/robots applicability, UTF-8 BOM, quoted multiline CSV, malformed or missing headers and sample scope. Static reference profile and all 24 sample URL identities validated without network. Independent live execution and accuracy triage remain open. Raw captures and client data must stay outside Git.

## Local CLI preflight (2026-11-30)

Installed Windows SEO Spider 23.0 CLI --help returned exit 0 and listed --crawl-list, --config, --headless, --output-folder, --export-tabs, --bulk-export and --project-name. No existing .seospiderconfig was found in the checked user configuration, Documents or Desktop locations (bounded directory search). This neither proves a missing licence nor confirms that headless crawling is licensed. No licence key or private configuration contents were read. Official configuration instructions distinguish request UA and robots UA; match both explicitly where supported. A separately saved known configuration is required before launching the independent crawl; never rely on the unknown existing defaults.

## SEOSled reference acquisition (2026-11-30)

The fixed 24-URL public sample was collected with the installed release's source-equivalent 0.5.0-rc.1 engine: 30.594 s, 25 network attempts including robots.txt, 15 HTTP 200, 3 HTTP 404, 1 HTTP 410, 2 HTTP 301, 2 HTTP 302, 1 HTTP 308. No rate/outage stop or request/time-budget stop. Snapshot SHA-256: 0e439a267255268e8fbc87023800b27b78e1acf8a988f1f9d8cb607a73903eef. This is only the SEOSled reference, not an independent comparison. Raw captures stay local. Repeat the reference if the external collection is not sufficiently contemporaneous to attribute discrepancies; use matched profiles and account for remote content changes.


## Large comparator checkpoint (2026-12-01)

Offline tooling only; no runtime/engine version change. See [external-scale-1.0.md](external-scale-1.0.md). The explicit 5,000-URL ceiling, input bounds, complete stratum declaration and distinct missing/ambiguous states are tested. A known-answer 5,000-row synthetic fixture and a 1,195-URL saved public catalog replay with dev.10 both pass the actual CSV CLI. Neither is a new live Screaming Frog execution. The production-site and independent Screaming Frog gates remain open.
