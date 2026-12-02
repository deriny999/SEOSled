# Dev.22 — legacy HTML query encoding

2026-12-02. P2 accuracy correction. Dev.21 integrated at
42484278d65f363b800b78e7db634c45a683ff78 (PR #46, exact-head Windows/Linux
CI 46870276274). Clean native dev.20 -> dev.21 cross-engine upgrade on
Python 3.14.7 and separate installed legacy tests on 3.11.9 passed.
Dev.21 package (63 files) SHA-256:
6ae56cb5a5de47fd83f50af5bb5558e1dd2abd5cd0337a87b8318e884eb92079.

## Confirmed gap

Pinned IIPC crawlertests ad6590ec8bb58d47b880b583b714e474201e6218,
url-encoding case. A Windows-1252 or Shift_JIS HTML page can use its
document encoding for the query portion of HTTP(S) URL attributes;
the URL path is still UTF-8 encoded for retrieval. The prior source
resolver used UTF-8 for both. Independent Chromium with exact source
bytes and Content-Type, scripts disabled, all other requests blocked:
the Windows-1252 query encodes cafe with e-acute as caf%E9 and the
Japanese query contains bytes 93 FA 96 7B. The prior production
scheduler actually requested two incorrect UTF-8 query variants.

Standards: https://url.spec.whatwg.org/#concept-basic-url-parser
and https://encoding.spec.whatwg.org/#shift_jis.
Preserve existing generic URI resolution, query ordering, percent
escapes, unsafe reference evidence, origin/robots/transport checks and
non-HTTP behavior. Add explicit encoding metadata only for the two
supported HTML encoding families; BOM precedence unchanged. No general
legacy charset expansion or WHATWG URL-parser replacement.

## Implementation and independent index check

Selected explicit HTML labels map to Windows-1252 or Shift_JIS according
to the Encoding Standard (within the existing header/meta sniff policy).
Use the correct Windows-1252 C1 mappings and Shift_JIS byte decoding.
Other MIME types, other charsets and the default UTF-8 fallback keep the
previous policy. Construct the Shift_JIS encoder lazily from CP932's
verified decoder in index order, excluding duplicate pointers
8272..8835 and decoder-only private use. Handle the standard single-byte
and minus-sign mappings. On unrepresentable Unicode, emit percent-encoded
decimal-reference fallback. Only explicit non-ASCII query characters
are converted. Existing percent escapes, query delimiters and inherited
base queries are not re-encoded.

Official index-jis0208.txt (dated 2024-09-18), SHA-256
341dcde7e8b984e9c7bbf5ed75c8da7c6087d47083a1a2b3ed558bfd5bef9468.
The direct CP932 encoder differs from the index's selected pointer on
373 duplicate characters; do not use it as the Shift_JIS encoder.
experiments/legacy_jis_index_review.py independently verifies all 7724
index decoder pairs, 1880 decoder-only private-use pairs and 7326
index-derived encoder mappings: zero differences on Python 3.11.9,
3.11.15 and 3.14.7. No runtime network, dependency or bundled index file.

Pass the selected encoding through source anchor/canonical/base,
HTML hreflang, direct resource attributes, and declared script/media
preparation. Keep raw source attributes as evidence. HTTP Link header
and CSS URL resolution unchanged; media evidence still omits queries.
Browser capture records a supported document.characterSet separately
from its UTF-8 DOM serialization. Reparse DOM with that query encoding
while retaining original source evidence. No new resource authorization
or change to browser isolation.

**Wire representation boundary:** keep the existing conservative URI
transport safe-byte set. Chromium can leave an ASCII trail byte such as
the left brace in a Shift_JIS query literally; SEOSled represents it as
%7B. Compare percent-decoded query octets and IIPC's normalized
expectations, not identical browser URL strings in such cases. Do not
claim wire identity on servers that distinguish those representations.
Unsupported browser resource spellings remain subject to the existing
transport/authorization policy. Existing raw ASCII whitespace/control,
backslash, invalid percent, authority and length checks are not weakened.

## Results

| Pinned IIPC 58 static cases | Dev.21 | Candidate |
|---|---:|---:|
| Completed / execution errors | 58 / 0 | 58 / 0 |
| Expected observed / total | 99 / 316 | 101 / 316 |
| Forbidden observed / total | 2 / 70 | 0 / 70 |
| Mock HTTP requests | 275 | 275 |

Only url-encoding changes across all saved deterministic task, edge,
sitemap-gap, count and coverage projections (exclude only observed_at).
It now meets 7/7 expected and 3/3 forbidden-avoidance checks. Actual
isolated JS replay of the same case: 7/7 expected, zero of three forbidden
observed, 11 mock HTTP requests, ten complete fixture DOMs, no execution
errors. Both legacy pages report the matching capture and source encoding
and zero static-only links after rendered extraction. This is not a
general WARC completeness or real-network speed claim. The other
unmet archive expectations remain visible.

Eight focused tests on Python 3.11.9, including browser query-byte
comparison and decoding matrix, actual durable crawler wire targets,
BOM/labels, literal source and character references, malformed byte
boundaries, percent/ordering preservation, metadata/resource consistency
and rendered DOM source identity, pass. On Python 3.11.15 and 3.14.7,
173 related tests each ran with 171 passes and two intentional skips.

Full pinned WCXB UTF-8 archive regression: 2002 compared documents,
24,024 field checks. Aggregate and per-member paired script-recovery
results exactly match the previously accepted dev.18 result, excluding
elapsed time. No additional differences; this corpus uses explicit UTF-8
and does not establish legacy-site prevalence. Receipt SHA-256:
cc9b06a963675fd87b89ddf2332fff797ba634340363de028d0be05eb22f5c4c.

IIPC receipt hashes:
- static: 290e3f4cfda6c15b5d77af712ac0fcc5fc085c860fedf635c6f1be7ebff72a5f
- JS case: 9035023143d0f86864ddc8d5f0c83ac0af9154a87bcfa88139611faa096bd94f

The candidate IIPC receipts were produced before the version bump, with
the dev.21 label, but after the runtime correction. Bump application and
engine to dev.22 for the changed semantics. Exact runtime
bd31304a59dfefc88a3be7a96a1ac7ed42ae398d passed clean package and
cross-engine upgrade on Python 3.14.7, all eight installed focused
tests, and exact-head Windows/Linux CI 46885039424. Package: 63 files,
SHA-256 e960d4a69b47fc2ded6dad4bd528f2a8c910ca3c3790cf0356a5cf6ee85aec42.
PR #47 integrated at 74289ab0; post-merge Windows/Linux CI 46885774623
passed. No raw corpora or operator installation changes.
See specsqa-dom-1.0.md for subsequent large saved-DOM commerce review.
Representative live production-like site acceptance remains open.
