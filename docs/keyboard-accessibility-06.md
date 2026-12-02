# Application 0.6.0-dev.17 — keyboard access and serial dependency decision

2026-12-02. Base bfb072450b55cb3de317084470250f4691adeb7d; PR #41 accepted after CI 46809508925. Application/frontend version 0.6.0-dev.17; **engine remains 0.6.0-dev.16**. No crawler, analysis, schema, dependency, security or request interval change.

## Serial dependency measurement — retain the durable path

The existing single-lane RenderBudget commits every approved dependency reservation before fetching and every response before returning to the renderer. Combining a completion with a future dependency reservation would need to know the next candidate after response MIME, byte and policy checks. It would require deferring completed evidence or a more complex protocol. Do not do so merely to reduce transaction counts.

Actual experiments/serial_dependency_poll_review.py: 24 verified script/stylesheet bodies from the sealed 59-asset manifest 2a27dbe5c37d97048cfdd1688bb411d6d4278386fed1ccae61224c1156ffd9be; fresh disk SQLite in each case; virtual clock advances the pacing waits, real measured transaction processing, no network or browser. Separate read-only connection verifies durable unfinished reservation before each fixture fetch, finished rows and pacing independently checked; all six databases quick_check ok, zero FK violations.

| Interval s | Repetitions | Row-changing contexts (each) | Unchanged contexts (each) | Measured unchanged time s | Share of write-context time |
|---:|---:|---:|---:|---:|---:|
| .005 | 2 | 48 | 24 | .002266 / .002017 | .129% / .125% |
| .1 | 2 | 48 | 24 | .002066 / .002071 | .126% / .141% |
| 1.05 | 2 | 48 | 120 | .005477 / .005395 | .314% / .329% |

Changed contexts took 1.469–1.754 s per case. The time values are measured local processing, not actual crawl speed; virtual dwell is excluded. Summary SHA-256 bdf2414ad61ed592ade23c2fc7f58d5e6a477f47ab8538e1074f549e8ce2c737. Optimizing empty gate polls is not justified by this measurement. Leave serial dependency persistence and its control/pacing semantics intact; this investigation closes the proposed empty-poll optimization, not every possible future storage improvement.

## Actual browser keyboard findings and corrections

Baseline installed dev.16, real sandboxed Chromium, isolated temporary workspace and local API. At 1440×900 and 390×844: first Tab focused the Overview navigation button, no skip link; command search had no combobox/active option semantics; arrows and Enter already functioned visually, Escape already restored previous focus; notice close button lacked an explanatory accessible label. Document width matched both tested viewports, no browser page errors. No general mobile/results-screen accessibility or compliance conclusion.

Correct:
- Add focus-visible skip link before the sidebar, keyboard activation explicitly focuses the main landmark (tabindex -1), without changing the session URL.
- Command palette: semantic combobox with controlled listbox and option selection, stable active-descendant IDs, an empty-state status, keyboard arrows/Enter, mouse selection and native modal focus restoration. No command action or permission change.
- Add meaningful Russian accessible names to error and notice close buttons.

Actual source candidate Chromium repeated both viewports: first Tab link, Enter main focus, ArrowDown changes active option overview -> projects, one selected option, Escape returns to main, keyboard Settings navigation works, notice label present, zero page errors and no document overflow at those measured widths. Existing full browser workflow extended with skip focus, no-match/Enter, option identity, Escape focus return and notice-label assertions; native test passed. The initial PowerShell edit attempt failed because non-ASCII text was not preserved in its pipe; it stopped before writing, then exact Unicode files were written and verified. This is targeted keyboard/ARIA evidence, not a screen-reader certification, WCAG conformance audit, or complete accessibility coverage.

Reproduce experiments/workspace_keyboard_review.py with --source pointing at reviewed compiled source or installed app, --output a new local directory; --require-fixed asserts the corrected behavior. All temporary workspaces are synthetic; real projects and operator installation unchanged.

## Version and acceptance

Only application package and UI version increment. Retain crawler_cli.VERSION unchanged so existing analysis/comparison identities and paused queues remain compatible. New experiments/app_upgrade_acceptance.py verifies same-engine upgrade from a separately installed prior package, restored backup, unchanged sealed observations, reused analyses/comparison IDs and retained issue workflow, resume of the old paused crawl and queued jobs, plus fresh runtime and launcher. Exact-head Windows/Linux CI 46816084251 passed. A repeated native same-engine installed upgrade from dev.16 to app dev.17 verified the same analysis/comparison IDs, old snapshots and original workspace unchanged, workflow retention, old paused crawl and all three queued jobs, six exports and fresh static/JS runtime, launcher protections and zero browser errors. PR #42 integrated at f099c26ddba1e45835bafabbdb7c0e0ef3abeecd. No release publication. P2 authorized representative production-site comparison and remaining P3/P4 acceptance still open.
