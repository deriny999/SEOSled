# Security

Report suspected vulnerabilities privately through the repository’s private vulnerability reporting channel when available, or contact a maintainer privately. Include the affected version, impact, reproduction steps on a controlled fixture and any relevant redacted logs.

Keep live credentials, local browser data and sensitive target URLs out of public issues and reports. For ordinary bugs without a security impact, use a minimal fixture in a public issue.


Never publish operator crawl databases, real-site reports, credentials or private research. Use a synthetic fixture for public reproduction. Do not disable public-address validation, TLS verification, robots rules, bounded requests, decompression or browser isolation to improve performance.

The workspace server is loopback-only and requires an ephemeral local session token with exact Host and same-origin mutation checks. Do not expose its port, forward it, share session URLs or weaken these checks. Keep operator data outside source control; backups contain private data and are not encrypted or signed. Restore only trusted archives into a new directory. Do not open saved crawl databases for writing outside the workspace application.

Full XLSX/CSV and findings indexes contain private site observations. Aggregate-only client PDF/share XLSX/JSON exclude target strings and operator notes, but numerical results may still be sensitive. Review any export before distribution. Treat imported snapshots and restored archives as trusted operator data; local backups are not encrypted or signed.

Whole-queue JS mode retains a dead proxy, offline contexts, sandboxed Chromium, disabled service workers and parent-only validated dependency requests. Approve exact public same-origin JSON GET URLs only when intended; do not approve endpoints with state changes. Treat page code as untrusted. Verify release archive checksums and install only trusted distributions. Release manifests verify integrity, not publisher signatures.
