# SEOSled 1.0 release-readiness register

Checkpoint 2026-12-08: release target app 1.0.0, retained engine compatibility
identity 0.6.0-dev.29. Accepted baseline Dev.37; PR #125 integrated 4f6804ac.
P2 scope explicitly accepted by the operator. This register does not announce
publication; exact release acceptance and verified publication remain required.

| Gate | Disposition | Evidence / remaining requirement |
| --- | --- | --- |
| P0 initial release candidate | Accepted | Published, verified RC05 archive. |
| P1 durability and scale | Accepted for scope | [100k acceptance](scale-acceptance-1.0.md): actual durable crawl, 3,383,294 rules, six exports, crash/backup/recovery. |
| P2 independent accuracy | Accepted for operator-approved 1.0 scope | [Register](p2-acceptance-register-1.0.md), [final scope](release-scope-1.0.md): real URL filtering and matched isolated DOM; server-dependent POST research deferred to 1.1. |
| P3 optimization and quality | Accepted for documented scope | [Consolidated Dev.37 evidence](dev37-pre-release-gates-1.0.md). Reopen for new demonstrated release-blocking defects. |
| P4 package/upgrade/restore | Dev.37 tested platform scope accepted | Windows AMD64 native, Ubuntu 22.04 x86_64, Ubuntu 26.04 x86_64 with trusted system Chrome, macOS 26 ARM64. [Evidence](dev37-pre-release-gates-1.0.md). |
| P4 stable publication | OPEN | Final identity, exact release acceptance, publication after required gates. |

## Latest candidate scope

[Dev.37 consolidated evidence](dev37-pre-release-gates-1.0.md)
records accepted Dev.36 sparse workflow reads and native upgrade,
Dev.37 native Windows upgrade and Ubuntu 26.04 protected system
Chrome path, integrated Ubuntu 22.04/macOS ARM64 preflight PASS.
The bounded P2 live category/pagination source scope is accepted
(30 matching distinct product URLs across nine pages); broader
representative multi-facet and real-site JS completeness stay open.
No additional speculative performance tuning; keep residual limits.

## Historical Dev.35 platform preflight

PR #117 head 8bc1ffdebb9ba27eb1e7296d4ca0da47d0de5134.
Core Windows/Linux CI 47857782188 PASS; Windows executed 853 tests,
97 intentional skips. Platform CI 47857782182 PASS: Ubuntu job
146763352944, macOS job 146763353620. Actual installed Python 3.14.10
and Playwright 1.63.0 on both: protected Chromium capture, four static
tasks, five JS tasks (two complete/one partial DOM), six exports,
restore two runs/two analyses/one comparison, launcher and API guards.
No external origin requests in fixtures.

Windows AMD64/Python 3.14.7 native candidate 01f433b passed clean
install, same-engine Dev.34, cross-engine Dev.28 and public RC05
upgrade/restore. Old snapshots, analysis/comparison/workflow and queue
preserved; incompatible old work blocked. New current-head Windows
archive has all 63 member hashes/lengths equal to accepted package;
only CI/research files changed. Ten installed large-read cases match
independent reference; four fresh/restored covering-index checks pass.
No claim of repeating all upgrades under the changed manifest alone.

Archive SHA-256:
- Original accepted Windows: 158aebea970b9a08315f63869b770e4903f8f31dc8a05d52352d89c2419ecdb9
- Exact-head Windows: 5dfe13469b389a67e3ccd2cbdbf70875568a45dccb8a816cbf927958450a7ad9
- Ubuntu 22.04.5: a84193e875701cd8cc956ca928f56fa99cf5b43ff9d8cdee982863b654ca6fe8
- macOS 26 ARM64: a0f8e7d2a490e81baa1260c24c425af5fb4698285a4d279107e5a58ca47fa07d
- Equivalent-package/installed read receipt: e80aa562cb70043cd6c64d56e4502a39371789d1bc396d413496ad99d0c8e181

## Platform limitations

Keep original failures 47852010028 (workflow validation),
47852602055 (missing build dependencies), 47852798655 (fallback)
and 47857126681 (Linux protected launch). Before/after actual launch
probes reproduce missing headless shell when installing --no-shell;
normal installation resolves it on Ubuntu 22.04.5 and macOS 26 ARM64.
Ubuntu latest was 26.04.1: default Playwright Chromium still fails
protected launch in the tested host. Dev.37 provides an accepted
opt-in trusted system Chrome configuration for the tested Ubuntu
26.04 host. Other Linux configurations remain unqualified. No no-sandbox, root browser,
global sysctl or AppArmor changes. Other Linux/macOS versions and
Mac Intel unqualified by this evidence. Static/core CI alone is not
isolated-JS acceptance. Sources:
https://playwright.dev/python/docs/browsers
https://ubuntu.com/server/docs/reference/security-architecture/defense-in-depth-layers/

## Product limitations and final decisions

- Dev.35 covering search index built for new analyses; old immutable
  same-engine indexes retain exact bounded search, unfiltered groups
  improve without migration. Measured scratch cost +704 MB (29.18%)
  and 11.594s build; not universal. Dense/filtered cases retain 5s cap.
- Full graph one million matching occurrences/15s/one slot, bounded
  selected URLs. Prefix can truncate. No complete-site inference.
- Isolated JS may be partial or fallback; adaptive experimental.
  Historical intermittent hosted Windows startup/diagnostic timeout
  remains monitored; no universal reliability guarantee.
- UI 56-state matrix and supplemental keyboard/visibility/color
  evidence are not WCAG or screen-reader certification. Exterior
  graph labels versus actual drawn-edge overlap remain unverified.

## Remaining release sequence

1. DONE: operator-approved [protected 1.0 scope](release-scope-1.0.md)
   accepted; further read-only POST research deferred to 1.1. No repeated
   static samples required.
2. Review P3 only for concrete material defects/risks, retain
   documented nonblocking limitations.
3. Application identity 1.0.0, unchanged compatibility engine 0.6.0-dev.29.
   Synchronize version fields, changelog, README and instructions; build
   from exact clean release commit and verify all archive hashes.
4. Exact-head CI, final advertised platform installation/restore/browser
   and upgrade acceptance. Verify the eventual downloadable package.
5. Publish stable only after all required gates; never overwrite the
   operator installation/workspace automatically.

[Russian installation/upgrade instructions](installation-upgrade-ru-1.0.md)
are a pre-release guide, not publication of a new archive.

## Latest bounded real-filter and distribution check

[Punctum evidence](p2-punctum-filter-dom-dev29-1.0.md) establishes
actual permitted multi-value filter URLs with exact source/DOM and
product-set parity, plus a real partial-load negative-evidence control.
Server-dependent status/sort and unrestricted hydration are not claimed.
PR #124 accepted and integrated: verified 64-member archive includes
Russian guide. Integrated CI 47917471702 PASS. Stable gate still open
until remaining P2 scope is resolved or explicitly accepted as a limit.

## Final operator decision

See [release-scope-1.0.md](release-scope-1.0.md) and
[roadmap-1.1.md](roadmap-1.1.md). P0-P3 accepted within their
documented scope. Do not reopen scope for unsupported POST or
unrestricted rendering; reopen only for a new demonstrated release
blocker. P4 requires exact 1.0.0 native clean/same-engine/cross-engine
upgrade, advertised hosted platform and core CI, verified distribution
and publication. No user workspace replacement.
