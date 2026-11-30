# Expanded P2 — representative independent comparisons

Operator requirement (2026-11-30): a 24-URL sample is insufficient for stable 1.0. Evaluate large URL populations, genuinely complex navigation/URL structure, and rich, varied content. Keep P2 open until the expanded checks are recorded. The prior public-sandbox and 100k durability acceptance remains valid in its declared scope; it is not a substitute for independent accuracy measurements.

## A. Large public catalog [running]

- Books to Scrape is an intentionally public crawler sandbox, not a customer production site. Discover its complete reachable bounded catalog with independent Scrapy/Parsel/lxml, up to 1,500 HTML URLs on the HTTPS origin. Expected scale is around one thousand product pages plus categories/pagination; actual population must be measured, not assumed.
- One lane, 1.25 s minimum interval, verified TLS, explicit fail-closed Protego robots policy, 12 s request timeout, no assets, authentication, interaction, retries, external URLs or redirect following. Stop on rate/outage or unexpected response and flag incomplete coverage. Restrict scope to ordinary catalog HTML paths; unexpected same-origin links are explicit limitations. 2 MiB per-response and 256 MiB total corpus bounds, 3,600 s collection budget.
- Independently discover links, preserve each observed body and header with SHA-256; replay the actual production SEOSled Spider scheduler against that corpus in an isolated durable SQLite file. Do not send extra live requests for replay. If SEOSled discovers a URL absent from corpus, do not invent a response. Record the coverage discrepancy and investigate.
- Compare full URL sets, HTTP, first metadata/robots/canonical fields, all observed internal link occurrences and unique pairs, independent breadth-first depth, H2 and image/alt counts. Keep raw response corpus private and local. No claim that this simple catalog alone covers complex modern sites.

## B. Complex controlled site [passed for specified fixtures]

- At least 10,000 product/content leaf URLs plus multilingual hubs, nested categories, pagination, parameterized URLs including pagination and differently ordered parameter examples, repeated links, known broken pages, redirects/cycles, scoped robots/noindex, canonical conflicts, structured data, hreflang, rich textual descriptions, nested headings/tables/images and technical sections, sitemap index + compressed URL set and independent sitemap-only pages.
- Build independent traversal/extraction using lxml, Protego and a separate breadth-first graph; use actual production parser/queue and deep analysis. Independently verify selected SEO outcomes against explicit fixture ground truth (not merely tool agreement). Keep distinction between complete observed graph and robots-limited graph. Record all counts, unavailable and disagreements with denominators. Fixture text is generated, not actual customer content.
- In-memory SQLite here tests discovery, parsing and rule accuracy; P1 already tested actual durable 100k execution separately. Do not represent this as a second durable throughput benchmark.

## C. Representative large complex real sites [required, open]

- At least three approved real-site types: rich editorial/service/CMS, multilevel catalog with filters and product variations, JavaScript-heavy SPA/SSR/hydration. Aim for 1,000–5,000 distinct observed HTML URLs per sufficiently large site, or a justified stratified sample for larger sites. Include deeper paths, category/pagination/filter URLs, multiple templates, language variants, rich media and structured data, not just homepage and near-root pages. A site with only a few pages cannot meet the large-sample criterion by counting assets.
- Keep the same scope, robots agent, URL identity, HTML/DOM mode, redirect policy, collection window and budgets for each comparator. Record sampling strata and per-template results. Capture identical responses where feasible to distinguish parser disagreements from live changes. Start at conservative concurrency/pacing; comply with robots, access rules and rate limits; do not run an unbounded crawl or include private/admin/cart/search endpoints. Confirm operator authorization for production targets before larger network collection. Customer data and URLs stay outside the public repository.
- For each representative JS site, compare a stratified 200–500 URL browser sample where available, plus controlled fixtures covering late hydration, DOM/metadata changes, same-origin script/data dependencies and explicit blocked-resource/timeout scenarios. Use verified capture address and declared dependency policy; never silently equate partial or skipped DOM with full DOM or a browser with unrestricted network.
- Existing Screaming Frog comparison module remains usable for legitimately supplied comparable exports. The independent verified Scrapy/lxml comparator is an additional path; do not call its results a Screaming Frog comparison.

## D. Completion gates

- Compare discovery, depth, sitemap memberships, redirects/chains/loops, canonical targets/conflicts/cycles, directives per agent, metadata multiplicities, text/H2/image observations, internal links, JSON-LD/hreflang and rule findings where scope allows. Report coverage and missing data separately; agreement between tools is not automatically ground truth.
- On controlled known-answer fixtures require exact matching expected rule/graph results or an explicitly justified scope limitation. On real sites resolve all reproducible material mismatches, record benign semantic/normalization differences and the denominator of comparable observations. Do not set arbitrary percentage targets that hide defects.
- Review representative visual and performance evidence only after correctness is assessed. P2 does not close on a running process or on the synthetic test alone. P3 profiling/optimization follows measured defects; P4 stable release remains gated.

## Evidence checkpoint

See [large-comparison-evidence-1.0.md](large-comparison-evidence-1.0.md) for 11,049-page controlled graph/metadata/content/rule results and the completed 200-page Chromium matrix. Large public catalog acquisition and representative production-site validation remain open.
