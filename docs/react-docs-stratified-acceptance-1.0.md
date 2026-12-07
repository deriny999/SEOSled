# P2 - fixed React route strata acceptance

Read-only research verifier; app Dev.30 and engine Dev.29 unchanged.
The frozen 206-route sample contains nine explicit strata, not a
whole-site census. The verifier reconciles the exact observed prefix
with the pinned route inventory, eight byte-identical static receipts,
equal durable SQLite projections, both rendered-content seals and
the saved per-group comparison hashes. It checks per-page content
and basic DOM observations, links, words, images and error counts.
Missing strata or routes remain explicit; full-scope acceptance
requires the exact complete 206-address population.

## Actual calibration

The earlier accepted 147-route corpus was independently reconciled
under Python 3.14 and 3.11. Both output receipts are byte-identical:
a92b8dc876bea0728dd64f5d468b14f98befe8c5426225dc152f7464e49eda10.
No additional network or browser requests. All 12 focused tests
(four new scope contracts and eight cohort execution contracts)
passed per interpreter.

| Frozen route stratum | Observed | Planned | Source internal occurrences | Rendered content checks |
| --- | ---: | ---: | ---: | ---: |
| blog | 25 | 25 | 1330 | 150 |
| learn | 28 | 51 | 3020 | 168 |
| reference/dev-tools | 2 | 2 | 379 | 12 |
| reference/eslint-plugin-react-hooks | 18 | 18 | 3082 | 108 |
| reference/react | 28 | 49 | 6226 | 168 |
| reference/react-compiler | 10 | 10 | 1898 | 60 |
| reference/react-dom | 27 | 42 | 5564 | 162 |
| reference/rsc | 5 | 5 | 932 | 30 |
| reference/rules | 4 | 4 | 742 | 24 |

Totals: 147/206 observed, 23173 source links, 1323 content/markup,
882 basic DOM and 882 rendered-content checks, 36397 selected
rule and 735 graph checks. Partial scope remains partial.
No rule-by-stratum assertion beyond the verified aggregate rules;
per-stratum observation counts are based on the saved rows.

The same read-only verifier was executed at through=23 against both
final static directories and both rendered-content receipts.
The final route-scope acceptance is recorded below. The known-chunk
diagnostic remains separate.

No production, policy, installation or release change.

## Final complete fixed-population verification

Both actual interpreter receipts are identical: c9c9057ba00f6eed8fff9c9ced5eb62c6241862cfbfc52ec3db9c3984b69a1c8.

| Frozen route stratum | Observed/planned | Source internal occurrences | Rendered content checks | Reference error pages |
| --- | ---: | ---: | ---: | ---: |
| blog | 25/25 | 1330 | 150 | 3 |
| learn | 51/51 | 5534 | 306 | 41 |
| reference/dev-tools | 2/2 | 379 | 12 | 1 |
| reference/eslint-plugin-react-hooks | 18/18 | 3082 | 108 | 0 |
| reference/react | 49/49 | 10489 | 294 | 33 |
| reference/react-compiler | 10/10 | 1898 | 60 | 0 |
| reference/react-dom | 42/42 | 8413 | 252 | 21 |
| reference/rsc | 5/5 | 932 | 30 | 1 |
| reference/rules | 4/4 | 742 | 24 | 1 |

206/206 distinct planned pages verified, 32799 source link occurrences,
1854 content/markup fields, 1236 basic DOM and 1236 rendered-content
checks, 51400 selected rule and 1030 graph checks. All nine strata
filled; no unobserved planned route. All native DOMs remain partial.
This is a read-only reconciliation, no new browser or network runs.
No per-stratum rule total or full-site inference beyond the actual
saved evidence.
