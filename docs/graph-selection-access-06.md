# P3 - Site Graph selection and keyboard correction (Dev.31 candidate)

Base: PR #110 integrated b5861ccbaaa8869366ae54858dacb86c4237ce50,
exact-head Windows/Linux CI 47795699488 PASS. Application-only
candidate 0.6.0-dev.31; engine remains 0.6.0-dev.29.

## Actual reproduction and correction

Use the already sealed isolated Compare Studio fixture, two 61-page
snapshots and its comparison index. Real installed Dev.30 baseline
(accepted e75eb5b24ef01323f7a0b61d9d2fb1553071229d), actual Chromium,
1440x900 and 390x844. Select the product cluster through a search,
then follow its adjacent root cluster using the keyboard. Baseline
opens root detail while the query still hides root from the graph
and cluster table; no visible selected node/row. Focus remains on
the neighbor button whose text changed to /product.

Candidate: clear search only when the requested neighbor falls
outside the visible filter. Keep the requested cluster selected,
focus its new detail heading, name the detail region, announce
visible/total cluster counts and explain search scope. No changes
to graph API, aggregation, persistence, evidence or engine semantics.
No automatic change of the operator installation.

Both actual compiled candidate viewports pass: the selected node
and table row are visible, root detail heading receives focus,
ordinary search retains input focus, no-match search clears selection,
refresh clears selection without stealing focus, inspector navigation
retains focus behavior. Zero browser errors and no horizontal
document overflow. Original sealed snapshot, comparison and index
hashes unchanged. No origin network requests.

Baseline receipt 695c18e86c73fbcfb3f5cdd63be52df717074f8ecd37c684da6e42b51be178b5.
Candidate receipt 6df5128bd8689aaa37ebb6434a329965e9e972bff03c53249f14e460dd2baf72.

TypeScript/Vite clean build PASS. 13 targeted tests PASS, including
the new actual two-viewport regression, full workspace browser
workflow, graph prefix/aggregation, caps, deadline and pinned
read-only snapshot checks. Browser gate enabled. This is focused
keyboard/navigation evidence, not universal accessibility conformance.

Reproduce experiments/graph_selection_review.py --source
<installed app or compiled checkout> --workspace <existing sealed
Compare Studio synthetic fixture> --output <fresh JSON>; add
--require-fixed for candidate acceptance. Dedicated optional
test_graph_selection_access.py creates a fresh fixture for CI.

Exact-head Windows/Linux CI, clean archive and isolated same-engine
upgrade/installed browser acceptance remain required before merge.
No stable release. P2 live authorized merchant-facet gate remains open.

## Final native acceptance (2026-12-07)

Exact candidate d3ca29888bdca83920ccaace3c382c96a7d75082 passed
Windows/Linux CI 47797071108. Clean 63-file Windows archive SHA-256
12214056c3d7c310ef8792afce05637e9477656046f31ed22db479700d9a0758. Manifest and installed versions verified.
Native same-engine upgrade from the isolated accepted Dev.30
installation completed with exit code 0. Both existing analysis
and comparison identities, sealed snapshots and workflow retained;
paused crawl resumed; three saved queued jobs finished, original
workspace unchanged. Fresh four static tasks, five JS tasks
(two complete/one partial rendered pages), six exports. Launcher
auto-port, port-conflict and duplicate-workspace guards, local API
authentication and cross-origin blocking passed; no browser errors;
Node not required on installed system.

Actual installed graph-selection regression passed at 1440x900 and
390x844, byte-identical to compiled candidate receipt 6df5128bd8689aaa37ebb6434a329965e9e972bff03c53249f14e460dd2baf72.
PR #111 integrated e41a5e2ba9f1e81449c07a40cb7d3899a7673836.
No operator installation, engine identity, security-policy or
stable-release change.
