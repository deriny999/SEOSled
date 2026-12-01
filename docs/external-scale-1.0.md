# P2 large external comparison - offline tooling acceptance

2026-12-01. Dev.10 PR #23 integrated at 40c06ce7ddc6a5ea3f8420704195f38e30d7ecbe after Windows/Linux CI 46644767500 and 46647637228 and verified installed acceptance. This checkpoint changes experiments/tests/docs only. No new runtime behavior, no production release or data migration.

## Contract

- Explicit static/source CSV comparison accepts 1..5000 unique same-origin URLs; URL normalization and non-equivalent query ordering remain unchanged.
- Optional Address,Stratum CSV must map every declared URL exactly once, with no extra or duplicate URLs, at most 100 nonempty labels of at most 120 characters. Per-stratum population and per-field counts reconcile with the global results; missing/ambiguous observations remain distinct.
- Default snapshot/CSV size bound stays 128 MiB per file. Explicit 256 or 512 MiB options are available for local files; these larger byte-limit choices are not measured maximum-size acceptance or a RAM guarantee. No network calls.
- Original first-value and link-pair semantics remain unchanged. Full discovery/depth/sitemap and occurrence parity are separate tests. Existing programmatic same-response comparison for larger fixtures remains supported.
- Four added regression tests; 16 focused and related tests passed.

## Known-answer comparator fixture

Actual CSV CLI, 5000 synthetic URLs in 16 language/template strata. 4800 shared, 50 only SEOSled, 50 only external, 50 ambiguous, 50 neither. 4600 shared HTML. All global/per-stratum state counts match the independently constructed oracle, including 50 HTTP disagreements and 50 title disagreements, unavailable observations, and 50 matched redirect targets. 96050 local link rows, 94000 external link rows; 88250 matching comparable pairs, 50 only on each side, all exact against oracle. This is comparator acceptance, not a network crawl.

Input snapshot 23861985 bytes. CLI plus output/hash verification 5.577 s. Result SHA-256 5c47bd2284d481c84acbb06a03d6bb94b8ce997027f584266b14fdc787b2e589. Timing is descriptive on the local machine, not a production performance claim.

## Real saved catalog, current engine

Same previously sealed Books to Scrape corpus, 1195 HTML pages and robots.txt. Manifest SHA-256 722f10c870ee90a1c407d06b3babae29601b419e11f0c54be1b6516058699d4b; each body hash verified by the actual production Spider replay. Dev.10 processes the full saved population in a separate durable SQLite database, quick_check ok; no live requests. All 1195 URL identities, statuses, robots decisions, full metadata lists and H2/image/missing-alt counts match the independent Scrapy/lxml observations. 33256 matching link occurrences, 22690 matching unique pairs, maximum depth 50, no depth mismatches. No stop reason. Replay plus analysis/comparison 128.75 s (not competitive live throughput).

Adapt the original independent Scrapy rows and links to the CSV input format without fabricating blanks in comparable fields. This is NOT a Screaming Frog export. The actual large CSV CLI confirms 1195/1195 matching URL/status and all eight applicable first-field families (HTTP status included), zero differences, all 22690 link pairs match. Three declared URL-path strata: catalog listing 52, categories/category pagination 143, product 1000. Redirect target is not applicable on all 1195.

Snapshot SHA-256 a29d431307b24db36954318ad58618851209a939d014df615435866927aa52f1. CSV result SHA-256 6621c440c93d527055faa61cc502860b12cfab94c08f9a0181cbb6c67a34f8ec. CLI plus output/hash verification 2.431 s. Inputs/results remain outside Git.

## Reproduction

1. Run experiments/large_public_catalog.py replay --root /local/sealed-catalog --output /new/local/replay against the pinned saved corpus.
2. Run experiments/external_scale_acceptance.py --output /new/local/acceptance --catalog-manifest /local/sealed-catalog/independent.json --catalog-snapshot /new/local/replay/snapshot.json. Omit both catalog arguments for the synthetic oracle only.

## Open gate

This closes the comparator's 5000-URL capacity preparation, not P2. No explicitly authorized large production domains or verified comparable actual Screaming Frog exports are currently documented. Do not conduct unapproved mass crawling, equate Scrapy adapters with Screaming Frog, or substitute synthetic/archive results for representative production-site/JS validation. Keep all actual customer targets and evidence local. P3 and stable 1.0 remain gated.
