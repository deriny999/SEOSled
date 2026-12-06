"""Actual isolated Compare Studio keyboard and detail review.

Use two sealed synthetic observations; exercise real comparison API/UI,
not a mock DOM. Baseline and candidate share the same private fixture.
No user workspace, origin traffic or mutation of sealed observations.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import socket
import sys
import threading
import time

SEED="https://fixture.test/"
URLS=tuple(SEED+f"product/{i:03}/" for i in range(60))
HTML={"content-type":"text/html; charset=utf-8"}

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def fixture(root):
    from crawler import Response
    from workspace_app.catalog import Workspace
    from workspace_app.worker import process_one
    from workspace_app.compare_studio import url_page
    from workspace_app.findings_store import delta_page
    require_fresh=not root.exists()
    if not require_fresh:raise ValueError("fresh fixture required")
    ws=Workspace(root)
    p=ws.create_project("Comparison fixture")
    site=ws.create_site(p["id"],"Comparison catalogue",SEED,{"mode":"list","entry_urls":[SEED,*URLS],
        "request_interval":0.1,"concurrency":4,"probe_sitemap":False,"resources":False,"canonical_targets":False,
        "analysis_profile":"quick","max_discovered":500,"max_requests":500,"max_seconds":120})
    runs=[]
    for variant in (0,1):
        run=ws.create_run(site["id"]);seen=[]
        @contextmanager
        def factory(r,s):
            def fetch(c,**kw):
                seen.append(c.url)
                if c.kind=="robots":return Response(404)
                if c.kind!="page":raise AssertionError("outside fixture")
                if c.url==SEED:
                    anchors="".join(f'<a href="{u}">Product {i}</a>' for i,u in enumerate(URLS))
                    return Response(200,("<html><head><title>Catalogue</title></head><body><main><h1>Catalogue</h1>"+anchors+"</main></body></html>").encode(),HTML)
                if c.url not in URLS:raise AssertionError("outside fixture")
                if not variant:return Response(404)
                i=URLS.index(c.url)
                return Response(200,f'<html><head><title>Product {i}</title></head><body><main><h1>Product {i}</h1><p>Recovered fixture item.</p></main></body></html>'.encode(),HTML)
            yield fetch
        for _ in range(4):
            if not process_one(ws,fetch_factory=factory):break
        assert len(seen)==62 and set(seen)=={SEED+"robots.txt",SEED,*URLS}
        assert ws.run_detail(run["id"])["state"]=="finished"
        runs.append(run["id"])
    c=ws.queue_comparison(*runs)
    assert process_one(ws)
    row=ws.get("comparison",c["id"]);assert row["state"]=="ready",row.get("error")
    urls=url_page(ws,c["id"],view="changed",limit=50)
    assert len(urls["items"])==50 and urls["has_more"]
    found=delta_page(ws,c["id"],status="resolved",category="links",limit=50)
    assert found["items"] and found["has_more"]
    result={"runs":runs,"snapshots":[digest(ws.snapshot(x,verify=True)) for x in runs],
        "comparison":c["id"],"comparison_sha256":digest(ws.comparison_path(row)),
        "index_sha256":digest(ws.comparison_path(row).with_suffix(".sqlite")),
        "pages_per_run":61,"network_requests":0}
    with (root.parent/"fixture.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print(json.dumps({"phase":"fixture",**result}),flush=True)

def check(root,out,require_fixed):
    from workspace_app.catalog import Workspace
    from workspace_app.api import create_app
    from render_check import _browser_executable
    import uvicorn
    from playwright.sync_api import sync_playwright,expect
    ws=Workspace(root,create=False)
    rec=json.loads((root.parent/"fixture.json").read_bytes())
    def verify_identity():
        assert [digest(ws.snapshot(x,verify=True)) for x in rec["runs"]]==rec["snapshots"]
        p=ws.comparison_path(ws.get("comparison",rec["comparison"]))
        assert digest(p)==rec["comparison_sha256"] and digest(p.with_suffix(".sqlite"))==rec["index_sha256"]
    verify_identity()
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0));listener.listen(32)
    port=listener.getsockname()[1];token="synthetic-compare-review"
    base=f"http://127.0.0.1:{port}/"
    server=uvicorn.Server(uvicorn.Config(create_app(ws,token,port,start_scheduler=False),
        host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error"))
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
                    ctx=browser.new_context(viewport={"width":width,"height":height},service_workers="block")
                    ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort("blockedbyclient"))
                    ctx.route_web_socket("**/*",lambda ws:ws.close())
                    page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+"#session="+token)
                    # Responsive side navigation can hide text labels.
                    nav=page.locator("nav[aria-label]").first
                    projects=nav.locator('button[title="Проекты"]')
                    if not projects.is_visible():page.locator(".pro-sidebar-toggle").click()
                    projects.click()
                    project=page.locator(".project-card").filter(has_text="Comparison fixture")
                    expect(project).to_be_visible()
                    project.click()
                    page.locator(".project-card").filter(has_text="Comparison catalogue").click()
                    compare=nav.locator('button[title="Сравнение"]')
                    if not compare.is_visible():page.locator(".pro-sidebar-toggle").click()
                    compare.click()
                    studio=page.locator(".nexus-compare-studio")
                    expect(studio).to_be_visible(timeout=10000)
                    toggle=studio.get_by_role("button",name="Открыть детализацию",exact=True)
                    toggle.focus();page.keyboard.press("Enter")
                    panel=studio.locator(".nexus-compare-browser");expect(panel).to_be_visible()
                    focused=lambda loc:loc.evaluate("(e)=>e===document.activeElement")
                    inside=lambda loc:loc.evaluate("(e)=>e===document.activeElement||e.contains(document.activeElement)")
                    result={"viewport":[width,height],"expanded_region_named":panel.get_attribute("aria-label") is not None or panel.get_attribute("aria-labelledby") is not None,
                        "expanded_toggle_state":studio.get_by_role("button",name="Скрыть детализацию").get_attribute("aria-expanded")}
                    panel.get_by_label("Статус изменения").select_option("resolved")
                    panel.get_by_label("Категория сравнения").select_option("links")
                    table=panel.locator(".table-wrap").first
                    expect(table.locator("tbody tr")).to_have_count(50)
                    first=table.locator("tbody button").first
                    first.focus();page.keyboard.press("Enter")
                    detail=panel.locator(".nexus-compare-detail")
                    expect(detail).to_be_visible()
                    result["finding_focus"]=inside(detail)
                    result["finding_named_region"]=detail.get_attribute("aria-labelledby") is not None
                    close=detail.get_by_role("button",name="Закрыть",exact=True)
                    close.focus();page.keyboard.press("Enter");expect(detail).to_have_count(0)
                    result["finding_return"]=focused(first)
                    # Escape should work from a descendant of the nonmodal detail.
                    first.focus();page.keyboard.press("Enter");expect(detail).to_be_visible()
                    close=detail.get_by_role("button",name="Закрыть",exact=True)
                    close.focus();page.keyboard.press("Escape")
                    result["finding_escape_closed"]=detail.count()==0
                    result["finding_escape_return"]=focused(first)
                    if detail.count():close.click()
                    # Actual cursor pagination, including disabled Next at the end.
                    next_btn=panel.get_by_role("button",name="Далее",exact=True)
                    next_btn.focus();page.keyboard.press("Enter")
                    expect(panel.locator(".pager")).to_contain_text("страница 2")
                    expect(table.locator("tbody tr")).to_have_count(10)
                    result["finding_pagination_focus"]=focused(table)
                    prev=panel.get_by_role("button",name="Назад",exact=True)
                    prev.focus();page.keyboard.press("Enter")
                    expect(table.locator("tbody tr")).to_have_count(50)
                    result["finding_previous_focus"]=focused(table)
                    panel.get_by_role("button",name="Изменения URL",exact=True).click()
                    expect(table.locator("tbody tr")).to_have_count(50)
                    first=table.locator("tbody button").first
                    first.focus();page.keyboard.press("Enter");expect(detail).to_be_visible()
                    result["url_focus"]=inside(detail)
                    result["url_named_region"]=detail.get_attribute("aria-labelledby") is not None
                    close=detail.get_by_role("button",name="Закрыть",exact=True)
                    result["url_close_available"]=close.count()==1
                    if close.count():
                        close.focus();page.keyboard.press("Enter");expect(detail).to_have_count(0)
                        result["url_return"]=focused(first)
                    else:result["url_return"]=False
                    if not detail.count():first.focus();page.keyboard.press("Enter")
                    if close.count():close.focus()
                    else:first.focus()
                    page.keyboard.press("Escape")
                    result["url_escape_closed"]=detail.count()==0
                    result["url_escape_return"]=focused(first)
                    next_btn=panel.get_by_role("button",name="Далее",exact=True)
                    next_btn.focus();page.keyboard.press("Enter")
                    expect(panel.locator(".pager")).to_contain_text("страница 2")
                    expect(table.locator("tbody tr")).to_have_count(10)
                    result["url_pagination_focus"]=focused(table)
                    search=panel.get_by_label("Поиск в сравнении")
                    search.focus();search.fill("NoMatchingFixtureQ9")
                    expect(panel.get_by_text("Нет результатов по фильтру.",exact=True)).to_be_visible()
                    result["filter_focus_retained"]=focused(search)
                    result["result_status_live"]=panel.locator('[role="status"]').count()>0
                    result["view_button_pressed"]=panel.get_by_role("button",name="Изменения URL",exact=True).get_attribute("aria-pressed")
                    if require_fixed:
                        # Reopen after a no-result query; refresh must clear
                        # stale evidence and must not steal focus from search.
                        search.fill("")
                        expect(table.locator("tbody tr")).to_have_count(50)
                        first=table.locator("tbody button").first
                        first.focus();page.keyboard.press("Enter")
                        expect(detail).to_be_focused()
                        refresh=panel.get_by_role("button",name="Обновить выборку",exact=True)
                        refresh.focus();page.keyboard.press("Enter")
                        expect(detail).to_have_count(0)
                        expect(table.locator("tbody tr")).to_have_count(50)
                        result["refresh_focus_retained"]=focused(refresh)
                        # A user changing the filter during a page load
                        # cancels the pending pager-focus request.
                        next_btn=panel.get_by_role("button",name="Далее",exact=True)
                        next_btn.focus();page.keyboard.press("Enter")
                        search.focus();search.fill("NoMatchingFixtureQ9")
                        expect(panel.get_by_text("Нет результатов по фильтру.",exact=True)).to_be_visible()
                        result["pending_page_does_not_steal_focus"]=focused(search)
                        # Explicit collapse/reopen leaves no stale detail.
                        studio.get_by_role("button",name="Скрыть детализацию",exact=True).click()
                        expect(panel).to_have_count(0)
                        studio.get_by_role("button",name="Открыть детализацию",exact=True).click()
                        expect(panel).to_be_focused()
                        expect(detail).to_have_count(0)
                        expect(panel.get_by_role("button",name="Находки",exact=True)).to_have_attribute("aria-pressed","true")
                        result["collapse_reopen_focus"]=True
                    expect(table).to_be_visible()
                    result["table_keyboard_focusable"]=table.get_attribute("tabindex")=="0"
                    result["document_overflow"]=page.evaluate("()=>document.documentElement.scrollWidth>innerWidth")
                    result["errors"]=errors
                    results.append(result);print(json.dumps(result,ensure_ascii=True),flush=True)
                    ctx.close()
            finally:browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=10);listener.close()
    verify_identity()
    with out.open("x",encoding="utf-8") as f:json.dump({"fixture":rec,"results":results},f,indent=2)
    if require_fixed:
        keys=("expanded_region_named","finding_focus","finding_named_region","finding_return",
            "finding_escape_closed","finding_escape_return","finding_pagination_focus","url_focus","url_named_region",
            "url_close_available","url_return","url_escape_closed","url_escape_return","url_pagination_focus",
            "filter_focus_retained","result_status_live","table_keyboard_focusable","finding_previous_focus",
            "refresh_focus_retained","pending_page_does_not_steal_focus","collapse_reopen_focus")
        assert all(all(x[k] for k in keys) and x["expanded_toggle_state"]=="true" and x["view_button_pressed"]=="true"
            and not x["errors"] and not x["document_overflow"] for x in results),results

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--source",type=Path,required=True);p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--prepare",action="store_true");p.add_argument("--output",type=Path);p.add_argument("--require-fixed",action="store_true");a=p.parse_args()
    sys.path.insert(0,str(a.source.resolve()))
    if a.prepare:fixture(a.workspace)
    else:check(a.workspace,a.output,a.require_fixed)
