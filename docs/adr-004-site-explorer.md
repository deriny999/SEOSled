# ADR-004: Site Explorer and bounded observed neighborhoods

Status: local development checkpoint, 0.3.0-dev.4. Not a release.

## Contracts

- Keep SQLite crawl observations authoritative. The explorer reads via the
  existing authenticated loopback API, using the same immutable historical
  run IDs and read-only database connection. No outbound requests or HTML
  execution.
- Extend task keyset pagination with intersected URL, task kind/state, HTTP
  class/exact-code/no-response and recorded rendering status filters. Title
  and render status come from stored observation JSON; unknown/unrecorded
  remains distinct from a successful check. Return at most the requested
  bounded page, rather than the entire crawl. The UI requests 100 rows.
- Bound SQLite query execution cooperatively (5 seconds for the table, 3
  seconds for the neighborhood, via the SQLite progress handler). Timeouts
  are reported explicitly, not presented as an empty successful result.
  This is not a hard wall-clock limit on file IO.
- Neighborhoods are single-hop internal observed relations (link, static_link,
  canonical, redirect). Aggregate multiple occurrences per neighbor and retain
  exact observed URL identity and known task/HTTP status. An unqueued target
  retains null task/status; missing or partial observations cannot prove a
  broken link or orphan. Limit 20 neighbors on each side, separate truncation
  flags; no global paths, graph scores or inferred depth. The UI supports
  navigation to known page nodes and relation/size selection.
- Add a partial SQLite edge target/relation/source index only when opening a
  writable crawl DB. Historical and imported DBs are not migrated by the
  explorer. Older edge tables can be read with the same query budget; imports
  without an edge table return explicit unavailable.
- Keep local React/TypeScript/CSS; no remote assets or graph library. The
  layout is a directional neighborhood, not a force-directed graph.

## Verification

Five synthetic projection tests cover HTTP/render filters and null/invalid
JSON, intersected keyset pagination, edge multiplicity and absent targets,
relation filters and truncation, legacy DBs and validation. Existing API
and browser tests additionally verify authentication, 404 filtering,
navigation through a stored link graph and URL Inspector. Full base suite:
271 tests, 17 skipped by environment. Targeted API and actual Chromium
browser workflow passed. UI build passed. No live site or RC2 acceptance
database used.

## Remaining gates

Large disk/RSS and external comparable acceptance are pending.
Future Site Graph extensions may add observed depth, clusters and overview
only with explicit snapshot/coverage guarantees. Next UI workstream:
Issue Center, SEO Health and Compare Studio. Do not advertise this checkpoint
as a stable release.
