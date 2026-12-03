# P2 — GOV.UK real-site bounded pilot

Date: 2026-12-03. Application dev.27, crawl engine dev.26. The accepted
main merge 47f124030d45c365cdda5fb26172ba8134493781 and tested dev.27
source e7a82278e875270f36dfd705882ff98a44cf63b7 have the same Git tree
d28106b75dbb4e5e1e2d3a598bf0b94a596974e0. No production code, runtime
dependencies, operator workspace or release change.

## Target and scope

The operator requested genuinely complex public sites and accepted
P2/P3/P4 gate ordering. Select the live GOV.UK editorial/service CMS
as the first explicitly crawl-permitted representative target:
https://www.gov.uk/help/reuse-govuk-content (scraping permitted subject
to robots.txt, rate limiting and reuse licence). The collection uses
the actual HTML, not the Content API or a search-engine excerpt.
https://www.gov.uk/robots.txt was fetched with the stated SEO crawler
token. The eight public document URLs span browse, subject categories,
guidance, step-by-step service, department and service information.
No login, form submission, search, assets, external origin, or
automatic redirects; no retry or access-control workaround.

One lane, 2.5 seconds minimum gap after the preceding response, 8-second
HTTP timeout, 75-second collection budget, 2 MiB response and 16 MiB
corpus limit; explicit Protego robots policy, stop on a rate/access/outage
response. The pilot captured robots and eight page responses in 21.381 s,
518,958 total bytes, no rate halt or robots-blocked selected page.
Seven HTTP 200 HTML responses and one 301 (government/publications).
The redirect destination was not fetched. Raw responses remain in the
local fixture directory; no raw HTML, local paths or operator data in Git.

## Evidence

- Python 3.14.7; Scrapy 2.20.0 / lxml 6.1.0; production parser and independent
  Scrapy/lxml projections of identical captured responses.
- All eight robots decisions agree (eight permitted). Eight HTTP statuses,
  seven each of first Title, Description, H1, HTML canonical, meta robots,
  X-Robots-Tag and one applicable redirect target agree: 51 first-value
  comparisons. Seven first HTTP-canonical comparisons unavailable;
  non-applicable fields and empty values remain separate.
- Seven full-value metadata families on seven HTML responses: 49/49 agree,
  including any jointly empty arrays (not proof of a positive directive).
  No comparable discrepancies. The 301 is compared directly, not scheduled
  for List replay because its destination was deliberately not captured.
- Initial native List replay saved 7/7 HTML tasks and exactly eight fixture
  requests including robots. The strengthened adapter verified the same
  sealed corpus and independently compared the persisted report: 49/49
  full-value families, 49 comparable first-value checks, 594/594 same-origin
  anchor occurrences, exact occurrence multisets on 7/7 pages, 8 fixture
  invocations, zero live replay requests. SQLite quick_check = ok and
  foreign_key_check = zero.
- Manifest SHA-256:
  5717d26d27de34eff8d1616bf876e78d10412f545647e6800ae010c159d0111a.
- Four offline adapter contracts passed: robots exclusion + complete replay,
  429 stop without retry, tampered body rejection and out-of-scope manifest
  rejection. The initial local live collector was used for acquisition;
  the committed strengthened collector was verified with mock transport
  and its replay path on those actual captured bytes, without repeating
  the live requests. No unrestricted JS, complete site graph, index status
  or whole-site accuracy claim.

## Reproduce

Install the existing optional independent research dependencies (Scrapy,
lxml, Protego, HTTPX) in a separate environment. Use a new private fixture
directory, never a user's active crawl. The research adapter has no live
default:

```text
python -B experiments/govuk_p2_pilot.py collect --live --root <new-private-capture>
python -B experiments/govuk_p2_pilot.py replay --root <private-capture> --output <new-private-replay>
python -B -m unittest -v test_govuk_p2_pilot
```

The live command requires a fresh robots and public policy review.
Future representative collections need a reviewed sitemap/sample inventory
and documented strata, conservative bounded requests and a separately
sealed corpus. A seven-HTML-page pilot does not close P2. Expand the
editorial CMS sample before proceeding to remaining representative
commerce and JS gates; keep P3/P4 open.
