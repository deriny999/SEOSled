# P2 independent comparison checkpoint (0.5.0-rc.1)

Date: 2026-11-30. Scope: fixed 24-URL public crawler-test.com List sample. SEOSled reference: 25 network attempts including robots.txt and one extra redirect target, 30.594 s. Independent Scrapy 2.20.0 / Parsel / lxml 6.2.1: 24 HTTP responses including robots.txt, 30.406 s. Both applied the same robots product token and request user agent, one lane, conservative pacing. Scrapy did not follow redirects or fetch assets. Its first two TLS attempts failed before obtaining an HTTP response; using the official certifi trust bundle through SSL_CERT_FILE resolved this without disabling certificate verification. No extra request scope or license workaround.

The installed Screaming Frog 23.0 UI identified itself as a modified build. It was not used for data collection; an independent open-source comparator was installed in a separate experimental venv. This is a methodological choice, not a finding about whether the user's installed program works. No production SEOSled dependency added. Screaming Frog-specific comparison remains unperformed.

## Results

Both separate live collections and same-response comparison agree on all compared HTTP statuses (23/23), first Title, Description, H1, HTTP canonical, generic meta robots and X-Robots-Tag fields (15/15 each), first applicable HTML canonical (14/14; one outside-head declaration withheld by conservative first-field comparison), redirects (4/4), and unique internal source-target hyperlink pairs (34/34) within the declared shared sample. Robots decisions agree on 24/24 URLs, including one blocked URL with no observed HTTP status. No observed field mismatches. All seven full extraction lists (titles, descriptions, H1, generic meta robots, X-Robots-Tag, applicable HTML canonicals, HTTP canonicals) agree on all 15 HTML pages (105/105 list comparisons); these are lists, not individual independent rule checks. The additional SEOSled URL is an out-of-sample redirect target, not a mismatch.

Same-response test retains independent HTTP body bytes and headers with hashes; production inspect_response and RobotsPolicy consume only those observed responses, offline. An initial queue replay correctly refused an out-of-sample redirect target not in the corpus; final experiment uses observation-level parsing instead of fabricating a response or calling the live site. It is not a scheduler benchmark. Source-only extraction is compared, not DOM completeness, all agent-specific directives, depth or sitemap. No claim of full site or all-rule accuracy. Distinguish agreement from correctness against a known ground truth. Raw captures stay local.

Independent corpus manifest SHA-256: d2a259249dacc8c1497dd5f7bf1592a150f19d0be054bf818f471f6eb31c7d06. Offline observation projection SHA-256: 34d68702dc067a98e8485ad98c21fce020ce4ea739181568e6b3f33d4134d02c. Prior live snapshot: 0e439a267255268e8fbc87023800b27b78e1acf8a988f1f9d8cb607a73903eef.

## Reproduction

Use a dedicated Python environment with Scrapy==2.20.0, verified TLS and its dependencies from the official package index. On Windows, if required, set SSL_CERT_FILE to the certifi.where() path. Run `python -B experiments/scrapy_public_reference.py --live --output /new/local/corpus` only for the fixed public fixture. Then use the SEOSled dev environment: `python -B experiments/same_response_review.py --input /local/corpus --output /new/local/review --prior-reference /local/seosled/snapshot.json`. Both scripts are experiment-only. Reproduce independent collection near the SEOSled acquisition; compare raw bytes where a temporal difference may affect results.

## Gate status

P2 remains open: extend deterministic ground-truth comparisons for redirects, depth, sitemap, scoped robots directives, and representative rule outcomes; triage any discrepancies. A Screaming Frog export comparison may be used as supplementary evidence if a verified compatible collection is provided. No release-blocking discrepancy has been identified by this bounded static sample.
