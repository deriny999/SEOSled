# P2 — real local WooCommerce lab and SpecsQA durable scale checkpoint

2026-12-02. Runtime dev.22 unchanged. PR #48 full SpecsQA DOM comparison
integrated at 9d4c2b97aeb0b04bb3f32b3d97ebf8989b39ac4e after exact-head
Windows/Linux CI 46889458044 passed.

## Docker-free live-local application

The home Ubuntu SSH/container access blocker remains. WSL user namespace
preflight succeeds, but the system Docker socket denies access and the
rootless engine/mapping helpers are not installed. No permission, firewall
or system service changes. Use official WordPress Playground CLI instead
of bypassing those constraints:
https://wordpress.github.io/wordpress-playground/developers/local-development/wp-playground-cli/
https://developer.woocommerce.com/docs/getting-started/scaffolding/

Pinned npm @wp-playground/cli 3.1.67, Node 24.21.0, PHP 8.3 WASM,
WordPress 7.1.5, WooCommerce 11.3.1, Storefront 4.6.2. Install in a
separate fresh lab directory (npm install --save-exact --ignore-scripts).
Package-lock SHA256 bfcfa396d962859b688990e16591429107c84a5dae6d328149c1e97757240c36.
CLI source uses listen(port) without a host. The lab-only preload
experiments/woocommerce_lab/loopback-only.cjs restricts every permitted
TCP listener to 127.0.0.1:19400 (port zero allowed for local probes).
Verified actual OS listener address. No auto-login, no site egress
feature, WP_HTTP_BLOCK_EXTERNAL and DISABLE_WP_CRON set; no host directory
mounts or production stores. Startup downloads use official pinned packages.
The two-worker expanded lab is left idle on loopback for repeat testing,
not conducting a background crawl. The original pilot was stopped.

Pilot seed: 30 synthetic products, six variable products, 18 variations,
nine nested categories. Scale blueprint generated deterministically:
1,050 products, 105 variable products with three choices each, 40
department/category terms. WordPress and commerce/variation JS are actual
upstream software; products are synthetic. Verify exact product URL set
via live sitemap and ten sampled variable forms (30 distinct variation IDs
across their respective forms), ten simple products have no variation
form. Do not treat the intended 315 total variations as independently
enumerated from all 105 variable pages.

Reproduce by copying the blueprint and preload into the isolated npm
directory, then run:

```sh
node --require ./loopback-only.cjs ./node_modules/@wp-playground/cli/wp-playground.js server --port=19400 --wp=7.1.5 --php=8.3 --workers=2 --blueprint=./blueprint-pilot.json --define-bool WP_HTTP_BLOCK_EXTERNAL true --define-bool DISABLE_WP_CRON true --verbosity=normal
```

Generate the scale blueprint with make_scale_blueprint.py in the same
fixture directory; use --blueprint=./blueprint-scale.json on a fresh
lab (stop the prior listener first). Do not bind the application to a
public interface or use these commands on an existing store.
The upstream CLI warns that fewer than six workers can deadlock;
both tested boots and selected HTTP requests completed successfully.
Do not infer production PHP speed from WASM fixture timings.

## HTTP, sitemap, browser results

All acquisition is explicit local GET without redirects/cookies; no
requests to public production domains. Exact same-byte Scrapy/lxml
comparison reuses the twelve-field WCXB projection. Chromium offline,
sandboxed, dead proxy; fulfill only sealed documents and allowlisted
local static assets, close WebSockets, block external/unknown requests.
Production SEOSled replay uses unchanged policy; injected loopback
responses do not establish production private-IP transport support.

| Test | Actual result |
|---|---:|
| Pilot source HTTP routes | 44/44 HTTP 200 |
| Pilot source field checks | 528/528 equal |
| Pilot isolated JS / fields | 3/3 captured; 18/18 equal |
| Expanded actual product sitemap | 1050 expected / 1050 observed |
| Expanded category sitemap | 40 |
| Index and two selected child maps | 1096 location checks, all equal |
| Expanded source sample | 34/34 HTTP 200; 408/408 fields equal |
| Expanded JS source sample | 4/4 HTTP 200; 48/48 fields equal |
| Expanded isolated JS | 4/4 captured; 24/24 fields equal |

