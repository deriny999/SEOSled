# Dev.24 — shared HTML source tokenization

Engine and application development candidate 0.6.0-dev.24. Dev.23
application/engine dev.22 integrated at bbcce5b626260044811b61954f8f995014572dc5
(PR #52). Native same-engine upgrade from dev.22, 13 installed graph/API/browser
tests, exact-head CI 46943554376 and integrated main CI 46945402953 all passed.
Both workflows were explicitly dispatched through the existing authorized
GitHub CLI because automatic runs did not appear; unchanged CI configuration.

## Production implementation

Feed one SourceHTMLParser tokenizer to PageParser, _ContentParser and
_MarkupParser, retaining independent extractor state, raw source tag
access and line/column positions. No event tape or global monkeypatch.
Borrowed cursor methods restored in finally. Preserve attribute-state
recovery, foreign scope, raw text/RCDATA, script recovery and every
extractor's separate event handling. Finalize markup evidence without
closing an unused secondary tokenizer. Explicit foreign-state divergence
discards all partial extractor state and re-enters the original
independent path. Release the partial consumers after exiting the exception
handler; do not silently catch unrelated exceptions. Resource extraction
remains separate because effective document base is known after page
extraction. No change to HTTP decoding, limits, scheduler, resource or
browser authorization, durability, observation schema or dependencies.

The runtime implementation changed even though paired observations
match, so advance engine identity conservatively. Existing engine
version boundaries remain explicit; do not silently resume an old-engine
crawl with a different parser. Old snapshots remain immutable.

## Full paired evidence

Compare complete Observation equality (state, reason, all nested data,
all ordered references and contexts) with the original independent
extraction path on identical sealed HTTP/DOM bytes, resources enabled.
Actual implementation, not the earlier research prototype.
Bounded process pool (3–4 workers, no more than twice that many tasks
outstanding), no live requests. Samsung is the 2030 staged unique
retrieval population, not all 2162 original fragment-state captures.
WooCommerce source headers are retained; WCXB/Samsung use the existing
UTF-8 archive envelope. Four completed runs:

| Corpus | Python | Compared / equal | References | Resources | Fallbacks |
|---|---|---:|---:|---:|---:|
| WooCommerce | 3.14.7 | 1050 / 1050 | 109830 | 63420 | 0 |
| WCXB | 3.14.7 | 2002 / 2002 | 559434 | 211973 | 0 |
| SpecsQA | 3.14.7 | 2030 / 2030 | 936569 | 144831 | 0 |
| WCXB | 3.11.9 | 2002 / 2002 | 559449 | 211974 | 0 |

7084 paired comparisons (5082 documents on modern Python, 2002 repeated
on legacy Python); 2165282 reference occurrences including 632198
resources. Zero changed fields or reference order/context differences.
The two WCXB interpreter-specific reference inventories already differ
in the independent baseline; equality is within each interpreter, not
a claim that the interpreters are identical. Full run timings include
concurrent workers and are not controlled speed comparisons. Final
fallback cleanup changes only the divergence branch; none of these
runs entered it, and explicit fallback regression was repeated.

Receipt SHA256:
- WooCommerce e732379a28820321bbbc6b38d448119918483f88b9e2d64ce34a0a29042e2e4c
- WCXB modern 84b916b465fe3142201c4b9f4602ccc9c04ebff4e700c629e94e9b50af989514
- Samsung 2e6d34cd895b5854a82399653b9b365207dbf71c43025411bff5aae6c3b1be16
- WCXB legacy af50a635b360226693cabe9e5accbe4e2fd73bb907ddb43a82547372920604ce

Pinned IIPC revision ad6590ec8bb58d47b880b583b714e474201e6218:
58 static cases compared to accepted dev.22, six actual isolated JS
cases compared with the separate-extraction baseline. Full saved
task/link/coverage/request projections equal except explicitly excluded
observation time and render-request wall timestamps. Static 101/316
expected observed, zero of 70 forbidden, 275 mock requests; JS
14/17 expected, zero of 21 forbidden, 30 mock requests. Remaining
archive expectations unchanged; no universal completeness claim.
Static parity receipt 6a189440104344144cd8e8a0ff2c61f884cbdc25f527c25ad0f6a5a8c69ed31d.
JS parity receipt 6bc6a69ab6895e7af5aac4365f1fbdacaa05d50e4515ce765dc9977046c9bb51.
These runtime receipts were collected before the version bump, with
the dev.22 engine label. No raw archives or captured pages committed.

Five new test methods cover 19 malformed/foreign/legacy/markup fixtures
in both resource modes, repeated HTTP headers, rendered/source-only
links, legacy DOM encoding, fallback and cursor restoration, MIME/size
guards. 86 related tests executed on each Python version with actual
browser tests enabled (3.11.9 all pass, 3.14.7 one intentional legacy-only
skip). Expanded 184 tests on Python 3.11.9: 183 pass, one intentional
skip. Standalone fixtures copied into the test module for installed
runtime verification; all five pass after fallback cleanup.

## Controlled actual runtime benchmark

Same 16 deterministic size-stratified Samsung DOMs (12 ordinary and
four >2 MiB) and 16 stratified WooCommerce products (12 simple/four
variable) per configuration. Actual inspect_response, fresh child
process per trial, ABBA order, median of two trials per implementation,
identical evidence SHA256 across all four trials. Exclude fixture
loading and verification serialization from elapsed measurements.
Peak RSS includes interpreter, input bodies and verification overhead.
No other corpus workers during the benchmark.

| Python | Corpus | Resources | Separate s | Shared s | Reduction |
|---|---|---|---:|---:|---:|
| 3.14.7 | Samsung | off | 3.605771 | 2.583023 | 28.36% |
| 3.14.7 | Samsung | on | 5.414039 | 4.418278 | 18.39% |
| 3.14.7 | WooCommerce | off | 0.249103 | 0.186090 | 25.30% |
| 3.14.7 | WooCommerce | on | 0.507952 | 0.440627 | 13.25% |
| 3.11.9 | Samsung | off | 3.559976 | 2.296265 | 35.50% |
| 3.11.9 | Samsung | on | 5.132881 | 3.975036 | 22.56% |
| 3.11.9 | WooCommerce | off | 0.252507 | 0.184540 | 26.92% |
| 3.11.9 | WooCommerce | on | 0.447391 | 0.396942 | 11.28% |

Largest measured RSS increase 425984 bytes, about 0.49% (legacy
Samsung resources enabled). All eight measured configurations improve
elapsed processing. These are local document-analysis measurements,
not an end-to-end live-network speed claim. Keep the existing document
limits and separate resource pass. No increased concurrency defaults.

Benchmark SHA256:
- modern 090f42e63fd528012da8918dc4193856d1335492a79762f61c9ff73e9e6f6878
- legacy f1dc7eba4d0ad0d416e11522c52a7a244257d38981ae11237a7f3a44ffec99bc

## Reproduce / acceptance

experiments/shared_html_full_review.py --root <private fixture root>
--corpus woocommerce|wcxb|specsqa --output <fresh directory>
--workers 4 (use 3 on legacy WCXB). Compare IIPC with
experiments/shared_html_iipc_parity.py --baseline <sealed baseline>
--candidate <new run> --output <fresh JSON>; for an independent
baseline run the iipc_fixture_review main under a scoped patch of
crawler._inspect_html_components to crawler._inspect_html_separate.
experiments/shared_html_runtime_bench.py --root <fixture root>
--output <fresh JSON>, no competing corpus workers.

Clean native package/cross-engine upgrade and 29 installed focused tests
(28 passed, one intentional skip) passed at 54bfdb7. Package SHA256
9385fef39746fccb2823635b5bb87d21e6582a2f4995b55b6f37dead82faced1.
Exact-head dispatch CI 46947134535 passed both platforms; PR #53 merged
at 94673c1. Integrated main CI 46950355675 passed. Additional PR Windows
CI 46949206516 observed one existing browser_timeout; see render-navigation-06.md.
No operator installation or public release change.
Broader authorized public production-site P2 gate remains open.
