# P3 preparation — measured isolated JavaScript costs and response reuse

2026-12-02. Integrated runtime 0.6.0-dev.13, base 3a72b6bd1b4bf0f8676f177b692853b27a02aef2 after PR #36 (Windows/Linux CI 46748105213). This is a measurement/experiment-only checkpoint; P2 representative production-site validation is still open. No production runtime, SQLite durability, render wait default, cache policy or transport permissions changed.

## Existing 200-route observations

Read the ten verified Vendure JS batches. There are 5000 render-asset observations across 28 exact resource addresses; 230609434 successful response body bytes; every page took three browser passes (600 in total). Sum of native batch elapsed times 1568.843 s; this is a sum of overlapping batch durations, not elapsed wall time for the entire experiment. A counterfactual 30-second shared-cache model using the existing replay_cache_opportunity analyzer finds 3740 hypothetical hits and 173460198 potentially avoided body bytes. The model uses original event timestamps and stable body sizes but lacks original cache headers and actual lane-local transport decisions. These counts are an opportunity estimate, not measured cache performance.

## Actual native stage profiling

experiments/vendure_render_profile.py uses the sealed ten-route pilot, 59 verified assets, existing independent reference, actual durable scheduler and sandboxed Chromium on native Windows Python 3.14.7. Time wrappers surround ReplayBrowser round trips, dependency reserve/fetch/finish and final observation parsing/commit. These intervals are mutually exclusive at the top level; dependency substage measurements are nested and must not be added again. Parent CPU is not total child-browser CPU. No real HTTP latency. Independent source/DOM field checks are rerun; no inference of full rendering.

| Metric | 1.2 s wait | 0.5 s wait |
|---|---:|---:|
| Total invocation measured s | 61.264592 | 39.979517 |
| Browser round trips s | 40.836981 | 19.783385 |
| Dependency reserve/fetch/finish s | 18.405490 | 18.216890 |
| Observation parse/commit s | 0.831655 | 0.864638 |
| Other s | 1.190466 | 1.114604 |
| Parent CPU s | 1.046875 | 1.015625 |
| Browser passes | 30 | 30 |
| Configured waits summed (not measured dwell) s | 36 | 15 |
| Dependency observations | 250 | 250 |
| Fixture attempts | 261 | 261 |
| Comparable field-family matches | 60/60 | 60/60 |
| Native partial DOM | 10/10 | 10/10 |

The baseline measured round-trip share is about 66.7%, dependency share 30.0%; final parse/commit about 1.4%. Each page observed 0, 23 and 25 assets in its three replay payloads. The second run additionally measured 250 durable reservation calls (9.117021 s) and 250 finish calls (9.079464 s), nested within the 18.216890 s dependency total. On this local workload the durable accounting is a major cost even with in-memory fixture fetch. Do not trade away reservation-before-fetch, completed evidence, crash recovery, fsync/durability or robots pacing for a faster number.

The single sequential 0.5 s trial took 34.7% less elapsed time than the 1.2 s baseline; the six compared fields, source/DOM canonical placement counts, partial-state counts and aggregated blocked/denied counts agreed with the same reference. This is not a statistically repeated benchmark or proof of equality of every possible DOM/content field. Source/DOM body canonicals remained four, head two, absent four; 84 image/78 fetch blocks and 96 optimizer denials each run. Baseline summary SHA-256 e0299dfb9911233eeab813af34fc7855b482fb94dd775af02a48608d8d7dcec1, short-wait summary 4a00fa4a14254ee731af558d3476cc98c88a1ccaae7174ba7529a7f534a5cbc9. Actual native operation completed with exit 0 in both runs.

### Delayed-content negative control

Actual isolated Chromium via experiments/render_wait_control.py, a deterministic inline callback scheduled 850 ms after DOMContentLoaded. Both trials captured the correct document address, with two fixture attempts each and valid SQLite. At 0.5 s the native result retained Source / Source heading and no delayed anchor. At 1.2 s it captured Delayed title / Delayed heading and the newly inserted /delayed link. Both were labeled complete within their configured isolation window. This illustrates that complete is not a guarantee of all future DOM mutations. The exact timing-sensitive result is kept as optional measured evidence, not a mandatory flaky timing assertion. Final control SHA-256 1c399e6ef7bba9301eafcba98c397b80fd74a579993d455923870f08b5c6fab5.

Keep default waits and rendering security unchanged. Shorter per-site configured waits may be validated against a representative reference, including delayed-content controls; no global recommendation of 0.5 s.

## Existing response-cache evidence with actual freshness headers

experiments/vendure_cache_review.py obtained current GET cache-policy headers from the same authorized loopback public asset inventory (59 responses, 1760481 bytes); all response bytes matched the earlier verified asset capture exactly. 57 assets: public,max-age=31536000,immutable; 2: public,max-age=0. Vary Accept-Encoding on 48; absent on 11; no Set-Cookie. Header evidence SHA-256 f24e647b864f743862637f74eb636c4374fc0fc70ecc140e5c3ed3e1d5b0ea41. Capture retained only public cache-policy fields, MIME and byte identity (no cookie values). Current headers are not invented historical capture headers.

Run the actual existing HttpTransport with injected MockTransport and synthetic DNS at a neutral fixture hostname. Replay the recorded 250 asset observations in original order but accelerated time, no browser, no actual network. Same-role cross-task cache reuse policy unchanged, same 30 s bounded freshness, no special permission for private hosts. Exact asset/body/status/MIME projection digest matches across both modes.

| Metric | Cache off | Cache on |
|---|---:|---:|
| Asset observations | 250 | 250 |
| Mock HTTP requests | 250 | 46 |
| Reused observations | 0 | 204 |
| Mock response body bytes | 11492156 | 1234672 |
| Distinct requested assets | 28 | 28 |

81.6% fewer mock requests, approximately 89.3% fewer response bytes. Timing 0.102899 vs 0.069109 s is descriptive only; not a network or browser speed ranking. Accelerated replay does not preserve actual 30 s expiration, so observed hit counts are not a prediction of live-browser runs. CLI/workspace already support response reuse; do not introduce a redundant cache or widen freshness/roles. Two new cache experiment contracts and existing render-cache contract passed on native Windows, including max-age=0, private, cookie/Vary:Cookie rejection and render-data nonreuse. Projection SHA-256 5c76eeb4d144e7ee33bef23034d41358f7f8ff4cf352fc57eba795631746a9f7; summary 558854fb67f7e72513877a3959935b07462e2adfd1da338ff3ab2f2655d98faf.

## Next work

Use measured per-lane/aggregate shared-database concurrency experiments at comparable evidence scope and actual pacing; distinguish the remaining per-request durability cost from network wait. Profile larger samples with real cache eligibility and original timing before altering defaults or architecture. Preserve all previously accepted partial/fallback/unknown semantics. P2 representative authorized real production-site validation, P3 optimization and UX checks, and stable 1.0 remain open. No operator app or data overwritten. Raw assets, receipts and private paths remain outside Git.
