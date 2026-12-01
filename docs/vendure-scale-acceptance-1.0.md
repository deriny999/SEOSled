# P2 — full sealed Vendure source acceptance (closed within declared scope)

**Follow-up (2026-12-02):** [full SiteOne commerce source comparison](siteone-scale-1.0.md) completed on all 2274 archived pages. Earlier SiteOne scale-pending statements below are historical. Other declared limitations remain.

2026-12-01. Integrated engine 0.6.0-dev.13 at f479575dc34fbb78aa420e5fdaa78ec994ac18c4 (PR #33 merged after Windows/Linux CI 46734371469). This is an experiment-only evidence follow-up.

## Execution prerequisite resolved

The previous attempt to process the corpus was blocked by the remote client before execution. The official Desktop Commander support procedure clarified that this is not a server permissions error: https://desktopcommander.app/help/troubleshooting/tool-call-blocked-by-safety-checks . A subsequent unchanged command retry was accepted and reached the server. Its initial Git clone failed with a TLS connection reset through the configured proxy. Read-only direct Git query returned the exact accepted main commit. A separate checkout and Python 3.12.3 virtual environment were then created using the working public Git/PyPI route on a per-command basis, with no global proxy, TLS verification, security settings, privileged access, or existing services changed. Scrapy 2.20.0, lxml 6.2.1 and pinned core requirements installed; pip check passed. One initial shell quoting error was corrected before any setup ran. The capture was not copied or collected again. Intermittent client checks may recur; use the supported unchanged-retry/review procedure rather than altering the command to evade it.

## Verified full source and durable acceptance

Actual `experiments/vendure_local_acceptance.py --case scale` ran directly on the authorized Ubuntu host holding the immutable corpus. Verified all 2274 body hashes and exact manifest SHA-256 c1486d330170c5bdb58e54f26c127f633f777b60f4641dbf09e411e029c3427a (367286538 bytes). All ten route strata, both locales and both known-missing controls verified. No actual network fetch in the comparative source/replay stages.

| Stratum | Responses |
|---|---:|
| Product | 2108 |
| Home | 2 |
| Collection | 18 |
| Collection pagination | 54 |
| Collection sort | 36 |
| Search pagination | 14 |
| Search term | 8 |
| Facet | 24 |
| Combined facets | 8 |
| Known missing | 2 |
| Total | 2274 |

| Acceptance metric | Verified result |
|---|---:|
| Shared HTML URL identities | 2274/2274 |
| HTTP status, first Title, Description, H1 (each) | 2274/2274 |
| Full metadata field families (seven) | 15918/15918 |
| Same-origin anchor occurrences | 59120/59120 |
| Pages with matching anchor multisets | 2274/2274 |
| Shared unique requested link pairs | 38322/38322 |
| Extra URL identities, different full-value or link checks | 0 |
| First applicable HTML canonical projection | 58 matched, 2216 unavailable |
| First generic meta robots projection | 2274 unavailable |
| Unavailable full-value/link checks | 0 |
| Durable List attempts | 2275 (2274 pages + synthetic robots) |
| SQLite integrity / foreign-key errors | ok / 0 |
| Known missing soft404 candidates | 2/2 |
| Additional soft404 candidates | 0 |
| Receipt state | matched_within_declared_scope |

The seven full-value families are Title, Description, H1, generic meta robots, X-Robots-Tag, applicable HTML canonical and HTTP canonical; matching empty lists are distinct from absent evidence. The first-field comparator deliberately withholds non-head canonical and agent-scoped robots cases; these are not counted as comparable first-value matches. All recorded HTTP responses were 200. This is an identical-source static List comparison, not independent live transport, full Spider graph discovery, hydration parity or search index verification.

Actual source processing 71.027 s, durable processing 69.675 s; combined 140.702 s, invocation completed 142.22 s. Receipt SHA-256 a9fec15b983afd83e8f50359b142bf141cba7cdd810b8d86f538cb441c34492f, source summary ea0fb9357a7e55c13b8981f5d3bdfa68bcc125e82318023a66620f0f1794a134, durable summary c2c72f7690f60ac0ce7d7af54f77c41025c15abedf1f3fb839a2b7065ecf564a. Outputs remain private on the lab host; no raw capture or local host identifier committed. Both commerce services still active after the run.

## Technical observations requiring separate interpretation

Canonical declarations: 2216 body-only (all 2108 product routes and 108 collection/pagination/sort routes); two head declarations on locale home routes; 56 routes without canonical. Generic noindex observed on 56 search/facet/missing routes. Durable rule results: HTTP 2274 PASS; possible soft404 2272 PASS and 2 FAIL; H1 missing 2272 PASS and 2 FAIL; canonical missing 2 PASS and 2272 FAIL; canonical invalid 58 PASS and 2216 FAIL; canonical conflict 2274 PASS; two canonical targets UNKNOWN. The generic noindex rule is not an automatic indexing error and the soft404 pattern is not a verified Google index status.

Next.js documents streaming metadata after initial UI and disabling it for HTML-limited User-Agents, as well as differing 200/404 status for streamed/non-streamed notFound() responses. See https://nextjs.org/docs/app/api-reference/functions/generate-metadata , https://nextjs.org/docs/app/api-reference/config/next-config-js/htmlLimitedBots and https://nextjs.org/docs/app/api-reference/file-conventions/not-found . Preserve raw source placement; do not infer search-engine rejection or silently relax canonical rules. A controlled local User-Agent comparison is the next evidence step, then actual hydrated DOM with safe dependencies. The full 2274-page source and durable acceptance blocker is closed; hydrated commerce JS, complete graph/independent SiteOne scale and representative authorized production-site P2 gates remain open.


## Verified User-Agent source evidence

Actual experiment code 8b50246d35baaff8fd6381a8ac97a7d5cb10edf6. Three targeted offline contracts passed both native Windows and Ubuntu in the independent reference environment. The source manifest selects 26 routes across all ten route kinds and both locales, including eight evenly spread products and both known missing controls. Three explicitly labeled test UA strings: SeoAuditCrawler/1.0-evaluation, Googlebot/2.1 (+http://www.google.com/bot.html), Bingbot/2.0. Only the authorized loopback storefront was contacted, one lane, 150 ms dwell, 2 MiB response/96 MiB corpus/180 s total limits; no redirects, credentials, cookie carry-over, browser execution or external network requests. This does not constitute a request from a verified search-engine IP or proof of search index behavior.

| Observed field | Crawler UA | Googlebot test UA | Bingbot test UA |
|---|---:|---:|---:|
| Response count / HTTP 200 | 26/26 | 26/26 | 26/26 |
| Head canonical pages | 2 | 2 | 16 |
| Body canonical pages | 14 | 14 | 0 |
| No canonical | 10 | 10 | 10 |

78 HTML responses, 12267093 bytes, 17.227 s. Actual production source parser vs independent lxml: Title, H1, Description, generic meta robots and canonical target/placement each 78/78 match (390 comparable field-family checks), no differences. Googlebot-test projection did not change compared with the normal crawler. Bingbot-test placement changed on 14/26 routes, with all 14 canonical targets unchanged. Generic robots ordering changed on both known missing routes (noindex and index/follow); both still returned HTTP 200 and generic noindex for all three agents. No status changed in this actual storefront run, despite framework documentation allowing non-streamed 404 behavior. The mock fixture tested that distinct 404 branch separately, not as an actual live result.

Summary SHA-256 95fb5123d60949f5e0e05bba65b5538dc41e337fdf150168b6c54874b00c485b. Raw captures and per-route data remain outside Git. Reproduce with experiments/vendure_user_agent_review.py --live-local --corpus /local/capture-scale-1 --output /new/local/review using the pinned independent environment on the authorized lab host. Full source acceptance closed; actual User-Agent-sensitive source behavior established. Preserve source placement and do not blanket-reclassify canonical errors until genuine complete/partial hydrated DOM evidence is available. No application rule or dependency change in this PR.
