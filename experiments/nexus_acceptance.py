"""Code-first visual review on a temporary workspace with synthetic site data.

Run with the UI built and Playwright installed. No real data or external site.
Screenshots are local review artifacts, not editable design files.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crawler import Response
from workspace_app.catalog import Workspace
from workspace_app.worker import process_one
from workspace_app.api import create_app
from render_check import _browser_executable

SEED="https://fixture.test/"
HTML={"content-type":"text/html; charset=utf-8"}


def factory(variant):
    @contextmanager
    def make(run,site):
        def fetch(c,**kwargs):
            if c.kind=="robots":return Response(200,b"User-agent: *\nDisallow: /private\n")
            if c.url==SEED:
                body='<title>Fixture catalog</title><h1>Catalog</h1>'+''.join(f'<a href="/catalog/product-{i:03}">Item {i}</a>' for i in range(36))+'<a href="/private">Private</a>'
                return Response(200,body.encode(),HTML)
            i=int(c.url.rsplit("-",1)[-1])
            if i%9==0 and not variant:return Response(404)
            if i%11==0:return Response(301,headers={"location":"/catalog/product-001"})
            title=f"<title>Product {i}</title>" if i%5 or variant else ""
            h1=f"<h1>Product {i}</h1>" if i%7 else ""
            desc=f'<meta name="description" content="A sample description of product {i}">' if i%3 else ""
            noindex='<meta name="robots" content="noindex">' if i%13==0 else ""
            return Response(200,(title+h1+desc+noindex+'<a href="/">Catalog</a><a href="/catalog/product-000">Product zero</a>').encode(),HTML)
        yield fetch
    return make


def build_workspace(folder):
    ws=Workspace(folder/"workspace")
    project=ws.create_project("Демонстрационный проект")
    site=ws.create_site(project["id"],"Тестовый каталог",SEED,{"probe_sitemap":False,"request_interval":.1,
                   "analysis_profile":"quick","resources":False,"concurrency":4})
    runs=[]
    for variant in (0,1):
        r=ws.create_run(site["id"])
        while process_one(ws,fetch_factory=factory(variant)):pass
        runs.append(ws.get("run",r["id"]))
    c=ws.queue_comparison(runs[0]["id"],runs[1]["id"])
    while process_one(ws,fetch_factory=factory(1)):pass
    assert ws.get("comparison",c["id"])["state"]=="ready"
    return ws,runs,c


def inspect_layout(page,width,screen):
    info=page.evaluate("""() => ({
        viewport: innerWidth, document: document.documentElement.scrollWidth,
        body: document.body.scrollWidth,
        offenders: [...document.querySelectorAll('main *')].filter(e=>{
          const r=e.getBoundingClientRect();
          return r.width>0 && r.right>innerWidth+2 && !e.closest('.table-wrap,pre');
        }).slice(0,12).map(e=>({tag:e.tagName,cls:String(e.className),right:Math.round(e.getBoundingClientRect().right)}))
    })""")
    return {"screen":screen,"width":width,**info}


def main():
    import uvicorn
    from playwright.sync_api import sync_playwright,expect
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--scratch",type=Path,required=True)
    args=p.parse_args()
    dest=args.output.resolve()
    dest.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(dir=args.scratch,prefix="nexus-review-") as folder:
        ws,runs,c=build_workspace(Path(folder))
        listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        listener.bind(("127.0.0.1",0));listener.listen(32)
        port=listener.getsockname()[1]
        token="fixture-local-review"
        app=create_app(ws,token,port,start_scheduler=False)
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error"))
        thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
        try:
            until=time.monotonic()+10
            while not server.started and time.monotonic()<until:time.sleep(.05)
            assert server.started
            checks=[];errors=[]
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True)
                context=browser.new_context(viewport={"width":1440,"height":900})
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(f"http://127.0.0.1:{port}/") else route.abort())
                page=context.new_page();page.on("pageerror",lambda exc:errors.append(str(exc)))
                page.goto(f"http://127.0.0.1:{port}/#session={token}")
                expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
                expect(page.locator(".visual-stat-grid")).to_be_visible()
                expect(page.get_by_text("Тестовый каталог",exact=True).first).to_be_visible()
                page.screenshot(path=str(dest/"00-overview.png"))
                for width in (1440,1024,390):
                    page.set_viewport_size({"width":width,"height":900})
                    checks.append(inspect_layout(page,width,"overview"))
                page.screenshot(path=str(dest/"00-overview-narrow.png"))
                page.set_viewport_size({"width":1440,"height":900})
                for screen_name in ("Задания","Настройки"):
                    page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name=screen_name,exact=True).click()
                    expect(page.get_by_role("heading",name=screen_name,exact=True)).to_be_visible()
                    page.screenshot(path=str(dest/("08-"+("jobs" if screen_name=="Задания" else "settings")+".png")))
                    for width in (1440,1024,390):
                        page.set_viewport_size({"width":width,"height":900})
                        checks.append(inspect_layout(page,width,screen_name))
                    page.set_viewport_size({"width":1440,"height":900})
                page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
                expect(page.get_by_role("heading",name="Проекты",exact=True).first).to_be_visible()
                expect(page.get_by_text("Тестовый каталог",exact=True).first).to_be_visible()
                expect(page.get_by_role("button",name="Открыть",exact=True).first).to_be_visible()
                page.screenshot(path=str(dest/"01-projects.png"))
                for width in (1440,1024,390):
                    page.set_viewport_size({"width":width,"height":900})
                    checks.append(inspect_layout(page,width,"projects"))
                page.set_viewport_size({"width":1440,"height":900})
                page.get_by_role("button",name="Открыть",exact=True).first.click()
                nav=page.get_by_role("navigation",name="Разделы результатов")
                a11y=[]
                axe_path=Path(__file__).resolve().parents[1]/"ui"/"node_modules"/"axe-core"/"axe.min.js"
                if axe_path.is_file():page.evaluate(axe_path.read_text(encoding="utf-8"))
                def accessibility(screen):
                    if not axe_path.is_file():return
                    results=page.evaluate("""async () => await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}})""")
                    a11y.append({"screen":screen,"violations":[{"id":v["id"],"impact":v["impact"],"nodes":[{"target":n["target"],"summary":n.get("failureSummary","")} for n in v["nodes"]]} for v in results["violations"]]})
                for view,selector,name in [("Обход",".nexus-mission","02-mission"),("SEO Health",".nexus-health","03-health"),("Находки",".nexus-issue-center","04-issues"),("URL",".nexus-explorer","05-explorer"),("Site Graph",".pro-graph-studio","13-graph"),("Отчёты","#result-reports","09-reports"),("История","#result-sessions","10-sessions")]:
                    nav.get_by_role("button",name=view,exact=True).click()
                    expect(page.locator(selector)).to_be_visible()
                    if view=="SEO Health":expect(page.get_by_role("heading",name="Карта SEO-проверок по категориям")).to_be_visible()
                    if view=="URL":
                        expect(page.locator(".nexus-url-table tbody tr").first).to_be_visible()
                        page.locator(".nexus-url-table tbody .link-button").first.click()
                        expect(page.locator(".nexus-inspector")).to_be_visible()
                    if view=="Site Graph":
                        expect(page.get_by_role("group",name="Кластеры URL и наблюдаемые связи")).to_be_visible()
                        page.locator(".pro-graph-node").first.click()
                        expect(page.locator(".pro-graph-example").first).to_be_visible()
                    page.screenshot(path=str(dest/(name+".png")))
                    accessibility(view)
                    for width in (1440,1024,390):
                        page.set_viewport_size({"width":width,"height":900})
                        checks.append(inspect_layout(page,width,view))
                    page.set_viewport_size({"width":1440,"height":900})
                page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Настройки",exact=True).click()
                page.get_by_label("Цветовая тема").select_option("dark")
                page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Результаты",exact=True).click()
                nav.get_by_role("button",name="SEO Health",exact=True).click()
                expect(page.get_by_role("heading",name="Карта SEO-проверок по категориям")).to_be_visible()
                page.screenshot(path=str(dest/"11-health-dark.png"))
                accessibility("dark-health")
                nav.get_by_role("button",name="URL",exact=True).click()
                expect(page.locator(".nexus-url-table tbody tr").first).to_be_visible()
                page.screenshot(path=str(dest/"12-explorer-dark.png"))
                accessibility("dark-explorer")
                page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Настройки",exact=True).click()
                page.get_by_label("Цветовая тема").select_option("light")
                (dest/"accessibility.json").write_text(json.dumps(a11y,indent=2,ensure_ascii=False),encoding="utf-8")
                page.get_by_role("button",name="Сравнение",exact=True).click()
                expect(page.get_by_role("heading",name="Изменения между обходами")).to_be_visible()
                expect(page.get_by_role("button",name="Скачать сравнение JSON")).to_be_visible()
                page.locator(".nexus-compare-studio").scroll_into_view_if_needed()
                page.evaluate("document.querySelector('.nexus-compare-studio').scrollIntoView({block:'start'})")
                page.screenshot(path=str(dest/"06-compare.png"))
                for width in (1440,1024,390):
                    page.set_viewport_size({"width":width,"height":900})
                    checks.append(inspect_layout(page,width,"compare"))
                page.screenshot(path=str(dest/"07-compare-narrow.png"))
                context.close();browser.close()
            result={"checks":checks,"page_errors":errors}
            (dest/"layout.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
            print(json.dumps(result,indent=2))
            if errors or any(row["document"]>row["viewport"]+2 for row in checks):
                raise AssertionError("visual layout regression")
        finally:
            server.should_exit=True;thread.join(10);listener.close()


if __name__=="__main__":main()
