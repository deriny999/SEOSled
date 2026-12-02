# P2 — actual local WooCommerce Spider and expanded JavaScript comparison

2026-12-02. Engine and application dev.22 unchanged. PR #49 merged at
1cccb9794a9280a33560fbfb16818a65bb0d3bbe after exact-head Windows/Linux
CI 46895598996; integrated main CI 46904645126 also passed. See
woocommerce-playground-1.0.md for the pinned isolated application,
loopback-only listener and synthetic 1,050-product seed.

## Actual HTTP Spider, bounded scope

The expanded two-worker Playground shop remained on the verified
127.0.0.1:19400 listener. New experiment
experiments/woocommerce_live_spider_review.py runs the ordinary production
Spider scheduler, actual robots and XML sitemap processing, and actual
public local GETs rather than supplying a predetermined list of HTML
responses. Test-only strict loopback fetch adapter; production
HttpTransport continues rejecting private addresses. Only catalogue
paths, fixed sort/search variants and known WordPress sitemap families
admitted. No arbitrary action parameters, checkout/account/admin,
off-origin requests, redirect following or cookies. Stop on local
acquisition error, HTTP 429 or 5xx. Limits: 128 scheduled page tasks,
220 invocations, 650 seconds and 128 MiB captured bytes. Pacing 0.1s,
one lane; this is not a production-site performance benchmark.

Actual completed run (344.642 s):
- 112 public HTML responses, including 104 product pages, all HTTP 200.
- Actual robots and seven sitemap responses HTTP 200; 1,105 sitemap
  locations independently compared, all 1,050 expected products
  observed and retained in task/deferred queue.
- 120 actual HTTP responses, 127 fixture invocations; seven explicitly
  excluded out-of-scope local page tasks recorded as failed synthetic
  adapter outcomes, not server errors. Nine scheduler-skipped tasks.
- 1,437 deferred pages, discovery_lost=false, zero leased/pending tasks;
  report incomplete and coverage limited by page/discovery budgets.
- 1,344/1,344 same-byte saved SEO field comparisons with Scrapy/lxml.
  SQLite quick_check ok; zero foreign-key violations.
- Actual capture bytes 8,915,432; preserve raw response/DB/receipts locally.

