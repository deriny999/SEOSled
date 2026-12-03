# GOV.UK P2 — real sitemap inventory and stratified candidates

2026-12-03. Application dev.27; engine dev.26. PR #59 accepted at
710d12e2b6aee0dd372b6609ec63d8066aa4f805 after exact-head Windows/Linux
CI 47089416628 passed. This is a separate research-only checkpoint.

The public policy at https://www.gov.uk/help/reuse-govuk-content permits
scraping subject to robots.txt and rate limiting. One-lane HTTPX collection:
robots plus sitemap index, then a fresh robots check plus exactly three
child maps (first, middle-left, last). Minimum gap 2.5 seconds, verified TLS,
no redirects, retries, assets or HTML requests, 8-second HTTP timeout.
Index bounded to 8 MiB; child bodies bounded to 16 MiB each, 60-second
child-stage budget. All acquired XML responses were HTTP 200; no halt.
Index acquisition took 3.25s overall, child stage 9.721s. The saved XML
was compared with the production sitemap parser and a strict independent
lxml parser; replay uses the known HTTP 200 and XML MIME, not a reconstruction
of all original headers. No entity resolution or external XML resources.

| Population | Raw loc occurrences | Unique within map | XML bytes | Exact raw and normalized multiset |
|---|---:|---:|---:|---|
| Index | 36 | 36 | 4865 | PASS |
| Child 1 | 25000 | 24994 | 5475889 | PASS |
| Child 18 | 25000 | 24999 | 5473816 | PASS |
| Child 36 | 5218 | 5218 | 1189080 | PASS |

All 55,218 page loc occurrences matched; 55,211 unique locations across
the three sampled maps. Seven duplicates retained in raw occurrence
comparison and deduplicated for sampling. All 36 index destinations
are clean same-origin HTTPS URLs. This is not a full inventory of all
36 child maps and not an observed HTML crawl. Zero HTML requests in
the sitemap checkpoint. Raw XML and candidate addresses stay local.

## Candidate population

A repeatable fixed 1000-URL candidate manifest over 12 allowlisted
document templates. Exclude query/fragment URLs, percent-encoded paths,
assets, login/payment/search/print/action segments, unapproved templates,
and robots-blocked locations. Round-robin across child-map position and
path-depth bucket within each quota; SHA-256 rank within buckets. All
quotas filled (no redistribution needed). Not a statistically random
sample of the entire GOV.UK domain; actual HTTP and template coverage
must be measured after acquisition.

| Template | Candidates |
|---|---:|
| Publications | 210 |
| Guidance | 150 |
| News | 120 |
| Statistics | 100 |
| Consultations | 100 |
| Collections | 80 |
| Case studies | 50 |
| Organisations | 50 |
| Statistical datasets | 50 |
| Travel advice | 50 |
| Calls for evidence | 25 |
| Service manual | 15 |

Candidate manifest SHA-256:
ba92510153f2194a5436e39a6588e5b5b213dcd9a40449e8fc5a26e16cb0b011.
The selection uses the sealed robots response from index preflight; refresh
robots before any subsequent live collection. All candidate addresses remain
unobserved until actual acquisition. Stop on any access/rate/outage signal.

## Reproduce offline

Use the private sealed input folders, with sitemap.xml and robots.txt
in index-root and child-0.xml, child-1.xml, child-2.xml and the acquisition
summary.json in child-root. The summary records the index and child URL,
size and SHA-256 and a null halt. The adapter verifies hashes, expected
child identities and index/child loc occurrence parity. It does not collect
live data itself.

```text
python -B experiments/govuk_sitemap_inventory.py --index-root <sealed-index> --child-root <sealed-children> --output <new-private-output>
python -B -m unittest -v test_govuk_p2_pilot test_govuk_sitemap_inventory
```

All seven combined offline contracts passed on Python 3.14.7. Three new
contracts cover duplicate occurrences, safe XML rejection and deterministic
scoped selection. Actual sealed replay matched all four XML maps and
produced 1000 candidate URLs. The live acquisition scripts were local
preflight tools; the committed inventory adapter is offline only.
No runtime dependencies, release, or operator installation changes.

Next P2 task: actual bounded resumable HTML collection of the staged
candidate population with the stated politeness policy and per-template
coverage; independent stored evidence and stratified JS checks. P2/P3/P4
remain open.
