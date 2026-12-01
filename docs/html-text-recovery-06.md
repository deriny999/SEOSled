# 0.6.0-dev.10 - bounded malformed HTML text recovery

Development checkpoint, not a stable release. Dev.9 PR #22 integrated at 47a88b452c0fffbb860e98d9eef796865dc6c236 after successful Windows/Linux CI and separate installed acceptance. P2 stays open for representative production-site validation.

## Changes

- Treat a stray HTML </br> token as a line break in ordinary body content. Do not apply this recovery in XHTML or protected/foreign/table/select contexts.
- Recover a direct nested anchor and the bounded case with exactly one intervening div. Reparent the div's subsequent source observations out of the previous anchor's scope, retaining the div's own hidden/inert/ARIA/inline-hidden flags and the enclosing scope. Previously extracted text is not rewritten. Complex adoption-agency cases are outside this bounded recovery.
- Respect list-item scope for explicit </li> tokens; an unmatched close inside an inner ul/ol cannot prematurely pop an outer list item and its hidden/navigation region.
- Eight additional focused tests; no new dependency, schema, network permission or change to the text-selection/normalization algorithm. Engine and application version advance together. Earlier observations remain immutable.

## Paired WCXB evidence

Same pinned 2008-member archive (SHA-256 eedb0ea21f0d024b212a972ba9441a8edbe49a71114c51a1c2e03427355ca06d). All 2002 eligible archived HTML observations parsed at the same 8 MiB limit, including 17 above the default limit. Six members lack a valid source URL. No parser exceptions. Baseline dev.6 has identical content/parser code to dev.9; the complete paired audit also verifies each archived body hash and every original independent field hash. Across all 2002 observations, only five text fingerprints and three word counts changed (five members total); no other measured field changed.

| Member | Previous words | Candidate words | Independent Chromium words | Candidate text triplet |
|---|---:|---:|---:|---|
| dev/html/0199.html.gz | 2568 | 2568 | 2568 | exact match |
| dev/html/0612.html.gz | 3902 | 4112 | 4112 | exact match |
| dev/html/0613.html.gz | 9964 | 10102 | 10102 | exact match |
| dev/html/4518.html.gz | 1541 | 1534 | 1534 | exact match |
| test/html/5436.html.gz | 2195 | 2195 | 2195 | exact match |

All five changed members were adjudicated in fresh Chromium contexts with JavaScript disabled and all subrequests blocked. The candidate and reference triplets (selected text region, word count and normalized SHA-256) match 5/5; all five baseline triplets were different. No new Chromium disagreement among changed observations. This is not a whole-corpus Chromium run: the paired static review establishes that the remaining 1997 text projections are unchanged, not that they have all been independently verified against Chromium.

The original lxml metric must remain visible: differing snapshots 153 -> 154; the non-overlapping-root corrected projection 84 -> 85, with 77 snapshots containing unavailable fields (overlap). The three lxml field match-to-different transitions are retained and explained by the independent browser evidence; one word-count and one fingerprint difference become lxml matches. Do not interpret lxml agreement alone as ground truth. The independent Chromium control subset of 19 targeted documents improves from 14 to 18 exact matches. Member 0193 differs by 38 words because malformed head noscript is processed differently depending on scripting mode. Separate html5lib tree projections with scripting enabled give exactly the production triplet (body, 597 words, SHA-256 923c57605aed7645cad787f7f7fe8ff205a22d90b1dbe020e464bc7cea07f68e); disabled gives the Chromium control triplet (body, 635 words, SHA-256 f1baeb82b083fccc3944933822da0f0faa7a0fde169448ced69d936f0881fd63). This is an explicit mode limitation, not proof that source-text analysis reproduces an arbitrary DOM or rendered visibility. Do not count it as a scripting-disabled match.

Reproduce:
1. experiments/wcxb_review.py --archive ... --output ... --limit-mib 8
2. experiments/wcxb_text_delta.py select --before ... --after ... --output selection.json
3. experiments/wcxb_text_browser_review.py --archive ... --triage selection.json --output browser.json
4. experiments/wcxb_text_delta.py audit --before ... --after ... --browser-result browser.json --output audit.json
5. Re-run the original 19-member triage and the separate wcxb_reference_evidence.py adjusted reference projection.

Evidence SHA-256: baseline pages.jsonl 4d0e6636bab1947f1468fce833832b393d953347ed86f4035dd9c9eb7b860c1b; candidate pages.jsonl 8103d7b6c7747036752961c0458828362fe284db3f96bd216ac2384fffc3843a; changed-member Chromium result 30e09e00374197bc58668f52a444d3a1578f0974253f4530dad5f379d0df2c57; audited delta 1ac75ec0e066f749413c36494c72017872a1872fcb1f1178feb771e5616cee63; targeted Chromium result 187187aaf545ead1a1c4693c9bc5aad7ef650b42f97890befafd84bbdde1f25f; corrected reference 615837294fe97162deab4439d0c95e037304d9e29f45879cff5365d77e9b8d91. Raw data remain local.

## Verification and remaining gate

32 related tests passed. Full Windows Python 3.11.15 suite with actual Chromium and built UI: 387 tests, 386 passed, one skipped, zero failures. TypeScript/Vite build passed. Windows/Linux CI 46644767500 passed for runtime commit 3545c65254233559f0c064bae113939043ae9412. Clean installation and independent dev.9 -> dev.10 workspace upgrade passed, including immutable old artifacts and queues, new analysis/comparison, workflow retention, current-engine resume, static/full/adaptive fixtures, six exports and launcher checks (automatic port, safe conflict and duplicate-workspace handling, API authentication, cross-origin blocking, zero browser errors, no Node runtime requirement). Package SHA-256 4b6f3c948810fde3746c5dd50592e61b8e49c7bf66e1e52e4e735ed0495175e6. User installation untouched. Documentation-only follow-up CI pending.

P2 remains open for representative authorized production sites, independent discovery/graph comparison, and representative JS coverage. Archived input checks do not establish full real-site crawler parity, live throughput, or zero HTML/DOM limitations.
