# P2 real corpus checkpoint — 2026-11-30

Engine: 0.5.0-rc.1. No production runtime change. The independent Scrapy/lxml comparison covers archived response evidence and real publisher-supplied HTML. Do not convert offline or sandbox scope into a commercial-site or universal accuracy claim.

## A. Independent public catalog — completed

Books to Scrape full bounded catalog collection completed with no halt, exclusions, or outstanding URLs. One lane, 1.25 s pacing; 1,196 HTTP responses (1,195 HTML pages, plus robots.txt). All raw bodies and selected headers retained with hashes. Independent collection 1502.297 s. Actual production SEOSled Spider replay on a separate durable SQLite database and comparison/deep audit 115.109 s; no live requests in replay. These stages do different work and are not a competitive speed benchmark.

| Criterion | Result |
|---|---:|
| Discovered URL set | 1195 / 1195 |
| HTTP statuses | 1195 / 1195 |
| Robots decisions | 1195 / 1195 |
| Title/description/H1/HTML canonical/HTTP canonical/meta robots/X-Robots-Tag full lists (each) | 1195 / 1195 |
| H2/image/missing-alt counts (each) | 1195 / 1195 |
| Internal link occurrences | 33256 / 33256 |
| Unique source-target link pairs | 22690 / 22690 |
| Maximum depth | 50 |
| Depth mismatches | 0 |
| Extra/missing URLs on either side | 0 |

Corpus 28375312 bytes. Corpus manifest SHA-256: 722f10c870ee90a1c407d06b3babae29601b419e11f0c54be1b6516058699d4b. The 1195/1195 agreement includes intentionally absent optional metadata; it is not proof that all SEO fields were populated. Redirects are not applicable in this particular catalog. Public test site has repetitive templates, so larger diverse content is separately evaluated.

## B. Real rich HTML documentation archives — completed within size scope

Three publisher/distribution HTML packages, distinct generators (Sphinx, DocBook, Doxygen). Local archives were not installed or executed. Read only HTML members. Original relative navigation, page bytes and links preserved; neutral archive-fixture origin used, not a live site crawl. Production List scheduler exercises parser, queue, observations and SQLite in memory. HTTP status and robots responses in this offline envelope are artificial; do not compare them or treat them as evidence of live server behavior. Depth is computed over links between archived HTML members, starting at index.html, independently of the live Spider/list mode.

| Archive | HTML members | Observed within 2 MiB | Internal link occurrences | Archive graph reachable | Max archived depth |
|---|---:|---:|---:|---:|---:|
| PostgreSQL 17 | 1144 | 1144 | 27863 | 1144 | 2 |
| Python 3.14 | 580 | 579 | 147686 | 562 | 3 |
| GNU C++ Library 14 | 3777 | 3776 | 386090 | 3625 | 6 |
| Total distinct corpus members (not one site) | 5501 | 5499 | 561639 | — | — |

All 5499 parsed pages matched on 11 field families per page: full Title/Description/H1/generic meta robots/applicable HTML canonical lists, H2/image/missing-alt counts, selected content source, exact word count and SHA-256 of normalized content. 60489 matching field observations, zero different, zero unavailable on this compared population. All internal link occurrences and unique pair multiplicities match, zero archived-graph depth discrepancies. Excluded over-limit pages and their outgoing edges are not counted in agreement. Reachable counts reflect only the retained archive graph; missing reachability is not a live orphan finding.

| Archive | Independent parse s | Production List/report s | Peak process RSS bytes |
|---|---:|---:|---:|
| PostgreSQL | 2.063 | 9.781 | 196362240 |
| Python | 7.985 | 32.031 | 574160896 |
| GNU C++ | 19.813 | 81.797 | 1310191616 |

Timing stages have different responsibilities and are not a competitive speed benchmark. Source archives stay outside Git; no redistributed text or raw captures in this repository.

Archive identities / acquisition:
- Python: https://docs.python.org/3.14/archives/python-3.14-docs-html.zip — downloaded 12949763 bytes, SHA-256 9dc1b0a1fd22a6cb3a8434d9af94d249f88126a722666d247f5b8baf7738793e. Moving version alias; reproduce against this saved hash. Official archive page https://docs.python.org/3.14/download.html.
- PostgreSQL: https://ftp.debian.org/debian/pool/main/p/postgresql-17/postgresql-doc-17_17.12-0+deb13u1_all.deb — 2200212 bytes, verified published SHA-256 d2bcd368b73c1a908043f337f794dd1b0aaf6062724313b1211d9edd0e6289c3. Package download metadata https://packages.debian.org/trixie/all/postgresql-doc-17/download.
- GNU C++: https://ftp.debian.org/debian/pool/main/g/gcc-14/libstdc++-14-doc_14.2.0-19_all.deb — 10300700 bytes, verified published SHA-256 e3be1826c40a35349f9c833506a0ec2b3cf865a711508b8741390c9645a24ee4. Package download metadata https://packages.debian.org/trixie/all/libstdc%2B%2B-14-doc/download.

Reproduce with the independent Scrapy/lxml environment: `python -B experiments/real_docs_archive_review.py --archive /local/package --kind python|postgres|libstdcxx --output /new/local/result` (select one kind). The archives are local inputs, not automatically downloaded by the script. Four new archive contracts plus existing eight comparison tests pass. Artifact hashes and per-field differences are retained locally.

## C. Measured coverage limitation: large HTML bodies

Two real documents exceed the production 2 MiB cap. Production returned failed/document_size_limit without silently asserting HTML field absence. Need to address large-doc support in P3 with a versioned, bounded static-document profile; separate network/body, decoded-character, metadata/edge, content-similarity, storage and browser/IPC budgets. No blanket increase for browser resources, robots or other downloads. The production limit remains 2 MiB.

Parser-only experiment, `experiments/oversized_archive_probe.py`: temporarily patch only the crawler document and content-character caps to 8 MiB inside an isolated process and compare to the independent lxml extraction of the original bytes. Both documents now produce matching 11 fields and links.

| Archived member | Bytes | Parsed words | Link occurrences within archive | SEOSled parser s |
|---|---:|---:|---:|---:|
| Python whatsnew/changelog.html | 6959550 | 322401 | 12445 | 2.953 |
| GNU C++ user/a01692.html | 3927346 | 85013 | 27198 | 2.204 |

Both content similarity states remain word_limit_exceeded; do not infer uniqueness. Peak process RSS (including archive load and independent comparison) 235597824 / 281108480 bytes. This is not an acceptance of 8 MiB transport, gzip/brotli limits, concurrent memory, durable storage or browser serialization. Before a production change require budget/version design and tests across core, CLI, workspace, reports and profile compatibility; measure failure behavior and keep old snapshots intact.

## Remaining P2

Public catalog gate and real rich static content archive comparison passed for the recorded scope. Continue with genuinely varied authorized live production targets (editorial/CMS, complex catalog filters, JS-heavy application), or suitable real HTTP corpora; the separate 10k+ real-site corpus and large real JS collection remain open. Do not substitute multiple documentation archives for that production-site gate. Independent comparison is Scrapy/lxml, not Screaming Frog. No customer site or original workspace touched.
