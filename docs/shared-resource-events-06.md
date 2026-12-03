# Dev.26 — bounded shared HTML resource events

Application and engine development candidate 0.6.0-dev.26. PR #55
research merged at 439ac9924a53f5049f66ea80e1ae21d5dec3cf8c.
CI 46955328236 passed on attempt 2 (initial Windows blocked-main
navigation browser_timeout, Linux passed). Integrated main CI
46957457879 passed both Windows/Linux. The intermittent hosted browser
timeout remains a separate known issue, not a resource-parser defect.

## Production implementation

With resources enabled, feed PageParser, _ContentParser, _MarkupParser
and _ResourceParser from the existing shared source tokenizer. Resource
events retain ordered raw candidate URL, role, context and CSS flag
until PageParser supplies the effective document base. Replay through
the unchanged _Collector with the chosen base/query encoding. No early
URL resolution, filtering change, deduplication or evidence loss.
When resources are disabled, keep the accepted dev.25 three-consumer
path. Source and serialized rendered DOM are separate extraction
invocations, including independent document bases.

The temporary collector enforces 10,000 raw candidates and a 16 MiB
conservative string-payload estimate. This is not a total RSS guarantee;
entry count separately bounds object overhead. The existing accepted
resource-reference cap, URL-size limit and truncation evidence remain
unchanged. If the tentative collector would overflow or a consumer
foreign scope diverges, discard all partial state and execute the
accepted three-consumer plus separate resource pass. No partial
successful result, no hidden cap increase. Release temporary records
after resolution even on failure. Unrelated exceptions propagate.
No global runtime patch, shared mutable cache or new dependency.
Engine version advances conservatively because extraction implementation
changes. Historical snapshots remain immutable; existing engine-resume
boundary is retained. Browser/transport policy and SQLite durability
are unchanged.

The prior experiments remain reproducible: adapt their baseline
selection to force the separate resource pass explicitly. The
attribute-cache research is not integrated.

## Paired complete observation regression

Actual production inspect_response on identical sealed bytes, resources
enabled. Compare full Observation (state, reason, nested data, ordered
references and contexts) with the accepted dev.25 path, not the older
three independent tokenizer baseline. WCXB/Samsung use existing UTF-8
archive envelopes; WooCommerce retains saved source headers. Four
bounded worker runs:

| Corpus | Python | Compared / equal | References | Resources | Resource fallbacks |
|---|---|---:|---:|---:|---:|
| WooCommerce | 3.14.7 | 1050/1050 | 109830 | 63420 | 0 |
| WCXB | 3.14.7 | 2002/2002 | 559434 | 211973 | 0 |
| SpecsQA | 3.14.7 | 2030/2030 | 936569 | 144831 | 0 |
| WCXB | 3.11.9 | 2002/2002 | 559449 | 211974 | 0 |

All 7,084 paired observations equal (5,082 modern documents plus 2,002
legacy-interpreter repetitions), 2,165,282 ordered references including
632,198 resources. No fallback or changed field in these populations.
Samsung uses the selected 2,030 normalized retrieval captures, not all
2,162 original fragment-state captures. Interpreter-specific counts
are compared within that interpreter; do not assert identical parser
inventories across Python versions. No network or original-site
coverage inference. Worker timing is not a controlled benchmark.

Summary receipt SHA256:
- WooCommerce 68a76ba730544359cd67b63d59551ad126a1df82d7f440e602c47c034388ba96
- WCXB modern fd4706bed72de9cc282857edd508f5343e06caaa45eefc32d83aa032e174003f
- Samsung 94881d592f366ea1b91081aec1ec26fca811e9c4996662f1b332e4283cf5b1f5
- WCXB legacy cae32082216249a445ba78892b95f3acbb34a549a7052a898a48b9e06300bef0

Pinned IIPC full 58 static and six actual isolated JS cases: exact
saved task/link/coverage/request projection parity with accepted
static and dev.25 JS receipts after the existing explicit time
exclusions. Static 101/316 expected, zero of 70 forbidden, 275 mock
requests; JS 14/17 expected, zero of 21 forbidden, 30 mock requests.
No changed archive coverage or universal completeness claim.
Static parity SHA256 c2daab4f355ff4514f268da0680b67af481df20a124db2d35c4c30ff5a00fc80.
JS parity SHA256 eb3a59e550c379f2ce531fc78e286f3074e35696edc67a0c366e3fcd87f0a0ac.
Receipts collected before the engine label bump.

Eleven new test methods cover effective base and resource order/context,
legacy encoding, foreign/rawtext and XHTML, duplicate/invalid/CSS
candidates, distinct tape and accepted-reference caps, exact 10000 and
10001 candidate boundaries, actual 16 MiB estimated string overflow
from rejected data URLs within the 8 MiB document limit, cleanup on
exceptions, divergence fallback, rendered vs source base, disabled
resources and four-thread independent extraction. Initial 96 focused
tests ran on each Python version with real browser tests enabled
(3.11.9 all pass, 3.14.7 one intentional legacy-only skip). The added
actual string-budget control also passes both. Full final focused
and installed acceptance are required.

