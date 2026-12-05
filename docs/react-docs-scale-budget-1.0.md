# P2 — React.dev stratified expansion and cross-pass budget diagnosis

Engine 0.6.0-dev.28; accepted base 50cc38c (PR #83 and post-merge
Windows/Linux CI 47560689568 PASS). Research only. No application or
network-policy change.

## Fixed population and first capture

Reconciled the complete pinned React.dev Git tree at
db4c455c987537e4f28a0ac10aa79f81e7756f05 against the prior local inventory:
227 Markdown files, 223 production routes after excluding three error
templates and one development-only route, zero missing/extra file/blob
identities. The deployed build is independently observed, not inferred
from this repository revision. Selected all 206 learn/reference/blog
candidates across nine strata, including the three existing pilot URLs.
The remaining 203 addresses form 23 deterministic round-robin batches
of at most nine pages; first batch covers every stratum. No live
eligibility or full-site census is inferred from repository inventory.

Tree SHA-256 f2f1ee22879ad73a702eab1369580929df0e36571ba8db9cc3ba8d01fb91126e.
Frozen plan SHA-256 d0058fc74d204acbab061091bba14e267d3afda5f429c58e68f00ae2541694da.

The first new batch was acquired exactly once: ten requests including
fresh robots, nine HTML 200 responses, 2471675 total body bytes,
52.119 s, same identity, minimum five-second pacing, no redirect,
retry, recursive expansion or new asset acquisition. Source build
QB91tXhi7tnBAyXhwPxil and page/route identities were checked as each
response arrived; all declared typed Next static assets belong to
the prior sealed 19-resource population. Both robots parsers allow
the pages and assets. Capture manifest SHA-256
72e16127f30fddda919a950b5d8218d6af6afef883af5dd9d80145fd01331a3e.

## Actual independent source and DOM review

Nine source documents: direct and durable metadata families 63/63
each, applicable first/status checks 72/72 each, 1563/1563 internal
anchor occurrences, ten fixture attempts, nine HTML tasks, SQLite
integrity/FK PASS. Source review on Python 3.14.7. All nine native
and independent browser addresses verified, all reference documents
positively client-attached, all nine native DOMs partial. Initial
Dev.28 browser result: 50/54 comparable SEO field families match.
Four differences (title, H1, canonical, anchors) belong exclusively
to the tutorial-tic-tac-toe page. Reference keeps the title, H1,
canonical and 132 internal anchor occurrences; native stores an
empty title and no H1/canonical/links. All original receipts preserved.
Two of three browser groups accepted only within partial scope.
The existing replay's exit code alone was not a success criterion;
the updated research runner explicitly rejects an unaccepted batch
after writing the comparison evidence.

## Reproduced cause and bounded feasibility probe

The native renderer prioritizes scripts within each discovery pass,
but its global hard cap of 40 asset attempts can be consumed before
the next pass discovers dynamic script dependencies. In the actual
tutorial capture, first-pass image/font/other attempts left only
five second-pass script slots; three already sealed script resources
were denied with asset_limit. This is a resource-scheduling/coverage
discrepancy, not evidence of an incorrect HTML extractor. Raising
the profile cap alone would not change the renderer's hard limit.

A research-only in-process probe derives a candidate from the exact
Dev.28 function: defer lower-priority image/font/other candidates when
a new critical dependency has been successfully added, until the
critical chain stabilizes or the last usable pass is reached. Keep
the hard 40-attempt, six-pass and 8 MiB limits and all existing
parent-side validation, transport and browser isolation. No live
requests. The actual durable native path is exercised on the same
nine source documents and 19 assets, against the preserved independent
reference. Do not treat this transient diagnostic as a runtime fix:
pending resource finalization on early failures, stale discovery,
aggregate event bounds and scheduling tradeoffs require a production
implementation and regression acceptance.

| Comparison | Dev.28 | Probe, both interpreters |
| --- | ---: | ---: |
| Comparable DOM field families | 50/54 | 54/54 |
| Pages with differences | 1 | 0 |
| Verified native pages | 9 | 9 |
| Partial native captures | 9 | 9 |
| Tutorial asset attempts | 40 | 40 |
| Tutorial successful sealed scripts | 14 | 17 |
| Tutorial replay passes | 3 | 3 |
| New live requests | 0 | 0 |

Probe on Python 3.14.7 and 3.11.9: 268 fixture dependency requests
each across nine pages; maximum 40 per page, at most three/four
passes respectively. All observed fields match, but trace/summary
bytes differ; do not claim identical browser ledgers. Reference
still contains errors on two pages and blocked resources on all nine.
No full DOM or native attachment acceptance.

Hashes:
- Initial batch comparison: 071233b7b0e8bb2832827f4125932f409c652c79edbe5b9cd5baff9328391389
- Probe Python 3.14.7: 79cdc5749e94e4c10c6cb915f431b64df79cbdbab4e3563733e1f826fdce4e35
- Probe Python 3.11.9: 399948537821d8184c165f52df0bb3eb325bf6769f0ab0b00f60d9b078441d2e

Five scale contracts and two priority probe contracts (23 related
tests per interpreter) check deterministic fixed scope, tree/plan
binding, build/route/asset identity, denial and no duplicate collection,
known-answer script starvation under the original cap, preservation
of robots/origin checks, and unchanged non-full rendering. Exact-head
CI required. The fixed plan and raw private evidence stay local.
Current collector explicitly pauses after batch one. No next live
batch is authorized by this receipt.

Next required: implement robust cross-pass scheduling with explicit
pending/terminal evidence on all exit paths, preserve hard limits and
isolation, test known-answer cases and existing sealed browser corpora
for regressions, version and package only after runtime acceptance.
Then review continuation using the existing plan without re-requesting
observed pages. P2 still open for representative live JS and commerce.