The independent resolved same-origin anchor comparison initially found
111/112 pages different, although total occurrences on each side were
4,770. Exact delta on every differing page: one absolute bare-authority
href (http://127.0.0.1:19400) represented by Python urljoin/urldefrag
without a path, while SEOSled correctly retains HTTP retrieval root '/'.
No other address discrepancy. Do not suppress original result. The
arbitration script reopens the exact saved database and verifies all
112 source hashes, checks each of the 111 deltas is exactly that one
root occurrence, then independently supplies only the empty HTTP path
without normalizing any other spelling. Actual isolated Chromium on
three deterministic saved pages confirms anchor.href contains '/'.
Corrected comparator: 112/112 page target multisets equal, 4,770/4,770
occurrences. No runtime change; new unit test preserves query order,
explicit empty query and repeated path separators.

Original manifest SHA256:
3424a8d1ab12f140e87b5e5874f1b8b55ea09021f7f0174751e34ddf661dc2aa.
Original summary:
a32c97115da67c31c0b0aabf99ab2c9c989ce6c5bd8a94e8dc7461dc4dbf906a.
Independent arbitration:
78724f834dec8642bf22aabc5a6c768caa4d3354ca19bb9df9cf441121b91e87.
The initial arbitration command had a transcription error in the
expected summary hash and refused the input; corrected to the measured
hash before actual verification.

## Actual budget expansion on an immutable backup copy

The original 128-page budget database and manifests remain untouched.
experiments/woocommerce_live_spider_resume.py verifies the exact original
receipt identities, copies SQLite using its backup API, changes only
max_pages from 128 to 192 through allow_operational_changes, and checks
64 promoted pending URLs against the original deferred set. Actual live
local GETs with the same strict adapter. Hash all original terminal task
IDs, observations, attempts and edges; compare against the extended DB.

All 64 promoted URLs yielded new HTTP 200 product HTML responses,
768/768 saved field checks and 2,634/2,634 resolved internal anchor
occurrences match. No excluded or repeated original requests. All 136
original terminal task receipts unchanged. Final totals across both
invocations: 176 actual HTML pages (168 products), 2,112 equal field
checks, 7,404 matching internal anchor occurrences, 184 actual HTTP
responses including robots/maps. Queue remains limited with 1,608
deferred page tasks (new links increased the known population),
zero pending/leased, all 1,050 product discoveries retained and
discovery_lost=false. SQLite integrity ok, zero FK errors. The seven
original scope exclusions and nine skips remain explicit; this is
not a complete 1,050-product HTTP acquisition.
Continuation receipt SHA256:
fe9681a56420288154b1b614b63f0da6c97c8b645aa0cb971f200d42fd10d154.

## Expanded same-response JavaScript comparison

New experiments/woocommerce_sealed_js_scale.py. Select 20 unique pages
from the pinned expanded store's 34 actual source responses: four
listing/search/pagination/sort, six categories, five simple and five
variable product pages. Verify source and asset manifest identities
and individual response hashes. Prior 34 exact static assets plus two
explicit local fallback font files (woff and ttf, both HTTP 200) yield
36 authorized assets; no other network or actions. Reference uses
independent actual offline sandboxed Chromium and sealed typed assets.
Native production isolated replay with unchanged dependency policy,
actual observed robots, full JS strategy, same 1.2s wait.

20/20 reference addresses and 20/20 native DOM captures verified.
120/120 compatible field comparisons equal (titles, descriptions,
H1, generic robots, canonical placement/target, same-origin link
occurrence multiset). All 20 native render statuses partial, not
unrestricted; 45 reference blocked requests, zero reference page
errors, zero unavailable native local asset requests. 606 replay
attempts, SQLite quick_check ok and zero FK errors. No React witness
expected for this jQuery/WooCommerce application. The earlier pilot
verified actual variation form/plugin/data. No interaction or cart
operation performed. Total comparison 180.808 s in concurrent host
workload, not a live-network crawl speed result.

Summary SHA256:
c0fbcefd201971694c776bf3a787e270e3834b6048c197ea99360d1f3e446cbd.

## Measured large-document runtime investigation

Separate local List experiment, 16 deterministic size-spaced SpecsQA
DOMs (12 normal, four >2 MiB, existing 4 MiB option), identical staged
hashes and independent field receipts. Two fresh isolated databases.
Timed run elapsed 6.3573 s, process CPU 4.4531 s. Breakdown:
- parse/preparation 4.3556 s wall / 4.2812 CPU;
- write transaction inclusive (18) 1.9589 s wall / 0.1250 CPU,
  includes _apply_finish 0.0840 wall / 0.0938 CPU;
- mock HTTP transport 0.0321 wall / 0.0469 CPU.
All 192 saved fields and 6,298 anchor occurrences identical in timed and
cProfile runs. Profiling overhead makes cProfile elapsed 14.3669 s;
do not compare it as a throughput measurement. Top self-time includes
SQLite commit 2.47671 s, HTMLParser.parse_starttag 1.65542 s,
regex match 1.37303 s, goahead 1.05334 s; 299,781 start-tag parses,
about three passes for 99,902 source start tags. Parsing dominates CPU;
durable commit contributes meaningful wall time. P3 candidate:
investigate shared event tokenization with existing independent parser
semantics and evidence parity. No change to commit durability, no
performance claim from this small overlapped workload.

Profile summary SHA256:
fa2af99e8720c438fbdf6e6d952aa808f95415542fb61ad00a12dd035ba162e4.

## Full SpecsQA durable retrieval acceptance

Continue the same database from the prior verified time-budget checkpoint
using experiments/specsqa_scale_resume.py, after the previous owner
exited. Exactly the remaining 793 mock-backed page attempts, not a
fresh crawl. Preserve the capture-selection policy, 4 MiB option and
synthetic HTTP/robots boundary. Actual completed receipt: 2,030 HTML
tasks plus robots done, no pending/leased/failed/skipped/deferred
tasks. All 2,031 tasks have exactly one historical attempt. No
repeated requests, quick_check ok, zero FK errors.

All 24,360 (2,030 x 12) saved field digests equal the independent
same-byte reference receipts. 789,708 anchor occurrences, 642,097
same-origin, 102,322 whose targets are in the selected retrieval
sample; 6,929 distinct internal targets. DB 429,182,976 bytes.
Continuation and final verification elapsed 1,180.496 s in the
overlapping workload, not a live-network speed measure. Scope is
complete for this explicit List of saved DOMs, not for live Samsung
or the 132 additional fragment-state captures.
Final continuation receipt SHA256:
f21a696504b3737cb7c2bdf1b152da8ff63529422cbaa5bb2e4d29e5fab4b9d9.

The independent Graph Studio comparison reads the complete database
read-only, joins destination tasks via SQL rather than the production
URL dictionary, and checks exact cluster and edge-pair counts,
outside-sample occurrences and truncation flags. Initial eight
configurations (250/1000/2000/10000 page limits, both depth 1 and 2)
all match. At node limit 10000 all 2,030 pages are retained, but
50,000 of 642,097 internal occurrences are used; 42,705 of those
have targets outside the recorded page population. Cluster limit 18
plus remainder is correctly reported at depth two. Native queries
0.016–0.107 s in these eight local runs. This is a bounded display
projection, not complete graph coverage.
Graph arbitration SHA256:
0c81211aef893b334b482d995a2a5300ad6d0d456346540f285d0ba4cd8bdcf4.

Four additional configurations (50000/100000 node budgets, both
depths) also match. 250,000 and 500,000 internal occurrences retained
respectively; the maximum current budget covers 77.9% of all 642,097
internal occurrences, still explicitly truncated. Native measured
queries 0.34–0.69 s; depth two has 19 grouped clusters and 70/129
cluster pairs. All twelve tested projections match SQL. Full graph
aggregation without first-occurrence selection bias is a P3
investigation; keep resource bounds and explicit coverage flags.
Large graph receipt SHA256:
51bb013ea1fab9cf7fa0bad127880b822f124ae5a2e2b78d897370388f555880.

Twenty adapter contract tests (including previous fixtures) pass on
Windows Python 3.11.9 and 3.14.7. No new runtime dependencies or
production changes. Keep the expanded lab idle on its restricted
listener for reproducible future tests; no active acquisition after
the completed experiments. Full real-site P2 gate remains open:
only 168 of the 1,050 local products were fetched in these Spider
stages. The subsequent complete product-sitemap List acquisition is
recorded in [woocommerce-full-catalogue-1.0.md](woocommerce-full-catalogue-1.0.md).
Full original production-site HTTP/JS coverage is not established;
Samsung was sealed DOM replay, and Magento not deployed.

## Reproduction

Use pinned local lab and fresh private outputs. Run
woocommerce_live_spider_review.py --live-local --pages 128 --output <new>,
woocommerce_link_arbitration.py --sealed <original> --output <new JSON>,
woocommerce_sealed_js_scale.py --source <scale inventory> --assets
<scale JS manifest> --live-local-fonts --output <new>,
specsqa_runtime_profile.py with the existing pinned archive, manifest,
full receipts and staged body directory. No raw corpus in Git.
