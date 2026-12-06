"""Actual Compare Studio keyboard/accessibility regression."""
from pathlib import Path
import importlib.util
import os
import tempfile
import unittest
from workspace_app.config import SOURCE

_ENABLED=(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1"
          and importlib.util.find_spec("fastapi") is not None
          and importlib.util.find_spec("playwright") is not None
          and (SOURCE/"ui"/"dist"/"index.html").is_file())

@unittest.skipUnless(_ENABLED,"build UI and enable optional browser tests")
class CompareStudioAccessTests(unittest.TestCase):
    def test_detail_navigation_and_focus_on_both_viewports(self):
        from render_check import _browser_executable
        from experiments.compare_studio_access_review import fixture,check
        if not _browser_executable(None):self.skipTest("no configured Chromium")
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            fixture(base/"data")
            check(base/"data",base/"receipt.json",True)

if __name__=="__main__":unittest.main()
