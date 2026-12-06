# Compare Studio keyboard and detail accessibility — application Dev.30

Base PR #99 integrated at 9ba64935d39a971b1e4a7b0cf5c6a863a0721024.
Exact-head CI 47681785538 and main CI 47682282391 passed Windows/Linux.
Application candidate 0.6.0-dev.30, engine stays 0.6.0-dev.29.
No engine, schema, comparison semantics, dependency or policy change.

## Actual baseline and fixture

Previously accepted isolated installed application Dev.29, actual
Chromium. Synthetic private workspace: two List snapshots of 61 pages
each, one root links to 60 target URLs, those targets return 404 in
the earlier and HTML 200 in the later observation. All responses are
fixtures, no origin traffic. Actual workspace workers create sealed
snapshots, analysis and indexed comparison. All 60 changed URLs and
60 resolved link findings permit actual 50/10 cursor pagination.
Same fixture, API, comparison and sealed index for baseline/candidate.
Snapshot, comparison JSON and index SHA-256 unchanged before/after.

Both actual baseline viewports 1440x900 and 390x844 reproduce missing
detail focus, missing return focus, no Escape close, no URL detail
close action, lost pagination focus and missing accessible table and
disclosure states. Search input focus already retained, no page errors
or viewport overflow. First baseline desktop run completed but mobile
navigation in the test expected a visible project text label on the
collapsed sidebar; correct navigation in the test and rerun both.
Initial PowerShell Unicode pipeline patch refused unmatched source
anchors; apply exact UTF-8 source edits via saved script.

## UI corrections and tests

- Named nonmodal detail regions for finding and URL evidence, focus on
  open, explicit close and Escape, restore focus to the actual opener
  (table/region fallback if the opener is gone). Escape is scoped to
  the detail, not global.
- Result disclosure and selected-view controls expose expanded/pressed
  state. Opened browser region receives focus. Result tables and detail
  scroll regions are keyboard-focusable and named; status announces
  loaded row counts, and focus is visible.
- Forward/back cursor paging focuses the newly loaded result table
  when the initiating pager still owns focus (or became disabled and
  focus fell to body). Changing filters cancels pending pager focus.
  Manual refresh, filters and collapse clear stale selected evidence.

Actual candidate UI built from pinned package/lock. Both viewports
pass every targeted scenario, including 50 -> 10 -> 50 paging,
opening/closing each detail with keyboard, Escape from descendants,
refresh and changing query during page load, and collapse/reopen.
The first extended test incorrectly asserted URL mode after reopen
(the established behavior opens findings). Correct the test assertion
to check both transitions; failed receipt retained. No extra runtime
change. Final report confirms all targeted checks on both viewports,
zero browser errors and no document-width overflow. Six actual
Compare Studio API/keyboard and complete workspace browser integration
tests passed in the existing Python 3.11.9 CI environment, browser gate
enabled. Targeted accessibility evidence, not WCAG certification or
a screen-reader audit.

Fixture checksums: snapshots 6683e66fc3db0f8f1e8bf3931bbcb501ed54c143217b14ec24fa13e98720874e /
0c2a2a5ae010dcab49f36e555f0dee2105d542fc575a1de1f7312c3819d910a0, comparison 5f8cbc8fbd188abd3c35ea5a4d8ae61b78924564723a2bbb11a63901af651bcc,
index 9ebf1a1e272b847ce5eb2b4e32ae6540f54f20a444c65690c45f7a850e31e31b.
Baseline receipt dc06e9b6181cb9bcac31758814fec2a86e5f319610cea8e2fbfcecff173a4123.
Candidate receipt 9ecbbda5f78a2aeed5796ad1d49cb43acb1a91ca90287033a08e6ecf37d79f12.

Reproduce experiments/compare_studio_access_review.py --source
<compiled checkout or accepted installed app> --workspace <private
data directory> --prepare once, then --output <fresh JSON>; candidate
--require-fixed. The dedicated optional test_compare_studio_access.py
exercises both viewports when the browser integration gate is enabled.

Version bump is application-only; previous engine-compatible paused
jobs, analysis/comparison IDs and sealed data must remain usable.
Clean package and isolated same-engine upgrade acceptance plus exact
head CI passed before integration. No automatic replacement
of the operator installation. P2 remains 75/206 accepted React pages;
this checkpoint prioritizes the concrete P3 UI defect.

## Final acceptance (2026-12-06)

Exact candidate e75eb5b24ef01323f7a0b61d9d2fb1553071229d: Windows/Linux CI
47683249003 PASS. Isolated Windows ZIP SHA-256
1f3cf499e4d8ad861add4330e9f8993d8c1fb761807f0446fa31139efee3e594.
Independent same-engine upgrade recheck exit 0: ready analysis/comparison
identities, old sealed snapshots and workflow state retained; paused
crawl resumed, three queued jobs finished, original workspace unchanged.
Fresh runtime: four static tasks, five JS tasks, six exports. Launcher,
API auth, cross-origin blocking, port conflict and duplicate workspace
controls passed; no browser errors. Installed Compare Studio checks
passed both viewports without overflow or browser errors. PR #100
integrated eeed38bd3040ad92cb9745e3d1b8c4e1c49fabee. No operator
installation change, no stable release.
