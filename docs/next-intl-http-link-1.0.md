# P2 — positive public HTTP Link hreflang (next-intl App Router)

2026-12-05. Engine 0.6.0-dev.28. Research and tests only.

## Source and bounded scope

The official next-intl examples page links to its public locale-based
App Router demonstration:
https://next-intl.dev/examples
The routing configuration documents automatic HTTP Link alternate
generation: https://next-intl.dev/docs/routing/configuration#alternatelinks-hreflang
The live example exposes Home and Pathnames in English and German.
Use only these two documented route pairs on
https://next-intl-example-app-router.vercel.app:
`/en`, `/de`, `/en/pathnames`, `/de/pfadnamen`.
This is a public feature demonstration, not a representative
production merchant or large JavaScript crawl.

One lane, five-second minimum post-response spacing, truthful existing
SeoAuditCrawler agent, verified TLS, no redirect following, cookies
carried between requests, automatic retry, external origin, assets,
or URL discovery. Fresh robots HTTP 200, 23 bytes, allows the fixed
scope; independent Protego/native policy agreement. Four HTML GETs,
all HTTP 200, five actual requests total. 64173 body bytes including
robots; 24.896 seconds. No halt, rate-denial response or Retry-After.
Raw bodies, headers and local paths stay private. Stop after the
fixed sample; do not reacquire to reproduce the offline result.

## Same-byte independent acceptance

The independent strict observed Link grammar and lxml extraction are
reused from the sealed Vendure review, with HTTPS same-origin
target normalization restricted to this demonstration. Replay the
actual Dev.28 List scheduler through durable SQLite, with canonical
target and asset discovery disabled. Only the five sealed responses
are available. Compare literal annotation multiplicities, normalized
language and URL, graph self/return evidence, observed target status
and selected professional rule identities.

| Criterion | Result |
|---|---:|
| HTML source extraction family checks | 4/4 |
| HTML hreflang occurrences | 0 |
| HTTP Link extraction family checks | 4/4 |
| Actual HTTP Link alternate occurrences | 12/12 |
| Positive HTTP Link pages | 4 |
| Distinct reciprocal HTTP Link pairs | 2 |
| Self / reciprocal / unavailable annotation occurrences | 4 / 4 / 4 |
| Graph projection checks | 24/24 |
| Target status checks | 12/12 |
| Selected finding identities | 12/12 |
| Independent differences | 0 |
| Durable tasks including robots / edges / fixture attempts | 5 / 16 / 5 |

Each observed page has en, de and x-default header annotations.
Four x-default occurrences refer to two deliberately unobserved
addresses (root and unprefixed pathnames). They remain unavailable;
no fabricated HTTP response or failed return is inferred. No positive
HTML hreflang in this sample. Exact stored task/edge/attempt
projections equal across Python 3.11.9 and 3.14.7; SQLite quick_check
and foreign_key_check pass. Final summary byte-identical on both
interpreters. The prior observed Link-header parser and graph
oracle agree with all actual bounded positive observations.

Manifest SHA-256:
dd5fdfd779ba5b4277a6d11247c164948f79b3e892ea7a88c7d963c51c1ad64f

Summary SHA-256:
e0e7b583e738337aa436f8691750e31363b6f3684386554e3d34e8ed825c2bb6

Four new contracts cover same-origin target scope, robots denial and
Retry-After, exact sealed mock capture/durable replay, tamper refusal
and no page request after robots failure. All 11 focused new and
existing Vendure/Kubernetes tests pass on each interpreter.
Offline reproduction:
`python -B experiments/next_intl_http_link.py --review <sealed-capture> --output <fresh-review>`.
The bounded capture requires explicit --live and a fresh destination;
it is not required for reproduction.

Positive public HTTP Link alternate and reciprocal evidence is
accepted in this specific feature scope, pending exact-head CI.
Do not infer indexing, general site coverage or complete DOM from
these results. P2 remains open for authorized representative real
production commerce and complete JavaScript evidence. No runtime,
dependencies, installation or release changes.
