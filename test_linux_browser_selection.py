"""Explicit Linux system browser admission; no browser installation or launch."""
import os
import stat
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import render_check as r


class LinuxBrowserSelectionTests(unittest.TestCase):
    def test_default_and_explicit_override_unchanged(self):
        with patch.object(r.sys,"platform","linux"), patch.dict(os.environ,{"SEOSLED_LINUX_CHROME":""}), patch.object(r,"_trusted_linux_chrome",side_effect=AssertionError("unexpected path admission")):
            self.assertIsNone(r._browser_executable(None))
            self.assertEqual(r._browser_executable("/operator/explicit/chromium"),"/operator/explicit/chromium")

    def test_linux_opt_in_only_admits_fixed_trusted_path(self):
        with patch.object(r.sys,"platform","linux"), patch.dict(os.environ,{"SEOSLED_LINUX_CHROME":"1"}):
            with patch.object(r,"_trusted_linux_chrome",return_value=True) as verify:
                self.assertEqual(r._browser_executable(None),str(Path("/opt/google/chrome/chrome")))
                verify.assert_called_once_with(Path("/opt/google/chrome/chrome"))
            with patch.object(r,"_trusted_linux_chrome",return_value=False):
                self.assertIsNone(r._browser_executable(None))

    def test_other_platform_does_not_use_linux_preference(self):
        with patch.object(r.sys,"platform","darwin"), patch.dict(os.environ,{"SEOSLED_LINUX_CHROME":"1"}), patch.object(r,"_trusted_linux_chrome",side_effect=AssertionError("unexpected Linux admission")):
            self.assertIsNone(r._browser_executable(None))

    def test_trusted_path_and_reject_unsafe_components(self):
        path=Path("/opt/google/chrome/chrome")
        def info(member, bad=None, uid=0, mode=0):
            default=stat.S_IFREG|0o755 if member==path else stat.S_IFDIR|0o755
            return SimpleNamespace(st_uid=uid if member==bad else 0,
                                   st_mode=mode if member==bad else default)
        with patch.object(type(path),"lstat",autospec=True,side_effect=lambda member:info(member)):
            self.assertTrue(r._trusted_linux_chrome(path))
        for bad,uid,mode in (
            (path,1000,stat.S_IFREG|0o755),
            (path,0,stat.S_IFREG|0o775),
            (path,0,stat.S_IFREG|0o644),
            (path,0,stat.S_IFLNK|0o777),
            (path.parent,0,stat.S_IFDIR|0o777),
            (path.parent.parent,1000,stat.S_IFDIR|0o755),
            (path.parent,0,stat.S_IFLNK|0o755),
            (path.parent,0,stat.S_IFREG|0o755),
        ):
            with self.subTest(bad=bad,uid=uid,mode=mode), patch.object(type(path),"lstat",autospec=True,side_effect=lambda member:info(member,bad,uid,mode)):
                self.assertFalse(r._trusted_linux_chrome(path))
        with patch.object(type(path),"lstat",side_effect=FileNotFoundError):
            self.assertFalse(r._trusted_linux_chrome(path))


if __name__=="__main__":
    unittest.main()
