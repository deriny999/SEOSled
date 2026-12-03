# Application dev.27 — large-table and detail navigation accessibility

2026-12-03. Application-only candidate 0.6.0-dev.27; engine remains
0.6.0-dev.26. PR #57 merged at e778a3095c4745cc7f40fbd3429d6c3c8b2fecaf,
exact-head CI 46998196449 and integrated main CI 47063442343 passed
Windows/Linux. No crawl, rule, API, schema, transport, dependency or
durability changes.

## Reproduced defects

Native production workspace, synthetic 560-URL List catalogue.
Real workspace worker and SQLite; 561 fixture requests including robots,
sealed finished snapshot and ready analysis. Every seventh non-root
product returns fixture 404; root links to last product outside the
first 200-row table page. Use the same immutable snapshot for the
accepted installed dev.26 UI and the compiled source candidate.
Actual local FastAPI, sandboxed Chromium, loopback-only browser requests,
fresh browser contexts at 1440x900 and 390x844. No operator data or
live origin requests.

- Opening URL and finding detail with Enter left focus in the table;
  reaching detail required tabbing through remaining rows.
- Direct URL close already restored the selected row. Following a
  graph neighbor outside that page lost the original opener and then
  returned focus to body; finding close also lost focus.
- Pagination disabled the active pager button while replacing rows;
  focus could fall to body, and did not move to a stable table region.
- The 500-selection cap correctly prevented extra selections, but
  the mixed page checkbox at capacity performed no useful action.
- With URL width 640 and inspector width 65%, actual wide-layout table
  viewport was 368 px. The horizontally sticky URL column covered all
  five tested hit points in the Title header at maximum horizontal
  scroll. Narrow stacked layout did not reproduce that particular
  obstruction.
- Finding scroll region lacked explicit keyboard focus, result status
  lacked live-region semantics, and severity/view selection lacked
  consistent exposed pressed state.

## Corrections

Explicit detail opening focuses the named nonmodal section; no focus
trap and no automatic focus moves merely because the data refreshes.
Preserve the original opener across local graph navigation, even
when a neighbor is not on the current table page. On explicit close,
restore a still-connected visible opener or current row by stable ID;
otherwise focus the named persistent table region. A graph-studio
cross-section opening has no table opener and uses that fallback.
Retain existing cross-section navigation and verified diagnostic focus.
Do not override focus if the user moved elsewhere before the scheduled
restore.

Before changing pages, focus the persistent scroll region and reset
its vertical scroll. This retains keyboard position through loading,
disabled pager controls and replaced rows. Regions expose accessible
names and busy state. Finding count and selected count use status
semantics; severity/view buttons expose pressed state, finding
checkbox names include the actual rule and URL/target, not only an ID.

Keep the global selection cap of 500 and existing reset behavior.
If capacity is exhausted and the current page is partly selected,
the mixed page checkbox explicitly becomes a clear-current-page
action. It removes only current-page selections. If none on that
page is selected, disable it until capacity becomes available.
The count announces the cap. No unrequested crawl or export action.

Use an inline-size container query at 800 px of actual table-pane
width (not window width). Remove horizontal URL pinning below that
width, preserving user's width setting, selection-column pinning and
vertical header stickiness. At wider pane sizes the existing pinning
remains. This conservative threshold leaves room for other columns
at the maximum supported URL width; it is a UI decision, not a
change to saved width values or table data.

## Browser evidence

| Scenario | Installed dev.26 | Source candidate |
|---|---|---|
| Enter focuses direct URL detail | 0/2 | 2/2 |
| Close direct URL returns to opener | 2/2 | 2/2 |
| Local graph neighbor focuses detail | 0/2 | 2/2 |
| Close off-page neighbor returns to original opener | 0/2 | 2/2 |
| URL page change focuses persistent region | 0/2 | 2/2 |
| Clear current partial page at 500 selected | 0/2 | 2/2 |
| Empty search retains input focus | 2/2 | 2/2 |
| Enter focuses finding detail | 0/2 | 2/2 |
| Close finding returns to opener | 0/2 | 2/2 |
| Finding scroll region explicitly focusable | 0/2 | 2/2 |
| Finding page change focuses persistent region | 0/2 | 2/2 |
| Finding result status / severity state | 0/2 each | 2/2 each |

Actual table selection 200 + 200 + 100 = 500, remaining 60 rows
disabled. Clear-current-page at cap returns to 400, selecting again
returns to 500, individual deselection 499 and global clear zero.
Desktop Title header hit test 0/5 -> 5/5, narrow 5/5 -> 5/5.
No document-wide horizontal overflow or browser page errors in either
candidate viewport. Snapshot hash unchanged before/after each review.

The first candidate run observed a false-negative close-focus check
on narrow viewport because the test sampled before requestAnimationFrame
restoration. Subsequent test waits for actual focus (bounded 1s
assertion), not an enlarged navigation timeout. Final paired review
reproduced baseline defects and passed all candidate checks.
Extended existing full browser workflow also passed: finding close
after saving a decision and replacing the list, URL focus and neighbor
return, cross-section Graph Studio close fallback, existing saved
views, downloads, comparison, backup and rendering diagnostics.

Receipt SHA256:
- baseline f4020d24e0bec7c251638b3a4c01912321cbe9e422d8039c5cfd05636135c89a
- candidate d0c535c0b43cbc7527159778c1cec859178055fb18c1803e02566bbf067a6f10

Reproduce experiments/workspace_detail_access_review.py --source
<compiled source or accepted installed app> --workspace <new private
fixture/data> --prepare once; repeat with --output <fresh JSON>
and --require-fixed for candidate. Native worker creates only the
synthetic workspace. Do not use an operator workspace. Raw data and
receipt files stay local. TypeScript/Vite and extended actual browser
workflow passed. This is targeted keyboard/ARIA and layout testing,
not a screen-reader or complete WCAG conformance audit. Compare Studio
and other detail workflows still need broader review. Existing rare
Windows render-worker timeout and authorized representative public
site P2 gate remain open.

## Acceptance

Same-engine application version bump only. Clean native install,
upgrade preserving existing analysis/comparison IDs, old queue and
paused-crawl resume, installed browser tests, exact-head Windows/Linux
CI required before merging. No operator installation or public release
change.
