# P2 - Pololu candidate and observed robots denial regression

Base PR #109 integrated at 444be44ba4548641558023aeded2952e2caa5639
after exact-head Windows/Linux CI 47787898257 PASS.
Operator approved independent bounded public merchant selection.
This does not override an origin's access restrictions.
Engine Dev.29, app Dev.30 unchanged.

## Fixed candidate scope

First-party catalogue and ordering pages confirm a real merchant
with nested categories, detailed product tables, product variants
and separate parameter-comparison pages. Reviewed links:
https://www.pololu.com/category/51/pololu-metal-dc-gearmotors
https://www.pololu.com/category/60/micro-metal-gearmotors
https://www.pololu.com/category/167/20d-metal-gearmotors
https://www.pololu.com/search/compare/51
https://www.pololu.com/search/compare/60
https://www.pololu.com/product/3036
https://www.pololu.com/ordering

The actual comparison pages have category and parameter controls.
The separate select-variant form is not part of this pilot.
No form submission, query enumeration, cart or account actions,
external assets, redirects, retries or recursive collection.
One honest agent, five-second post-response minimum,
two-MiB body/12-MiB corpus/120-second bounds, fresh robots first.
The research browser could not obtain robots.txt. This was not
treated as an allowed policy or as a specific server status;
the one fresh explicit policy preflight was therefore performed.

## Actual observed preflight

GET https://www.pololu.com/robots.txt returned HTTP 200, text/plain,
378 bytes, 0.597 seconds elapsed for the stopped pilot. The
wildcard group explicitly disallows /search and /search/.
Both independent Protego and native robots implementations agree
on the exact six addresses: four ordinary category/product pages
allowed, two comparison pages denied. The fixed all-or-nothing
scope stops before any catalogue HTML request. None of the six
was fetched by the collector. No fallback spelling, new agent,
proxy rotation or retry.

Manifest SHA-256 abf8aa1df07f514a18393a61ded7406fd9b1f057b0957fe98bb5bcef3d7b8f09.
Observed robots body SHA-256 12f966e37e27a1bf457915ca8995ce6ab18f79c98be3680651ff2d9e5f104bb9.
The original incomplete capture remains immutable.

## Actual native denied-URL regression

Replay only the captured robots response in a fresh actual native
List scheduler, with the two specifically denied comparison URLs.
The four allowed but unattempted routes are not included in this
replay. Network-client construction is forbidden. Both interpreters
save one robots HTTP 200, two skipped/robots page tasks with
zero attempts, no HTTP status or parsed observations, zero edges.
The queue is terminal (complete=true), but ready_for_analysis=false
and html_pages=0. A terminal skipped queue is not a completed
HTML audit. All 18 selected native finding states remain UNKNOWN:
two http.page, ten agent-specific index.noindex, two missing
Title, two missing canonical and two orphan states. No false
missing-metadata or graph findings.

Both actual interpreter receipts and durable task/edge/attempt
projections match: 48a4911a62303a0c982849b5787a25867ae41b3dd6b4e4e4ad94f7d9eabc8f17.
Ten related tests pass per interpreter (five new Pololu
contracts and five previous OBP contracts). Optional independent
robots-library checks skip when that dependency is unavailable
in the ordinary application environment.

The six-page source replay is prepared but intentionally
unexecuted. The candidate cannot establish the remaining live
filtered-merchant gate; do not scale the four ordinary addresses
as a substitute. No new catalogue corpus, real filter interaction,
full DOM or site-acceptance claim.

## Next gate disposition

Retain P2 live authorized merchant-facet coverage as open.
The completed archived merchant, isolated store facet-pair and
206-route React evidence remains accepted in its own scope.
Avoid repeatedly selecting ordinary stores whose relevant
filter/compare routes are denied. Continue independent P3 checks
allowed by the roadmap's parallel-work rule, using isolated
fixtures and measured acceptance gates; do not close P2 or
publish a stable release based on those checks. No automatic
change of operator installation, scope or runtime security.

Offline reproduction:
`python -B -m experiments.pololu_denial_review --root <sealed-halt> --output <fresh-review>`.
