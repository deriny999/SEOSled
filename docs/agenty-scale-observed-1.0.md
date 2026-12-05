# P2 — Agenty fixed 200-product scope, accepted observed subset

Date: 2026-12-05. Engine 0.6.0-dev.28. Research, test and documentation
only. PR #75 merged at ea5b2cc after exact-head Windows/Linux CI
47510734623 passed; post-merge main CI 47514930040 passed.

## Population and bounds

The public Agenty Scraping Sandbox explicitly invites scraping and
browser testing. Its source at
https://github.com/Agenty/scrapingsandbox/tree/db031e8d9f3560b8391e48e5df8321cd9194c692
defines 500 generated products; this is not a live merchant catalogue.
A fixed deterministic sample of 200 distinct new product IDs was
prepared before requests: 20 from each of ten contiguous 50-ID strata,
ranked by SHA-256 of a fixed salt and ID, two from each stratum in
each 20-page batch. Exclude the three previously observed pilot product
IDs (1, 13, 24); no pilot page is counted again. Numeric-ID strata
are not assumed to be category strata. Actual product identity,
category, vendor, stock flag and variant inventory are checked
against the captured JSON preview.

One live lane, actual robots checked with both native and Protego
policies, honest evaluation user agent, TLS verification, minimum
three-second post-response interval (or larger allowed crawl delay).
No redirect following, retries, browser network, forms, accounts,
external requests or additional discoveries. Per-body 2 MiB,
total 64 MiB, 270 seconds per phase / 1800 seconds total limits.
Fresh robots for each batch, required to match pilot robots bytes.
Revalidate the 17 declared product build assets once at acquisition
start against their exact pilot byte hashes; all 17 match. Every new
product must declare exactly that same asset/type set. This verifies
the captured build at the initial revalidation window and the
subsequent declarations, not continuous live asset byte identity.
Offline replays use only the verified sealed bytes.

## Actual collection outcome

Collection stopped on ReadTimeout in batch five after 387.899 seconds.
No HTTP status was observed for the timed-out request; do not infer
rate limiting, a broken page or the underlying transport cause.
No retry or automatic continuation. Preserve the original manifest
and state unchanged.

| Outcome | Count |
|---|---:|
| Fixed candidate URLs | 200 |
| Full batches captured | 4 |
| HTML 200 pages in full batches | 80 |
| Additional observed prefix of halted batch | 6 |
| Total observed HTML 200 | 86 |
| Attempt with no response | 1 |
| Never attempted | 113 |
| Actual requests including robots and build | 110 |
| Actual responses | 109 |
| Response body bytes | 4591770 |

The 109 responses comprise 86 HTML, six robots and 17 build assets.
The terminal prefix has seven retained responses (robots + six HTML)
and eight actual attempts; all retained bodies verify. The offline
adapter derives the exact observed prefix in memory, never modifies
the original ledger, never fabricates a response and never marks the
halted batch complete. Reconcile all completed phases, exact candidate
ordering, checksums, witnesses, robots and actual request/byte totals.
No live continuation is authorized by this receipt.

## Actual isolated browser comparison of all 86 observed pages

Same verified product build bytes and captured robots, independent
Chromium browser projection versus actual Dev.28 full-render List
scheduler and its ordinary dependency checks. Sandbox enabled,
offline contexts, dead proxy, exact typed response fulfillment,
blocked service workers and websocket closure. Default host browser
locale ru / Europe/Moscow; 1.2-second post-DOMContentLoaded wait
in both paths. Four complete 20-page batches and a separate six-page
observed-prefix replay. No additional live network.

| Criterion | Result |
|---|---:|
| Actual observed / independently verified native DOM | 86 / 86 |
| Verified reference DOM | 86 |
| Positive reference React attachment | 86 |
| Title/H1/description/generic robots/canonical/internal anchor multiset | 516/516 |
| Source-vs-reference product structural witnesses | 86/86 |
| Source-vs-reference complete preview digest changed | 86 |
| Six selected source-to-reference field families changed | 0 pages |
| Observed categories / vendors | 15 / 20 |
| In stock / out of stock flags | 80 / 6 |
| Product variant rows (sum of within-page distinct variant SKUs) | 288 |
| Native partial DOM | 86 |
| Native / reference JavaScript error pages | 86 / 86 |
| Independent field differences or unavailable comparisons | 0 |

