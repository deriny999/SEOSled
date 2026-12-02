# Full local WooCommerce catalogue acceptance and P3 feasibility

2026-12-02. Runtime remains 0.6.0-dev.22. PR #50 integrated at
5b3356aff455645ca330a847424c09da1ee17b7f after exact-head Windows/Linux
CI 46909569833 passed.

## Fixed catalogue population

The 1,050 product URLs come from actual WordPress product sitemap HTTP
responses in the already authorized isolated WooCommerce Playground lab.
The current loopback application revalidated the complete population and
the actual robots body before each bounded invocation. The source and
previous live Spider evidence remain pinned and immutable.

The full-catalogue adapter uses the existing concurrent List scheduler
(two lanes, one SQLite owner), strict product URL allowlist, actual local
HTTP GET only for uncaptured products, and sealed earlier HTTP responses
for products already captured. No general private-IP transport changes,
no external network, cart actions, account or admin requests. This is
complete HTTP acquisition for the explicit product sitemap population,
not unrestricted Spider traversal or a live original public-site crawl.

184 unique product captures came from previous expanded-store inventory
and Spider stages (20 + 102 + 62, with duplicate samples removed).

## Initial failure, preservation and recovery

First bounded invocation retained 258 successful HTML pages (184 prior,
74 actual new), plus actual robots, 790 pending and two failed product
attempts (0235 and 0236, local ReadTimeout). No leased or skipped tasks.
Independent audit of saved evidence: 3096/3096 fields, 10642 internal
occurrences, 11158 total anchors; valid SQLite, zero FK errors.

Host diagnosis identified an abandoned descendant of the earlier
SpecsQA inventory experiment, not the current crawler: approximately
54 GiB private allocation, causing memory pressure. The exact process
identity was checked before terminating only that experiment process.
Available physical memory recovered to approximately 45 GiB. Temporal
association with the two timeouts is observed, not a proven server
root-cause analysis. No other user processes or system settings changed.

No runtime mechanism was used to erase/requeue terminal failures.
The original failed checkpoint is retained; a separate acceptance
database imports the 258 verified successful captures and uses the same
product population. This is a new List run, not continuation of original
task IDs. Both original failed URLs were subsequently successfully
captured. The initial failed audit's 258-page evidence and two failures
remain explicit. Repeated recovery validates both pinned receipt and
database hash, exact prior bodies and the capture inventory.

Original failed database SHA256:
5e35cf7525588ef143a2807c29bf6ea8f200c073e6854ffcbbd80dfb70fe96d1.
Original failed checkpoint receipt:
dcb595e24f18cbdc2617d87a62b4fadf1694a6dba937514e0bc78d333e07bf23.
Imported successful capture inventory:
bcebba35bf39e6e399ee6884555441642582765de7ba584daafcd9107317171c.

Recovery invocation 1: 259 sealed replays including robots, 714 actual
new product responses. Cooperative deadline pause at 972 products
verified / 78 pending, 973 done incl robots, no failures or leases.
11664 matching fields and 40048 matching internal occurrences.
Elapsed 915.439 s includes verification, not a production speed claim.
Recovery invocation 2: same recovery database and profile, exactly 78
remaining actual local HTTP responses, no repeated product fetch. Final
verification and receipt elapsed 106.126 s. In both runs two additional
actual HTTP preflight requests (product sitemap and robots) are
reported separately from scheduler attempts. Earlier two failed requests
remain in the original database.

## Final independent acceptance

- 1050/1050 distinct product pages with successful actual HTTP source
  evidence; 184 earlier captures and 866 newly acquired across the
  initial/recovery stages. Final acceptance database: 1051 terminal
  successful tasks including robots, exactly one historical attempt
  per task; no pending, leased, failed, skipped or deferred tasks.
- 12600/12600 saved SEO field digests equal independent Scrapy/lxml
  projections on identical HTML bytes (1050 x 12 fields).
- 1050/1050 resolved same-origin anchor multisets equal; 43260
  internal anchor occurrences and 45360 total anchor occurrences.
- 945 simple and 105 variable products, 315 distinct actual variation
  identifiers, three variations on every variable product, none on
  simple products. Independent product H1/JSON-LD identity, 1050
  JSON-LD scripts and exact native/reference type sets match; all
  products have Product, all simple have Offer, all variable have
  AggregateOffer. Zero mismatches.
- SQLite quick_check ok, zero FK errors. Capture bytes 82323795.
  No original user installation or workspace data modified.

Final recovery checkpoint 1 SHA256:
23d4724fcf8edbf4c8402aaeeee0838c3c825aaf682e4b9ef63d648cbef3ae0e.
Final recovery receipt:
b361352b1c83215bc2f66ee483d4f63e9bf471c6ab7a3a1062abd78c850de1dd.
Final product evidence receipt:
3bb4c24565220ba12d11af302189fcec95c0ea4f60bf2e7419ad819e020e586a.

