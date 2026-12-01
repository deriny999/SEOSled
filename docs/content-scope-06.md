# 0.6.0-dev.6 — retain text regions across malformed document roots

Development checkpoint; P2 remains open. Application and engine version 0.6.0-dev.6. PR #18 (dev.5) merged at b253ea44413269e51abd1405ffb462c2fc713ae2 after Windows/Linux CI and separate clean installation and installed dev.4 -> dev.5 acceptance. Packaged commit 88792868c1a5c1f87061c4628457c76a711b10f8, archive SHA-256 4d720bc0d56b8addd0a2a4e20a948440316cf7c1195740f418f8cb9e256cf995. Old artifacts/queues, new analysis/comparison, resume, static/full/adaptive fixtures, six exports and launcher protection passed. Operator's installed release and original workspace unchanged.

## Targeted correction

Malformed HTML contains repeated body tokens inside existing main/article content. Treating an inner body end as an ordinary stack pop prematurely dropped the selected text region. HTML body/html end tokens instead change tree construction insertion mode. The source content parser now retains its active text regions across such tokens, ignores repeated body/html starts outside protected markup (without emulating attribute merging), and closes an open head on non-whitespace character data outside protected/raw/inactive/foreign markup. XHTML retains earlier behavior. No change to word-token regex, normalization, hidden-element policy, text-source priority or similarity budgets. This is bounded recovery, not an HTML5 tree builder. No new runtime dependency or network permission.

The actual 19-document Chromium arbitration from content-recovery-06.md was repeated with the same selected members, scripts disabled, fresh contexts and all network subrequests blocked. Exact triplet matches (selected text region, word count, normalized fingerprint) increased from eight to 14; five remain different. Four real documents previously dropped main-region text on repeated body markup:

| Member | dev.5 words | dev.6 words | Independent reference words |
|---|---:|---:|---:|
| dev/html/4025.html.gz | 635 | 1845 | 1845 |
| dev/html/4601.html.gz | 5509 | 5528 | 5528 |
| dev/html/4864.html.gz | 6746 | 6799 | 6799 |
| dev/html/4893.html.gz | 6969 | 7049 | 7049 |

Other targeted improvements include 1435 -> 1438 on member 0455 and 2415 -> 2568 on 0199. For 0199 the word count matches the independent Chromium projection, but its fingerprint does not; do not call it a complete DOM match. Five remaining Chromium differences: 0193 (597 vs 635), 0199 (2568 vs 2568, differing fingerprint), 0612 (3902 vs 4112), 0613 (9964 vs 10102), 4518 (1541 vs 1534). Their policy/recovery causes are still open. No blanket attempt to imitate browser tree repair or count hidden/noscript content.

## Paired full-corpus comparison

Exact same WCXB archive, 2002 accepted of 2008 snapshots, all 17 oversized members parsed at 8 MiB; six invalid/missing source URLs excluded. No parsing exceptions. Verified byte identity and all original independent hashes for dev.5 -> dev.6. Seven word-count and eight fingerprint differences become matches, eight snapshots no longer differ at all, no match-to-different transition and no newly discrepant snapshots. Original lxml metric 161 -> 153 differing snapshots. Separate corrected projection (non-overlapping text roots; mode-dependent canonical placement unavailable):

| Field | Match | Different | Unavailable |
|---|---:|---:|---:|
| Title / description / generic robots / H2 (each) | 2002 | 0 | 0 |
| H1 | 1993 | 9 | 0 |
| Applicable HTML canonical | 1989 | 0 | 13 |
| Images / missing alt (each) | 2002 | 0 | 0 |
| Raw anchor multiset | 1999 | 3 | 0 |
| Word count | 1938 | 64 | 0 |
| Selected text source | 1972 | 30 | 0 |
| Text fingerprint | 1886 | 52 | 64 |

84 snapshots differ under the corrected projection (dev.5: 92); 77 have an unavailable field, with overlapping populations. 14/19 targeted Chromium matches; the previously verified H1/anchor reference disagreements remain documented. No claim of zero defects or full-site accuracy. Comparison wall time 123.485 s, peak process RSS 99667968 bytes; concurrent test activity makes timing descriptive.

Six focused tests and 30 related content/recovery tests passed; full local Windows Python 3.11.15 suite with actual Chromium enabled: 362 total, 361 passed, one skipped, no failures. Dev.6 CI and clean package acceptance pending.

See [real-js-archive-pilot.md](real-js-archive-pilot.md) for the separate initial real application replay, its blockers and the next gate. P2 remains open for representative large real-site and JS collections.
