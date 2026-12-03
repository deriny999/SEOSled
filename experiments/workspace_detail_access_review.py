"""Native local 560-URL workspace and browser accessibility regression.

Use a separately created synthetic workspace. No operator data, no
external requests; server is bound to loopback and browser network
restricted to that server. Reuse the same sealed workspace for
baseline and candidate UI; verify immutable snapshot identity.
"""
from __future__ import annotations
import argparse,hashlib,importlib.util,json,socket,sys,threading,time
from pathlib import Path
from contextlib import contextmanager

SEED="https://fixture.test/"
URLS=(SEED,*tuple(SEED+f"product/{i:04}/" for i in range(1,560)))
LAST=URLS[-1]

def prepare(root):
    from crawler import Response
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.worker import process_one
    ws=Workspace(root)
    p=ws.create_project("Accessibility fixture")
    site=ws.create_site(p["id"],"Large catalogue",SEED,{"mode":"list","entry_urls":list(URLS),
        "request_interval":0.1,"concurrency":4,"probe_sitemap":False,
        "resources":False,"canonical_targets":False,"analysis_profile":"quick",
        "max_discovered":1000,"max_requests":1000,"max_seconds":240})
    run=ws.create_run(site["id"])
    calls=[]
    @contextmanager
    def factory(r,s):
        def fetch(c,**kw):
            calls.append(c.url)
            if c.kind=="robots":return Response(404)
            if c.kind!="page" or c.url not in URLS:raise AssertionError("outside fixture")
            i=URLS.index(c.url)
            if i and i%7==0:return Response(404)
            target=LAST if i==0 else SEED
            body=f'<html><head><title>Product {i}</title></head><body><h1>Product {i}</h1><a href="{target}">Next</a></body></html>'
            return Response(200,body.encode(),{"content-type":"text/html; charset=utf-8"})
        yield fetch
    if not process_one(ws,fetch_factory=factory):raise ValueError("fixture crawl did not run")
    if not process_one(ws,fetch_factory=factory):raise ValueError("fixture analysis did not run")
    detail=ws.run_detail(run["id"])
    if detail["state"]!="finished" or len(calls)!=561 or set(calls)!={SEED+"robots.txt",*URLS}:
        raise ValueError("unexpected fixture population")
    if not any(a["state"]=="ready" for a in detail["analyses"]):raise ValueError("fixture analysis unavailable")
    receipt={"run_id":run["id"],"snapshot_sha256":sha256(ws.snapshot(run["id"])),"pages":560,
             "attempts":len(calls),"state":detail["state"]}
    with (root.parent/"fixture.json").open("x",encoding="utf-8") as f:json.dump(receipt,f,indent=2)
    print(json.dumps({"phase":"fixture",**receipt}),flush=True)

