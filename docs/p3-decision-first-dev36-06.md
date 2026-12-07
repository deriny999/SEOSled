# P3 — explicit finding workflow selection (Dev.36 candidate)

2026-12-07. App 0.6.0-dev.36, engine 0.6.0-dev.29.
This is a candidate acceptance record, not an integrated release.

## Dev.35 residual review

Installed Dev.35, the previously accepted synthetic 100,000-page
analysis (3,383,294 rule results; 196,945 FAIL), and the previously
accepted covering-index scratch copy. Final 14-case read-only review:
eight exact results (seven covering cases and legacy rule substring),
six correctly bounded legacy read rejections. All three source hashes
and file identities unchanged. Peak process working set 44,609,536
bytes (read harness only, not whole analysis/browser memory).
Receipt SHA-256:
e3d4ca7f5fc4e5379de76662d21578822fc6481724e48d999b71b519e1830196.

The independent reference on the legacy index was stopped when
unexpectedly slow; repeated reference reads use the already accepted
covering copy, with a 15s reference budget. The first continuation
failed only at Windows RSS collection after verifying source identity;
the ctypes handle declaration was corrected and the full review passed.

Ten additional SQL-plan probes: two exact useful results, eight
bounded rejections. Primary-key ordering improves dense open-state
search in one case but not absence/category cases. Forced group index
and sequential filtered group aggregation do not establish a robust
benefit. Reject global hints and preserve the current read deadline.
Workflow-first empty non-open state: ~2 ms. Probe receipt:
d2ed4e03f8b9293497566e6ebd9d2ad47ec3a6e58180fb8019b403c80e1f8afd.

## Candidate

Only explicit non-open states use a site-local workflow-first join,
matching finding ID and rule version. All existing filters are applied
before LIMIT. Default/open state retains original LEFT JOIN semantics.
No index migration, crawl, rule, engine, schema, network, timeout or
durability change.

Focused tests: ten executions per interpreter (Python 3.11.9 and 3.14);
all pass. Explicit state parity against the original LEFT JOIN includes
current/stale decisions, cross-site collisions, old/new indexes, query,
rule/category/severity/group and paginated results.

Actual native candidate against both original and covering indexes:
120 observed FAIL identities with 133 synthetic decision records in a
separate catalog copy; stale/foreign decisions, non-FAIL and unknown
IDs retained as controls. Independent Python projection matches all
28 scenarios and 110 page calls, including empty results, full evidence
and workflow metadata, cursor/order, and no legacy/covering scan.
Medians ~1.3–2.0 ms, largest measured call 56.75 ms. Original catalog
and both finding indexes match their previous SHA-256 and file identities.
Receipt SHA-256:
31745d938b894da6510f301fa538c68759ec2e9741d437c415a67c2a12b1c8e7.
Reproduction: experiments/p3_dev36_decisions_review.py uses the accepted
isolated local fixture and prior receipt. Raw data and receipts stay local.

Retain bounded dense/open/legacy filter limitations. Sparse synthetic
workflow decisions are not a general worst-case performance guarantee.
No automatic index migration. Final candidate requires exact-head CI,
native clean package and same-engine upgrade acceptance before merge.

## Integrated acceptance and residual quality disposition

PR #121 integrated 14eadfb269da37ecd68621f78af5ee2ca5ec1988.
Exact-head CI 47890926076 and integrated main CI 47893289894 PASS.
Native clean package and same-engine upgrade Dev.35 -> Dev.36 PASS.
Archive SHA-256 8cbef0b6321d60c2cac3b292a701527e974ddaf8801edce942beec24c6c5b629.
P3 accepted for documented measured scope; reopen for new demonstrated
release-blocking defects. [Consolidated register](dev37-pre-release-gates-1.0.md).
No operator installation changed.
