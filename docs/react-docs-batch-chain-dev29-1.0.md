# P2 — React.dev sequential paired acceptance, batches 03 and 04

Base: PR #86 merged at d0fe5c0ea9bad855a6ad9e8d9e89b0fc83e797ea;
exact-head CI 47571636979 and post-merge CI 47572138054 passed on
Windows and Linux. Engine remains 0.6.0-dev.29.

## Reviewed continuation chain

The original 206-candidate plan, pilot, first batch and second batch
are unchanged. The new research-only adapter accepts one explicitly
requested next batch, never an automatic network loop. It binds the
fixed plan and accepted engine to the original capture and the paired
second-batch receipts. Every later admission recomputes all prior
paired receipts from their sealed bodies, reference results and
durable SQLite databases, rejects altered/missing receipts, enforces
disjoint page populations and refuses an already attempted batch.
A source-only review cannot create a browser acceptance. Each
interpreter's observed results must independently pass the fixed
comparison, and cross-version source/DOM projections and completed
render-request reservations are checked before sealing. Browser
trace differences are retained rather than asserted byte-identical.
The adapter only collects ordinary fixed HTML routes, with fresh
robots, five-second minimum post-response spacing, one lane, no
redirects/retries, and no new asset acquisition.

## Actual observations

| Metric | Batch 03 | Batch 04 |
| --- | ---: | ---: |
| New HTML 200 pages | 9 | 9 |
| Real GETs including robots | 10 | 10 |
| Total response bytes | 2647734 | 2029893 |
| Collection seconds | 52.346 | 53.458 |
| Source metadata families, direct/stored each | 63/63 | 63/63 |
| Applicable first/status checks, direct/stored each | 72/72 | 72/72 |
| Source internal anchor occurrences | 1441/1441 | 1396/1396 |
| Compared DOM SEO families per interpreter | 54/54 | 54/54 |
| Verified independent document attachment | 9/9 | 9/9 |
| Verified native DOM | 9/9 | 9/9 |
| Partial native captures | 9 | 9 |
| Reference pages with script errors | 5 | 3 |
| Equal durable DOM edge rows | 1837 | 1720 |
| Completed render reservations (Py3.14/Py3.11) | 268/269 | 254/254 |

Both collections retain build QB91tXhi7tnBAyXhwPxil and the exact
19 sealed typed assets. On Python 3.14.7 and 3.11.9, the source
receipts and static task/edge/attempt projections match; all selected
DOM observations excluding rendering/fetch trace metadata, edge
rows including context and container, and document/robots attempt
projections match. Each render reservation is completed and agrees
with the saved request projection in its own run. Trace differences
remain: six/seven rendering observations and nine fetch-evidence
observations respectively; batch 03 has one additional render
reservation on Python 3.11.9. No new live requests in replay.

Eight new offline contracts and 49 related tests pass per interpreter.
The chain's admission for batch 05 has been recomputed without live
collection. The cumulative fixed sample now has 39/206 observed
HTML pages (three pilot and 36 Dev.29 pages), 167 never attempted,
6653 source anchor occurrences and 234 matched DOM SEO families in
their accepted partial comparison scopes. All 39 captures remain
partial; the independent reference's documentation attachment is
not proof of native full hydration or embedded example execution.

## Remaining JS limitations

Offline inspection of all 39 independent references identifies
two absent same-origin Next.js scripts: chunks 921 and 834, observed
on 15 and five pages respectively (overlap possible). Both exact
hashed filenames are indicated by the existing sealed Webpack
bundle. The associated page-error events number 91 and seven.
External analytics is blocked on all 39 pages. Other blocked events
include 363 fonts, 89 images, 690 fetches, 78 other resources and two
document requests. These are event counts, not unique URLs. No
request is authorized by this inventory alone. A separate bounded
diagnostic of the two known scripts may improve completeness, but
must preserve the original 19-asset comparison and must not silently
claim all DOM is complete. No policy relaxation, external network,
or recursive discovery is authorized by the review.

## Receipt hashes

- Batch 03 manifest: 48a0d1ac2a15794bdf369eb1768b69b5e26f2e4c9f0d7d72d0f5645067b894bd
- Batch 03 paired review: 3651438f85790a9864ee076a4557d653a17611f4f04ec5756171d55a9d487cac
- Batch 03 Py314/Py311: a7bcccaa013c702533d1064a555468752ab207f246a4b1a541cf2ffc4b7bf875 / b98f095a143d14efbbf3f525b53194085c77ca17c781b99eb8ffd52a9e425eff
- Batch 04 manifest: 6e7aac02cdd69cbbd1db05fc717cf44f3b8df15b8dfff6b4655977713c876d87
- Batch 04 paired review: be72e48e5c59ca475efa1f023732a4652c0874c4e5a0a497b9af2b340bf6f9ad
- Batch 04 Py314/Py311: 9906c25b2bb7100c8c2b23c97ddaa3bdffbab82ba7acd2dcb8bab3de773d8ce5 / 8dbfb05e3dd1ec9abb842b293b9f5f42d5ce1565206d9482bc468f84db743823

Reproduce the read-only admission with
`python -B -m experiments.react_docs_batch_chain prepare --parent <private-root> --batch 5`.
An explicit capture phase requires --live and one batch. Separate
source-review and browser-review phases support the existing Python
3.11 research environments; seal only follows both independent
reviews. Raw bodies, databases and detailed receipts remain local.

P2 remains open for representative JS and complex commerce.
No runtime, dependency, installed application or release changes.
