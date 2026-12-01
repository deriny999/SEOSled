# 0.6.0-dev.11 candidate — declared crawl delay

The public sandbox probe in docs/web-scraping-dev-pilot-1.0.md demonstrates that dev.10 permits a page reservation after 1 s when the site declares 2 s. This change is a versioned pacing correction, not a new RFC 9309 requirement.

A separate extension parser selects exact product-token groups, otherwise wildcard; repeated selected valid values use their maximum. Other agent groups cannot influence the chosen delay. Extension records do not alter RFC Allow/Disallow grouping. Nonnegative ASCII decimal values are rounded up to millisecond precision; zero is valid; malformed values are explicitly counted but not interpreted. Supported range 0..86400 seconds. An applicable syntactically valid value beyond this bound fails closed with robots_crawl_delay_unsupported, rather than silently imposing a shorter delay. The original robots body and the selected extension evidence are retained.

Pages, sitemap tasks, assets and authorized render requests use max(operator interval, declared delay) in the existing durable origin reservation. Successful robots acquisition/refresh extends the host gate conservatively from completion; no shortening of any existing deadline. Direct legacy core/CLI reopen with missing extension evidence conservatively establishes a new deadline and does not rewrite the old observation; workspace cross-engine guards remain unchanged. A legacy unsupported declared delay cannot authorize work. No schema, transport permissions, network scope or runtime dependencies change.

Offline deterministic tests cover parsing and isolation, fraction rounding, unsupported values, initial and resumed reservation, stricter operator intervals, concurrent/render dependency reservations and Retry-After, refresh and legacy reopen. The saved sandbox replay now uses a virtual clock while exercising the real pacing gates. No further live requests are required to verify this correction. Runtime CI and hosted installed upgrade acceptance passed. Stable 1.0 and the representative production-site gate remain open.

## Verified hosted Windows installation and upgrade

2026-12-01. Runtime commit 05a52ccaf85f526442683d2f9dbff4b9c7c22e20 passed Windows/Linux CI 46659105696. Candidate commit 17a31de29afa8b987d98eaf57cc143a59dc672ce passed Windows/Linux CI 46661288758; Windows with built UI and actual Chromium: 403 tests, 400 passed, three skipped. Optional independent sandbox tests were run separately.

Hosted Windows installed acceptance 46661288780 (jobs 142691222873 and 142691223411) built two archives per job from exact previous source a48f3daa567af978c52d016090c3dfb9553c70ef (dev.10) and candidate 17a31de29afa8b987d98eaf57cc143a59dc672ce (dev.11). Clean build and installation, prepared two old runs and three queued jobs, preserved sealed old artifacts and queues, blocked old-engine execution, generated new analyses/comparison, retained issue workflow, resumed current-engine crawl, all six exports ready. Fresh static/full/adaptive fixtures and launcher passed, including automatic port, occupied port, duplicate workspace, API auth, cross-origin guard, zero page errors and no Node runtime dependency. All ten declared-delay tests executed against the installed package in each job; two optional sandbox mock tests passed separately on each Python.

| Hosted Windows Python | dev.10 ZIP SHA-256 | dev.11 ZIP SHA-256 |
|---|---|---|
| 3.11.9 | 87a2362c8e1ad6614b7f58b65d4653ee08fc3b63938df91e53ff81cb099efbe4 | c68fdba89c4791e65e8a4e32c058089812bebc332793a8d7e9fd322d17c8d03e |
| 3.14.10 | 55df3dabbb797de788b2160e5e22459060b011103f892fb9c4cc6d65c53b4e66 | 04292fe666d28bdb6c0985ba9b6224c7cc4238ba4ea09d7cf2630f937dbb8e71 |

The first hosted workflow attempt 46661114578 failed before build due to a missing core build dependency (idna), not a runtime/package installation failure; the corrected workflow installed pinned core build requirements and both jobs passed. No new live crawl. Archives and synthetic workspace data existed only on ephemeral hosted runners, not a public release. The operator's Windows device was unavailable and has not been changed. Exact Python 3.14.7 on that device has not been tested by this hosted run. The temporary one-shot workflow is removed before merging; the reusable versioned acceptance script remains. Documentation-only follow-up CI required.


## Native Windows follow-up (2026-12-01)

After the operator device reconnected, built the data-free package from integrated main 2578f2470d17cad8b2a51c168b4ce5e4c8fa3f7b (PR #26 merged at 7932623; PR #27 merged at 2578f24). Separate local installation on the operator's actual Python 3.14.7 passed. Previous dev.10 packaged source 3545c65254233559f0c064bae113939043ae9412; fresh synthetic cross-engine upgrade preserved old artifacts/queues and issue workflow, blocked stale-engine execution, generated new analysis/comparison, resumed the new crawl, six exports ready. Static/full/adaptive browser fixtures and real launcher passed (auto port, occupied port, duplicate workspace, API authentication, cross-origin rejection, zero page errors). All 10 installed Crawl-delay tests passed. Native archive SHA-256 d7cbdedbf5a75ab1eab88fa12557e85c97c3296edfc73c38c6332d665b07cebb. No previous application or operator workspace overwritten. This is native acceptance, not a new public release.
