# P2 — public multilingual XML Sitemap hreflang

Date: 2026-12-05. Engine 0.6.0-dev.28. Research/test/documentation only.
PR #70 merged at c77d901 after exact-head Windows/Linux CI 47450686532
passed; post-merge CI was not yet available when this receipt was prepared.

## Public source and bounded acquisition

The three sealed GOV.UK child maps contain no XHTML hreflang
alternatives. Kubernetes publishes multilingual documentation using
Hugo and declares its sitemap in robots.txt. Relevant source documents:
- https://kubernetes.io/robots.txt
- https://kubernetes.io/docs/contribute/localization/
- https://gohugo.io/templates/sitemap/
- https://developers.google.com/search/docs/specialty/international/localized-versions

Use only the public robots file, its declared sitemap index and the
English/German child maps advertised by that index. This is not
authorization to crawl the linked HTML population. No assets,
redirect following, retries, credentials, cookie carry-over,
off-origin requests, script execution or production changes.
One request lane, honest evaluation agent, verified TLS, five-second
minimum inter-request interval (or the greater declared crawl-delay),
bounded response and total byte budgets. Require native/Protego
robots agreement and HTTP 200 without Retry-After.

Actual initial acquisition: robots, index, English child; three
responses, 1,063,916 bytes. It halted locally on the independent
oracle's deliberately narrow URL grammar, not on a network, rate
or access failure. Offline inspection confirmed all 7,997 English
location/alternate URLs are absolute same-origin HTTPS, no queries
or fragments. Two alternate URLs contain uppercase percent-encoded
UTF-8 Chinese path text. The reference oracle now accepts only valid
UTF-8 percent-encoded non-ASCII path octets, not escaped ASCII
separators, controls or dot segments. The captured original
English XML and manifest remain unchanged.

Explicit continuation is allowed solely for that verified local
oracle halt. Bind the original receipt digest, revalidate all
original bodies and advertised children, obtain fresh robots and
require byte equality with the original robots, then fetch only the
remaining German child. Two further requests, 194,519 bytes.
The original index and English child are not refetched. Any
transport/access/rate/robots failure is not eligible for this
continuation. Final five actual requests (two robots and three
XML documents), 1,258,435 total response-body bytes. All statuses
200. No HTML requests. The two collection manifests retain their
actual attempt histories and the initial local halt.

## Independent same-byte XML review

Strict lxml XML parser: disable entity resolution, DTD loading and
network access; reject NUL/DTD and over-budget input. Require
standard sitemap and XHTML namespaces, single loc per entry,
supported URL identity and syntactic language shape. Compare exact
raw/normalized loc occurrence multisets and
(source page, raw language, raw href, resolved target) alternate
multisets against production inspect_response. No general URL,
language-registry or indexability validation claim.

| Document | loc occurrences | Alternate occurrences |
|---|---:|---:|
| Sitemap index | 17 | 0 |
| English child | 1898 | 6099 |
| German child | 144 | 1737 |
| Total | 2059 | 7836 |

All six XML occurrence-family comparisons agree. All 2,059 loc
occurrences and 7,836 alternate occurrences match exactly.
2,042 unique listed page URLs across the two child maps;
1,537 pages carry alternate annotations. Seventeen distinct
normalized language values. No duplicate or conflicting
language-target groups in these two captured maps.

## Sitemap-only graph and coverage semantics

Construct the report from the three actual observed sitemap
tasks and their extracted references. Do not manufacture page
tasks, HTML statuses, robots decisions for individual pages or
canonical/indexing facts. The independent graph oracle derives
per-map membership, per-language self/duplicate/conflict sets
and every occurrence's reciprocal state and provenance.

| Criterion | Result |
|---|---:|
| Annotated-page graph families | 9222/9222 |
| Sitemap membership/status/eligibility/finding checks | 10210/10210 |
| Self-reference occurrences / annotated pages | 1537 / 1537 |
| Observed reciprocal occurrences | 246 |
| Reciprocal undirected distinct-page pairs | 123 |
| Return evidence unavailable | 6053 |
| Duplicate / conflicting groups | 0 / 0 |
| Sitemap target findings UNKNOWN | 2042 |
| Actual HTML observations | 0 |
| Independent discrepancies | 0 |

All 123 reciprocal pairs are actual reciprocal XML declarations,
not proof of fetched or indexable HTML. Only two of the seventeen
advertised language maps were collected. Do not infer missing
returns on the other fifteen maps or treat 6,053 unavailable
return observations as errors. Every listed page remains
unobserved, with null HTTP status and UNKNOWN sitemap-target
finding. Audit graph is explicitly partial.

## Acceptance and reproduction

Python 3.11.9 and 3.14.7 produce byte-identical summary and
difference receipts. Four focused tests pass on both interpreters:
UTF-8 path identity and narrow rejection, namespace/occurrence
semantics, sitemap-only reciprocal/negative/unknown states,
and source-bound continuation with mock HTTP and refusal to
continue a rate failure. Minimal application environment:
two tests pass, two explicitly skipped without independent
research dependencies. No application dependency changes.

Private aggregate receipt SHA-256:
- initial manifest: 5cb2680aadeace18b40a67eda161bafc30c56b82cb68a1bacacd96131b2ad926
- continuation manifest: 60c2e00be4cf8ed77fb75550b70c0026694743d2738c7657909ead463ae91b96
- robots (both): a596f8f693e5eee502900b033a46f73d564da30aef78b63c9233f8283fd8a4fa
- index: 5a5470c6fc727ea65b9ab3ce0c0556e7d5c3a3d0913850375927f7e50ecfc985
- English map: 883e4bbcddb6d9c7506441e99320ec9dadc3f8b77296e7928d5a36ec680e4475
- German map: a4999a023f17c09a54ecb1bf6c4c8d9fc6ab30a3bfa40c139e5ba6bc3a468366
- review summary: 29e92b81747866730d031f016b7b2acbf351a56eb12f380a4690335873dbcbe5

Reproduce offline using:
`python -B experiments/kubernetes_sitemap_hreflang_review.py --root <sealed-initial> --continuation <sealed-continuation> --output <new-private-output>`.
The capture adapter requires explicit --live; do not rerun the
original acquisition just to reproduce the receipt. Only aggregate
evidence committed, no raw XML, page-level results or private paths.

Positive public XML sitemap alternate and distinct-page
reciprocity evidence now passes within this declared scope.
Public reciprocal HTML/header clusters, representative public
commerce and JS coverage remain open. The controlled Vendure
header evidence and WCXB archived HTML evidence remain separate.
P2 not closed; no runtime, operator installation or release
change. Exact-head CI required for this research checkpoint.