## Controlled runtime measurements

Sixteen deterministic size-stratified Samsung DOMs (including four
above 2 MiB) and sixteen stratified WooCommerce products. Fresh process
per trial, ABBA, actual inspect_response, resources enabled. Identical
complete observation digest for all four trials of each case. Fixture
loading and evidence serialization excluded from elapsed time; peak
RSS includes both, plus interpreter. No concurrent corpus workers.

| Python | Corpus | Separate s | Shared s | Reduction |
|---|---|---:|---:|---:|
| 3.14.7 | Samsung | 4.294945 | 3.616058 | 15.81% |
| 3.14.7 | WooCommerce | 0.440779 | 0.404517 | 8.23% |
| 3.11.9 | Samsung | 4.219971 | 3.467710 | 17.83% |
| 3.11.9 | WooCommerce | 0.402363 | 0.375803 | 6.60% |

Maximum measured RSS increase 28,672 bytes (~0.033%, modern Samsung);
other cases decrease. Not a general memory guarantee. Consistent
direction across the four tested configurations supports integration;
do not generalize to end-to-end live crawl throughput.

Runtime SHA256:
- modern eb498631079f2b65805a837543f94e33c30f6ffdf5b400d5cebcd8779b4a868c
- legacy 36310ffa41f50351f91c1a836cf8707341fcb4a2d4072d461695334d16455070

## Durable scheduler replay

The same 16 pages per corpus, resources enabled, up to 100 asset tasks.
Actual serial scheduler and durable SQLite; Samsung production
HttpTransport with MockTransport and synthetic DNS, WooCommerce
strict injected sealed-response adapter (no production private-IP
policy change). All assets intentionally get synthetic 404 responses;
no dependency acquisition or live-site performance claim. Fresh
process and DB per trial, ABBA on Python 3.14.7. Exact saved task/link/
coverage/request projections equal across all four trials per corpus
after excluding fetch observation time. No leases, deferred tasks or
failed tasks. SQLite quick_check and foreign keys pass.

| Corpus | Baseline median s | Shared median s | Reduction | Requests | Saved reference occurrences |
|---|---:|---:|---:|---:|---:|
| Samsung | 8.592685 | 8.728703 | -1.58% | 71 | 8097 |
| WooCommerce | 3.031497 | 2.757289 | 9.05% | 62 | 1688 |

Samsung run times overlap (baseline 9.029386/8.155985, candidate
8.800685/8.656722); no clear end-to-end gain established on this
small sample. SQLite transaction wall time is substantial. The
WooCommerce result is favorable but also includes commit variability.
Retain existing durability, defaults and concurrency. The optimization
is justified by exact evidence and consistent parser-level gains;
do not claim a universal total-crawl acceleration.
Durable receipt SHA256 00565fbfa7151c7633662fffdf52a612ae92051505483ce577f864cac8c5108f.

Reproduction: experiments/shared_resource_full_review.py --root
<private fixture root> --corpus woocommerce|wcxb|specsqa --output
<fresh directory> --workers 4 (3 on legacy WCXB); shared_resource_runtime_bench.py
--root <root> --output <fresh JSON>; shared_resource_crawl_bench.py
--root <root> --output <fresh directory>. Keep raw bodies and DBs
local. Next P3: cumulative end-to-end benchmark on larger stratified
population, resolve remaining browser CI flake, practical UX and
keyboard review. P2 authorized representative public production-site
gate remains open. Native package and cross-engine acceptance passed
on Python 3.14.7 at exact runtime commit
1179abd4f6d6c68640548ffca7c8648d37537e63. Package: 63 files, SHA256
0b96d4cfb330ecf60d7185609062a2007dbebc8e5242666613ffaad92ede93c0.
Historical artifacts and queue unchanged, old-engine resume explicitly
blocked, new workflow/comparison/resume and six exports verified,
static/JS/adaptive/launcher safety passed with zero browser errors.
Final 97 focused tests per interpreter: all pass on 3.11.9, one
intentional legacy-only skip on 3.14.7. Installed test harness
initially omitted test_http_transport.py and test_findings.py;
after copying test modules only, 71 installed tests ran (70 pass,
one intentional skip). No runtime/package change for harness correction.
Exact-head Windows/Linux CI 46996563300 passed. PR #56 merged at
1bac184be079f6085793a4c3ab55cd136d5bcca4. Integrated main CI
46997297681 passed Windows/Linux. See cumulative-performance-06.md
for the installed-engine cumulative scheduler benchmark.
No public release or operator install change.
