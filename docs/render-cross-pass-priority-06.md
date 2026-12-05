# P2 — cross-pass dependency priority (Dev.29 candidate)

Baseline: app/engine 0.6.0-dev.28, PR #84 integrated at
2e2c96bb95ea278142341b39ab47749ceef5a2a7; post-merge CI 47565829476 PASS.
See [React.dev budget diagnosis](react-docs-scale-budget-1.0.md) for the
original capture, preserved mismatch and research-only feasibility probe.

## Runtime correction

The bounded full crawler replay previously sorted critical dependencies
within each pass but could exhaust the 40-attempt cap on early media
before discovering late scripts. Dev.29 changes scheduling, not eligibility:
following a verified capture and successful script/data/CSS acquisition,
defer eligible lower-priority dependencies to a subsequent pass while
reserving the final usable pass for still-requested dependencies.

- Pending rows count toward the existing shared diagnostic cap; preserve
  their original first-seen pass, deduplicate and recheck all policy and
  budget conditions when rediscovered. Never fetch a stale candidate just
  because it occurred in an earlier pass.
- A vanished pending resource is terminally recorded as
  dependency_not_rediscovered. Explicit invalid/moved/unverified captures
  or failed replay close pending rows with replay_interrupted. Unexpected
  browser/budget exceptions preserve source fallback and known terminal
  dependency evidence; a failed budget operation is dependency_interrupted.
- No changes to network origins, typed approvals, robots, transport
  reservations, timeouts, browser sandbox, storage schema, or hard caps:
  40 attempts, six passes, 8 MiB of accepted resources, 100 diagnostic
  events. The standalone non-full render check retains its ordering.
  Incomplete coverage remains conservative. Historical Dev.28
  source-derived probe is version-bound and its two tests run on that
  original engine, not on the changed production function.

## Actual acceptance evidence (offline)

Nine React.dev documents, all nine strata, same sealed original response
manifest and 19 assets. Replayed production Dev.29 without a patched
renderer. Python 3.14.7 compared with a fresh independent reference; Python
3.11.9 compared with the preserved original independent reference.

| Metric | Dev.28 | Dev.29 |
| --- | ---: | ---: |
| Compared DOM field families | 50/54 | 54/54 on both interpreters |
| Different pages | 1 | 0 |
| Verified, partial pages | 9 | 9 |
| Tutorial successful script responses | 14 | 17 |
| Tutorial internal anchors | 0 | 132 |
| Tutorial dependency attempts | 40 | 40 |
| Total dependency attempts | 268 | 268 |

Static direct/stored metadata 63/63 each, applicable first/status checks
72/72 each, internal anchors 1563/1563. Exact static task/edge/attempt
projections and source comparison receipts unchanged. On the other eight
pages all native observation fields except rendering/fetch-evidence
metadata equal the original Dev.28 values. All final dependency rows
terminal and reconciled with denied rows. SQLite integrity/FK PASS.
The tutorial retains restored positive observations, not a complete DOM.
Selected deep findings preserve nine render.incomplete FAIL, 45 agent
noindex UNKNOWN, nine each title/H1/canonical-missing UNKNOWN. The
reference still has script errors on two pages. No unrestricted native
hydration or browser trace identity is asserted.

Additional sealed regression controls on Python 3.14.7:
- Vendure: ten pilot documents, 60/60 SEO field families, 10 partial;
  original canonical placement retained. Agenty: four sandbox pilot
  documents, 24/24 families, 4 partial; same reference scope.
- ECharts: deterministic 12-route selection from the pinned 297-route
  archive (six historical complete/six partial, with prior frame
  discrepancies included). Actual paired Dev.28 and Dev.29 against the
  same independent reference: 120/120 root families each, six complete
  and six partial each; nine matched frame counts each. Three previously
  discrepant frames remain; no new per-route field/frame/completeness
  regressions. 250 fixture attempts each, verified SQLite. One paired
  elapsed observation 36.44 -> 41.829 s is not a speed improvement or
  statistically reliable performance measurement. More replay passes can
  be needed; correctness is the purpose of this correction.
- Real isolated known-answer Chromium fixture with 39 image requests
  and three late scripts: durable DOM title/H1/canonical/internal link
  recovered under 40 attempts. Missing images still report partial.
- Thirteen deterministic new scheduling contracts plus the real browser
  contract cover starvation, bounds, rediscovery, policy recheck,
  invalid capture, replay failure, exceptions and unchanged non-full
  behavior. 71 focused tests on each interpreter with 16 intentional
  skips (including historical Dev.28-only probe); 64 real-browser-enabled
  focused tests and separate new real-browser contract PASS on Python
  3.14.7. Exact-head CI and native installed acceptance are required.

No live network replay, re-acquisition of the captured pages, user
installation changes or public release. The evidence covers the
selected regressions only, not a rerun of every earlier archive.

Receipt SHA-256:
- React Dev.29 Python 3.14.7 batch: bd1f23e11101ffd58f397754e06a038f8e13d0c7590c7142bb0e52b84112a639
- React Dev.29 Python 3.11.9 regression: 14b4728986c568eba353f33be97b9486a9edcc8e54df2b9668958b67a5186cff
- Commerce regression: 39291af03e882ce745dcd07b6a60af0020304376d78b394f01830a2b7559da54
- ECharts fixed selection: 88c9129528053b30e0cc300de11a726969d73ac0c0095943421d98bd67521cb0
- ECharts Dev.28: b842ffb799c3809dbac415393482a7f070b365cf57ffea167a8651e4bbf3a5ca
- ECharts Dev.29: 2f2eef57f14011b365e1d9227425ce362b0a35f38ab2b9390c4166f684d578cb

Reproduce the offline controls with
`python -B -m experiments.render_cross_pass_regression react|commerce|echarts --root <private-corpora-parent> --output <fresh-directory>`
(select one case), or the existing scale replay with the fixed first-batch
manifest. P2 remains open; retain the collection pause until the
versioned correction and reviewed continuation are accepted.
