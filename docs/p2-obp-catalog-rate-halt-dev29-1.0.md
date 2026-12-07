# P2 - Open Book Publishers catalogue candidate and actual rate halt

Base PR #108 integrated at 3f380a8e7ff869e930329b116ccabdfd549caa56
after exact-head Windows/Linux CI 47785780974 PASS. App Dev.30,
engine Dev.29 unchanged. Candidate preflight and independent
research regression only.

## First-party scope review

Open Book Publishers is a real nonprofit publisher selling print
editions, with a multi-dimensional catalogue (categories, series,
language, publication type and other filters), book and chapter
landing pages. Published catalogue and technology description:
https://www.openbookpublishers.com/books
https://www.openbookpublishers.com/categories
https://blogs.openbookpublishers.com/new-website/

The website states CC BY 4.0 except where otherwise noted; its
publisher metadata is distributed under CC0 via the open Thoth API.
https://www.openbookpublishers.com/open-software/open-metadata
https://www.openbookpublishers.com/libraries/marc-records
Information policy concerns customer data; no customer information,
accounts, purchase, cart, chapter contents or file download included.
https://www.openbookpublishers.com/policies/information
A published robots observation showed wildcard and empty Disallow:
https://www.openbookpublishers.com/robots.txt
This observation is not substituted for fresh live policy.

Fixed small pilot: seven reviewed ordinary HTML addresses (five
catalogue/category/textbook routes and two book detail pages),
one fresh robots request first. No query expansion, redirects,
retry, credentials or cross-origin request. One lane, five-second
post-response minimum, two-MiB body/14-MiB corpus/120-second bounds,
verified TLS and independent/native robots decisions. Require
the exact reviewed wildcard policy; a change stops admission.
No larger merchant population admitted.

## Actual capture: stopped before page requests

The actual honest crawler-agent GET to robots.txt returned HTTP 429,
HTML content type, no recorded Retry-After, 25117 bytes. Only one
request was made; zero catalogue requests. The collector stopped
with fresh robots unavailable, 0.576 seconds elapsed. Preserve
the exact original incomplete manifest and response; do not retry
the rate-limited scope, rotate identity, or substitute a cached
robots observation. This is not a successful catalogue acquisition.

Manifest SHA-256 821b1b465ba6afb99e8dd1befd2419df9954ac337f3c8fc17d3b8b47969a62bb.
Observed response body SHA-256 893ae88b0ffd24ac82874661d47d6c0f6238be40c591592a1a8f84d99fd79bcf.

## Native durable rate-halt regression

Replay the exact captured response offline using the current
production List scheduler and its usual response handling, with
explicit one-attempt profile and virtual clock. No network client
permitted; no invented response for any planned HTML page.
Both actual interpreter runs independently complete:
one fixture robots response 429, zero page attempts, seven
pending unobserved pages, no HTML/metadata evidence, eight
saved tasks, zero edges and one attempt. The native robots
task fails with retryable_http_response. Both complete and
ready_for_analysis false; no false successful or ready report.
The coverage limited flag remains false because no list-scope
budget was exceeded; that flag does not imply completion.
All durable projections and summary bytes match:
026a4d15121bc2f02cbc0198e2beee0bd06fc8cf2cf33cf2c458716ea2f10f92.

The initial supplemental oracle expected robots_unavailable but
the actual scheduler records retryable_http_response before
ordinary parsing; inspection of the preserved actual fixture
confirmed the correct distinct classification. Corrected only
the research expectation, kept the original failure evidence,
and reran both reviews successfully. Five new tests pass on
both interpreters; optional independent robots-library contract
is explicitly skipped when that research dependency is absent.
No production change or general default-retry assertion.

Reproduce the offline check with:
`python -B -m experiments.obp_rate_halt_review --root <sealed-halt> --output <fresh-review>`.
Keep the captured response and all raw private evidence outside Git.
The fixed catalogue replay remains unexecuted because no HTML
was acquired. Do not run it against the incomplete capture.

## Disposition

The separate Punctum Books publisher also documents CC BY website
text and CC0 metadata (https://punctumbooks.com/accessibility).
Its published homepage shows category and genre buttons and a
sort control, but the research browser could not retrieve robots.txt
or establish distinct crawlable filter URLs. No new crawler
collection admitted for that host. A second publisher is not
a workaround for the first host's 429.

Keep the representative live filtered-commerce gate open. Next
select a separate real merchant with verified current access and
actual URL-state facets, or obtain explicit owner approval for a
bounded comparison scope. Existing archived merchant and isolated
commerce evidence stays accepted within its scope. No stable
release or production-site completion claim.
