# P3 - Dev.33 supplemental semantic regions and gradient contrast

Base: accepted installed Dev.32, PR #113 integrated
d28af2d21eb032ae57ded3313648c932b674a6f2. Exact-head CI 47815766314
passed and isolated Dev.32 same-engine upgrade/installed UI accepted.
App-only candidate Dev.33; engine Dev.29 unchanged.

## Detailed incomplete-state inventory

Repeat the exact same 56-state sealed fixture matrix with opt-in
capture of axe incomplete nodes, reason codes and computed paint
ancestors. No new production requests. Dev.32 detailed capture:
1581 contrast-node occurrences (797 gradient, 560 partially
obscured, 150 short text, 54 overlap, 8 image/SVG, 12 symbol)
and 16 ARIA review occurrences. The earlier aggregate capture
reported 1586 contrast occurrences; preserve both populations,
not a claim of exact incomplete-node identity across browser runs.
Axe 4.14.1, same fixture and axe-library hashes.

Four actual named focusable divs lack a semantic role in the
baseline: SEO evidence table, graph canvas, clusters table,
neighbor links table (each present in four theme/viewport states).
Add named region semantics, a visible focus outline and consistent
Russian labels; apply the same correction to the optional blocked
navigation evidence table, with its distinct name. That optional
table is not present in this static fixture; do not count it as
a fifth browser-observed region.

## Conservative gradient review

For the exact four reviewed computed gradient signatures (seven
component classes), the independent supplemental review bounds
the background by component-wise maximum reviewed sRGB stops.
The only reviewed translucent white overlay is composited with
upward rounding. Require opaque foreground, normal paint/opacity,
no unrecognized preceding layers. Actual detailed rows also
have normal opacity/blend/filter/shadow throughout their recorded
ancestor chain to HTML. Compute a lower bound on contrast using
relative luminance and the applicable 3:1 or 4.5:1 threshold.
Reject unknown gradient signatures/layers instead of inferring
a pass. This is conservative color-pair evidence for these
reviewed gradients, not measured per-pixel coverage, arbitrary
CSS analysis, or proof of unobscured readable text.

Dev.32: 758/797 bounds satisfy threshold, 39 insufficient to
guarantee threshold throughout the background; minimum bound
4.0288:1. An insufficient bound does not prove actual text is
at the lowest-contrast position. All 39 share the muted hero
foreground #91adbe. Replace the three related declarations with
one semantic --pro-hero-muted token #b6c7d8 already in the dark
panel palette. Keep the gradient/design intact.

Compiled Dev.33: 56/56 states, zero axe-detected violations,
page errors and document overflow. 800/800 known gradient
bounds satisfy threshold, minimum 5.0043:1; no unrecognized
gradient bounds and zero incomplete ARIA occurrences.
Both receipts independently recomputed from saved detailed rows.
Baseline detailed receipt 417b638cd20b242f4d58fbec0de1c7e0eb76fefaa905ec5876f24af28acc2c9b.
Candidate detailed receipt d8f0ef06dea5e75ba2b28ebdd512fb9d409d4aed680c2618492ad79a0b985240.
Baseline supplemental receipt c2e9d399eddab1cbef2de7b54de6064c8244c718a836e76181d326dbf4cd6393.
Candidate supplemental receipt ae4cba7153c5e5f67d5f4ab9fb137354bd6e3fad10c604171004c457407c6d1c.

## Remaining limits and gates

786 other incomplete contrast occurrences in this candidate:
560 partially obscured, 150 short text, 56 overlapping, 8 image
nodes and 12 symbols. These remain a separate actual visual/
keyboard inspection scope, not 786 confirmed defects or
successful checks. Do not remove the incomplete evidence from
reports or infer WCAG conformance. Three new conservative bound
contracts and the actual fresh 56-state matrix with four named
regions x four theme/viewport combinations verify role exposure,
tabindex, actual focus and focus indication. Seven related tests PASS (94.234 s), including fresh matrix, three
contrast contracts, graph and comparison accessibility, and complete
workspace browser workflow. Exact-head CI, clean archive and isolated
same-engine upgrade/installed UI remain mandatory before merge.

Reproduce with ui_quality_matrix.py --capture-incomplete
--require-clean (and --require-regions for candidate), then
experiments/ui_incomplete_contrast.py --receipt <detailed>
--output <fresh JSON> --require-gradient-clean for candidate.
Raw evidence stays local. No network, database, crawler,
analysis, dependency or operator installation change.
P2 live filtered-commerce gate remains open.

## Final native Dev.33 acceptance (2026-12-07)

Exact candidate eb434cb2ba293a81e9e46c7b07b6bae0e4630019 passed
Windows/Linux CI 47817740533. Isolated clean Windows archive SHA-256
57119daa2827b3ab34ec8799ce522c31a6144e90833a43f24d8a60bfc2dbfd67.
Same-engine upgrade and installed 56-state matrix completed with
exit 0, 800 reviewed gradient bounds pass, zero detected axe
violations, zero ARIA incomplete and all 16 named region focus
checks pass. Original synthetic snapshots/comparison retained.
Installed detailed receipt dcbf4305f21658570364350215fcfd23db381a6416bf1a9462873001f9986979.
PR #114 integrated 137c63ddd0f708b87f3f2615f1b93477d45a6d33.
See [supplemental scroll and SVG review](ui-scroll-svg-06.md).
No operator installation, engine or stable-release change.
