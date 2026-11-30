# 0.6.0-dev.1 — bounded large static documents

Status: development checkpoint, not a stable release. Application and engine identity 0.6.0-dev.1. P2 representative production-site validation remains open; this P3 prerequisite fixes a concrete coverage limit found in the real archive comparison.

## Contract

- Default stays 2 MiB. The explicit immutable run setting max_document_bytes may be 2, 4 or 8 MiB (MiB = 1,048,576 bytes). CLI: --document-limit-mib 2|4|8. The workspace form exposes the same values. It is a page response cap (including non-HTML page response bodies) and decoded HTML character cap. >2 MiB requires static mode and at most two concurrent lanes. UI reduces lane selection accordingly and resets the document limit to 2 MiB when switching to JavaScript; API/core reject invalid combinations. No automatic expansion for existing runs.
- The HTTP transport applies the separate page cap to both received and decompressed bytes, including cached responses. Robots, sitemap, assets/render dependencies, response cache sizes, browser capture and replay limits stay unchanged. No external-network isolation changes. Larger documents may require substantially more memory (the byte and lane limits are not an RSS guarantee).
- The core rejects over-limit documents without claiming HTML observations; the existing transport records failure reason transport_error with exact attempt error response_too_large. An observed HTTP 200 does not prove absence/presence of SEO metadata if the body was unavailable.
- A legacy profile without the new field means 2 MiB. The setting is frozen, not an operational resume adjustment. Both native profile comparison and finding resolution guard include the limit; targeted recheck inherits it. Changing the limit requires a new run. Workspace engine boundary preserves old unfinished jobs and immutable snapshots/analyses as implemented in RC1.
- The content parser accepts the explicit decoded-character budget but retains its independent word/similarity, media sample, and other existing evidence limits. In particular word_limit_exceeded remains not-run/unavailable similarity evidence, not proof of uniqueness.
- No new runtime dependencies or schema migration.

## Real oversized HTML acceptance

The same two previously excluded archive members (fixed SHA-256 source packages documented in real-corpus-acceptance-1.0.md) were tested with the actual workspace worker and HttpTransport through an injected mock HTTP backend. Raw HTML bytes were not modified. Independent Scrapy/lxml oracle produced separately in its existing experimental environment. No live HTTP.

| Member | Decoded bytes | Transport envelope | Default / 8 MiB | Matched archived link occurrences | Matched fields | Exports | Extended run + analysis |
|---|---:|---|---|---:|---:|---:|---:|
| Python whatsnew/changelog.html | 6959550 | gzip, 1216593 wire bytes | partial / finished | 12445 | 11/11 | 6/6 | 11.375 s |
| GNU C++ user/a01692.html | 3927346 | raw, 3927346 wire bytes | partial / finished | 27198 | 11/11 | 6/6 | 9.141 s |

Both default runs preserve the observed HTTP 200 with unknown HTML/title evidence and response_too_large in the attempt journal. Extended runs preserve all 28650 / 27201 recorded link occurrences respectively (including out-of-inventory links). All 39643 comparable archived hyperlink occurrences, normalized word counts and fingerprints match the independent reference. Similarity remains word_limit_exceeded. All six exports are ready for each extended analysis. Previous default snapshots remain unchanged; backup and restore checked all four snapshot hashes and ready analysis states. Peak process RSS checkpoints (entire process, including archive loads, previous work, SQLite and analysis): 224473088 and 340901888 bytes. Not a production throughput or high-concurrency memory benchmark.

Reproduce: experiments/large_document_acceptance.py prepare with independent Scrapy environment, then accept with SEOSled environment; pass --archives with the saved package files, --reference new oracle path, and --output new external workspace directory.

## Tests and limits

Seven new focused tests pass: valid/frozen/legacy profiles, parser/no false absence, gzip/raw transport and separate roles, cache role limit, worker/recheck/immutable history, comparison resolution guard and real two-lane synthetic fixture. Browser regression exercises selecting 8 MiB and limiting lanes, then switching to JS resetting to 2 MiB. TypeScript/Vite build passed. Full local Windows suite before the final additional two-lane test: 334 tests, one skipped, zero failures. Seven focused tests passed after the final test-only refinement. CI must pass before integration. No release or upgrade of the installed 0.5.0-rc.1. Remaining: representative complex live production sites, large JS real corpus, larger-document stress and actual runtime package acceptance before a stable release.
