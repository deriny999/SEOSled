# Contributing to SEOSled

Set up a Python 3.10+ environment and install the requirements before running tests.

~~~sh
python -m pip install -r requirements.txt
python -B -m unittest discover -q
~~~

Browser tests are opt-in. Install the browser dependencies, set the environment variable `SEO_CRAWLER_BROWSER_TESTS=1`, and run `python -B -m unittest -v test_render_check` where the test browser can start in its sandbox.

Use the offline demo, reserved hostnames or controlled fixtures when illustrating a change. If a change affects crawling, check robots.txt, request pacing, resumption and the distinction between observed responses and unknown results. For report changes, include an example and describe how older snapshots are handled.

Keep credentials, crawl databases, downloaded content, reports containing real site data and local browser profiles out of commits. For a bug report, provide the version, a minimal example, the expected result and a redacted excerpt of the actual result.
