"""End-to-end browser review over a synthetic historical 100k-page snapshot.
No external requests or operator workspace access; the fixture is imported into
a new temporary workspace using the production import/API/UI paths.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import socket
from statistics import median
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic,perf_counter,sleep

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from workspace_app.catalog import Workspace,sha256
from workspace_app.artifacts import import_snapshot
from workspace_app.api import create_app
from render_check import _browser_executable
from experiments.nexus_acceptance import inspect_layout

def main():
    import uvicorn
    from playwright.sync_api import sync_playwright,expect
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot",type=Path,required=True,help="Existing generated fixture.test synthetic snapshot")
    parser.add_argument("--scratch",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    source_sha=sha256(args.snapshot)
    with TemporaryDirectory(dir=args.scratch,prefix="browser-scale-") as tmp:
        ws=Workspace(Path(tmp)/"workspace")
        project=ws.create_project("Synthetic 100k UI benchmark")
        site=ws.create_site(project["id"],"Fixture 100k","https://fixture.test/",{"probe_sitemap":False})
        t=perf_counter()
        imported=import_snapshot(ws,site["id"],args.snapshot)
        import_seconds=round(perf_counter()-t,3)
        run_id=imported["id"]
        frozen=sha256(ws.snapshot(imported,verify=True))
        path=ws.run_dir(imported)/"import_tasks.sqlite"
        import sqlite3
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            assert db.execute("SELECT COUNT(*) FROM task WHERE kind='page'").fetchone()[0]==100000
        print("Imported 100,000 synthetic page tasks in",import_seconds,"seconds",flush=True)
        listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        listener.bind(("127.0.0.1",0));listener.listen(32)
        port=listener.getsockname()[1];origin=f"http://127.0.0.1:{port}"
        token="fixture-local-browser-scale"
        server=uvicorn.Server(uvicorn.Config(create_app(ws,token,port,start_scheduler=False),host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error"))
        thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
        try:
            until=monotonic()+15
            while not server.started and monotonic()<until:sleep(.05)
            assert server.started
            measurements={};errors=[];requests=Counter()
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True)
                context=browser.new_context(viewport={"width":1440,"height":900})
                context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                page=context.new_page()
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.on("request",lambda r:requests.update([r.url.split("?")[0]]) if r.url.startswith(origin+"/api/") else None)
                page.goto(origin+"/#session="+token)
                expect(page.get_by_role("heading",name="Обзор",exact=True)).to_be_visible()
                page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
                page.get_by_role("button",name="Открыть",exact=True).first.click()
                nav=page.get_by_role("navigation",name="Разделы результатов")
                rows=page.locator(".nexus-url-table tbody tr")
                tasks_endpoint=origin+"/api/runs/"+run_id+"/tasks?"
                def measure(name,action,check,expected_count=None,repetitions=1,reset=None):
                    elapsed=[];api_times=[];responses=[]
                    for i in range(repetitions):
                        if reset:reset()
                        start=perf_counter()
                        with page.expect_response(lambda r:r.url.startswith(tasks_endpoint) and r.status==200,timeout=15000) as response_event:
                            action()
                        response=response_event.value
                        payload=response.json()
                        after_api=perf_counter()
                        if expected_count is not None:assert len(payload["tasks"])==expected_count
                        check(payload)
                        expect(rows).to_have_count(len(payload["tasks"]),timeout=15000)
                        # Confirm rendered row content and wait two animation frames for paint opportunity.
                        if payload["tasks"]:
                            expect(rows.first).to_contain_text(payload["tasks"][0]["url"],timeout=15000)
                        page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                        elapsed.append(round((perf_counter()-start)*1000,2));api_times.append(round((after_api-start)*1000,2))
                        responses.append(len(payload["tasks"]))
                    measurements[name]={"samples":len(elapsed),"median_ms":round(median(elapsed),2),"max_ms":max(elapsed),"response_median_ms":round(median(api_times),2),"returned_rows":responses}
                    print(name,measurements[name],flush=True)
                measure("first_grid_100",lambda:nav.get_by_role("button",name="URL",exact=True).click(),lambda p:assert_more(p),100)
                size=page.get_by_label("Размер страницы")
                measure("page_size_200",lambda:size.select_option("200"),lambda p:assert_more(p),200)
                seen=set(rows.locator("td.url button").all_text_contents())
                measure("next_page_200",lambda:page.get_by_role("button",name="Далее",exact=True).click(),lambda p:assert_more(p),200)
                assert not seen.intersection(rows.locator("td.url button").all_text_contents())
                page.get_by_role("button",name="Назад",exact=True).click()
                expect(rows).to_have_count(200)
                sort=page.get_by_label("Сортировка URL")
                measure("http_desc_200",lambda:sort.select_option("http:desc"),lambda p:assert_http(p,404),200,repetitions=3,reset=lambda:reset_sort(page,sort,rows))
                measure("title_desc_200",lambda:sort.select_option("title:desc"),lambda p:assert_titles(p),200,repetitions=3,reset=lambda:reset_sort(page,sort,rows))
                reset_sort(page,sort,rows)
                with page.expect_response(lambda r:r.url.startswith(tasks_endpoint) and "search_by=title" in r.url and r.status==200):
                    page.get_by_label("Область поиска").select_option("title")
                expect(rows).to_have_count(200)
                measure("title_search",lambda:page.get_by_label("Поиск URL",exact=True).fill("Item 12345"),lambda p:assert_search(p),1)
                first=rows.locator("td.url button").first
                first.click()
                expect(page.locator(".nexus-inspector")).to_be_visible()
                page.screenshot(path=str(output/"scale-inspector.png"))
                page.get_by_role("button",name="Закрыть",exact=True).click()
                page.get_by_label("Поиск URL",exact=True).fill("")
                expect(rows).to_have_count(200)
                page.screenshot(path=str(output/"scale-grid.png"))
                checks=[inspect_layout(page,1440,"large-explorer")]
                before=requests.copy()
                page.wait_for_timeout(9000)
                delta=requests-before
                idle={k.replace(origin,""):v for k,v in delta.items()}
                assert delta[origin+"/api/runs/"+run_id]<=2,idle
                assert delta[origin+"/api/info"]<=2,idle
                assert delta[origin+"/api/jobs"]>=3,idle
                assert delta[origin+"/api/runs/"+run_id+"/tasks"]==0,idle
                assert not errors,errors
                assert sha256(ws.snapshot(imported,verify=True))==frozen
                context.close();browser.close()
            result={"synthetic":True,"imported_pages":100000,"import_seconds":import_seconds,"source_sha256":source_sha,"measurements":measurements,"idle_api_requests_9s":idle,"layout":checks,"page_errors":errors,"note":"Historical import lacks an edge index; this benchmark measures actual browser/API task table, not all-site graph or analysis."}
            assert sha256(args.snapshot)==source_sha
            (output/"benchmark.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
            print(json.dumps(result,indent=2),flush=True)
        finally:
            server.should_exit=True;thread.join(10);listener.close()

def assert_more(payload):
    assert payload["has_more"]
def assert_http(payload,code):
    assert all(r["http_status"]==code for r in payload["tasks"])
def assert_titles(payload):
    titles=[r["title"] or "" for r in payload["tasks"]]
    assert titles==sorted(titles,reverse=True)
def assert_search(payload):
    assert payload["tasks"][0]["title"]=="Item 12345"
def reset_sort(page,sort,rows):
    from playwright.sync_api import expect
    if sort.input_value()!="id:asc":
        with page.expect_response(lambda r:"/tasks?" in r.url and "sort=id" in r.url and r.status==200):
            sort.select_option("id:asc")
        expect(rows).to_have_count(200)

if __name__=="__main__":
    main()
