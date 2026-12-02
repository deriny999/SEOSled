"""Offline contracts for the SpecsQA research adapter; no dataset dependency."""
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from experiments.specsqa_dom_review import (members, select, verify_archive, MAX_DOCUMENT_BYTES, load_manifest)
from experiments.specsqa_durable_review import FixtureResolver, projection

class SpecsQAReviewTests(unittest.TestCase):
    def test_archive_reader_only_regular_bounded_members(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.tar.xz"
            with tarfile.open(p,"w:xz") as t:
                for name in ("scraped_data/one.html","scraped_data/../outside.html"):
                    info=tarfile.TarInfo(name);info.size=3
                    t.addfile(info,io.BytesIO(b"abc"))
            reader=members(p)
            info,tar=next(reader)
            self.assertEqual(tar.extractfile(info).read(),b"abc")
            with self.assertRaisesRegex(ValueError,"unsafe or duplicate"):
                next(reader)
    def test_archive_reader_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.tar.xz"
            with tarfile.open(p,"w:xz") as t:
                info=tarfile.TarInfo("scraped_data/link.html")
                info.type=tarfile.SYMTYPE;info.linkname="other"
                t.addfile(info)
            with self.assertRaisesRegex(ValueError,"unsupported member"):
                list(members(p))
    def test_exact_archive_identity(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"data.tar.xz";p.write_bytes(b"abc")
            with patch("experiments.specsqa_dom_review.ARCHIVE_BYTES",3),patch(
                    "experiments.specsqa_dom_review.ARCHIVE_SHA",hashlib.sha256(b"abc").hexdigest()):
                verify_archive(p)
                p.write_bytes(b"abd")
                with self.assertRaisesRegex(ValueError,"unexpected SpecsQA archive"):
                    verify_archive(p)
    def test_manifest_rejects_unknown_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"manifest.json";p.write_text("{}")
            with self.assertRaisesRegex(ValueError,"unexpected SpecsQA manifest"):
                load_manifest(p)
    def test_stratified_selection_preserves_large_and_layout_classes(self):
        rows=[]
        for n,(category,layout,size) in enumerate([("tv","A",1),("tv","A",2),("tv","A",3),
                         ("tv","A",MAX_DOCUMENT_BYTES+1),("tv","B",1),("phone","C",3)]):
            rows.append(dict(member=str(n),category=category,layout=layout,size=size,sha256=str(n)))
        chosen=select(rows,1)
        self.assertEqual({r["member"] for r in chosen},{"0","3","4","5"})
        self.assertEqual(select(list(reversed(rows)),2),select(rows,2))
        self.assertEqual(select(rows,1,True),rows)
    def test_fixture_dns_only_known_origin(self):
        self.assertEqual(FixtureResolver().resolve("www.samsung.com",443),("8.8.8.8",))
        for host,port in (("samsung.com",443),("www.samsung.com",80),("other.test",443)):
            with self.assertRaises(OSError):
                FixtureResolver().resolve(host,port)

if __name__=="__main__":unittest.main()
