# P2 public SEO sandbox — initial real pilot

2026-12-01. Engine 0.6.0-dev.10. Operator approved web-scraping.dev and an isolated local Spree Commerce store as complementary test environments. Prior external-scale PR #24 passed Windows/Linux CI 46648968346 and merged at 39531de92ebfa414156bd3b451f0a51433b9ec93.

## Scope and safeguards

Public test platform: https://web-scraping.dev/. Published scenario inventory and robots policy checked (https://web-scraping.dev/robots.txt). One explicitly selected read-only GET collection: 36 page URLs, three sitemap URLs and robots.txt; only exact approved same-origin addresses. One HTTPX client, TLS verification, no external redirect following, auth, cookie carry-over, proxy, retry, recursive sitemap or trap expansion. Protego explicitly gates each GET; minimum 2.5 s after previous request completes, increased for a stricter supported declared delay. Stop on rate/outage/403 or unsafe/oversize input. 2 MiB decoded per-body, 32 MiB corpus, 180 s collection budget. No requests to the robots-denied trap.

Independent Scrapy/Parsel/lxml extraction uses the same saved HTTP response bytes as SEOSled's production parser. Exact hash verification before replay. Actual durable SEOSled List scheduler then receives only those captured responses; no live calls. Separate lxml XML parser rejects unsafe DTD/NUL, uses no entity expansion or network, bounds gzip expansion. This is not an independent comparison of transport speed/status acquisition, unrestricted browser DOM, or a whole-site crawl.

## Execution

Windows operator computer did not respond to Desktop Commander and subsequently reported Offline. The approved small live pilot ran in an isolated GitHub Actions runner with read-only repository permission. The temporary one-shot PR workflow is removed before integration; ordinary CI is offline. No raw HTTP bodies uploaded or committed. They existed only in the ephemeral runner; aggregate logs remain available, but the original corpus is not retained for later byte-identical replays. Local reproduction writes a new explicit output directory.

First collection (run 46656730153, commit 8872a467421431a560e8579c23460c9bdc026447): 39 HTTP responses, 1 robots-blocked address, 289450 decoded bytes, 99.027 s, no acquisition halt. The independent XML comparator raised XMLSyntaxError for whitespace before an XML declaration. That run is a harness failure, not a proven SEOSled defect. Corrected harness reports invalid syntax separately and continues; two offline MockTransport tests passed for robots, external and uncaptured redirects, valid XML/gzip, invalid XML rejection and immediate stop on 429.

Second collection/replay (run 46657446565, job 142677607331, tested commit 3e648c04c8610e28162eeacdac73f68cf6a126ea): 39 HTTP responses, 1 blocked address, 289379 decoded bytes, 97.222 s, no acquisition halt. Independent test-only fixtures are not counted in these results.

| Criterion | Observed result |
|---|---:|
| Selected page URLs | 36 |
| Actual observed page responses | 35 |
| Robots decisions agreeing | 36/36 |
| HTML observations | 25 |
| Status agreement on observed responses | 35/35 |
| First-value title, description, H1, HTML canonical, HTTP canonical, generic meta robots and X-Robots-Tag (each) | 25/25 |
| Full observed metadata value lists (same seven families, each) | 25/25 |
| Same-origin link occurrences | 240/240, all 25 comparable pages |
| Redirect destinations | 10/10 |
| Sitemap index | 50/50 child entries |
| Invalid XML maps | sitemap.xml and sitemap.xml.gz both rejected by both parsers |
| Durable List replay | 36 saved pages; 36 fixture attempts incl. robots; no stop reason |
| SQLite quick_check | ok |
| Robots trap | skipped, never fetched |
| External origin fetched | no |

HTTP status comparison uses identical acquired responses and does not test independent live transport. The blocked page is shared in the declared population but has unavailable HTTP/SEO fields, not a match. Ten redirects have non-applicable HTML metadata; 25 HTML pages have non-applicable redirect target. Empty optional fields may agree. The 50 child sitemap entries were compared but not followed; no 5000-page live coverage claim. The static JS-link route intentionally has zero initial anchors; no rendered-link claim.

## Confirmed production limitation: Crawl-delay

The actual saved robots policy declares Crawl-delay: 2. Offline deterministic durable reservation test: configured interval 1.0 s, robots reserved at t=1000, finished at t=1000.1, the scheduler grants the next page reservation at t=1001.0. Independent Protego reports declared delay 2.0; production probe reports declared_delay_enforced_at_probe=false. This is an optional robots extension, not a failure of RFC 9309 Allow/Disallow matching. The real acquisition was paced at >=2.5 s; no violation in the pilot.

Next versioned runtime change: retain existing robots matching behavior and implement conservative declared crawl-delay for applicable user-agent groups. Never shorten an operator interval, durable Retry-After/host recovery gate, pause/resume reservation or render-dependency gate. Test exact/wildcard and repeated groups, invalid/large values, initial robots fetch and refresh, concurrent lanes, browser dependencies, persisted deadlines and operational changes. No silent cap that makes a valid requested delay shorter. Installed upgrade and cross-platform acceptance required before runtime integration.

## Remaining scoped work

1. Correct and verify declared-delay handling.
2. Extend public fixture coverage in bounded phases: sitemap child samples, known redirect loop and trap limits (prefer archived/offline for large or endless cases), malformed/oversized/slow transport, JS-only discoveries and partial coverage. Do not trigger deliberate shared-service rate-limit stress or global report reset.
3. Independent SiteOne Crawler comparison. Official CLI docs (https://crawler.siteone.io/configuration/command-line-options/) and https://docs.rs/crate/siteone-crawler/latest/source/README.md describe URL-list support with a caveat: explicitly listed URLs bypass robots filtering. Verify the actual installed version, prefilter and bound scope, disable unneeded requests and use an isolated local/replayed corpus where possible. Do not use it on the prohibited trap.
4. Local Spree store: official https://github.com/spree/spree and https://github.com/spree/storefront currently document a Next.js 16 / React 19 storefront and a full-stack setup needing Node.js 24+, Git and Docker. Pin actual release/commit and dependencies after checking local host capacity; use separate Docker project/ports and synthetic products/categories/variants/translations, no customer data, payments, external analytics, emails or public deployment. SEOSled's existing HTTP transport denies nonpublic IPs; do not weaken SSRF protection for this fixture. Capture through an explicitly local independent adapter and replay exact verified responses with the production crawler. Confirm the actual local environment before bootstrapping.
5. Representative authorized commercial/editorial/JS site comparison remains the P2 gate. Neither this small public test site nor Spree seeded data closes it on its own.

Reproduce: install the normal requirements and the verified independent Scrapy 2.20.0 environment. Run `python -B -m unittest -v test_web_scraping_dev_pilot` offline, then `python -B experiments/web_scraping_dev_pilot.py collect --live --root /new/local/corpus`; follow with `python -B experiments/web_scraping_dev_pilot.py replay --root /new/local/corpus --output /new/local/review`. Do not repeatedly recollect merely to test the parser. Keep responses and detailed evidence outside Git.
