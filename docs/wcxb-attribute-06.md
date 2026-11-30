# 0.6.0-dev.2 — diverse real HTML comparison and attribute-state fix

P2 remains open. This is a development checkpoint, not a stable release. Application and engine identity 0.6.0-dev.2. Previous 0.6.0-dev.1 was clean-built, installed in a separate directory, and passed an actual installed 0.5.0-rc.1 -> 0.6.0-dev.1 synthetic-workspace upgrade. PR #14 merged at b44c953f6b149030c14c57ec42ccb85f04572030; packaged source 0a6af333cb6715baeae30e03e5325a3593f03193. Candidate SHA-256 ea8801e13f829c3b998d0fa793ce9103193950acd42c418ac125b0fbeed164f5. Old ready artifacts/queued jobs, workflow decisions, separate new analysis/comparison, current-engine resume, six exports, static/full/adaptive fixtures and launcher protections passed. The published 0.5 RC and user's original workspace were not replaced.

## Diverse source HTML corpus

Murrough Foley, Web Content eXtraction Benchmark (WCXB), https://github.com/Murrough-Foley/web-content-extraction-benchmark, CC BY 4.0 per repository. Fixed revision c039d5ee9f5a3a984a0e167e63aacd04e76e78a9. Downloaded archive 84434909 bytes, SHA-256 eedb0ea21f0d024b212a972ba9441a8edbe49a71114c51a1c2e03427355ca06d. Read only the HTML gzip and JSON data members from the bounded ZIP; no upstream code, HTML scripts or live websites executed. The data are real archived snapshots, not fresh HTTP responses or complete site graphs.

The archive has 2008 HTML snapshots and matching annotations: article 1050, service 224, forum 164, collection 151, product 147, listing 139, documentation 133. All bytes valid UTF-8, expanded total 463430872 bytes. Six records excluded because the annotated source URL is missing or invalid for the HTTP(S) observation contract. 2002 snapshots compared, 1865 unique valid URL identities as provided, 1614 distinct parsed hostnames. Repeated URL observations remain separate, not unique pages. All 17 snapshots above the default 2 MiB cap compared at the explicit 8 MiB static limit; no parsing errors on the accepted population.

Independent Scrapy 2.20.0 / Parsel / lxml 6.2.1 tree extraction compares the documented static observation policy. Main-content annotations have a different semantic contract; do not infer their correctness from exact word-count agreement. Raw href multisets are compared rather than pretending that these unrelated snapshots form a single site graph. Missing text fingerprints are unavailable, not matches. Archive HTTP statuses/robots, dynamic execution and whole-site discovery/depth are not compared.

| Field | dev.1 match / different / unavailable | dev.2 match / different / unavailable |
|---|---:|---:|
| Title lists | 2002 / 0 / 0 | 2002 / 0 / 0 |
| Description lists | 2002 / 0 / 0 | 2002 / 0 / 0 |
| H1 lists | 1987 / 15 / 0 | 1987 / 15 / 0 |
| Generic meta robots lists | 2002 / 0 / 0 | 2002 / 0 / 0 |
| Applicable HTML canonical raw values | 2001 / 1 / 0 | 2001 / 1 / 0 |
| H2 count | 2002 / 0 / 0 | 2002 / 0 / 0 |
| Image count | 1999 / 3 / 0 | 1999 / 3 / 0 |
| Missing alt count | 1999 / 3 / 0 | 1999 / 3 / 0 |
| Content word count | 1869 / 133 / 0 | 1869 / 133 / 0 |
| Content-source selection | 1967 / 35 / 0 | 1967 / 35 / 0 |
| Normalized text fingerprint | 1816 / 117 / 69 | 1816 / 117 / 69 |
| Raw anchor occurrence multiset | 1955 / 47 / 0 | 1985 / 17 / 0 |

197 snapshots had one or more discrepancies in dev.1; 168 in dev.2. Exact per-member body hashes, populations and all independent field hashes verified unchanged. Exactly 30 raw-anchor multisets changed from different to match; 29 snapshots no longer have any compared discrepancy. No new discrepant snapshot; no other compared SEOSled field hash changed. This does not mean 168 proven engine bugs: differences in malformed markup recovery, source observation semantics and content selection require adjudication. Baseline comparison 101.516 s, updated comparison 121.657 s; concurrent regression/other activity makes these descriptive timings, not a controlled performance comparison.

## Defect and fix

The standard parser's text-state HTML entity decoding can interpret a URL's literal semicolonless named-reference prefix, e.g. query parameter `&reg=2` as the registered mark plus =2. The HTML attribute tokenizer historical exception requires leaving that reference literal if followed by an ASCII alphanumeric or '='. See https://html.spec.whatwg.org/multipage/parsing.html#named-character-reference-state. A second independent HTML5 tree parser (html5lib 1.1, no script execution) arbitrated 81 selected cases (80 processed, one error); for 44 of 46 compared raw-anchor discrepancies the two independent trees agreed, for two SEOSled agreed with HTML5. This was triage, not a universal correctness verdict. A subsequent targeted comparison reproduced text-state entity changes in 29 entire affected anchor multisets and individual examples. The patch corrected 30 on exact full-corpus rerun.

`html_source.py` performs a bounded re-read of the current start-tag text, checks names/order and agreement with the standard parser's attribute values, and decodes named references with the HTML attribute-state rule. It preserves semicolon-terminated references, numeric references and single decoding (e.g. `&amp;reg=2` becomes literal `&reg=2`). Ambiguous lexical cases retain the original parser event rather than inventing a different tag. This is not a full HTML5 tree builder. Use across page/encoding, content, markup, resource, script detection, adaptive triage and accessibility source extractors. No network policy change or new runtime dependency. Release allowlist includes the module. Engine identity changes; old unfinished jobs cannot silently resume under it.

## Verification / reproduction

- Six focused tests pass (attribute-state cases, quoted/unquoted/duplicate/empty attributes, chunked input closed explicitly, uncertain lexical fallback, exact canonical/hreflang/script/resource URL, distinct query targets in actual durable queue).
- Full local Windows regression: 341 tests, 340 passed and one skipped, actual Chromium tests enabled. Four standard-library-only attribute tests additionally passed on installed Python 3.14.7 after correcting the test's missing close() call; full suite uses Python 3.11.15. Full suite preceded that test-only correction; six focused tests re-run after it.
- Reproduce with the isolated independent Scrapy/lxml environment: `python -B experiments/wcxb_review.py --archive /local/corpus.zip --limit-mib 8 --output /new/review`. For baseline arbitration, use `experiments/wcxb_html5_triage.py --archive /local/corpus.zip --review /local/dev1-review --output /new/triage` at the baseline engine with html5lib installed separately. Logs contain hashes and member IDs; raw bodies and results stay local. Neither experiment executes third-party scripts or makes network requests.

Remaining: 17 link-multiset, 15 H1, one canonical, image/alt and text projection discrepancies need scope-aware triage; malformed tags and reference/URL semantics are not automatically errors. Representative authorized multi-thousand-URL real production sites and real JS collections remain outstanding. Do not close P2 or release 1.0 on this result.
