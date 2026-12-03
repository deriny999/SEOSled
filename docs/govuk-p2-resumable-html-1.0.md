# GOV.UK P2 — resumable real HTML collection

2026-12-03. Application dev.27, engine dev.26 unchanged. PR #60 merged at
77e9300d935a52ce4010c5605e461eb7bc3e80f0; exact-head Windows/Linux
CI 47090327405 and integrated main CI 47112899954 passed. Research-only
checkpoint, not a production feature or release.

## Protocol

Use the accepted fixed 1000-URL candidate manifest (SHA-256
ba92510153f2194a5436e39a6588e5b5b213dcd9a40449e8fc5a26e16cb0b011).
Recheck manifest identity, unique URL population, all 12 approved template
quotas, and scope before collection. Round-robin across template groups,
preserving the chosen order within each. Fresh robots per batch; independent
Protego and native robots decisions must agree. GOV.UK's public reuse
policy permits scraping subject to robots.txt and rate limiting.

One lane, minimum 2.5 seconds after each response, explicit public SEO
crawler UA, verified TLS, no redirects, retries, cookies, external URLs,
assets or interaction. 8-second HTTP timeout, 240-second batch budget,
maximum 60 candidates per invocation, 2 MiB response and 1 GiB cumulative
body budget. Stop on rate/access/outage responses or Retry-After.
Private SQLite ledger (FULL synchronous) records candidate identity,
fresh robots bytes/hash, batch state, attempted URLs, complete response
bodies/headers/status and SHA-256. A completed batch can resume without
requesting its URLs again. Exclusive collector lock and prior
halt/interruption guard deliberately require review rather than silently
retrying an uncertain request. No unattended collector remains running.

Offline replay verifies identity, hashes, robots, request accounting and
integrity, compares direct source observations, then independently compares
the saved production List/SQLite report. Use each batch's own robots
response. Redirects and HTTP errors are directly compared and not followed;
only observed HTML 200 is replayed into the durable List scheduler.
Verify exact same-origin link occurrence multisets, not only counts.
Extended independent lxml text/content projection is restricted to
strictly decoded explicitly declared UTF-8 HTML.

## Actual checkpoint: 60/1000 candidates

- Batch 1: 24 page responses plus robots; 71.247 seconds; no halt.
- Batch 2: 36 new page responses plus fresh robots; 103.935 seconds;
  no halt. No repeated page acquisition. Both batches are done.
- 60 distinct actual HTTP 200 HTML responses, five from each of the
  12 declared template groups; 4,694,419 total HTML bytes; 62 live requests
  including the two robots requests.
- Native source vs Scrapy/lxml: 420/420 applicable first-value comparisons
  (HTTP status, title, description, H1, HTML canonical, meta robots,
  X-Robots-Tag), 420/420 full-value metadata-family comparisons. Stored
  report independently matches the same denominators. Sixty first HTTP
  canonical comparisons unavailable, sixty redirect fields not applicable;
  jointly empty lists are not proof of positive directives.
- Stored content: 360/360 H2 count, image count, missing-alt count,
  word count, text source and text SHA-256 comparisons on 60 UTF-8 pages.
- Exact same-origin link occurrence multiset matched on all 60 pages:
  4484/4484 occurrences. All 60 HTML tasks saved; 62 fixture invocations
  including robots. Zero live requests during offline replay.
- No compared differences. Ledger and both replay databases pass SQLite
  quick_check and foreign_key_check. Local capture ledger SHA-256:
  b61b340c52efc67634fc3cce1cfca9f24d13b6ad76b8e9d6d7c9051e58b9ecd5.
  Aggregate replay summary SHA-256:
  5ee45b6467d8e941381f08c79a57d0923518638109504a64fb9d7977d703ce3a.
- Python 3.14.7, Scrapy 2.20.0, lxml 6.1.0, HTTPX 0.27.2.
  All 14 combined offline GOV.UK tests pass, including seven new batch
  contracts: manifest/strata, two-batch resume, robots/rate halt,
  redirect/error accounting, tamper rejection, interrupted attempt and
  exclusive lock. First actual replay of 24 and cumulative replay of 60
  both completed successfully.

## Reproduce / continue

Use an isolated research environment and a private root, not an operator
crawl. The candidate manifest is the previous accepted offline inventory
result. Explicit live flag is required. Never run multiple collectors
against the ledger or bypass the pacing, policy or halt guard.

```text
python -B experiments/govuk_p2_batch.py collect --live --root <private-ledger-dir> --candidates <private-candidates.json> --sha256 ba92510153f2194a5436e39a6588e5b5b213dcd9a40449e8fc5a26e16cb0b011 --limit 60
python -B experiments/govuk_p2_batch.py replay --root <private-ledger-dir> --candidates <private-candidates.json> --sha256 ba92510153f2194a5436e39a6588e5b5b213dcd9a40449e8fc5a26e16cb0b011 --output <new-private-review-dir>
python -B -m unittest -v test_govuk_p2_pilot test_govuk_sitemap_inventory test_govuk_p2_batch
```

940 candidates remain. Continue bounded batches from the same ledger, then
reconcile final template coverage and investigate any discrepancies. JS
comparison, representative commerce and remaining P2 gates stay open.
This is source/List evidence, not proof of complete website discovery,
rendered DOM or search index status. Raw addresses, bodies, detailed
receipts and databases remain private. No production code, runtime
dependencies, operator installation or public release change.