Product structural witness agreement compares the captured preview
to independent Chromium for ID/category/vendor/SKU/in-stock and
variant counts; it is not a native product entity extraction or
full product-value accuracy claim. The entire JSON preview digest
differs for all 86. The previous Agenty pilot established environment-
sensitive hydration; exact changed preview values across these 86
are not asserted by this experiment. The matching six SEO families
are not equality of all DOM content. No runtime locale or dependency
policy change. Errors and blocked resources keep every native
observation partial. Do not interpret successful React attachment
or matching projected fields as complete rendering.

Five isolated SQLite databases: 91 terminal tasks including five
robots, 951 edges, 91 document/robots attempts and 1548 dependency
reservations (1376 successful sealed responses, 172 unavailable
favicon attempts), 1639 total fixture attempts. Read-only task
population, dependency response identity, exact attempt accounting,
quick_check/FK and zero unfinished reservations verified.
Professional findings preserve render.incomplete FAIL=86,
index.noindex UNKNOWN=430 per-agent rows, and UNKNOWN=86 each for
meta.title.missing, meta.h1.missing, canonical.missing,
canonical.invalid, markup.jsonld, markup.hreflang.conflict.
No invented negative evidence from incomplete DOM.

## Receipt and reproduction

Ten focused Agenty tests pass on Python 3.11.9 and 3.14.7;
minimal app environment four pass and six independent research
tests explicitly skipped. The final observed-subset reconciliation
is byte-identical on both interpreters; actual browser acquisition
and replay were performed with Python 3.14.7, not a second full
browser run on Python 3.11.

Private aggregate SHA-256:
- fixed plan: c6847b1635abd1250d56a854223c337e0671ebcddd3bcf8402671adbbeead48a
- verified build manifest: bd83cda8bd7753e3c48668b34ac3cd17a9fc2de3f9d5879c2912a4ef67df0d3b
- stopped capture state: 9c2eaf4ea7880198b2f50acae3f69a16f1a33603383e88c3758eea9805f6d810
- halted manifest: 24ac7693e50cd0d4d58c4ef76f9f4f0568df1824c227b5202875b1c8a4ad5d26
- final observed subset receipt: a0076694d573eecfda6970bac8088682a02ee3705f51465cac032fd8a909e7ab

Use existing sealed private inputs; no repeated live requests:
`python -B experiments/agenty_scale_review.py --capture <capture> --pilot <pilot> --output <fresh-review-batch> --batch <1..4>`
`python -B experiments/agenty_scale_halt_review.py --capture <capture> --pilot <pilot> --output <fresh-prefix-review>`
`python -B experiments/agenty_scale_observed_receipt.py --capture <capture> --pilot <pilot> --reviews <review-root> --halt-review <prefix-review> --output <fresh-receipt.json>`
The complete-batch receipt separately supports the fixed-sample
completion gate and does not count the halted prefix as a full batch.
No raw source, dependency bodies, per-page rows or private paths
committed.

## Disposition

All 86 actually observed pages accepted for the stated partial-DOM
comparison scope. Fixed 200-page sample is incomplete: 113 never
attempted and one unresolved transport attempt. Review the transport
halt before any separate bounded acquisition of remaining addresses;
do not repeat the unresolved request merely to fill a denominator,
alter identity/network path to evade limits, or relax robots/pacing.
No automatic live resume. Public production merchant and full
representative JavaScript gates remain open, as does positive public
HTTP Link alternate evidence. P2 is not closed. No production runtime,
dependency, operator installation or release change.

## Windows CI concurrency-test correction

Exact-head run 47516197712 passed Ubuntu but failed Windows in
`test_async_coordinator_parity_pause_and_independent_clients`:
observed peak concurrency 1 instead of at least 2. All new Agenty
contracts passed; the pre-existing test used an 80 ms sleep as an
implicit overlap window. On the unchanged Windows test a controlled
240 ms owner-side reservation delay reproduced the exact assertion
failure. This establishes a timing-dependent test assumption, not the
unobserved cause of the specific GitHub runner delay.

The test now uses a two-sibling Barrier with a bounded five-second
rendezvous. The overlap assertion and parity, independent-client
ownership, queue and resume checks remain. Under the same controlled
reservation delay the corrected test passes; a deliberately serialized
claim gate still fails at the bounded rendezvous. All 21 targeted
concurrency and Agenty tests pass on Python 3.11.9 and 3.14.7 on
Windows. No production scheduler or runtime changes. New exact-head
CI must pass both operating systems before merge.
