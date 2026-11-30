# Contributing to SEOSled

Set up a Python 3.11+ environment and install the requirements before running tests.

~~~sh
python -m pip install -r requirements.txt
python -B -m unittest discover -q
~~~

Browser tests are opt-in. Install the browser dependencies, set the environment variable `SEO_CRAWLER_BROWSER_TESTS=1`, and run `python -B -m unittest -v test_render_check` where the test browser can start in its sandbox.

Use the offline demo, reserved hostnames or controlled fixtures when illustrating a change. If a change affects crawling, check robots.txt, request pacing, resumption and the distinction between observed responses and unknown results. For report changes, include an example and describe how older snapshots are handled.

Keep credentials, crawl databases, downloaded content, real-site reports, local browser profiles and private research/working notes outside the source directory and out of commits and release packages. Use a separate local data directory, such as ../seosled-data/.

Use synthetic fixtures only in public examples, tests, documentation, issues and pull requests. Reproduce defects with controlled fixtures and include version, expected and actual fixture behavior. Follow SECURITY.md for private vulnerability reports.

Include only intended source files and synthetic fixtures in releases. Do not archive a working directory wholesale: ignored data may still be on disk. Ignore rules do not sanitize tracked content or history.


For workspace development, install the optional requirements-ui.txt, run npm ci and npm run build in ui/, and keep ui/dist and node_modules untracked. The application and browser tests use temporary synthetic workspaces and local fixtures. Run the core suite and the optional UI/browser suite before merging. Do not use real customer sites, workspace databases, exports, credentials or browser logs as public test fixtures.

Release builds require a clean tracked checkout and use release_build.py to rebuild the UI and whitelist source/assets. Run the optional actual Chromium tests with its sandbox enabled; do not disable sandboxing to make CI pass. GitHub CI runs on standard public runners. Do not commit build output, operator data or local test/benchmark reports.
