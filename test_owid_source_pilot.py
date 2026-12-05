"""Offline OWID pilot contracts; no network access."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from experiments import owid_source_pilot as p

@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("lxml", "protego")), "optional research dependencies")
class OWIDSourcePilotTests(unittest.TestCase):
    def fixture(self, root):
        requests=[]
        for i,u in enumerate((p.ROBOTS,*p.PAGES),1):
            body=(b"User-agent: *\nDisallow:\n" if i==1 else
                  b'<html><head><title>Test</title><script src="/assets/app.mjs"></script><link rel="preload" as="fetch" href="https://api.ourworldindata.org/data.json"></head><body><h1>Test</h1><a href="/x">Link</a></body></html>')
            name=f"{i:02d}.body"
            (root/name).write_bytes(body)
            requests.append({"url":u,"body":name,"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),"status":200,
                "headers":{"content-type":["text/plain" if i==1 else "text/html; charset=utf-8"]}})
        m={"requests":requests,"halt":None,"robots":{"delay":5}}
        (root/"manifest.json").write_text(json.dumps(m),encoding="utf-8")
        return m

    def test_scope_and_dependency_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root)
            _,corpus,blocked=p.load(root)
            self.assertFalse(blocked)
            self.assertEqual(set(corpus),{p.ROBOTS,*p.PAGES})
            for row in p.dependency_inventory(corpus).values():
                self.assertEqual((row["declared"],row["same_origin"],row["cross_origin"]),(2,1,1))
                self.assertEqual(row["render_claim"],"not_tested")

    def test_changed_body_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root)
            (root/"02.body").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"body receipt"):
                p.load(root)

    def test_scope_expansion_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);m=self.fixture(root)
            m["requests"][1]["url"]="https://example.com/"
            (root/"manifest.json").write_text(json.dumps(m),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"capture scope"):
                p.load(root)

    def test_robots_denial_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);m=self.fixture(root)
            body=b"User-agent: *\nDisallow: /grapher/\n"
            (root/"01.body").write_bytes(body)
            m["requests"][0].update(bytes=len(body),sha256=hashlib.sha256(body).hexdigest())
            (root/"manifest.json").write_text(json.dumps(m),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"robots scope"):
                p.load(root)

if __name__ == "__main__":
    unittest.main()
