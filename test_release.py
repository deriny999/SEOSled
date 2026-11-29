"""Distribution manifest checks; no package downloads or live crawls in tests."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from install_release import verify
from crawler_cli import VERSION


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        names=("crawler_cli.py","robots_rfc9309.py","workspace_app/__main__.py","ui/dist/index.html",
               "requirements-ui.txt","requirements-render.txt","constraints-release.txt",
               "licenses/react.txt","licenses/react-dom.txt","licenses/scheduler.txt")
        entries=[]
        for name in names:
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
            data=("fixture "+name).encode()
            path.write_bytes(data)
            entries.append({"path":name,"size":len(data),"sha256":hashlib.sha256(data).hexdigest()})
        self.manifest={"format":"seosled-release","version":VERSION,"commit":"a"*40,"files":entries}
        self.save()

    def save(self):
        (self.root/"release-manifest.json").write_text(json.dumps(self.manifest),encoding="utf-8")

    def test_valid_and_modified_manifest(self):
        self.assertEqual(verify(self.root)["version"],VERSION)
        (self.root/"crawler_cli.py").write_text("changed",encoding="utf-8")
        with self.assertRaises(ValueError):
            verify(self.root)

    def test_path_escape_and_duplicates_rejected(self):
        for name in ("../escape.py","workspace.sqlite","ui/dist/../../x.py","test_private.py"):
            original=self.manifest["files"][:]
            self.manifest["files"].append({"path":name,"size":0,"sha256":"x"})
            self.save()
            with self.assertRaises(ValueError):
                verify(self.root)
            self.manifest["files"]=original
        self.manifest["files"].append(self.manifest["files"][0])
        self.save()
        with self.assertRaises(ValueError):
            verify(self.root)


if __name__=="__main__":
    unittest.main()
