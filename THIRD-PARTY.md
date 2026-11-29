# Third-party dependencies

The direct Python dependencies are installed separately from SEOSled. Their licenses apply to those dependencies.

| Package | Version | License |
|---|---|---|
| HTTPX | 0.27.2 | BSD-3-Clause |
| httpcore | 1.0.9 | BSD-3-Clause |
| idna | 3.11 | BSD-3-Clause |
| Playwright (optional browser mode) | 1.63.0 | Apache-2.0 |

Browser mode requires a separately installed Chromium-compatible browser. See the installed packages and browser distributions for their full license texts and notices.


Optional local workspace dependencies (installed separately):

| Package | Version | License |
|---|---|---|
| FastAPI | 0.165.0 | MIT |
| Uvicorn | 0.55.0 | BSD-3-Clause |
| React / React DOM | 19.3.1 | MIT |
| Vite (build only) | 8.4.0 | MIT |
| TypeScript (build only) | 7.0.2 | Apache-2.0 |
| @types/react (build only) | 19.3.3 | MIT |
| @types/react-dom (build only) | 19.3.0 | MIT |

See requirements-ui.txt, ui/package-lock.json and installed package license texts for transitive dependencies and notices. A distributable installer must include the applicable dependency notices. Browser builds are not bundled in the source checkout.

Optional professional report dependencies: openpyxl 3.1.5 (MIT), ReportLab 4.4.4 (BSD-3-Clause). See requirements-reports.txt and installed package licenses for transitive notices. PDF uses a system-installed font; do not distribute font files without appropriate rights.

The installable archive contains compiled React/React DOM and Scheduler (MIT) with their license notices under licenses/. Python packages are installed separately under tested constraints-release.txt; see their installed license metadata. The Chromium binary is not bundled. System fonts are not redistributed.
