# P2 — SpecsQA Samsung UK independent saved-DOM review

2026-12-02. Engine and application dev.22, accepted main
74289ab0a5b343879b942e04dfe17f2733ffad7e (PR #47). Exact-head
CI 46885039424 and integrated main CI 46885774623 passed Windows/Linux.
Experiment and documentation only: no production or version change.

## Dataset and identity

SpecsQA, DualGraphRAG authors, Samsung UK product pages collected in
November 2025 for semi-structured question-answering research.
Source:
https://github.com/corneliocristina/DualGraphRAG/tree/edb67df0debf47cc27720039e4acddae1b65d1eb/SpecsQA
Data license CC BY-ND 4.0; code MIT. Retain attribution. The original
archive, its metadata and all extracted page-level results remain local.
Do not redistribute modified corpus data or use upstream scraping code.

The acquisition is a shallow data-only checkout of the pinned commit.
All five tar.xz parts verified against Git blob identities and exact
sizes before concatenation. Combined archive: 80,308,404 bytes,
SHA-256 c36c45c9b39356d183ed113cb81e2e50f5a995f6a806b25af0585d550aa80631.
Bounded streaming inventory (no path extraction) includes:

- 2,162 .html files (3,468,451,531 bytes), all distinct body hashes.
- 5,386 JSON variant records (7,842,331,966 bytes); 2,969 distinct
  embedded DOM hashes. JSON variants are NOT additional URL observations.
- One ignored .swp file (12,288 bytes), two directories.
- All 2,162 HTML stems join uniquely to the upstream URL metadata using
  the documented MD5-of-original-URL filename convention; 2,152 HTML
  body hashes also appear in embedded JSON captures.
- 26 product categories, three layouts A/B/C (1,941/10/211 HTML files),
  33 populated category/layout/size strata. File sizes 1,249,295 to
  2,730,125 bytes; 55 exceed the 2 MiB default, all fit the existing
  4 MiB option. No query-bearing seed addresses.
- 160 original addresses include fragments. 2,162 distinct original
  URL strings correspond to 2,030 distinct retrieval URLs after fragment
  removal; 132 surplus capture identities. Preserve separate DOM
  observations; do not collapse different captured states or claim
  2,162 distinct HTTP fetch targets.

Manifest SHA-256 042f6b1edd89ded704323c6efd688b986156975b5709bed2948b17ed771893b1.
Reproduction using experiments/specsqa_dom_review.py --inventory
generated the exact same manifest bytes.

**Scope:** upstream collection code saves Selenium page_source,
sometimes after opening product specifications or choosing variants.
These are browser DOM snapshots, not original HTTP responses, not
current live pages and not proof of complete site discovery. Treat
HTTP 200 / text/html UTF-8 as synthetic parser envelopes. No browser
execution, origin requests, original robots/header/status or timing
claims. Unlike the Vendure source corpus, the contents may be hydrated
and interaction-dependent. This is representative same-byte DOM
analysis, not a live JS crawler acceptance.

## Independent comparison

Production inspect_response with the existing 4 MiB document option;
independent Scrapy 2.20.0 / lxml 6.1.0 reference tree. Python 3.14.7.
Reuse the existing WCXB twelve-field projection and text normalization.
Compare exact ordered title, description, H1, generic robots meta and
applicable canonical raw values; H2 count, image count, missing alt
count, word count, text scope, normalized text SHA-256, and full multiset
of raw anchor occurrences. This measures the stated projections, not
every possible SEO metric or resolved-link/browser visibility behavior.
A missing field on both sides is an agreement in that field's observed
absence, not a successful detection of a positive example.

Deterministic pilot picks up to three size-spaced documents from each
category/layout/over-default stratum, then the full run evaluates all
2,162 .html captures. Four bounded worker processes, no network.
Archive/member identity validated before comparison. Full runtime
204.281 s is local experiment time, NOT a real crawl speed rating.

| Projection | Pilot | Full |
|---|---:|---:|
| Documents / errors | 93 / 0 | 2,162 / 0 |
| Exact field checks | 1,116/1,116 | 25,944/25,944 |
| Raw anchor occurrences | 36,446 | 843,876 |
| Same-origin anchor occurrences | 29,887 | 684,636 |
| Above default document limit | 12 | 55 |
| Categories / strata | 26 / 33 | 26 / 33 |

All 12 fields match on every compared document; all 93 pilot member
receipts are identical to the full run excluding elapsed time.
Generic robots lists are empty on both sides in 2,155/2,162 full
observations, so only seven contain generic robots meta. Missing-alt
count is zero on both sides in 2,161/2,162. No universal performance
or accuracy conclusion follows from this one site.

Receipt SHA-256:
- pilot summary: 09e3b66370fa95190b1344cd8be683dcdda82aad7898f229a57e2d7ab6b5d397
- full summary: 5e914013582de80065871ebaf42d69534ed7f0d8446fb3d44de9ff423b13b4eb
- full per-member receipt file: d8f34d00653cf79ce9e392e0a90fb298f91372b3001949004c66542813539fdb

## Durable List replay (pilot)

The same 93 selected DOMs include four fragment-bearing originals but
93 unique retrieval URLs. Normalize only the retrieval identity; reject
any duplicate normalized target rather than merging different captures.
Actual production HttpTransport with a MockTransport and fixed synthetic
DNS, durable List scheduler, SQLite and standard audit. The mock checks
the validated numeric connection address, original Host/SNI, exact raw
path and bounded request count. Synthetic robots 404 and HTTP 200/UTF-8;
no outside network or live discovery.

Final run: 93 HTML tasks, 94 fixture attempts including robots, complete
List scope, quick_check ok, zero foreign-key errors. All 1,116 saved
field digests agree with the independent pilot's native projection;
36,446 saved anchor occurrences. 36,427 rule rows: PASS 2,604, FAIL 18,
UNKNOWN 33,526, NOT_RUN 186, NOT_APPLICABLE 93. Unknown states remain
unknown (most linked targets are not in the List sample); not a live
Samsung SEO audit. Runtime 37.548 s for this local replay.

Two experiment-adapter issues were corrected: initial request matching
incorrectly used the numeric connection URL rather than Host/SNI and
raw path; the next attempt compared original fragment-bearing labels
with normalized task identities. The latter database already had all
93 done HTML tasks; the exact retrieval-set comparison identified the
four fragment labels. No crawler runtime changes. Final corrected replay
and six offline adapter contract tests pass.

Durable receipt SHA-256:
ecfa0eaa805a378d6e2fed0e03655af49c1a5db81f0f8d5119a41e8b02fe90a1.

## Remaining scope

This closes the full same-byte source/DOM comparison for this corpus
and its durable pilot, not the representative live production-like
site gate. Full scheduler coverage across the 2,030 distinct retrieval
URLs would require an explicit capture-selection policy for the 132
additional fragment states. Live rendering and resource acquisition
are not tested. WebArena Magento remains blocked by isolated container
runtime access; Common Crawl Open Food Facts October archive produced
one verified 224,041-byte HTML capture before the second WARC range
returned HTTP 503; no repeat requests or mass origin crawl. Continue
P2 using safe reproducible alternatives.

## Reproduction

Acquire the exact five split archive parts at the pinned revision,
concatenate in numeric order, verify combined SHA-256. Use a separate
environment with the project requirements plus Scrapy 2.20.0 and
lxml 6.1.0. No additional runtime dependencies. The inventory generator
uses a fixed CRLF JSON output to preserve the checked receipt identity
across platforms. Example commands from the repository:

```sh
python -B experiments/specsqa_dom_review.py --archive /local/specsqa.tar.xz --manifest /new/manifest.json --inventory
python -B experiments/specsqa_dom_review.py --archive /local/specsqa.tar.xz --manifest /local/manifest.json --output /new/pilot --per-stratum 3 --workers 4
python -B experiments/specsqa_dom_review.py --archive /local/specsqa.tar.xz --manifest /local/manifest.json --output /new/full --all --workers 4
python -B experiments/specsqa_durable_review.py --archive /local/specsqa.tar.xz --manifest /local/manifest.json --pilot-receipts /local/pilot/pages.jsonl --output /new/durable
```

Never extract arbitrary archive member paths or execute saved HTML.
Keep the manifest and page-level receipts outside Git.
