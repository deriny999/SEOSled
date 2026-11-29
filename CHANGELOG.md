# Changelog

## Unreleased — engine optimization (0.2.0-dev.2)

- Reuse validated single-origin HTTP connections and bounded same-wire response evidence; preserve cookie isolation, DNS revalidation, absolute deadlines and source provenance.
- Prioritize pages over resources; batch discovery and edge writes, intern repeated link-container strings, and parse successful documents outside the write transaction.
- Preserve bounded deferred discoveries and explicitly allow safe operational setting changes while retaining coverage gaps and profile revisions.
- Add spider/list modes, TXT/CSV URL imports, lightweight read-only progress and paginated tasks, and a cooperative runner service.
- Add quick/standard/deep analysis profiles with explicit skipped modules and a single-analysis JSON/HTML/CSV bundle with source manifest.
- Add engine regression tests. Existing crawl databases migrate forward; legacy reports remain readable. Back up before upgrading. No release or license change.

## Unreleased — reliability package (0.2.0-dev)

- Replace REP wildcard regex backtracking with deterministic literal matching.
- Refresh stale or untimestamped robots policies before resuming pending requests; preserve policy history, attempts, redirect guards and Retry-After.
- Distinguish final HTTP observations, incomplete bodies and parsed HTML; compare terminal HTTP failures and observed bot-specific noindex.
- Parse separate scoped X-Robots-Tag fields and HTTP Link canonical; preserve ignored body canonical evidence and report target conflicts.
- Separate 404, 410, access/rate-limit, other client, server and network link findings in JSON, HTML and CSV.
- Support independent bounded Sitemap XML parsing, gzip, diagnostics, optional standard sitemap probing and explicit same-origin sitemap and canonical-target discovery.
- Recognize HTML BOM, HTTP charset and early meta charset; prefer first duplicate attributes in the link parser.
- Use a linear-space dot-segment resolver and reject oversized retrieval URLs without rewriting them.
- Try up to four validated addresses on pre-response connection failure; no replay after an HTTP response.
- Keep source separate from operator data and private research; fix optional-browser test isolation and add reliability regressions.

Migration: existing crawl databases gain robots policy history and default discovery settings on open. JSON analysis/comparison schema is 2. Legacy snapshots cannot establish facts they did not collect. Backup before upgrading. No license change.

## 0.1.0

First standalone CLI crawler release.
