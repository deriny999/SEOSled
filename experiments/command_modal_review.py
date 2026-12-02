"""Independent Chromium close/reopen review using an isolated workspace.

The stale-close event models delayed notification delivery; rapid cycles
use actual keyboard input. Never touch the operator's workspace or profile.
"""
import argparse, json, socket, sys, tempfile, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
p=argparse.ArgumentParser()
p.add_argument("--source",type=Path,required=True)
p.add_argument("--output",type=Path,required=True)
p.add_argument("--require-fixed",action="store_true")
a=p.parse_args()
sys.path.insert(0,str(a.source.resolve()))
import uvicorn
from workspace_app.api import create_app
from workspace_app.catalog import Workspace
from render_check import _browser_executable
with tempfile.TemporaryDirectory() as folder:
    ws=Workspace(Path(folder)/"data")
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0));listener.listen(32)
    port=listener.getsockname()[1];token="synthetic-dialog-race-token"
    base=f"http://127.0.0.1:{port}/"
    server=uvicorn.Server(uvicorn.Config(create_app(ws,token,port,start_scheduler=False),host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error"))
    thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
    results=[]
    try:
        until=time.monotonic()+10
        while not server.started and time.monotonic()<until:time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True)
            try:
                for width,height in ((1440,900),(390,844)):
                    ctx=browser.new_context(viewport={"width":width,"height":height})
                    ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+"#session="+token)
                    expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
                    page.keyboard.press("Control+k")
                    d=page.locator("dialog.pro-command-dialog")
                    field=page.get_by_role("combobox")
                    expect(field).to_be_focused()
                    # Model a previously queued native close event delivered late.
                    # The modal is still open; a stale notification must not close it.
                    d.evaluate("(el)=>el.dispatchEvent(new Event('close'))")
                    page.wait_for_timeout(100)
                    stale_ok=d.evaluate("(el)=>el.open")
                    if not stale_ok:
                        page.keyboard.press("Control+k")
                        expect(field).to_be_focused()
                    success=0;failures=0
                    for n in range(20):
                        page.keyboard.press("Escape")
                        expect(d).to_be_hidden()
                        page.keyboard.press("Control+k")
                        try:
                            expect(field).to_be_focused(timeout=1000)
                            success+=1
                        except AssertionError:
                            failures+=1
                            page.keyboard.press("Control+k")
                            expect(field).to_be_focused()
                    page.keyboard.press("Escape")
                    expect(d).to_be_hidden()
                    results.append({"viewport":[width,height],"stale_close_did_not_close":stale_ok,"rapid_success":success,"rapid_failures":failures,"errors":errors})
                    ctx.close()
            finally:browser.close()
    finally:server.should_exit=True;thread.join(timeout=10);listener.close()
with a.output.open("x",encoding="utf-8") as output:
    json.dump(results,output,indent=2)
print(json.dumps(results),flush=True)
if a.require_fixed:
    assert all(r["stale_close_did_not_close"] and r["rapid_success"]==20
               and not r["rapid_failures"] and not r["errors"] for r in results)
