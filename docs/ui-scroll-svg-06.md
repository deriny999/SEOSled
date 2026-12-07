# P3 - installed Dev.33 supplemental scroll and SVG review

Base PR #114 integrated 137c63ddd0f708b87f3f2615f1b93477d45a6d33
after exact-head Windows/Linux CI 47817740533 and native package
acceptance. Research only; application Dev.33 and engine Dev.29
unchanged.

Repeat the actual 56-state matrix on the accepted installed
application with the same sealed synthetic fixture. Record detailed
axe 4.14.1 incomplete nodes plus a bounded scroll and SVG probe.
No DOM style, text, graph data or position-rule mutation. Restore
scroll positions after each state. Preserve snapshots/comparison.
No origin network requests.

The original installed semantic matrix had 800 gradient and
786 other contrast-incomplete occurrences. This separate run has
797 gradient and 784 other occurrences (no claim that repeated
browser evaluations yield identical incomplete sets). All 797
reviewed gradient bounds meet their respective threshold. All 56
states remain free of detected violations, document overflow and
page errors. No incomplete ARIA occurrence.

## Reconciled supplemental evidence

| Reviewed class | Count | Minimum base-pair ratio |
| --- | ---: | ---: |
| Known ordinary HTML ancestor color pairs | 746 | 5.1694:1 |
| SVG text inside solid circles (observed bounds) | 18 | 4.6299:1 |
| Exterior SVG label versus canvas base | 8 | 12.3048:1 |
| Decorative comparison arrows (aria-hidden) | 12 | n/a |

For the 746 HTML occurrences, the computed-style ancestor chain
has normal opacity/blend/filter/shadow. Resolve only a known
opaque background or the already reviewed gradient bound. This
is color-pair evidence, not proof of unobscured text. For all
560 partly obscured table/control occurrences, use ordinary
scroll positions and hit-test the center of each nonempty text
range rectangle. All have positive reachable text points and
all sampled centers visible together in a tested scroll position:
158 explorer, four projects, 100 findings, four sessions,
150 comparison and 144 comparison-finding detail. This is an
actual scroll visibility witness, not an exhaustive keyboard-only
or per-character readability audit.

For SVG, use actual computed fill and text bounding-box corners.
The 18 interior labels fit within a known opaque filled circle
inside its stroke boundary. Eight exterior labels pass contrast
against the canvas base; actual drawn edge overlap remains
unresolved. Do not claim all SVG pixels or all table backgrounds
in every interaction state are verified. The 12 arrows are
decorative as confirmed by their actual class, text and aria-hidden;
comparison headings retain meaning. No confirmed new defect from
this bounded review, no additional production UI change warranted.

Source detailed capture 377f859b5f73e05a5e730e569e8f8102394879d50e161751ecbc8e6342aea927.
Both independent read-only Python 3.11/3.14 review receipts
byte-identical: 850220a201255c731b7c0ba68190f5f97ab10f1d161dc57b3491e5d635e75cb2. Seven focused tests per interpreter PASS
(four new color-pair/scroll contracts and three gradient contracts).
Initial test fixture omitted the cls field; corrected only the
test input. Initial ad hoc report formatting also failed on the
Windows console arrow character and the decorative check has no
numeric threshold; final verifier uses escaped JSON and handles
the symbol separately. Actual original captured evidence retained.

Reproduce via existing matrix --scroll-svg-review --require-clean
on the isolated accepted installation; then
`python -B -m experiments.ui_scroll_svg_review --receipt <capture>
--output <fresh-review> --require-reviewed`.
New supplemental capture is opt-in, not another full ordinary
CI browser audit. The review reconciles all captured occurrences,
but leaves the explicitly qualified visibility/SVG edge limits.
No universal accessibility or WCAG certification.

Decision: retain the accepted Dev.33 visual implementation, do
not iterate on axe-incomplete counts without a demonstrated defect.
Proceed with remaining P3 measured graph/performance acceptance
and P4 preparation, preserving the open live filtered-commerce
P2 gate and the monitored historical browser-launch risk.
