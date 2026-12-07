"""Actual UI theme and keyboard quality matrix in the gated browser suite."""
from pathlib import Path
import importlib.util
import os,tempfile,unittest
from workspace_app.config import SOURCE

_AXE=SOURCE/"ui"/"node_modules"/"axe-core"/"axe.min.js"
_ENABLED=(os.environ.get("SEO_CRAWLER_BROWSER_TESTS")=="1"
          and importlib.util.find_spec("fastapi") is not None
          and importlib.util.find_spec("playwright") is not None
          and (SOURCE/"ui"/"dist"/"index.html").is_file()
          and _AXE.is_file())

@unittest.skipUnless(_ENABLED,"build UI and enable optional browser/axe tests")
class UIQualityMatrixTests(unittest.TestCase):
    def test_light_dark_56_state_matrix(self):
        from render_check import _browser_executable
        from experiments.ui_quality_matrix import prepare,run,require_clean
        if not _browser_executable(None):self.skipTest("no configured Chromium")
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            prepare(SOURCE,base/"data")
            result=run(SOURCE,base/"data",_AXE,base/"receipt.json")
            require_clean(result)

if __name__=="__main__":unittest.main()
