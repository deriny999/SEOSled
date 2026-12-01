"""Sealed browser input and selection contracts; no network."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from experiments import vendure_browser_review as lab
from experiments.vendure_local_acceptance import CASES

class BrowserReviewTests(unittest.TestCase):
    def test_scale_selection_is_exact_and_balanced(self):
        rows=[]
        for locale in ("en","de"):
            for kind,count in CASES["scale"]["strata"].items():
                for i in range(count//2):
                    rows.append({"locale":locale,"kind":kind,"url":f"{lab.BASE}/{locale}/{kind}/{i:04d}"})
        self.assertEqual(len(rows),2274)
        selected=lab.select_scale(rows)
        self.assertEqual(len(selected),200)
        self.assertEqual(len({r["url"] for r in selected}),200)
        self.assertEqual(Counter(r["locale"] for r in selected),{"en":100,"de":100})
        expected={**CASES["scale"]["strata"],"product":34}
        self.assertEqual(Counter(r["kind"] for r in selected),expected)
        self.assertEqual(len({(r["locale"],r["kind"]) for r in selected[:20]}),20)
        self.assertEqual(selected,lab.select_scale(list(reversed(rows))))

    def test_asset_hash_and_mime_fail_closed(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"bodies").mkdir()
            b=b'console.log("fixture")';body=root/"bodies"/"001.body";body.write_bytes(b)
            row={"url":lab.BASE+"/_next/static/fixture.js","status":200,"kind":"script",
                 "headers":{"content-type":["application/javascript"]},"body":"bodies/001.body",
                 "bytes":len(b),"sha256":hashlib.sha256(b).hexdigest()}
            manifest={"completed":True,"origin":lab.BASE,"bytes":len(b),"responses":[row]}
            path=root/"manifest.json"
            def write():
                raw=json.dumps(manifest).encode();path.write_bytes(raw);return hashlib.sha256(raw).hexdigest()
            h=write()
            assets,kinds=lab.load_assets(root,h)
            self.assertEqual(assets[row["url"]].body,b)
            self.assertEqual(kinds[row["url"]],"script")
            body.write_bytes(b"x"*len(b))
            with self.assertRaisesRegex(ValueError,"hash/status"):lab.load_assets(root,h)
            body.write_bytes(b);row["headers"]["content-type"]=["text/html"]
            with self.assertRaisesRegex(ValueError,"MIME"):lab.load_assets(root,write())

    def test_inventory_does_not_include_server_or_secrets(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/".next/static/chunks").mkdir(parents=True)
            (root/".next/server").mkdir();(root/"public").mkdir()
            (root/".next/BUILD_ID").write_text("fixture")
            (root/".next/static/chunks/main.js").write_text("console.log(1)")
            (root/".next/server/private.js").write_text("private")
            (root/".env.local").write_text("not part of static inventory")
            (root/"public/logo.svg").write_text("<svg/>")
            result=lab.inventory(root)
            self.assertEqual(set(result),{lab.BASE+"/_next/static/chunks/main.js",lab.BASE+"/logo.svg"})

if __name__=="__main__":unittest.main()
