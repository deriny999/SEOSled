# SEOSled 1.1 - deferred research and safety gates

Agreed direction 2026-12-08: investigate controlled support for
confirmed read-only POST data dependencies. Not a promise of support
or permission to broaden the current 1.0 implementation.

## R1 - threat model and feasibility

Inventory legitimate read-only examples (e.g. publicly authorized
GraphQL queries or filter/search requests). Establish server-side
semantics with documentation, owner authorization or isolated test
fixtures. POST method, path names, JSON content, GraphQL syntax or a
successful response alone cannot prove absence of side effects.

Define an explicit, default-deny admission design with narrowly scoped
origin, exact endpoint, allowed operation and bounded request body
schema. Do not admit unknown methods, mutations, auth/session
credentials, account actions, purchases, writes, external redirects,
or arbitrary browser requests. For uncertain operations retain denial.

## R2 - prototype only if R1 passes

Isolated mock/owned fixtures first. Preserve robots, public-address,
DNS/TLS/pinning, same-origin, cookies/credentials, sandbox, request
pacing and Retry-After, body/time/count limits, durable reservations
and replay boundaries. Explicit operator opt-in per authorized scope;
no automatic retries of non-idempotent or uncertain operations.
No live POST collection without separately reviewed authorization
and demonstrated read-only semantics.

## R3 - evidence and release decision

Independent exact source/DOM and data membership checks for positive,
empty, delayed, blocked and malformed responses; prove forbidden
mutations, redirects, private targets, request bodies and unintended
replay are rejected. Verify durable audit logs, uncertainty labels,
same-engine/cross-engine compatibility, performance and regression
suites. Adopt only when safe and measurably useful; otherwise retain
the 1.0 protected GET-only mode and document the reason.

1.0 remains the fallback and release scope. No timeline commitment,
network-policy relaxation or new implementation in this roadmap.
