# P2 — full extended SpecsQA saved-DOM regression acceptance

Date: 2026-12-05. Engine 0.6.0-dev.28. Research/test/documentation only.
PR #73 merged at 2f1c863 after exact-head Windows/Linux CI 47505216793
passed; post-merge main CI 47505878211 also passed.

## Scope and evidence lineage

Reuse the existing pinned Samsung UK SpecsQA saved Selenium DOM corpus,
original archive, inventory and independently accepted Dev.22 durable
List database. See specsqa-dom-1.0.md and zyte-product-snapshot-review-1.0.md.
The original 2162 snapshots correspond to 2030 distinct retrieval
identities. Keep the same previously approved representative capture
per retrieval identity and the 26 product categories; do not merge
or count alternate fragment states as additional HTTP responses.

Original archive SHA-256:
c36c45c9b39356d183ed113cb81e2e50f5a995f6a806b25af0585d550aa80631.
Pinned inventory SHA-256:
042f6b1edd89ded704323c6efd688b986156975b5709bed2948b17ed771893b1.
Previous independent 12-field receipt file SHA-256:
d8f34d00653cf79ce9e392e0a90fb298f91372b3001949004c66542813539fdb.

The source adapter from merged PR73 (Git blob
df7f936923aac17b1442d49a3ddd1a3e825d2228) reparses exact verified
staged DOM bytes on Dev.28. Compare each of the twelve previously
independently accepted field digests, then independently compare
literal JSON-LD script validity/root/type sets, raw hreflang
occurrences, raw anchor multiplicity and supported simple
same-origin resolved-link occurrences. Compare the entire current
(raw href, target, multiplicity) projection with the old durable
database's saved projection using read-only access. A narrow
independent URL oracle deliberately withholds other raw occurrences
rather than treating them as matches.

These are archived captured DOM bytes, not live JavaScript
execution, source HTTP responses, real HTTP/robots observations,
whole-site discovery/depth or indexability. Synthetic HTTP
envelopes only. No source acquisition, no new origin requests,
no archived scripts executed or prior database modifications.
No product price/SKU/availability or rich-result validation claim.

## Full result — Python 3.14.7

Actual full run exited 0 after 1060.50 seconds of local experiment
runtime; all 2030 distinct retrieval snapshots processed. This is
not a live crawl throughput or controlled speed benchmark.

| Criterion | Result |
|---|---:|
| Retrieval observations | 2030/2030 |
| Categories | 26 |
| Previous independent field digests | 24360/24360 |
| JSON-LD inventory families | 2030/2030 |
| Raw hreflang families | 2030/2030 |
| Raw anchor multiplicity families | 2030/2030 |
| All anchor occurrences | 789708 |
| Same-origin occurrences | 642097 |
| Independently comparable simple same-origin occurrences | 639411/639411 |
| Missing/extra comparable occurrences | 0/0 |
| Other raw occurrences outside the resolved-link oracle | 150297 |
| Entire saved link-projection digests | 2030/2030 |
| JSON-LD scripts | 8342 |
| Invalid literal JSON-LD scripts | 2 |
| Pages with JSON-LD | 2030 |
| Positive literal Product type pages | 1762 |
| Positive literal Offer/AggregateOffer type pages | 1534 |
| Positive hreflang pages | 0 |
| Differences / different pages | 0/0 |

The resolved-link oracle excludes 2686 of the actual same-origin
occurrences plus the 147611 other-origin/non-internal occurrences.
All original anchor multiplicities and the full previous native
stored raw-target projection are still independently reconciled
as specified above. Do not count the 150297 withheld occurrences
as independent resolved-link agreement. No positive hreflang
evidence in this corpus; presence tests from WCXB/Kubernetes
and Vendure remain separate.

The new receipt verifier checks all 2030 unique member identities,
ordered population, body/metadata lineage, per-member denominators,
category aggregates, and previous reference totals. Read-only SQLite
integrity/FK checks pass and exact original task identity, 2031
historical fixture attempts and all 789708 anchor/642097 internal
edge occurrences reconcile. No new durable crawl is represented
by the extended direct-parser experiment.

## Independent stratified Python 3.11.9 rerun

Select three size-spaced members per populated category/layout/
above-default-size group (or all if fewer); 93 unique members,
all 26 categories, all 33 populated strata. Actual second interpreter
reruns those exact bytes using the same independently bounded
oracle. All 93 complete per-member result records match the
corresponding Python 3.14.7 full-run records, not merely totals.

- 1116 prior field checks, 93 JSON-LD, 93 hreflang, 93 raw anchor
  multiplicity and 93 previous stored link projections.
- 36409 anchor occurrences, 29842 internal, 29723 independently
  comparable resolved occurrences; 6686 outside oracle.
- 470 JSON-LD scripts, one invalid; zero positive hreflang.
- Zero discrepancies. A second rerun using the final committed-style
  reusable sample adapter reproduced all 93 result records.

Full population tested on Python 3.14.7; only the 93-member
stratified rerun provides new cross-version evidence. Do not claim
a second full 2030-member interpreter run. Two new receipt tests
plus the four existing Zyte/SpecsQA review contracts pass on each
interpreter (six tests each). Minimal application environment:
five pass and one optional independent research case skipped.

## Reproduction and private aggregate receipts

- full summary: e139a334a455d87310ad2f5af30d4d2f8cf30131dcc191bd6202ef5a48186dff
- full member receipt: 9bf0b3ca7aa90f7eb81e4d16aba4e94fe97e7786cb3ec199cdd309ceb963bc91
- original Python 3.11 stratified receipt:
  1e8dee57a9abebfd453d6ae41357c34630cd064be103f41722c0250c44fb9ebe

`python -B experiments/specsqa_extended_markup_review.py --root <private-research-root> --output <fresh-full-review> --workers 4`

On the second interpreter:
`python -B experiments/specsqa_extended_receipt.py --root <private-research-root> --rerun-sample --output <fresh-sample.json>`

Then reconcile:
`python -B experiments/specsqa_extended_receipt.py --root <private-research-root> --review <full-review> --sample <sample.json> --output <fresh-acceptance.json>`

Only aggregate evidence committed. No production code, dependency,
version, installation or release change.

## Remaining P2 gate and next candidate

The extended full SpecsQA regression is accepted in its declared
saved-DOM scope. Do not repeat already accepted static corpus work
solely to increase counts. Remaining representative authorized
public commerce/JS rendering coverage and positive public HTTP Link
alternate evidence are not established by this result.

Next candidate for an explicitly permitted public browser-rendering
pilot: https://scrapingsandbox.com/ (Agenty Scraping Sandbox).
The public site invites scraping/browser testing; the published
source README states a 60-request/10-second limit, which is a
ceiling, not an operating target. Source reviewed read-only at
https://github.com/Agenty/scrapingsandbox/tree/db031e8d9f3560b8391e48e5df8321cd9194c692 .
The Next.js App Router/Cloudflare site exposes 500 generated sample
products, 15 categories, 20 vendors, product variants, pagination
and client components. Static product routes are generated from
the product inventory. The source sitemap lists only the home
and practice routes, not the full product population. Source
robots permits all paths and advertises sitemap, but actual live
robots/status and route inventory must be verified before capture.
No new sandbox requests have been made by this research adapter.
Use a small same-origin read-only pilot with conservative pacing,
explicit sealed dependency allowlist and independent actual browser
comparison; do not interact with forms, rate-limit challenges,
accounts or checkout. Do not infer permission for other sites
or claim this synthetic catalogue is a real merchant.
P2 remains open; exact-head CI required for this receipt.
