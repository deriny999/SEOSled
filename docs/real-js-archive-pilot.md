# Real JavaScript application — archived Apache ECharts pilot

## Source and scope

Apache ECharts examples website, Apache Software Foundation, published built deployment repository https://github.com/apache/echarts-website, asf-site revision 566f0e7d964f169b9e5fcd508daaf360fe5c188f. Upstream example source and documentation https://github.com/apache/echarts-examples (Apache-2.0). This test uses upstream published browser assets, not invented page templates. Obtain the Git tree for the exact revision, e.g. `gh api 'repos/apache/echarts-website/git/trees/566f0e7d964f169b9e5fcd508daaf360fe5c188f?recursive=1'`. Saved tree is not truncated, 17617 entries, local tree SHA-256 3d13cb61a02887d46a6609fb708908081011c37a2c46622afaad8a630a067349. Within examples/examples there are 913 files (636 JS, 275 TS, one MD, one JSON). The bounded top-level JS inventory gives 297 distinct candidate route addresses; these are inventory-derived candidates, not independently discovered, verified-indexable, or tested pages.

Initial three routes: /examples/en/view.html?c=line-simple, ?c=bar-simple, ?c=pie-simple. Fetch only explicitly listed pinned public Git blobs from raw.githubusercontent.com, verify declared byte sizes, Git blob SHA-1 and local SHA-256. No archive build/install hooks, no live requests to echarts.apache.org, no execution of external scripts outside the archived allowlist. The initial corpus had 19 files, 2905708 bytes; the extended corpus adds five independently observed missing assets from the same commit (24 files, 3194567 bytes). Both corpora retained separately. Third-party content and binaries are not added to SEOSled's repository.

The replay maps allowed same-origin paths to immutable blobs; asset query versions share the same saved bytes. Original pilot route queries remain distinct. HTTP envelope and content types are reconstructed locally, robots.txt is an explicit synthetic absent response for the production replay. This is not real captured HTTP headers, live TLS/robots observations or a performance test of the live website. An unavailable archive dependency is not asserted to be a real HTTP 404. Reference uses isolated Chromium with scripts enabled, fresh contexts, dead proxy, no service workers/downloads, and interception serving only saved allowlisted GET responses. Production uses the actual durable SEOSled List scheduler and its existing isolated replay policy. No real external network in either browser.

## Results (engine 0.6.0-dev.6)

| Observation | Initial corpus | Extended corpus |
|---|---:|---:|
| Pilot routes | 3 | 3 |
| Independent reference blocked subrequests per route at 1.2 s | 5 | 0 |
| SEOSled verified capture addresses | 3/3 | 3/3 |
| SEOSled partial / complete captures | 3 / 0 | 3 / 0 |
| Missing archive dependency fetches in SEOSled | 3 | 0 |

In the extended run all three SEOSled partial observations matched the reference on title, description, empty H1 list and observed hyperlink count (one). This is not proof of successful application rendering. The production diagnostics explicitly report a failed-to-load-example JavaScript error, an XHR GET for the pinned route-specific JavaScript example blocked by existing network policy, three font MIME rejections, and a blocked favicon of unsupported type. The independently constructed browser did receive the three example JS XHRs, but an additional 4 s inspection found no ECharts instance or chart-render node and no canvas for any route, despite zero missing subrequests and zero page errors. Therefore the independent application oracle is not yet complete. Do not interpret matching metadata as complete dynamic content. The font MIME rejections also need validation against real HTTP MIME types rather than the archive's reconstructed MIME envelope.

This pilot demonstrates a specific coverage constraint in a real application: code loaded through XHR is not equivalent to approved JSON data. The existing policy is conservative by design; no change to network isolation, SSRF checks, origin restrictions, robots, budgets, or supported resource types was made. Never add unrestricted browser network access to pass the benchmark.

## Reproduction and expanded gate

`python -B experiments/echarts_archive_pilot.py acquire --tree /local/pinned-tree.json --output /new/corpus --extended` in an environment with requests, then `python -B experiments/echarts_archive_pilot.py replay --corpus /local/corpus --output /new/pilot` in the SEOSled browser environment. Omit --extended for the original 19-file corpus. Outputs include verified corpus manifest, independent DOM fields, production snapshot and diagnostics. Run only the three fixed public application routes; no user targets or live target crawl.

Before scaling to 200+ actual routes, establish a reference readiness condition (expected chart instance/rendering and representative dynamic content, not merely a successful document load), a reproducible complete same-origin dependency corpus, and a separately tested explicit typed dependency approval design if warranted. Check exact URL identity, MIME/body validation, no arbitrary executable fetches or external origins, robots/budgets and fail-closed evidence. Capture loaded-versus-blocked dependency types and avoid classifying partial DOM as full. The 297 candidate inventory is preparation only. Large real JS acceptance remains open, as do representative authorized commercial/editorial/filter-heavy live or archived site comparisons.
