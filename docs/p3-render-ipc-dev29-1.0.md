# P3 ? measured IPC costs and lossless codec experiment

Base PR #96 integrated at 897d72cec47cfa1fc696a55bc067430118bb70bc.
Engine 0.6.0-dev.29. No runtime, installation or release change.
Post-merge main CI 47678255418 failed one Windows DNS timing test;
Linux passed. Separate test-only PR #97 (03bcdd81795509ac014d5a3504b5741701f4d32d)
addresses the synthetic test's dependence on OS sleep/timer granularity.
Transport-local deterministic clock asserts 30/50 ms DNS phases and 87 ms
total, retains real resolver threads/deadline queue and MockTransport.
300 local repetitions passed (100 each in three environments), complete
HTTP transport suite passed in the existing CI environment. Do not
misrepresent the failed original integration CI.

## Current renderer profiling

Actual current production ECharts fixed 12-route sample, same reference,
same two lanes and existing policy. Timers wrap parent JSON encoding,
worker round trips and existing SQLite owner/gateway operations.
No change to scheduling, browser waits, isolation or durable writes.

| Metric | Measured |
| --- | ---: |
| Browser round trips | 63 |
| Input wire bytes | 170387550 |
| Base64 body bytes | 170136560 |
| Same-page repeated body bytes | 117657148 |
| Parent JSON encoding, sum s | 0.290253 |
| Browser response JSON decoding, sum s | 0.005708 |
| SQLite owner write flushes | 437 |
| Owner write-flush time, sum s | 13.741565 |
| Durable render reservations / finishes | 237 / 237 |
| Lane reserve calls (including due checks) | 260 |
| Reserve/finish SQL inside transaction, sum s | 0.035464 / 0.008978 |

All 120 root-field observations match; six complete and six partial,
nine matched frame counts, same three historical frame discrepancies.
Timers across lanes overlap; nested stages must not be added again
or subtracted directly from wall time. Repeated byte counts are an
opportunity estimate, not achieved elapsed savings. Owner flush time
includes transaction/scheduling work; not a standalone fsync measurement.
The prior durable batching/commit-before-ack policy stays unchanged.

## Independent message codec

Prototype only, no modification to production IPC. Per-message zlib
level 1 and strict Base64 framing, raw fallback when compression does not
reduce wire size. Enforce original 32 MiB encoded AND uncompressed bounds;
reject malformed/truncated/concatenated members, keep same worker lifetime,
fresh browser contexts, isolation, time/request budgets, typed resource
policy and durable reserve/finish. No cross-page cache or dictionary.
Instrument same production parent call path; only input representation
and local alternate worker differ. Four actual sequential trials ABBA.

| Mode | Invocation seconds | Median s | Input wire bytes |
| --- | --- | ---: | ---: |
| Raw | 44.162243 / 41.170997 | 42.666620 | 170387550 |
| Compressed | 42.711854 / 42.563657 | 42.637755 | 104737302 |

All four runs: 63 passes, 237 durable dependency reservations, identical
per-route selected field/frame/state evidence and successful resource
multisets. Original strict all-request parity gate FAILED: the same
circle-packing route generates two unavailable d3-hierarchy requests
with varying 13-digit cache-buster timestamps in every trial, including
the other raw trial. Read-only arbitration preserves exact old/new
request records; only this exact unavailable URL/error shape is classified
as volatile. No general normalization of query parameters and no success
claim for the original strict gate. The chart trials are retained without
rerunning them. Separate actual React tutorial raw/compressed controls
verify 6/6 fields, 17 scripts, 40 dependencies and three passes each.

Wire reduction 38.52996%; median elapsed reduction
0.06765%. With only two observations per mode and
overlapping wall intervals, no meaningful speed gain is established.
Compression increases encoding cost; do not ship the extra protocol
complexity. Production candidate rejected, prior priority fix retained.
No resource acquisition or new browser permissions.

Receipts:
- Profiling d0d45c6911094f8230c1d308b2972948e49369e16795a69d411c22b228c90e35.
- Codec arbitration 937a00400d4e373ef2f7b31e243bed6e8735b4428cb7d6fc0e60476c0116d9ff.
- Actual tutorial controls f2056eb5b16eca38b4c6a872ed85f1ade17940159fbd3e640efde8fb58f0e497.

Six new offline test contracts cover exact codec roundtrip, malformed
framing, uncompressed cap, restoration, profile evidence and strict
volatile-request classification. Next P3: inspect measured owner
transaction/queue costs and experimentally validate any improvement
without weakening durability, pacing or evidence. Also practical UX and
accessibility acceptance remain open. P2 React fixed plan remains at
66/206 accepted partial DOM routes: no new live batch in this checkpoint,
because main CI repair and P3 measurements were prioritized. Do not
restart the prior full local Vendure archive work. No user action needed.
