# P2 real production targets - preflight and OWID source checkpoint

Date: 2026-12-05. Engine 0.6.0-dev.28. No runtime or installation change.

## Live candidate decisions

One honest SeoAuditCrawler identity, no redirect following, retries, credentials,
external resources or access-policy bypass. Minimum five-second spacing between
successful responses on each origin. Fixed scope, no recursive expansion.

| Candidate | Observed result | Decision |
| --- | --- | --- |
| GPO Bookstore | robots.txt HTTP 403; no catalog requests | Stop; do not bypass |
| USGS Store | robots.txt HTTP 200; native and Protego agree that the base listing and selected product are allowed but selected filter query is disallowed | Stop the original fixed preflight; no catalog requests; not accepted as representative filtered commerce |
| Our World in Data | robots.txt and all three planned HTML documents HTTP 200; native and Protego agree on allowed scope | Source-only pilot accepted |

## OWID source replay

Two Grapher routes and one editorial topic page. Four live requests including
robots; 3 HTML responses, 404875 HTML bytes. Sealed bodies and manifest kept
locally; replay makes zero network requests. Capture manifest SHA-256:
2286934112939c2d8cfd734c1ac338f6b4e51df230e961f2ea211a9575399087.

Independent Scrapy/lxml vs actual Dev.28 direct and durable List observations:
21/21 metadata-family checks on each path, 24/24 applicable first-field/status
checks on each path, 213/213 internal link occurrences (all three per-page
multisets equal). Four fixture attempts, three saved HTML pages; SQLite
quick_check ok, zero foreign key errors and no halt. Identical summary SHA-256
on Python 3.11.9 and 3.14.7:
e04902be57b008bae8a59f69f65d82277d28924a7a125643b2eec165e7691ea4.

Independent source dependency inventory: 30 declared script/link occurrences,
23 same-origin and seven cross-origin. The two Grapher pages explicitly preload
data and metadata on api.ourworldindata.org; all three declare an external
Cloudflare Insights script. These are declarations, not runtime requests.
No JS assets/data fetched or executed in this checkpoint. No claim of complete
DOM, data rendering, third-party authorization or runtime accuracy. The
observed dependencies explain why scaling a same-origin-only browser test would
not establish the complete chart-rendering gate.

Offline reproduction (private input only):
`python -m experiments.owid_source_pilot --root <sealed-owid-directory> --output <new-review-directory>`.

## Disposition

Positive public HTTP Link alternate feature review integrated in PR #79 at
459de1a. P2 remains open: representative authorized real commerce and complete
JS comparisons. Next: find a suitable allowed commerce scope, and separately
review each required JS dependency origin/permission and exact bounded fixture
scope before a browser pilot. Do not relax production origin/security policy
to obtain a complete label. Raw captures and local preflight scripts are not
included in the repository.