Full local product-population acquisition/independent field/variant gate
is complete. Existing 176-page live-local Spider and 20-page isolated
partial DOM comparisons remain distinct evidence. The entire P2
representative authorized public production-site gate is still open;
do not infer arbitrary-site correctness or complete JS hydration.

## P3 graph aggregation feasibility (experiment only)

Use completed 2030-page SpecsQA durable database, same read-only
snapshot and source sample as Graph Studio. Independent streamed exact
occurrence counts and SQL destination-join grouped counts agree on
250, 1000 and 2030 pages. At the 10000-node selection, baseline prefix
is 50000 occurrences while exact aggregate covers all 642097 internal
occurrences: 102322 targets inside selected population, 539775 outside.
153 cluster pairs. ABBA median stream 2.730112 s, SQL 0.661208 s.
Concurrent workload/caching may affect times. Python traced allocation
peak for separate stream trial 151704 bytes (not total process RSS).

Bounded SQL candidate uses one pinned query-only transaction and a
COUNT of at most cap+1 eligible occurrences before grouping. It rejects
over-budget queries rather than publishing an unmarked prefix; one
15-second deadline covers preflight and grouping. On the full sample,
three-trial median 0.923303 s including preflight; all counts and pairs
equal independent exact results. The 100/500000 row cap controls reject
correctly. Feasibility cap 1000000 occurrences; no production limits,
defaults, UI or database changes. Larger/other graph shapes and
time/space limits require validation before integration.

Exact aggregate receipt SHA256:
4228ee13288eed1ca319acd8136c8bdc5689ba73965bc3f99e580b94a94bba23.
Bounded SQL receipt:
2537fde0dd743d08993a87cfb4cc84fec4ab5aab99af95bafc634c1eb9309a19.

## P3 shared HTML event feasibility (experiment only)

One SourceHTMLParser tokenizer dispatches events to existing PageParser,
ContentParser and MarkupParser delegates, with source position/raw
start-tag evidence and separate extractor states. Foreign-scope
divergence fails the experiment rather than suppressing evidence.
12 malformed/foreign/script/rawtext/legacy-query/XHTML fixtures and
16 exact size-stratified real SpecsQA DOM captures compare full three
component results including references, contexts and locators, not
just the selected 12 fields. ABBA repeated trials:
- Python 3.14.7: median ordinary 4.849045 s, shared 3.618912 s
  (25.37% lower elapsed).
- Python 3.11.9: median ordinary 4.888276 s, shared 3.396699 s
  (30.51% lower elapsed).

Full equality on tested inputs. This is narrow parser feasibility,
not end-to-end speedup or a production parser replacement. Resource
extractor, all HTTP/rendered observation semantics, full corpora and
larger malformed-input matrix remain to be tested before integration.
No new dependency or runtime version change.

Modern receipt SHA256:
41f7e8ae46d3ab739f9fc58ba407254e1cb13243204bc5c553b5665d326e5bb8.
Legacy receipt:
486235dfe1f8e37276019a4cb796a3ff210bbee46eaf7b5a8d00061c1e84e379.

## Integration and CI

29 adapter/experiment contract tests pass on native Python 3.11.9 and
3.14.7, including previous SpecsQA/WooCommerce fixtures. Post-merge
CI 46920104012: Linux pass, Windows one existing
test_blocked_main_navigation_keeps_source_and_records_target failure
(browser_timeout, 518 tests, eight skips). Exact-head PR #50 CI passed;
runtime unchanged. Ten independent local repetitions on 3.11.9 pass
without changing timeout or assertions. Requested rerun of the
unchanged failed Windows job 143598863355; root cause not reproduced.
Require successful CI before merging this experiment checkpoint.

## Reproduction

Use the pinned isolated lab and private evidence directories. Run
experiments/woocommerce_catalogue_acceptance.py with --live-local
--owner-exited --prior-root <private captures root> --output <checkpoint>
--receipt <fresh receipt> and bounded --requests/--seconds.
For the specifically verified failed checkpoint add --recover-from
<original checkpoint> --failed-receipt <original audit receipt>; use a
separate output and preserve original data. Run
woocommerce_product_evidence_review.py --checkpoint <completed>
--output <fresh JSON>. Use graph_full_aggregation_review.py and
graph_sql_budget_review.py with --database <completed SpecsQA DB>
--output <fresh JSON>. Shared tokenizer experiment:
shared_html_events_review.py --archive <pinned archive> --manifest
<pinned manifest> --staged <verified bodies> --output <fresh JSON>.
No raw archive, raw captures, database files or private paths committed.