Real variation JavaScript and jQuery witnessed on the sampled variant
pages, including product 1050; no reference browser errors. Pilot and
expanded native DOMs are all partial (external fonts/emoji, cart AJAX
and blocked worker requests, unavailable local dependencies).
Pilot captured 32 assets/605008 bytes, 16 reference blocks and three
unavailable image dependencies in native replay. Expanded fixture
allowlists only the three precise generated placeholder WebP names;
34 assets/619140 bytes, 10 reference blocks, four native missing
font fallback requests (fa-solid-900.woff, one per page). No weakened
production policy or claim of unrestricted DOM completeness.

Replay actual robots and product/category sitemap bodies through
production Spider with max_pages=1: 1050/1050 expected product URLs
present in sitemap edges and task/deferred queue, 1113 deferred page
tasks, discovery_lost=false, zero active leases, SQLite quick_check
ok and zero FK errors. Four unrelated sitemap bodies not acquired:
explicit failed observations, report complete=false. Nine fixture
attempts, including one actual captured HTML seed. This verifies
discovery and durable budget handling, not a full 1050-page HTTP crawl.

Receipt SHA256:
- pilot summary 453f9a1e3909b35e685ad1672b760d7446d984394434902fcda03c5bf91f3863
- expanded inventory summary 1102705401286fbc8c62bc73dd3ac59ea12093667560e26124c88836608426bb
- expanded Spider summary c71a8b1e890c66c7adb041a0c5305fbe6fd398af3fc399f27daed8d352908400
- expanded JS summary 835a78db9381f88c660ae5b2f00762d16fc7df86f9ac6c13292f199bad2c2a2c

Reproduction scripts: woocommerce_playground_review.py --live-local
(pilot, --scale-js for four expanded routes), woocommerce_scale_inventory.py
--live-local, woocommerce_sitemap_spider.py --sealed <inventory output>.
Use --output fresh directory. No raw page captures in Git.

## SpecsQA larger durable List checkpoint

Same pinned corpus from specsqa-dom-1.0.md. For each of 2030 normalized
retrieval URLs, prefer the fragment-free original capture, otherwise
the first member in lexical order. Preserve 132 other DOM captures as
separate archive evidence. Stage 3,247,194,395 bytes in a private directory,
verify member and receipt hashes; actual HttpTransport with MockTransport,
one SQLite owner, no live origin network.

First bounded invocation: 129 attempts (128 pages plus synthetic robots),
1902 pending; close/reopen same database. Second invocation: 1109
additional page attempts, time_budget reached. Final queue is 1237 HTML
pages plus robots done, 793 pending, no leased/skipped/failed/deferred
tasks. DB 257282048 bytes. The original experiment adapter incorrectly
required the full request budget even when time_budget safely stopped
the run; process exit 1 reflects that harness assertion, not a crawl
integrity error. Adjusted adapter retains partial completion receipt.
Added bounded continuation/zero-request verification script; only run
after previous owner exited. The actual zero-request check reopened
the existing DB and confirmed 14,844/14,844 saved field digests,
477028 anchor occurrences, 383527 same-origin, 55844 targets in selected
retrieval sample, each completed task one attempt, pending none,
quick_check ok, zero FK errors. No page re-request in verification.
Receipt SHA256 e0d1beffd30f43eee5da91444fdb5b5a9a1ef4f5ca74e066036dc1b0b924c9da.

The continuation script was subsequently executed: see
woocommerce-live-spider-1.0.md for the completed 2,030-page acceptance,
24,360 matching stored fields and independent graph arbitration. Local 1367.20 s stage plus
replay elapsed includes competing lab setup and is not a live crawl
speed result. Twelve adapter tests pass on native Python 3.11.9.
Full representative-site P2 gate remains open for broader live HTTP/JS
coverage and independent production-site evidence. The saved-DOM queue
was subsequently completed. Magento not deployed. No new engine release.
