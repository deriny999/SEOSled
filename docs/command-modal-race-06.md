# Application 0.6.0-dev.19 candidate — command palette close/reopen race

Engine remains 0.6.0-dev.18. UI-only development candidate; no changes to
crawler, rule registry, database, network authorization or user data.

## Observed failure and root cause

Dev.17 PR #42 passed its exact-head CI and independent installed upgrade.
After merging, main CI 46842006298 failed on Windows at the immediate
Ctrl+K reopening after Escape in test_workspace_browser (combobox locator
timeout). The isolated baseline experiment against the actual installed
dev.17 app reproduces the defect: on 390x844, 3 of 20 rapid keyboard reopen
cycles failed. On 1440x900, 20/20 passed. A synthetic delayed-close
notification while the modal was open closed it in both viewports. This is
a timing-dependent native dialog/controlled React state interaction, not a
reason to remove the keyboard assertion or extend its timeout.

Native dialog close events are queued. React's onCancel and onClose both
reset the open state, so a delayed notification can close a newly reopened
dialog. React is the single owner of open state. Prevent the native default
cancel action, route Escape through the existing state-close callback,
and do not reset state from asynchronous close notifications. Modal effect,
command execution, explicit close and backdrop handlers retain their existing
behavior, including native focus restoration.

## Independent browser evidence

Actual Chromium, sandboxed browser, isolated loopback API and synthetic
workspace, other requests blocked. Run the same review against installed
baseline and compiled candidate (one explicit delayed-notification model,
20 actual Escape/Ctrl+K cycles per viewport).

| Evidence | Baseline dev.17 | Candidate dev.19 |
|---|---:|---:|
| Delayed close while reopened: modal stays open | 0/2 | 2/2 |
| Rapid reopen cycles 1440x900 | 20/20 | 20/20 |
| Rapid reopen cycles 390x844 | 17/20 | 20/20 |
| Browser page errors | 0 | 0 |

Baseline result SHA-256 ff8a5445b732f59901c4fb916191d83ad1c686eab9b3b3a6f69465617270d50c.
Candidate result SHA-256 8d5dff27ca560c576e31ad6a1cba901e611e7ea8881f72b03dbddc6fc2929c43.
Evidence is for these two viewports, not general WCAG or all-device coverage.

Reproduce with experiments/command_modal_review.py --source /local/compiled-or-installed-app --output /new/result.json
and use --require-fixed for the candidate. The existing actual browser
workflow now tests stale close notification, five rapid close/reopen cycles,
focus restoration and successful command navigation; full workflow passed
in the Windows Python 3.11.9 environment. TypeScript/Vite build passed.
Clean installed same-engine upgrade passed on Python 3.14.7 for commit
57dbab965a236837dbe9ff0462370ed9dc9adf12 (63 files, package SHA-256
274228721593c87246310e5d11b8fe7a57f34cda08156d5f2ed92ce7b105ea3e).
Historical analysis/comparison IDs, snapshots, workflow, original workspace
and resumed queued jobs retained; six exports and launcher checks passed.
Installed 40/40 rapid keyboard cycles and 2/2 stale-close model checks passed;
nine native source/browser regression tests on Python 3.14.7 passed.
Exact-head Windows/Linux CI 46843473079 passed; PR #44 integrated at
40ea89b39df2d37d3d26d10a9d244c8b4ca047a9. No public release or replacement of
operator data.

## Predecessor acceptance

Dev.18 PR #43 merged at c7d13488dbb443a7b73872da4b8ddfbb74d4dd54 after
corrected runtime f120b85 passed Windows/Linux CI 46842181160, installed
acceptance, and the complete paired WCXB regression. See script-data-recovery-06.md.
P2 representative authorized real production-site gate remains open;
no unauthorized mass crawl or changes to network policy.
