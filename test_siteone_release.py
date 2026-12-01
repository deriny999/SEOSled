"""Verify platform-specific SiteOne archives and installed executables offline."""
import hashlib
import io
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from experiments import siteone_catalog_review as lab

class SiteOneReleaseTests(unittest.TestCase):
    def fixture(self,root,system):
        archive_name,exe_name,_=lab.RELEASES[system]
        archive=root/archive_name
        payload=b"fixture executable, never executed"
        member="siteone-crawler/"+exe_name
        if system=="Windows":
            with zipfile.ZipFile(archive,"w") as z:z.writestr(member,payload)
        else:
            with tarfile.open(archive,"w:gz") as t:
                item=tarfile.TarInfo(member);item.size=len(payload)
                t.addfile(item,io.BytesIO(payload))
        exe=root/"extract"/member
        exe.parent.mkdir(parents=True)
        exe.write_bytes(payload)
        digest=hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive,exe,digest,archive_name,exe_name

    def test_platform_archives_and_executable_identity(self):
        for system in ("Windows","Linux"):
            with self.subTest(system=system),TemporaryDirectory() as d:
                root=Path(d)
                archive,exe,digest,archive_name,exe_name=self.fixture(root,system)
                with patch.object(lab.platform,"system",return_value=system),patch.object(lab.platform,"machine",return_value="x86_64"),patch.dict(lab.RELEASES,{system:(archive_name,exe_name,digest)}):
                    self.assertEqual(lab.verified_release(root),(exe,digest,system,archive_name))
                    exe.write_bytes(b"tampered")
                    with self.assertRaisesRegex(ValueError,"executable digest"):lab.verified_release(root)
                    archive.write_bytes(b"tampered")
                    with self.assertRaisesRegex(ValueError,"archive digest"):lab.verified_release(root)

    def test_unsupported_platform_fails_closed(self):
        with patch.object(lab.platform,"system",return_value="Linux"),patch.object(lab.platform,"machine",return_value="aarch64"):
            with self.assertRaisesRegex(ValueError,"unsupported"):lab.verified_release(Path("."))

if __name__=="__main__":unittest.main()