def check(root,output,require_fixed):
    import uvicorn
    from playwright.sync_api import sync_playwright,expect
    from workspace_app.catalog import Workspace,sha256
    from workspace_app.api import create_app
    from render_check import _browser_executable
    receipt=json.loads((root.parent/"fixture.json").read_bytes())
    ws=Workspace(root,create=False)
    if sha256(ws.snapshot(receipt["run_id"]))!=receipt["snapshot_sha256"]:raise ValueError("fixture changed")
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0));listener.listen(32)
    port=listener.getsockname()[1];token="synthetic-detail-review"
    base=f"http://127.0.0.1:{port}/"
    server=uvicorn.Server(uvicorn.Config(create_app(ws,token,port,start_scheduler=False),host="127.0.0.1",port=port,
                       access_log=False,proxy_headers=False,log_level="error"))
    thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
    results=[]
    try:
        until=time.monotonic()+10
        while not server.started and time.monotonic()<until:time.sleep(.05)
        if not server.started:raise ValueError("server not ready")
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True)
            try:
                for width,height in ((1440,900),(390,844)):
                    ctx=browser.new_context(viewport={"width":width,"height":height})
                    ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                    page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base+"#session="+token)
                    page.get_by_role("navigation",name="Основная навигация").get_by_role("button",name="Проекты",exact=True).click()
                    page.get_by_role("button",name="Открыть",exact=True).click()
                    nav=page.get_by_role("navigation",name="Разделы результатов")
                    nav.get_by_role("button",name="URL",exact=True).click()
                    explorer=page.locator("#result-explorer")
                    table=explorer.locator(".nexus-url-table")
                    page.get_by_label("Размер страницы").select_option("200")
                    expect(table.locator("tbody tr")).to_have_count(200)
                    row=table.get_by_role("button",name=SEED,exact=True)
                    row.focus();page.keyboard.press("Enter")
                    detail=page.locator("#result-explorer-detail")
                    expect(detail).to_be_visible()
                    expect(detail.get_by_role("heading",name="Связи выбранного URL")).to_be_visible()
                    direct_focus=detail.evaluate("(e)=>e===document.activeElement||e.contains(document.activeElement)")
                    # Test the explicit wide URL preference when the inspector
                    # narrows its neighboring table. At narrow widths the
                    # inspector is stacked below, not alongside the table.
                    explorer.get_by_text("Столбцы и вид",exact=True).click()
                    size=page.get_by_label("Ширина столбца URL")
                    size.focus();page.keyboard.press("End")
                    expect(size).to_have_value("640")
                    explorer.get_by_text("Столбцы и вид",exact=True).click()
                    if width==1440:
                        slider=page.get_by_label("Ширина инспектора URL")
                        slider.focus();page.keyboard.press("End")
                        expect(slider).to_have_value("65")
                    title=table.get_by_role("button",name="Сортировать Title",exact=True)
                    title.scroll_into_view_if_needed()
                    reachable=table.evaluate("""e=>{
                      e.scrollLeft=e.scrollWidth;
                      e.scrollTop=0;
                      const h=e.querySelector('thead th:last-child');
                      const r=h.getBoundingClientRect(),v=e.getBoundingClientRect();
                      const left=Math.max(r.left,v.left),right=Math.min(r.right,v.right);
                      const y=Math.max(r.top,v.top)+Math.min(r.height,20)/2;
                      let hits=0;
                      for(let i=1;i<=5;i++){const x=left+(right-left)*i/6;
                        if(right>left&&h.contains(document.elementFromPoint(x,y)))hits++;
                      }
                      return {visible_header_points:hits,table_width:e.clientWidth,
                         sticky_url:getComputedStyle(e.querySelector('thead th:nth-child(2)')).position};
                    }""")
                    # A graph neighbor outside the current page can be opened.
                    # Close must return to the original row, not body.
                    close=detail.get_by_role("button",name="Закрыть",exact=True)
                    close.focus();page.keyboard.press("Enter")
                    expect(detail).to_have_count(0)
                    direct_return=row.evaluate("(e)=>e===document.activeElement")
                    row.focus();page.keyboard.press("Enter")
                    neighbor=detail.get_by_role("button",name="Открыть узел "+LAST,exact=True)
                    expect(neighbor).to_be_visible()
                    neighbor.focus();page.keyboard.press("Enter")
                    expect(detail.locator(".nexus-center-card")).to_contain_text(LAST)
                    neighbor_focus=detail.evaluate("(e)=>e===document.activeElement||e.contains(document.activeElement)")
                    close.focus();page.keyboard.press("Enter")
                    expect(detail).to_have_count(0)
                    neighbor_return=row.evaluate("(e)=>e===document.activeElement")
                    # Select full pages to reach the documented 500 cap.
                    pager=explorer.locator(".pager")
                    next_button=pager.get_by_role("button",name="Далее",exact=True)
                    select_all=page.get_by_label("Выбрать URL на странице",exact=True)
                    select_all.check();expect(explorer.locator(".pro-selection-bar")).to_contain_text("200 / 500")
                    next_button.focus();page.keyboard.press("Enter")
                    expect(explorer.locator(".nexus-explorer-summary")).to_contain_text("страница 2")
                    expect(table.locator("tbody tr")).to_have_count(200)
                    pager_focus=table.evaluate("(e)=>e===document.activeElement")
                    select_all.check();expect(explorer.locator(".pro-selection-bar")).to_contain_text("400 / 500")
                    next_button.focus();page.keyboard.press("Enter")
                    expect(explorer.locator(".nexus-explorer-summary")).to_contain_text("страница 3")
                    expect(table.locator("tbody tr")).to_have_count(160)
                    select_all.click();expect(explorer.locator(".pro-selection-bar")).to_contain_text("500 / 500")
                    disabled_unselected=table.locator('tbody input[type="checkbox"]:disabled:not(:checked)').count()
                    header=table.locator('thead input[type="checkbox"]')
                    cap_header_disabled=header.is_disabled()
                    cap_header_label=header.get_attribute("aria-label")
                    cap_page_clear=False
                    if not cap_header_disabled:
                        header.click()
                        page.wait_for_timeout(50)
                        cap_page_clear="400 / 500" in explorer.locator(".pro-selection-bar").inner_text()
                        if cap_page_clear:
                            select_all.click()
                            expect(explorer.locator(".pro-selection-bar")).to_contain_text("500 / 500")
                    expect(next_button).to_be_disabled()
                    # The selected count persists, and current-page selections
                    # can still be removed through explicit row checkboxes.
                    table.locator('tbody input[type="checkbox"]:checked').first.uncheck()
                    expect(explorer.locator(".pro-selection-bar")).to_contain_text("499 / 500")
                    explorer.get_by_role("button",name="Снять выбор",exact=True).click()
                    expect(explorer.locator(".pro-selection-bar")).to_contain_text("0 / 500")
                    page.get_by_label("Поиск URL").fill("NoMatchingUrlZ99")
                    expect(explorer.get_by_text("Нет наблюдений по выбранному фильтру.")).to_be_visible()
                    no_results_focus=page.get_by_label("Поиск URL").evaluate("(e)=>e===document.activeElement")
                    nav.get_by_role("button",name="Находки",exact=True).click()
                    issues=page.locator("#result-issues")
                    issue_table=issues.locator(".table-wrap").last
                    issue_button=issue_table.locator("tbody tr button.link-button").first
                    expect(issue_button).to_be_visible()
                    issue_button.focus();page.keyboard.press("Enter")
                    issue_detail=issues.locator(".nexus-issue-detail")
                    expect(issue_detail).to_be_visible()
                    issue_focus=issue_detail.evaluate("(e)=>e===document.activeElement||e.contains(document.activeElement)")
                    issue_close=issue_detail.get_by_role("button",name="Закрыть",exact=True)
                    issue_close.focus();page.keyboard.press("Enter")
                    expect(issue_detail).to_have_count(0)
                    # Closing schedules focus restoration after DOM removal.
                    # Observe the actual resulting focus rather than racing
                    # the browser's next animation frame.
                    try:
                        expect(issue_button).to_be_focused(timeout=1000)
                        issue_return=True
                    except AssertionError:
                        issue_return=False
                        print(json.dumps({"phase":"issue_return_failure","active":page.evaluate("""()=>{
                            const e=document.activeElement;return {tag:e?.tagName,id:e?.id,label:e?.getAttribute("aria-label"),text:e?.textContent?.slice(0,100)};
                        }""")}),flush=True)
                    issue_scroll_focusable=issue_table.evaluate("(e)=>e.tabIndex>=0")
                    issue_next=issues.locator(".pager").get_by_role("button",name="Далее",exact=True)
                    issue_next.focus();page.keyboard.press("Enter")
                    expect(issues.locator(".nexus-issue-result-meta span").first).to_contain_text("страница 2")
                    expect(issue_table.locator("tbody tr")).to_have_count(50)
                    issue_pager_focus=issue_table.evaluate("(e)=>e===document.activeElement")
                    issue_meta_live=issues.locator(".nexus-issue-result-meta span").first.get_attribute("role")=="status"
                    severity_state=issues.locator(".severity-strip button").first.get_attribute("aria-pressed") is not None
                    overflow=page.evaluate("()=>document.documentElement.scrollWidth>innerWidth")
                    result={"viewport":[width,height],"direct_focus":direct_focus,"direct_return":direct_return,
                        "neighbor_focus":neighbor_focus,"neighbor_return":neighbor_return,
                        "title_header_reachability":reachable,"pager_focus":pager_focus,"selection_cap_disabled_rows":disabled_unselected,
                        "cap_header_disabled":cap_header_disabled,"cap_header_label":cap_header_label,
                        "cap_page_clear":cap_page_clear,"no_results_focus":no_results_focus,
                        "issue_focus":issue_focus,"issue_return":issue_return,"issue_scroll_focusable":issue_scroll_focusable,"issue_pager_focus":issue_pager_focus,
                        "issue_status_live":issue_meta_live,"severity_state":severity_state,"document_overflow":overflow,"errors":errors}
                    results.append(result);print(json.dumps(result),flush=True)
                    ctx.close()
            finally:browser.close()
    finally:server.should_exit=True;thread.join(timeout=10);listener.close()
    if sha256(ws.snapshot(receipt["run_id"]))!=receipt["snapshot_sha256"]:raise ValueError("sealed snapshot changed")
    with output.open("x",encoding="utf-8") as f:json.dump({"fixture":receipt,"results":results},f,indent=2)
    if require_fixed:
        assert all(all(r[k] for k in ("direct_focus","direct_return","neighbor_focus","neighbor_return","pager_focus",
                "no_results_focus","issue_focus","issue_return","issue_scroll_focusable","issue_pager_focus","issue_status_live","severity_state"))
                and r["title_header_reachability"]["visible_header_points"]>0
                and r["selection_cap_disabled_rows"]==60 and r["cap_page_clear"]
                and not r["document_overflow"] and not r["errors"] for r in results),results

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--prepare",action="store_true")
    p.add_argument("--output",type=Path)
    p.add_argument("--require-fixed",action="store_true")
    a=p.parse_args()
    sys.path.insert(0,str(a.source.resolve()))
    if a.prepare:
        if a.workspace.exists():p.error("fresh fixture workspace required")
        a.workspace.parent.mkdir(parents=True,exist_ok=False)
        prepare(a.workspace)
    else:
        if a.output is None or a.output.exists():p.error("fresh output required")
        check(a.workspace,a.output,a.require_fixed)
if __name__=="__main__":main()
