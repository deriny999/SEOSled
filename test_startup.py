"""Startup ownership, version identity and real loopback socket tests."""
from contextlib import redirect_stderr,redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,mock
import socket

from crawler_cli import VERSION
from release_version import RELEASE_VERSION
from workspace_app.__main__ import bind_listener,main
from workspace_app.locks import FileLock

class StartupTests(TestCase):
    def test_version_prints_both_identities_without_opening_workspace(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)/"data"
            out=StringIO()
            with mock.patch("sys.argv",["workspace_app","--workspace",str(root),"--version"]),redirect_stdout(out):
                with self.assertRaises(SystemExit) as result:
                    main()
            self.assertEqual(result.exception.code,0)
            self.assertEqual(out.getvalue().strip(),f"SEOSled {RELEASE_VERSION} (engine {VERSION})")
            self.assertFalse(root.exists())

    def test_auto_port_and_conflict_before_workspace_creation(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)/"data"
            with bind_listener(0) as listener:
                host,port=listener.getsockname()
                self.assertEqual(host,"127.0.0.1")
                self.assertGreater(port,0)
                err=StringIO()
                with mock.patch("sys.argv",["workspace_app","--workspace",str(root),"--port",str(port),"--no-browser"]),redirect_stderr(err):
                    self.assertEqual(main(),2)
                self.assertIn(f"Port {port} is already in use",err.getvalue())
                self.assertFalse(root.exists())
                self.assertEqual(listener.getsockname(),(host,port))
            with bind_listener(port) as reopened:
                self.assertEqual(reopened.getsockname()[1],port)

    def test_workspace_lock_precedes_catalog_initialization(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)/"data"
            dist=Path(folder)/"source"/"ui"/"dist"
            dist.mkdir(parents=True)
            (dist/"index.html").write_text("test",encoding="utf-8")
            with FileLock(root/".server.lock"):
                err=StringIO()
                with mock.patch("workspace_app.__main__.SOURCE",Path(folder)/"source"),mock.patch("sys.argv",["workspace_app","--workspace",str(root),"--port","0","--no-browser"]),redirect_stderr(err):
                    self.assertEqual(main(),2)
                self.assertIn("workspace is already open",err.getvalue())
                self.assertFalse((root/"workspace.sqlite").exists())
            with FileLock(root/".server.lock"):
                pass

    def test_invalid_ports(self):
        for port in (-1,1,1023,65536):
            with self.assertRaises(ValueError):
                with bind_listener(port):pass
