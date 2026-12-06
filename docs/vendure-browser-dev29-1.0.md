# P2 — complete Dev.29 Vendure browser and rendered-content regression

Base: PR #89 merged at bd5ee9fdbef87341eb215f05b1f79107454aa913.
Exact-head CI 47641938744 and integrated main CI 47643697838
passed on Windows and Linux. Engine remains 0.6.0-dev.29.

## Scope and historical input verification

This is the entire previously selected 200-route multilingual local
Vendure/Next.js lab browser population, not a new live-site collection.
Both en/de locales, all ten route types, including filters, pagination,
sorting and known missing controls. Revalidate every source/asset
body hash and the ten historical comparison receipts; recompute the
earlier independent Chromium comparison from the saved reference
and native snapshots. The historical summary SHA-256 is
3367122262f4f4d362d6368bc66dfd47a9fd05a40561bcbd907461676f290c2c.
Source sample 2c66929fe4e4b8d4a7ce7c1d4990e89e20214d8defe181560176c526c7a53b4e.
Asset manifest 2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be.
New immutable plan 285064d2bc654949c46a0f3c8fd30d653024ad070b4cdd9b0b2f448435ff9bcb.

Actual Dev.29 production renderer, Python 3.14.7, ten 20-route
batches, two independent process lanes, fresh SQLite per batch.
Identical existing request policy, typed build assets, synthetic
robots 404 and offline same-response scope. No retry or automatic
admission after an unaccepted batch. Existing runtime limits stay
40 dependency attempts, six passes and 100 discovery events.
Every batch validates terminal state, exact route identities,
non-regressing field/placement evidence, snapshot and database
projections, and completed render request reservations. Actual
whole matrix execution 651.23 s; this is not a controlled
performance benchmark.

| Metric | Result |
| --- | ---: |
| Actual current native DOMs | 200/200 |
| Previously independent verified DOMs | 200/200 |
| Six basic SEO field families | 1200/1200 |
| Canonical placement body / head / absent | 142 / 2 / 56 |
| Native partial captures | 200 |
| New compared discrepancy | 0 |
| Durable tasks / edges / attempts | 210 / 6350 / 210 |
| Completed render reservations | 5000 |

All 5000 dependency reservations agree with the saved requests;
historical matrix also made 5000 render-asset attempts. The
1794 optimizer_parameters denials remain explicit. The reference
observes React attachment for all 200 pages, no JS errors, and
blocked resources on every page. No native full attachment,
complete hydration or real-site indexability claim.

## New independent rendered-content reference

The earlier 200-route source review found only 84 words and two
available text fingerprints; 198 source fingerprints were
unavailable. Inspect source ancestor markers: on 196 product,
collection, search and filter routes, the examined heading lies
within a hidden ancestor (two missing-product and two home routes
do not show that heading witness). The source text policy properly
excludes explicit hidden/streamed fragments, nav/header/footer
and other documented noncontent regions. Do not equate the presence
of hidden source headings with visible content.

The previous DOM matrix compared six SEO families, not the
content fingerprint. New independent Chromium execution on
all 200 sealed routes with the same isolated reference policy
adds separate DOM tree text collection, H2, images and missing-alt
counts. The independent text normalization is applied to
main/article/body pieces, not CSS-computed visibility. All 200
fresh references verify the requested address and positive React
attachment, have no page errors, and retain the earlier six-field
control. Actual reference collection 284.71 s.

| Metric | Source | Rendered native / independent |
| --- | ---: | ---: |
| Pages with selected text | 2 | 200/200 |
| Selected text words | 84 | 13785/13785 |
| Previously unavailable text recovered | 198 | 198 |
| Text source projection | - | 200/200 |
| Word count projection | - | 200/200 |
| Text SHA-256 projection | - | 200/200 |
| H2 count projection | 258 total | 260 total, 200/200 |
| Image count projection | 2850 total | 2850 total, 200/200 |
| Missing-alt projection | 0 total | 0 total, 200/200 |

All six rendered-content field families: 1200/1200. Zero
unavailable or different fields in the rendered comparison.
Compared text observations (source, count, digest, normalization,
similarity evidence) also unchanged across all 200 historical
and current native DOMs. The positive restoration is in the
existing renderer, not a new production fix. Both browser
executions used Python 3.14.7; the final read-only content
acceptance was repeated on Python 3.11.9, not a second browser
execution. Acceptance receipts byte-identical. Combined 2400
field-family checks on the same 200 routes, not 400 distinct pages.

Matrix summary SHA-256
f4942c50b605660557d5468d397f6e4dce105c26f02c07231670a3e4fa02c72e.
Content acceptance SHA-256 (both interpreters)
1f7912f6f545837b3e009a0eaf6836c6e5ad2a50f6f2a3ec2c731cfa17892cb9.

Eight new offline contracts (bounded batches, no overwrite, no
admission after failure, exact text evidence and unavailable
fingerprint classification). All 43 related tests pass on both
research interpreters; eight new contracts also pass in the
minimal application CI environment. An initial reference row
comparison failed because the Python recomputation contains
tuples while JSON stores arrays; compare the exact JSON
representation rather than changing any projected field.

## Remaining access and representative-site constraints

The full 2274-page earlier local Vendure corpus is retained on
the authorized Ubuntu host; this run uses only its exact 200
exported pages. Windows is online and the Ubuntu peer is reported
online. OpenSSH exits 255 without stderr even for its version
command; the previously configured identity file is absent at
its expected path in the current execution context. A standard
Tailscale SSH read-only probe produced no confirmed remote
identity. Cause not established, no authentication, key, VPN,
host-key, network or server configuration changes made. Official
Desktop Commander help search did not yield a relevant article;
support outcome remains blocked. The earlier full 2274-route
acceptance remains historical; other 2074 are not new executions.

P2 real production merchant and representative actual JS-site
coverage remain open. This additional local browser evidence
does not authorize a larger live crawl or close P2. No runtime,
dependency, installed application or release change.

Reproduction (private evidence root, new output): use
vendure_dev29_browser_matrix prepare then run (one or two lanes).
Use vendure_dev29_text_review reference on a fresh directory,
then review with the completed native and fresh reference
directories. Preserve all historical and current raw receipts
locally. Require exact-head Windows/Linux CI before merge.
