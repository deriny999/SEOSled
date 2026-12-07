"""Real local graph selection regression, on the accepted sealed comparison fixture."""
from __future__ import annotations
import argparse,json,socket,sys,threading,time
from pathlib import Path
from hashlib import sha256

def digest(p):return sha256(p.read_bytes()).hexdigest()

def run(source,root,out,require_fixed):
    sys.path.insert(0,str(source.resolve()))
    from workspace_app.catalog import Workspace
    from workspace_app.api import create_app
    from render_check import _browser_executable
    from release_version import RELEASE_VERSION
    from crawler_cli import VERSION
    import uvicorn
    from playwright.sync_api import sync_playwright,expect
    rec=json.loads((root.parent/"fixture.json").read_bytes())
    ws=Workspace(root,create=False)
    def verify():
        assert [digest(ws.snapshot(u,verify=True)) for u in rec["runs"]]==rec["snapshots"]
        p=ws.comparison_path(ws.get("comparison",rec["comparison"]))
        assert digest(p)==rec["comparison_sha256"] and digest(p.with_suffix(".sqlite"))==rec["index_sha256"]
    verify()
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0));listener.listen(32)
    port=listener.getsockname()[1];token="synthetic-graph-selection-review"
    base=f"http://127.0.0.1:{port}/"
    server=uvicorn.Server(uvicorn.Config(create_app(ws,token,port,start_scheduler=False),
          host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error"))
    thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
    rows=[]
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
                    nav=page.locator("nav[aria-label]").first
                    projects=nav.locator('button[title="\u041f\u0440\u043e\u0435\u043a\u0442\u044b"]')
                    if not projects.is_visible():page.locator(".pro-sidebar-toggle").click()
                    projects.click()
                    page.locator(".project-card").filter(has_text="Comparison fixture").click()
                    page.locator(".project-card").filter(has_text="Comparison catalogue").click()
                    page.get_by_role("button",name="\u041e\u0442\u043a\u0440\u044b\u0442\u044c",exact=True).first.click()
                    result_nav=page.get_by_role("navigation",name="\u0420\u0430\u0437\u0434\u0435\u043b\u044b \u0440\u0435\u0437\u0443\u043b\u044c\u0442\u0430\u0442\u043e\u0432")
                    result_nav.get_by_role("button",name="Site Graph",exact=True).click()
                    graph=page.locator("#result-graph");expect(graph).to_be_visible()
                    expect(graph.get_by_role("group",name="\u041a\u043b\u0430\u0441\u0442\u0435\u0440\u044b URL \u0438 \u043d\u0430\u0431\u043b\u044e\u0434\u0430\u0435\u043c\u044b\u0435 \u0441\u0432\u044f\u0437\u0438")).to_be_visible()
                    expect(graph.locator(".pro-graph-node")).to_have_count(2)
                    graph.get_by_label("\u041f\u043e\u0438\u0441\u043a \u043a\u043b\u0430\u0441\u0442\u0435\u0440\u0430").fill("product")
                    nodes=graph.locator(".pro-graph-node")
                    expect(nodes).to_have_count(1)
                    nodes.first.focus();page.keyboard.press("Enter")
                    expect(nodes.first).to_have_attribute("aria-pressed","true")
                    detail=graph.locator(".pro-graph-detail > div").last
                    expect(detail.get_by_role("heading",name="/product",exact=True)).to_be_visible()
                    neighbor=detail.get_by_role("button",name="/",exact=True)
                    expect(neighbor).to_be_visible()
                    neighbor.focus();page.keyboard.press("Enter")
                    expect(detail.get_by_role("heading",name="/",exact=True)).to_be_visible()
                    page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    row={"viewport":[width,height],"filtered_nodes_before":1,"query_after_neighbor":graph.get_by_label("\u041f\u043e\u0438\u0441\u043a \u043a\u043b\u0430\u0441\u0442\u0435\u0440\u0430").input_value(),
                         "visible_nodes_after_neighbor":nodes.count(),
                         "visible_selected_node":graph.locator('.pro-graph-node[aria-pressed="true"]').count()==1,
                         "visible_selected_table_row":graph.locator('.pro-graph-detail > div:first-child button[aria-pressed="true"]').count()==1,
                         "neighbor_detail_focus":detail.evaluate("(e)=>e===document.activeElement||e.contains(document.activeElement)"),
                         "active_element":page.evaluate("()=>({tag:document.activeElement?.tagName,text:document.activeElement?.textContent?.slice(0,80)})")}
                    if require_fixed:
                        expect(graph.get_by_label("\u041f\u043e\u0438\u0441\u043a \u043a\u043b\u0430\u0441\u0442\u0435\u0440\u0430")).to_have_value("")
                        expect(nodes).to_have_count(2)
                        expect(graph.locator('.pro-graph-node[aria-pressed="true"]')).to_have_count(1)
                        expect(detail.get_by_role("heading",name="/",exact=True)).to_be_focused()
                        expect(graph.get_by_role("status").filter(has_text="\u041a\u043b\u0430\u0441\u0442\u0435\u0440\u044b")).to_be_visible()
                    search=graph.get_by_label("\u041f\u043e\u0438\u0441\u043a \u043a\u043b\u0430\u0441\u0442\u0435\u0440\u0430")
                    search.focus();search.fill("NoMatchingClusterZ9")
                    expect(graph.get_by_text("\u041d\u0435\u0442 \u043a\u043b\u0430\u0441\u0442\u0435\u0440\u043e\u0432 \u043f\u043e \u0442\u0435\u043a\u0443\u0449\u0435\u043c\u0443 \u0444\u0438\u043b\u044c\u0442\u0440\u0443.",exact=True)).to_be_visible()
                    expect(detail.get_by_role("heading",name="\u0412\u044b\u0431\u0435\u0440\u0438 \u043a\u043b\u0430\u0441\u0442\u0435\u0440",exact=True)).to_be_visible()
                    row["filter_focus_retained"]=search.evaluate("(e)=>e===document.activeElement")
                    row["no_hidden_selection"]=graph.locator('.pro-graph-node[aria-pressed="true"]').count()==0
                    search.fill("");expect(nodes).to_have_count(2)
                    nodes.first.focus();page.keyboard.press("Space")
                    expect(nodes.first).to_have_attribute("aria-pressed","true")
                    refresh=graph.get_by_role("button",name="\u041e\u0431\u043d\u043e\u0432\u0438\u0442\u044c \u0433\u0440\u0430\u0444",exact=True)
                    refresh.focus()
                    with page.expect_response(lambda r:"/graph-studio?" in r.url and r.status==200):
                        page.keyboard.press("Enter")
                    expect(nodes).to_have_count(2)
                    expect(detail.get_by_role("heading",name="\u0412\u044b\u0431\u0435\u0440\u0438 \u043a\u043b\u0430\u0441\u0442\u0435\u0440",exact=True)).to_be_visible()
                    row["refresh_focus_retained"]=refresh.evaluate("(e)=>e===document.activeElement")
                    row["refresh_selection_cleared"]=graph.locator('.pro-graph-node[aria-pressed="true"]').count()==0
                    nodes.first.focus();page.keyboard.press("Enter")
                    expect(detail.locator(".pro-graph-example").first).to_be_visible()
                    detail.locator(".pro-graph-example").first.click()
                    expect(page.locator("#result-explorer-detail")).to_be_focused()
                    row["url_inspector_focus"]=True
                    row["document_overflow"]=page.evaluate("()=>document.documentElement.scrollWidth>innerWidth")
                    row["browser_errors"]=errors
                    rows.append(row);print(json.dumps(row,ensure_ascii=True),flush=True)
                    ctx.close()
            finally:browser.close()
    finally:
        server.should_exit=True;thread.join(timeout=10);listener.close()
    verify()
    result={"app":RELEASE_VERSION,"engine":VERSION,"fixture":rec,"results":rows,"snapshot_and_comparison_unchanged":True,"origin_requests":0}
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    if require_fixed:
        assert all(all(row[k] for k in ("visible_selected_node","visible_selected_table_row","neighbor_detail_focus","filter_focus_retained","no_hidden_selection","refresh_focus_retained","refresh_selection_cleared","url_inspector_focus")) and row["query_after_neighbor"]=="" and row["visible_nodes_after_neighbor"]==2 and not row["browser_errors"] and not row["document_overflow"] for row in rows),rows
    print("GRAPH_SELECTION_REVIEW_PASS",digest(out),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--workspace",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--require-fixed",action="store_true");a=p.parse_args();run(a.source,a.workspace,a.output,a.require_fixed)

