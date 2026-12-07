"""Create an installable, data-free SEOSled archive from a clean Git checkout."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from crawler_cli import VERSION as ENGINE_VERSION
from release_version import RELEASE_VERSION

ROOT=Path(__file__).resolve().parent
DOCS={"README.md","CHANGELOG.md","LICENSE","SECURITY.md","THIRD-PARTY.md","CONTRIBUTING.md",
      "docs/installation-upgrade-ru-1.0.md"}
REQUIREMENTS={"requirements.txt","requirements-render.txt","requirements-ui.txt","requirements-reports.txt","constraints-release.txt"}
PRODUCTION={
    "audit.py","compare.py","content_audit.py","crawler.py","crawler_cli.py","crawl_render.py","crawl_runner.py",
    "crawl_status.py","concurrent_runner.py","dashboard.py","demo.py","findings.py","http_transport.py","markup_audit.py",
    "professional_exports.py","render_check.py","render_evidence.py","report_bundle.py","report_export.py","resource_audit.py",
    "robots_rfc9309.py","seo_evidence.py","sitemap_export.py","site_audit.py","url_audit.py","url_resolution.py",
    "web_quality.py","install_release.py","release_version.py","render_strategy.py","html_source.py"
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,encoding="utf-8").strip()


def build(destination):
    destination=Path(destination).resolve()
    if destination==ROOT or ROOT in destination.parents:
        raise ValueError("release destination must be outside source tree")
    if destination.exists():
        raise ValueError("release file already exists")
    if git("status","--porcelain"):
        raise ValueError("release requires a clean tracked checkout")
    commit=git("rev-parse","HEAD")
    package=json.loads((ROOT/"ui"/"package.json").read_text(encoding="utf-8"))
    lock=json.loads((ROOT/"ui"/"package-lock.json").read_text(encoding="utf-8"))
    if any(v!=RELEASE_VERSION for v in (package.get("version"),lock.get("version"),lock["packages"][""].get("version"))):
        raise ValueError("release and frontend package versions disagree")
    tracked=set(git("ls-files").splitlines())
    wanted=DOCS|REQUIREMENTS|PRODUCTION|{p for p in tracked if re.fullmatch(r"workspace_app/[a-z_]+\.py",p)}
    if not wanted<=tracked:
        raise ValueError("required release sources are not all tracked")
    # Vite's compiled files are generated from the pinned lockfile in a clean
    # temporary build directory; no unchecked local dist is copied.
    npm=["cmd.exe","/d","/c","npm"] if os.name=="nt" else ["npm"]
    with tempfile.TemporaryDirectory(prefix=".seosled-build-",dir=destination.parent) as folder:
        folder=Path(folder)
        build_ui=folder/"ui"
        import shutil
        build_ui.mkdir()
        for name in tracked:
            if name.startswith("ui/"):
                source=ROOT/name
                target=folder/name
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(source,target)
        subprocess.run([*npm,"ci","--no-audit","--no-fund"],cwd=build_ui,check=True)
        subprocess.run([*npm,"run","build"],cwd=build_ui,check=True)
        files={name:ROOT/name for name in wanted}
        for path in (build_ui/"dist").rglob("*"):
            if path.is_file():
                name="ui/dist/"+path.relative_to(build_ui/"dist").as_posix()
                if name!="ui/dist/index.html" and not re.fullmatch(r"ui/dist/assets/[a-zA-Z0-9_-]+\.(?:js|css)",name):
                    raise ValueError("unexpected compiled asset")
                files[name]=path
        if "ui/dist/index.html" not in files:
            raise ValueError("compiled UI is missing")
        # Include license notices for the libraries embedded in the JS bundle.
        for package in ("react","react-dom","scheduler"):
            files["licenses/"+package+".txt"]=build_ui/"node_modules"/package/"LICENSE"
        manifest={"format":"seosled-release","version":RELEASE_VERSION,"engine_version":ENGINE_VERSION,"commit":commit,"files":[]}
        temporary=folder/"release.zip"
        with zipfile.ZipFile(temporary,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
            for name,path in sorted(files.items()):
                if path.is_symlink() or not path.is_file():
                    raise ValueError("unsafe release input")
                manifest["files"].append({"path":name,"size":path.stat().st_size,"sha256":sha(path)})
                archive.write(path,name)
            archive.writestr("release-manifest.json",json.dumps(manifest,indent=2,ensure_ascii=True))
        if destination.exists():
            raise ValueError("release destination already exists")
        os.rename(temporary,destination)
    return {"path":str(destination),"version":RELEASE_VERSION,"engine_version":ENGINE_VERSION,"commit":commit,"sha256":sha(destination),"files":len(manifest["files"])}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    args.output.resolve().parent.mkdir(parents=True,exist_ok=True)
    print(json.dumps(build(args.output),indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
