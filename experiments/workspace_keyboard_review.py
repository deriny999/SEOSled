"""Inspect keyboard navigation on the actual isolated workspace UI.

No real site or browser user profile. Local API, temporary workspace,
external requests denied. Use the installed application path via --source.
"""
from __future__ import annotations
import argparse,json,socket,sys,tempfile,threading,time
from pathlib import Path
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--require-fixed",action="store_true")
    a=p.parse_args();sys.path.insert(0,str(a.source.resolve()))
    import uvicorn
    from playwright.sync_api import sync_playwright,expect
    from render_check import _browser_executable
    from workspace_app.api import create_app
    from workspace_app.catalog import Workspace
    with tempfile.TemporaryDirectory() as folder:
        ws=Workspace(Path(folder)/"data")
        listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        listener.bind(("127.0.0.1",0));listener.listen(32)
        port=listener.getsockname()[1]
        token="synthetic-keyboard-test-session"
        base=f"http://127.0.0.1:{port}/"
        server=uvicorn.Server(uvicorn.Config(create_app(ws,token,port,start_scheduler=False),
           host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error"))
        thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
        try:
            deadline=time.monotonic()+10
            while not server.started and time.monotonic()<deadline:time.sleep(.05)
            assert server.started
            results=[]
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True)
                try:
                    for width,height in ((1440,900),(390,844)):
                        ctx=browser.new_context(viewport={"width":width,"height":height})
                        ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                        page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                        page.goto(base+"#session="+token)
                        expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
                        page.keyboard.press("Tab")
                        first=page.evaluate("()=>({tag:document.activeElement.tagName,text:document.activeElement.innerText,href:document.activeElement.getAttribute('href')})")
                        row={"viewport":[width,height],"first_tab":first,
                             "skip_link_count":page.locator('a[href="#workspace-main"]').count(),
                             "document_width":page.evaluate("()=>document.documentElement.scrollWidth")}
                        if row["skip_link_count"]:
                            page.keyboard.press("Enter")
                            row["skip_main_focused"]=page.evaluate("()=>document.activeElement.id")== "workspace-main"
                        page.keyboard.press("Control+k")
                        expect(page.get_by_role("dialog",name="Быстрые действия")).to_be_visible()
                        field=page.get_by_label("Поиск команды")
                        expect(field).to_be_focused()
                        row["command_input_role"]=field.get_attribute("role")
                        row["command_active_before"]=field.get_attribute("aria-activedescendant")
                        page.keyboard.press("ArrowDown")
                        row["command_active_after"]=field.get_attribute("aria-activedescendant")
                        row["selected_option_count"]=page.locator('[role="option"][aria-selected="true"]').count()
                        page.keyboard.press("Escape")
                        expect(page.get_by_role("dialog",name="Быстрые действия")).to_be_hidden()
                        row["focus_after_escape"]=page.evaluate("()=>({tag:document.activeElement.tagName,id:document.activeElement.id,text:document.activeElement.innerText})")
                        page.keyboard.press("Control+k")
                        field.fill("Настройки")
                        page.keyboard.press("Enter")
                        expect(page.get_by_role("heading",name="Настройки",exact=True)).to_be_visible()
                        row["keyboard_navigation"]=True
                        page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
                        page.get_by_label("Название проекта").fill("Keyboard fixture")
                        page.get_by_role("button",name="Создать",exact=True).click()
                        notice=page.get_by_role("status").filter(has=page.locator("button"))
                        expect(notice).to_be_visible()
                        row["notice_close_label"]=notice.get_by_role("button").get_attribute("aria-label")
                        row["page_errors"]=errors
                        if a.require_fixed:
                            assert row["first_tab"]["href"]=="#workspace-main"
                            assert row["skip_link_count"]==1 and row["skip_main_focused"]
                            assert row["command_input_role"]=="combobox"
                            assert row["command_active_before"]=="pro-command-option-overview"
                            assert row["command_active_after"]=="pro-command-option-projects"
                            assert row["selected_option_count"]==1
                            assert row["focus_after_escape"]["id"]=="workspace-main"
                            assert row["notice_close_label"] and not errors
                            assert row["document_width"]==width
                        row["focus_after_escape"]["text"]=row["focus_after_escape"]["text"][:120]
                        results.append(row)
                        ctx.close()
                finally:browser.close()
        finally:
            server.should_exit=True;thread.join(timeout=10);listener.close()
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"summary.json").write_text(json.dumps(results,ensure_ascii=True,indent=2),encoding="utf-8")
    print(json.dumps(results,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
