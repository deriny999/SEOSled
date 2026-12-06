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

Run the same read-only verifier at through=23 against both final
206-page static directories and both rendered-content receipts.
Both output bytes must agree before the final route-scope
acceptance is recorded. The known-chunk diagnostic remains separate.

No production, policy, installation or release change.
