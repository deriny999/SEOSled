# P2 — portable acceptance of the sealed commerce corpus

**Follow-up:** the full sealed source and durable acceptance was executed successfully. See [verified full results](vendure-scale-acceptance-1.0.md). The earlier blockers below are historical; hydrated JS remains open.

2026-12-01. Runtime 0.6.0-dev.12. Integrated base fc2720dcc50cbaa14bb80f52e1a52f08b4b9febe (PR #31, Windows/Linux CI 46706354928). Experiment-only follow-up; no production parser, scheduler, network security, application version or dependencies changed.

## Complete local runner

The 2274-response corpus is already collected and sealed. A prior remote transfer and on-host execution attempt were rejected. The corpus must be processed on a host with authorized access to the original files, without retrying blocked operations or transferring the raw corpus. No collection is needed.

`experiments/vendure_local_acceptance.py` accepts the exact known pilot or scale manifest, independently validates every saved body identity, size and SHA-256, exact URL uniqueness, status, page count, total bytes, strata and the two labeled missing-product controls. Then runs the existing independent source comparator and durable List scheduler/audit in separate child processes. It checks both summary identities, coverage, first-value denominators, complete-value counts, link occurrence and pair discrepancies, SQLite integrity and foreign keys, rule totals and labeled controls. Inconsistent results raise an error; legitimate unavailable fields are not treated as matches. A real difference yields `review_required`, not a fabricated pass. Output must be a new directory separate from source and input; raw evidence and logs remain local. Only aggregate receipt is intended for review outside that host.

Use the reviewed source checkout and an isolated Python 3.11+ virtual environment with the normal project requirements and Scrapy 2.20.0. On the authorized Ubuntu terminal, from the directory containing the already captured `capture-scale-1` directory:

```sh
LAB="$(pwd)"
python3 -m venv "$LAB/acceptance-reference-venv"
"$LAB/acceptance-reference-venv/bin/python" -m pip install -r /path/to/reviewed/SEOSled/requirements.txt scrapy==2.20.0
"$LAB/acceptance-reference-venv/bin/python" -B /path/to/reviewed/SEOSled/experiments/vendure_local_acceptance.py --case scale --corpus "$LAB/capture-scale-1" --output "$LAB/acceptance-scale-dev12"
```

Review the resulting `receipt.json`. For an interrupted or failed execution preserve its existing output and logs, then use a new directory for a verified retry. The scale manifest must match c1486d330170c5bdb58e54f26c127f633f777b60f4641dbf09e411e029c3427a; 2274 pages and 367286538 bytes. Runner tests and real pilot do not establish that the full scale job has completed.

## Verified local pilot

The final runner passed against the exact sealed 54-response pilot manifest a848f10fa877323ee0921bae44cb4dda8748e5b4e0a688da74a7c29048b65b92 on Windows. Source stage 1.995 s; durable stage 6.060 s. Receipt SHA-256 627e48835a1fafc2e007158b6bea39e1e1e043d8016e09c05491fc1ff6f54e49. Source summary SHA-256 37aa8e10508f81ca6298ce9c6e1a2a583c44d4e154dc641cadff3c8ac29456fe. Durable summary SHA-256 2a0d5bd4b60b7118ef7f9a3407b80b608affac00aea2d0fd54be52092568c3e4.

All 54 responses observed, 378 full-value field-family comparisons agree (seven families), 1439 matching internal anchor occurrences, 276 shared unique link pairs; zero differences or unavailable full-value/link checks. First applicable HTML canonical: 12 matches, 42 unavailable; first generic robots: 54 unavailable because agent scope requires separate evidence. They remain explicitly disclosed, not added to first-value matches. Both labeled soft404 controls detected, 52 other routes pass the narrow pattern check, 55 durable fixture attempts including synthetic robots, SQLite quick_check ok, zero FK errors. All nine targeted receipt contracts passed, covering tamper detection, denominator mismatches, incomplete durable DB, query identity, unavailable fields and labeled controls.

## Independent SiteOne comparison extended to commerce

The existing verified Windows SiteOne 2.5.1.20260627 binary was exercised using an extended loopback-only list replay. The new Vendure case loader verifies the exact sealed manifest and all body hashes. Joins preserve literal path and query order/repetition; no global URL normalization to conceal mismatched addresses. No real browser, AI, external target acquisition or live transport speed claim. Synthetic robots 404 for Vendure only; prior Books to Scrape case keeps its captured robots response.

| Dataset | HTTP status | Title | First H1 | First Description | Unexpected local requests |
|---|---:|---:|---:|---:|---:|
| Vendure pilot | 54/54 | 54/54 | 54/54 | 54/54 | 0 |
| Books archived catalog (regression) | 1195/1195 | 1195/1195 | 1195/1195 | 1195/1195 | 0 |

Actual pilot: all 54 distinct selected pages served, 55 requests including synthetic robots; 216 compared values agree, 4.435 s (SiteOne plus production parser), SiteOne report SHA-256 b5b31e43e9e48be7a216d000bf2d3427a14fb08eb075a104539ec65088f3ae20, comparison summary SHA-256 8e2832eed6cb711d3f82559fbc6001d30e0568a2c0cecbff6f530c0960fec4b5. Regression: 1195 distinct pages, 1196 requests, 4780 matched values, 36.512 s; report SHA-256 3a02592a5ef403e8aea4e9fe54d1ad42e8a99c4ede34456ba830a3323bb91ac0, summary SHA-256 75924e7ae7be3ad1d2bbbb82356fc801a1ef7f06c612f4d6ec9b83e91f2d61fa.

Reproduce with `experiments/siteone_catalog_review.py --vendure-case pilot --corpus /local/capture-pilot-1 --tool /local/verified-siteone-windows-release --output /new/output`; the previous Books option remains compatible. The optional `--vendure-case scale` supports the sealed full case but is not yet exercised. The independent executable and raw data remain outside Git.

Full 2274-response comparison is still outstanding until the local runner can actually be invoked where the sealed corpus resides. Actual hydrated commerce JS, complete graph discovery and representative authorized production-site acceptance also remain open. No P2 or stable 1.0 closure claim.
