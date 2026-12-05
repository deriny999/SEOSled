# P2 — public multilingual HTML clusters and mixed-method hreflang

Date: 2026-12-05. Engine 0.6.0-dev.28. Research/test/documentation only.
PR #71 merged at 235fb8b after exact-head Windows/Linux CI 47451828846
passed; post-merge CI 47461056615 also passed.

## Fixed sample and collection

Reuse the verified original English/German Kubernetes XML map receipts
from kubernetes-sitemap-hreflang-1.0.md. Both actual acquisition
manifests and body hashes verified. Of 123 reciprocal en/de XML pairs,
78 have eligible documentation paths. Deterministic round-robin
selection across eight English documentation path groups (concepts,
contribute, home, reference, root, setup, tasks, tutorials) takes
twelve pairs. Both exact addresses must already appear in their
published maps. The sample was fixed before new requests. This is a
24-address feature probe, not a representative-scale crawl.

One lane, verified TLS, honest evaluation User-Agent, five-second
minimum post-response interval or greater declared robots delay,
fresh robots and native/Protego agreement. No redirect following,
retry, assets, off-origin requests, authentication or discovery.
2 MiB response, 32 MiB corpus and 210-second bounds. Attempt history
and body hashes retained; incomplete capture or access/rate/transport
failure is not accepted or automatically retried.

Actual acquisition: 25 requests including fresh robots, 24 distinct
page outcomes (22 HTML HTTP 200 and two HTTP 301), 11,691,684 bytes
including robots, 142.154 seconds, no halt. Both redirect destinations
are independently captured members of the fixed sample. The initial
offline adapter expected HTML/terminal errors only; extended to
accept these actual redirects after checking exact Location and
in-sample target. No additional live request or invented response.

## Independent extraction and mixed-method graph

Actual production Dev.28 durable static List replay: 25 exact fixture
attempts, 24 terminal page tasks; SQLite integrity and FK checks pass.
The adapter rejects any request outside sealed evidence. Independently
resolved both redirect destinations. Compare lxml HTML alternate
attributes, language shape, target and region, plus the independent
strict Link grammar from the Vendure review. No positive HTTP Link
alternate declarations occurred; absence agreement is not positive
public-header coverage.

Combine saved page observations with the three actual previously
captured XML tasks and their references, from a separate collection
window. Derive self-reference, per-method reciprocity, duplicate and
conflict groups and per-occurrence target observations independently.
Unobserved targets retain unknown HTTP status.

| Criterion | Result |
|---|---:|
| Captured HTTP status checks | 24/24 |
| Redirect Location/target checks | 2/2 |
| HTML extraction page families | 22/22 |
| Positive HTML alternate occurrences | 220/220 |
| HTTP Link page families | 22/22 |
| Positive HTTP Link occurrences | 0 |
| Combined graph pages | 1537 |
| Graph projection-family checks | 9222/9222 |
| Selected finding identities | 244/244 |
| Independent discrepancies | 0 |

The prior 123 reciprocal XML pairs remain. Eleven distinct pairs now
have actual reciprocal HTML declarations on two HTTP 200 pages,
22 positive reciprocal HTML occurrences. All twelve selected XML
pairs have observed HTTP statuses, including the pair of redirect
sources. Do not describe that last pair as reciprocal HTML.
Across 8056 combined annotation occurrences: 268 observed returns,
1537 self occurrences and 6251 unavailable returns. Only 70 target
occurrences have an observed HTTP status; 7986 remain unobserved.
No conflict group.

All 22 HTML pages have exactly the same language-target set as their
captured map except the source URL's own language declaration:
220 shared values, zero HTML-only values, 22 XML-only self values
and zero other XML-only values. The 220 duplicate groups reflect
shared HTML/XML declarations, not conflicting targets. Separate
collection windows preclude a search-engine acceptance claim.
Unobserved language targets are unavailable, not proven missing returns.

Selected findings: markup.hreflang.return 22 PASS and 198 UNKNOWN;
markup.hreflang.conflict 22 PASS and two NOT_APPLICABLE. No FAIL in
these selected rule identities. Not a full SEO audit or universal
hreflang quality assessment.

## Reproduction and acceptance

Python 3.11.9 and 3.14.7: byte-identical summary/difference receipts and
exact SQLite task/edge/attempt projections (24 page tasks, 21626 edges,
25 attempts). All 15 targeted hreflang tests pass per interpreter,
including three new tests for fixed mutual-pair selection, rate-stop
and receipt rejection, and mixed-method returns. The three new tests
are optional in the minimal app environment without independent
research dependencies.

Private aggregate SHA-256:
- capture manifest: b47ba92fdb6b37255756bcb54b1b4c3186bada9062d9c5b199617c887974d25c
- final review summary: 50a80dcd5b90fe5ddfa869b226e2d28591a67afb1008e7143f2fb96a6398d405
- previous XML review: 29e92b81747866730d031f016b7b2acbf351a56eb12f380a4690335873dbcbe5

Reproduce without network:
`python -B experiments/kubernetes_html_cluster_review.py --root <sealed-xml-initial> --continuation <sealed-xml-continuation> --captured <sealed-html> --output <fresh-private-dir>`.
No raw HTML/XML, private paths or page-level receipts committed.

Positive public HTML and XML reciprocity now established in this
bounded feature scope. Positive public HTTP Link alternates remain
unobserved; controlled Vendure header evidence stays separate.
Representative authorized public commerce and JS/DOM scale remain
open. Do not close P2 or request more pages solely to fill an absent
field. No runtime, installation or release change. Exact-head CI
required.
