"""Distribution manifest checks; no package downloads or live crawls in tests."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from install_release import verify
from crawler_cli import VERSION as ENGINE_VERSION
from release_version import RELEASE_VERSION


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        names=("release_version.py","crawler_cli.py","robots_rfc9309.py","workspace_app/__main__.py","ui/dist/index.html",
               "requirements-ui.txt","requirements-render.txt","constraints-release.txt",
               "licenses/react.txt","licenses/react-dom.txt","licenses/scheduler.txt")
        entries=[]
        for name in names:
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
            data=("fixture "+name).encode()
            path.write_bytes(data)
            entries.append({"path":name,"size":len(data),"sha256":hashlib.sha256(data).hexdigest()})
        self.manifest={"format":"seosled-release","version":RELEASE_VERSION,"engine_version":ENGINE_VERSION,"commit":"a"*40,"files":entries}
        self.save()

    def save(self):
        (self.root/"release-manifest.json").write_text(json.dumps(self.manifest),encoding="utf-8")

    def test_valid_and_modified_manifest(self):
        self.assertEqual(verify(self.root)["version"],RELEASE_VERSION)
        self.assertEqual(verify(self.root)["engine_version"],ENGINE_VERSION)
        (self.root/"crawler_cli.py").write_text("changed",encoding="utf-8")
        with self.assertRaises(ValueError):
            verify(self.root)

    def test_version_fields_and_legacy_manifest(self):
        self.assertEqual(verify(self.root)["engine_version"],ENGINE_VERSION)
        self.manifest["engine_version"]="invalid"
        self.save()
        with self.assertRaises(ValueError):verify(self.root)
        self.manifest["engine_version"]=ENGINE_VERSION
        original=self.manifest["files"]
        self.manifest["files"]=[x for x in original if x["path"]!="release_version.py"]
        self.save()
        with self.assertRaises(ValueError):verify(self.root)
        self.manifest.pop("engine_version")
        self.manifest["version"]=ENGINE_VERSION
        self.save()
        self.assertEqual(verify(self.root)["version"],ENGINE_VERSION)

    def test_bundled_guide_verified_and_tamper_rejected(self):
        name="docs/installation-upgrade-ru-1.0.md"
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        body=b"Installation and recovery guide"
        path.write_bytes(body)
        self.manifest["files"].append({"path":name,"size":len(body),"sha256":hashlib.sha256(body).hexdigest()})
        self.save()
        self.assertEqual(verify(self.root),self.manifest)
        path.write_bytes(b"x"*len(body))
        with self.assertRaisesRegex(ValueError,"checksum mismatch"):
            verify(self.root)

    def test_arbitrary_document_not_admitted(self):
        name="docs/private-research.md"
        path=self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        body=b"not an allowed guide"
        path.write_bytes(body)
        self.manifest["files"].append({"path":name,"size":len(body),"sha256":hashlib.sha256(body).hexdigest()})
        self.save()
        with self.assertRaisesRegex(ValueError,"unexpected release member"):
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
