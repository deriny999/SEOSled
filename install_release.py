"""Install a verified SEOSled distribution into a new local app directory.

Python 3.11+ is required. Dependencies come from the public package index.
The compiled UI is included, so Node is not needed on the end user's PC.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT=Path(__file__).resolve().parent
_ALLOWED=re.compile(r"(?:[a-z_][a-z0-9_]*\.py|(?:README|CHANGELOG|SECURITY|THIRD-PARTY|CONTRIBUTING)\.md|docs/installation-upgrade-ru-1\.0\.md|LICENSE|requirements(?:-render|-ui|-reports)?\.txt|constraints-release\.txt|licenses/(?:react|react-dom|scheduler)\.txt|workspace_app/[a-z_][a-z0-9_]*\.py|ui/dist/index\.html|ui/dist/assets/[A-Za-z0-9_-]+\.(?:js|css))\Z")


def verify(root):
    manifest=json.loads((root/"release-manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format")!="seosled-release" or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[a-z0-9.]+)?",manifest.get("version","")):
        raise ValueError("invalid release manifest")
    if not re.fullmatch(r"[a-f0-9]{40}",manifest.get("commit","")):
        raise ValueError("invalid release commit")
    engine=manifest.get("engine_version")
    if engine is not None and (not isinstance(engine,str) or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[a-z0-9.]+)?",engine)):
        raise ValueError("invalid engine version")
    files=set()
    for entry in manifest["files"]:
        name=entry["path"]
        if name in files or not _ALLOWED.fullmatch(name) or name.startswith("test_"):
            raise ValueError("unexpected release member")
        files.add(name)
        path=root.joinpath(*name.split("/"))
        if path.is_symlink() or root not in path.resolve().parents or not path.is_file() or path.stat().st_size!=entry["size"]:
            raise ValueError("missing or changed file: "+name)
        with path.open("rb") as stream:
            if hashlib.file_digest(stream,"sha256").hexdigest()!=entry["sha256"]:
                raise ValueError("release checksum mismatch: "+name)
    if not {"crawler_cli.py","workspace_app/__main__.py","ui/dist/index.html","requirements-ui.txt","requirements-render.txt","constraints-release.txt",
            "licenses/react.txt","licenses/react-dom.txt","licenses/scheduler.txt"}<=files:
        raise ValueError("incomplete distribution")
    if engine is not None and "release_version.py" not in files:
        raise ValueError("release version module missing")
    return manifest


def default_destination(version):
    if os.name=="nt":
        return Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData"/"Local"))/"SEOSled"/("app-"+version)
    if sys.platform=="darwin":
        return Path.home()/"Library"/"Application Support"/"SEOSled-apps"/version
    return Path(os.environ.get("XDG_DATA_HOME",Path.home()/".local"/"share"))/"seosled-apps"/version


def install(root,destination=None,*,download_browser=False):
    if sys.version_info<(3,11):
        raise ValueError("Python 3.11 or later is required")
    root=Path(root).resolve()
    manifest=verify(root)
    destination=Path(destination or default_destination(manifest["version"])).expanduser().resolve()
    if destination.exists() or destination==root or root in destination.parents or destination in root.parents:
        raise ValueError("choose a new installation directory outside the extracted distribution")
    if str(destination).startswith(("\\\\","//")):
        raise ValueError("install on a local disk")
    # Never overwrite a previous version or any operator data.
    destination.mkdir(parents=True,exist_ok=False)
    marker=destination/".installation-incomplete"
    marker.write_text("Incomplete installation; choose a new directory on retry.",encoding="utf-8")
    app=destination/"app";app.mkdir()
    for entry in manifest["files"]:
        name=entry["path"]
        target=app.joinpath(*name.split("/"))
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root.joinpath(*name.split("/")),target)
    shutil.copyfile(root/"release-manifest.json",app/"release-manifest.json")
    verify(app)
    venv.EnvBuilder(with_pip=True).create(destination/"venv")
    python=destination/"venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    subprocess.run([str(python),"-m","pip","install","--disable-pip-version-check",
                    "-c",str(app/"constraints-release.txt"),"-r",str(app/"requirements-ui.txt"),
                    "-r",str(app/"requirements-render.txt")],cwd=app,check=True)
    if download_browser:
        subprocess.run([str(python),"-m","playwright","install","chromium"],cwd=app,check=True)
    subprocess.run([str(python),"-B","-c","import fastapi,openpyxl,reportlab,playwright,workspace_app.api,crawl_render"],cwd=app,check=True)
    subprocess.run([str(python),"-B","crawler_cli.py","--version"],cwd=app,check=True)
    if "engine_version" in manifest:
        actual=subprocess.check_output([str(python),"-B","-m","workspace_app","--version"],cwd=app,text=True).strip()
        expected=f"SEOSled {manifest['version']} (engine {manifest['engine_version']})"
        if actual!=expected:
            raise ValueError("installed application version disagrees with manifest")
    if os.name=="nt":
        launcher=destination/"Start-SEOSled.cmd"
        launcher.write_text('@echo off\r\nsetlocal\r\ncd /d "%~dp0app"\r\n"%~dp0venv\\Scripts\\python.exe" -B -m workspace_app %*\r\nif errorlevel 1 pause\r\nendlocal\r\n',encoding="ascii")
    else:
        launcher=destination/"start-seosled.sh"
        launcher.write_text('#!/bin/sh\nset -eu\ncd -- "$(dirname -- "$0")/app"\nexec ../venv/bin/python -B -m workspace_app "$@"\n',encoding="utf-8")
        launcher.chmod(0o755)
    marker.unlink()
    return launcher


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination",type=Path)
    parser.add_argument("--download-browser",action="store_true",help="Install Playwright Chromium into the user's browser cache.")
    args=parser.parse_args()
    try:
        launcher=install(ROOT,args.destination,download_browser=args.download_browser)
    except (ValueError,OSError,subprocess.CalledProcessError) as exc:
        print("Installation not completed:",exc,file=sys.stderr)
        print("Existing application and workspace were not overwritten.",file=sys.stderr)
        return 2
    print("Installation ready. Start:",launcher)
    print("Workspace data will be created separately on first launch.")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
