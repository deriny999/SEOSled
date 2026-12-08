# SEOSled 1.0 - final operator-approved release scope

Decision 2026-12-08. The operator explicitly agreed to preserve the
existing protected GET-only JavaScript replay in 1.0, investigate
verified read-only POST in 1.1, and exclude automatic operations that
can change website data.

## Accepted evidence and limitations

P0/P1 and P3 accepted within their documented scopes. P2 accepted for
1.0 based on the [evidence register](p2-acceptance-register-1.0.md),
large independent source/corpus/JS checks, actual live Kurodyne
category/pagination, Punctum URL-subject and partial DOM
[evidence](p2-punctum-filter-dom-dev29-1.0.md), and the supplemental
[ShopForge](p2-shopforge-dynamic-dev29-1.0.md) practice witness.

The Punctum positive 50/4/9 book sets match native and independent
browser. The status filter's zero observed books are a failed-fetch
partial state, not proof of an empty listing. Native audit reports
23 UNKNOWN, 4 PASS and 1 render.incomplete FAIL. No assertion that
blocked POST alone caused the failure; both GET and POST dependencies
were withheld. No new live access or security policy changes follow
from this acceptance.

1.0 browser replay is bounded, same-origin, robots-aware GET only.
Non-GET requests remain denied. Even GET does not prove arbitrary
server endpoints have no side effects; retain approved data scope,
public-address/TLS/DNS checks, budgets and confinement. No arbitrary
interaction automation, unrestricted browser access or search engine
parity claim. Missing dynamic links, titles, content or filter results
may be unobserved; use partial/fallback and UNKNOWN evidence instead
of treating missing information as a proven failure or pass.

## Release identity and gate

Application 1.0.0; retain the immutable crawl/analysis compatibility
identity 0.6.0-dev.29. Renaming this identity without a semantics
change would unnecessarily block compatible old unfinished work.
No schema, rule version or network-policy change. The license version
label is synchronized; grant, terms and change date remain unchanged.

P2 closure is an explicit scope decision, not a claim of unperformed
tests. P4 remains open until exact-version clean builds, core CI,
native install and same/cross-engine upgrade, advertised platform
checks, verified archive and publication. Do not overwrite the
operator's existing installation or data.

[1.1 research roadmap](roadmap-1.1.md) is nonblocking for 1.0.
