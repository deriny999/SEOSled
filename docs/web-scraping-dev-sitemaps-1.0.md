# P2 — full public sitemap inventory checkpoint

2026-12-01. Engine 0.6.0-dev.11. Tested code 5b5d4a51bd3dd074d17b9aff8e742421aa337eca. Public website explicitly selected by the operator: https://web-scraping.dev/. The published scenario says 50 child maps x 100 URLs; actual XML inventory, not the published count, is authoritative.

## Safe collection and comparison

One bounded collection: robots.txt, seed HTML, both explicitly declared root XML maps, exactly one level of 50 same-origin XML child maps. Single lane, >=2.5 s between completed requests and the next request, verified TLS, no redirect following, no recursive expansion, no auth, no cookie carry-over, no proxies, retries or target-page collection. Every child address is independently scope-validated against the strict sitemap index and Protego robots policy. 2 MiB per decoded body, 32 MiB corpus, 300 s budget. Network stops on unexpected status or unsafe scope.

All collected body SHA-256s verified before replay. Strict independent lxml XML parser, separate invalid/unavailable states; bounded whitespace-repair diagnostic only, never counted as valid. Actual production Spider durable SQLite replay with max_pages=1, max_discovered=128 and virtual clock. It uses only the captured responses. Exact sitemap edge multiset and preservation of expected page candidates are compared; there are no invented responses for uncaptured URLs.

## Verified evidence

[One-shot hosted run 46661945592](https://github.com/deriny999/SEOSled/actions/runs/46661945592), job 142693591326. Two offline mock tests passed before live collection. Collection: 54 HTTP responses, 384028 decoded bytes, 133.499 s; interval 2.5 s, no halt. Manifest SHA-256 4832f2d90e6f233dd081f337ffc178daf927bd75f82f7bfb27313389947b2289.

| Criterion | Result |
|---|---:|
| Child XML maps | 50/50 valid |
| Actual child page occurrences | 5001 |
| Distinct valid listed page URLs | 5001 |
| Reference and native sitemap edges (50 child locations plus listed pages) | 5051 / 5051, exact multiset |
| Map classification disagreements | 0 |
| Reference unavailable | 0 |
| Missing expected sitemap page candidates | 0 |
| Deferred page URLs (includes non-sitemap seed discoveries) | 5011 |
| Page fetches | 1 (seed only) |
| Offline fixture attempts | 54, every captured response used once |
| Lost discovery | false |
| SQLite quick_check | ok |
| Foreign-key errors | 0 |
| Declared delay / minimum virtual reservation gap | 2 s / 2 s |
| Report complete | false, page/discovery budget explicitly disclosed |

The actual 5001 URLs differ from the published 5000 expectation; this is a fixture inventory difference, not a crawler error. All child maps were valid. The malformed root map was separately recorded and rejected by both parsers as in the initial pilot; no strict-map discrepancy. No 5001-page network crawl occurred. The deferred queue remains incomplete by design. This does not establish completeness of the unvisited HTML graph, page metadata, or live competitive throughput.

Raw bodies and detailed per-map results existed only on the ephemeral runner. No raw corpus or user data uploaded; the aggregate run logs and manifest identity remain. Reproduction uses a new directory and explicit live opt-in only when needed:

- `python -B -m unittest -v test_web_scraping_dev_sitemaps`
- `python -B experiments/web_scraping_dev_sitemaps.py collect --live --root /new/local/corpus`
- `python -B experiments/web_scraping_dev_sitemaps.py replay --root /new/local/corpus --output /new/local/review`

Independent environment: normal requirements and Scrapy 2.20.0. The temporary PR-only workflow is removed before integration; no regular CI network crawl. Next P2 steps are bounded trap/transport and JS validation, independent SiteOne comparison and approved representative production-site comparisons. The operator's Windows device was unavailable; no change was made there.
