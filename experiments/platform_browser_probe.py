"""Classify an actual installed Playwright launch in the unchanged sandbox.

Only a synthetic offline local fixture. Never disable sandbox or proxy.
The no-shell observation is diagnostic, not a passing runtime gate.
"""
from __future__ import annotations
import argparse,json,os,platform,sys,time
from pathlib import Path

def run(install,expectation):
    install=install.resolve()
    sys.path.insert(0,str(install/"app"))
    from importlib.metadata import version
    from playwright.sync_api import sync_playwright
    from render_check import _browser_session,_browser_executable
    from release_acceptance import check_install
    m=check_install(install)
    root=Path(os.environ["PLAYWRIGHT_BROWSERS_PATH"]).resolve()
    assert root.is_dir() and root.name=="seosled-preflight-browsers"
    assert sys.platform in ("linux","darwin")
    with sync_playwright() as pw:
        full=Path(pw.chromium.executable_path)
    shells=sorted(p.name for p in root.glob("chromium_headless_shell-*") if p.is_dir())
    row={"event":"installed_browser_probe","phase":expectation,"os":platform.system(),
         "architecture":platform.machine(),"python":sys.version.split()[0],
         "app":m["version"],"engine":m["engine_version"],"commit":m["commit"],
         "playwright":version("playwright"),"full_exists":full.is_file(),
         "shell_revisions":shells,"uses_default_executable":_browser_executable(None) is None,
         "sandbox":True}
    start=time.monotonic()
    try:
        with _browser_session({"browser_executable":None}) as browser:
            context=browser.new_context(service_workers="block",offline=True)
            try:
                context.route("**/*",lambda route:route.abort())
                page=context.new_page()
                page.set_content("<title>Fixture</title><script>document.title='Rendered'</script>")
                assert page.title()=="Rendered"
                row["state"]="captured"
            finally:context.close()
    except Exception as e:
        msg=str(e)
        # Print categories, not raw browser environment/path details.
        row["state"]="launch_or_capture_failed"
        row["exception"]=type(e).__name__
        row["missing_executable"]="Executable doesn't exist" in msg
        row["missing_headless_shell"]="chromium_headless_shell" in msg or "chrome-headless-shell" in msg
        row["sandbox_unavailable"]=any(q in msg.lower() for q in ("no usable sandbox","failed to move to new namespace","sandbox initialization failed","operation not permitted"))
        row["first_line_category"]="missing_executable" if row["missing_executable"] else ("sandbox_or_permission" if row["sandbox_unavailable"] else "other")
    row["seconds"]=round(time.monotonic()-start,6)
    print(json.dumps(row),flush=True)
    assert row["full_exists"] and row["uses_default_executable"]
    if expectation=="no-shell":
        assert not shells,"expected a fresh full-browser-only installation"
        # Preserve observed result; do not require a particular failure on
        # every future Playwright build. The next normal install must pass.
    else:
        assert shells and row["state"]=="captured",row

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--install",type=Path,required=True)
    p.add_argument("--expectation",choices=("no-shell","normal"),required=True)
    a=p.parse_args();run(a.install,a.expectation)

