"""Installed UI broad review: synthetic sealed snapshots, no origin network."""
from __future__ import annotations
import argparse,json,socket,sys,threading,time
from pathlib import Path
from hashlib import sha256
from collections import Counter
from contextlib import contextmanager
def digest(p):return sha256(p.read_bytes()).hexdigest()
def prepare(source,root):
    assert not root.exists(),"fresh synthetic fixture required"
    sys.path.insert(0,str(source.resolve()))
    from crawler import Response
    from workspace_app.catalog import Workspace
    from workspace_app.worker import process_one
    seed="https://fixture.test/"
    pages=tuple(seed+f"catalog/product-{i:03}" for i in range(36))
    ws=Workspace(root)
    project=ws.create_project("Quality fixture")
    site=ws.create_site(project["id"],"Mixed catalogue",seed,{"probe_sitemap":False,"request_interval":.1,
        "analysis_profile":"quick","resources":False,"concurrency":4})
    runs=[]
    for variant in (0,1):
        r=ws.create_run(site["id"])
        calls=[]
        @contextmanager
        def factory(run,site):
            def fetch(c,**kw):
                calls.append(c.url)
                if c.kind=="robots":return Response(200,b"User-agent: *\nDisallow: /private\n",{"content-type":"text/plain"})
                if c.url==seed:
                    body="<title>Fixture catalogue</title><h1>Catalog</h1>"+"".join(f'<a href="{u}">Item {i}</a>' for i,u in enumerate(pages))+'<a href="/private">Private</a>'
                    return Response(200,body.encode(),{"content-type":"text/html"})
                assert c.url in pages and c.kind=="page"
                i=pages.index(c.url)
                if i%9==0 and not variant:return Response(404)
                if i%11==0:return Response(301,headers={"location":"/catalog/product-001"})
                title=f"<title>Product {i}</title>" if i%5 or variant else ""
                h1=f"<h1>Product {i}</h1>" if i%7 else ""
                desc=f'<meta name="description" content="A sample description of product {i}">' if i%3 else ""
                noindex='<meta name="robots" content="noindex">' if i%13==0 else ""
                return Response(200,(title+h1+desc+noindex+'<a href="/">Catalog</a><a href="/catalog/product-000">Product zero</a>').encode(),{"content-type":"text/html"})
            yield fetch
        for _ in range(4):
            if not process_one(ws,fetch_factory=factory):break
        detail=ws.run_detail(r["id"])
        assert detail["state"]=="finished" and any(a["state"]=="ready" for a in detail["analyses"])
        assert set(calls)=={seed+"robots.txt",seed,*pages}
        runs.append(r["id"])
    c=ws.queue_comparison(*runs)
    assert process_one(ws)
    assert ws.get("comparison",c["id"])["state"]=="ready"
    p=ws.comparison_path(ws.get("comparison",c["id"]))
    result={"runs":runs,"snapshots":[digest(ws.snapshot(x,verify=True)) for x in runs],"comparison":c["id"],"comparison_sha256":digest(p),"index_sha256":digest(p.with_suffix(".sqlite"))}
    with (root.parent/"fixture.json").open("x",encoding="utf-8") as f:json.dump(result,f,indent=2)
    print("FIXTURE_READY",json.dumps(result),flush=True)
def run(source,root,axe,out,*,capture_incomplete=False,require_regions=False,supplement_script=None):
    assert not out.exists(),"fresh receipt required"
    sys.path.insert(0,str(source.resolve()))
    from workspace_app.catalog import Workspace
    from workspace_app.api import create_app
    from release_version import RELEASE_VERSION
    from crawler_cli import VERSION
    from render_check import _browser_executable
    import uvicorn
    from playwright.sync_api import sync_playwright,expect
    rec=json.loads((root.parent/"fixture.json").read_bytes())
    ws=Workspace(root,create=False)
    def verify():
        assert [digest(ws.snapshot(x,verify=True)) for x in rec["runs"]]==rec["snapshots"]
        p=ws.comparison_path(ws.get("comparison",rec["comparison"]))
        assert digest(p)==rec["comparison_sha256"] and digest(p.with_suffix(".sqlite"))==rec["index_sha256"]
    verify()
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0));listener.listen(32)
    port=listener.getsockname()[1];token="synthetic-ui-quality"
    base=f"http://127.0.0.1:{port}/"
    server=uvicorn.Server(uvicorn.Config(create_app(ws,token,port,start_scheduler=False),host="127.0.0.1",port=port,access_log=False,proxy_headers=False,log_level="error"))
    thread=threading.Thread(target=lambda:server.run(sockets=[listener]),daemon=True);thread.start()
    rows=[];fail=None
    try:
        end=time.monotonic()+10
        while not server.started and time.monotonic()<end:time.sleep(.05)
        assert server.started
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=_browser_executable(None),headless=True,chromium_sandbox=True)
            try:
                for theme in ("light","dark"):
                    for width,height in ((1440,900),(390,844)):
                        ctx=browser.new_context(viewport={"width":width,"height":height},service_workers="block")
                        ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort("blockedbyclient"))
                        ctx.route_web_socket("**/*",lambda s:s.close())
                        page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                        page.goto(base+"#session="+token)
                        expect(page.locator(".visual-stat-grid")).to_be_visible()
                        page.evaluate(axe.read_text(encoding="utf-8"))
                        def nav(name):
                            b=page.locator('nav[aria-label="\u041e\u0441\u043d\u043e\u0432\u043d\u0430\u044f \u043d\u0430\u0432\u0438\u0433\u0430\u0446\u0438\u044f"] button[title="'+name+'"]')
                            if not b.is_visible():page.locator(".pro-sidebar-toggle").click()
                            b.click()
                        def audit(screen):
                            page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                            # Wait for finite theme color transitions, not infinite animations.
                            settled=page.evaluate("""async()=>{const a=document.getAnimations().filter(x=>Number.isFinite(x.effect?.getComputedTiming().endTime));return await Promise.race([Promise.allSettled(a.map(x=>x.finished)).then(()=>true),new Promise(r=>setTimeout(()=>r(false),2000))]);}""")
                            assert settled,"finite transitions not settled"
                            value=page.evaluate("""async(captureIncomplete)=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa','wcag22aa']}});return {version:r.testEngine.version,violations:r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary,html:n.html.slice(0,400)}))})),incomplete:r.incomplete.map(v=>{const item={id:v.id,nodes:v.nodes.length};if(captureIncomplete)item.details=v.nodes.map(n=>{
const e=n.target.length===1&&typeof n.target[0]==='string'?document.querySelector(n.target[0]):null;
let trail=[];for(let p=e;p&&trail.length<24;p=p.parentElement){const c=getComputedStyle(p),r=p.getBoundingClientRect();trail.push({tag:p.tagName,cls:p.getAttribute('class'),id:p.id||null,role:p.getAttribute('role'),color:c.color,background:c.backgroundColor,image:c.backgroundImage,opacity:c.opacity,blend:c.mixBlendMode,filter:c.filter,shadow:c.textShadow,rect:[r.x,r.y,r.width,r.height]});}
return {target:n.target,html:n.html.slice(0,400),summary:n.failureSummary,checks:[...n.any,...n.all,...n.none].map(c=>({id:c.id,message:c.message,data:c.data})),trail};
});return item;})};}""",capture_incomplete)
                            reach=page.evaluate(supplement_script,value["incomplete"]) if supplement_script else None
                            row={"theme":theme,"viewport":[width,height],"screen":screen,"overflow":page.evaluate("()=>document.documentElement.scrollWidth>innerWidth+2"),"browser_errors":errors[:],**value}
                            if supplement_script:row["supplement"]=reach
                            rows.append(row)
                            print(json.dumps({"theme":theme,"width":width,"screen":screen,"overflow":row["overflow"],"errors":len(errors),"violations":{v["id"]:len(v["nodes"]) for v in value["violations"]}}),flush=True)
                        nav("\u041d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438")
                        page.get_by_label("\u0426\u0432\u0435\u0442\u043e\u0432\u0430\u044f \u0442\u0435\u043c\u0430").select_option(theme)
                        expect(page.locator("html")).to_have_attribute("data-theme",theme)
                        audit("settings")
                        nav("\u041e\u0431\u0437\u043e\u0440");expect(page.locator(".visual-stat-grid")).to_be_visible();audit("overview")
                        nav("\u0417\u0430\u0434\u0430\u043d\u0438\u044f");expect(page.get_by_role("heading",name="\u0414\u0438\u0441\u043f\u0435\u0442\u0447\u0435\u0440 \u0437\u0430\u0434\u0430\u043d\u0438\u0439")).to_be_visible();audit("jobs")
                        nav("\u041f\u0440\u043e\u0435\u043a\u0442\u044b")
                        page.locator(".project-card").filter(has_text="Quality fixture").click()
                        page.locator(".project-card").filter(has_text="Mixed catalogue").click()
                        expect(page.get_by_role("button",name="\u041e\u0442\u043a\u0440\u044b\u0442\u044c",exact=True).first).to_be_visible();audit("projects")
                        page.get_by_role("button",name="\u041e\u0442\u043a\u0440\u044b\u0442\u044c",exact=True).first.click()
                        resultnav=page.get_by_role("navigation",name="\u0420\u0430\u0437\u0434\u0435\u043b\u044b \u0440\u0435\u0437\u0443\u043b\u044c\u0442\u0430\u0442\u043e\u0432")
                        for name,selector,screen in (("\u041e\u0431\u0445\u043e\u0434",".nexus-mission","mission"),("SEO Health",".nexus-health","health"),("\u041d\u0430\u0445\u043e\u0434\u043a\u0438",".nexus-issue-center","findings"),("URL",".nexus-explorer","explorer"),("Site Graph",".pro-graph-studio","graph"),("\u041e\u0442\u0447\u0451\u0442\u044b","#result-reports","reports"),("\u0418\u0441\u0442\u043e\u0440\u0438\u044f","#result-sessions","sessions")):
                            resultnav.get_by_role("button",name=name,exact=True).click()
                            expect(page.locator(selector)).to_be_visible()
                            if screen=="health":expect(page.get_by_role("heading",name="\u041a\u0430\u0440\u0442\u0430 SEO-\u043f\u0440\u043e\u0432\u0435\u0440\u043e\u043a \u043f\u043e \u043a\u0430\u0442\u0435\u0433\u043e\u0440\u0438\u044f\u043c")).to_be_visible()
                            if screen=="findings":
                                expect(page.locator("#result-issues .table-wrap").last.locator("tbody tr").first).to_be_visible()
                            if screen=="explorer":
                                expect(page.locator(".nexus-url-table tbody .link-button").first).to_be_visible()
                                page.locator(".nexus-url-table tbody .link-button").first.click()
                                expect(page.locator("#result-explorer-detail")).to_be_visible()
                            if screen=="graph":
                                expect(page.locator(".pro-graph-node").first).to_be_visible()
                                page.locator(".pro-graph-node").first.click()
                                expect(page.locator(".pro-graph-example").first).to_be_visible()
                            audit(screen)
                            if require_regions and screen in ("explorer","graph"):
                                names=("Таблица SEO-доказательств",) if screen=="explorer" else (
                                    "Прокручиваемая схема кластеров",
                                    "Таблица кластеров",
                                    "Связи выбранного кластера")
                                regions=[]
                                for name in names:
                                    loc=page.get_by_role("region",name=name,exact=True)
                                    expect(loc).to_be_visible()
                                    expect(loc).to_have_attribute("tabindex","0")
                                    page.keyboard.press("Tab")
                                    loc.focus()
                                    expect(loc).to_be_focused()
                                    focus=loc.evaluate("""e=>{const s=getComputedStyle(e);return {visible:e.matches(':focus-visible'),style:s.outlineStyle,width:parseFloat(s.outlineWidth)}}""")
                                    assert focus["visible"] and focus["style"] not in ("none","hidden") and focus["width"]>=2,focus
                                    regions.append({"name":name,"focus":focus})
                                rows[-1]["named_regions"]=regions
                            if screen=="sessions":
                                history=page.locator("#result-sessions > .table-wrap")
                                named=history.get_attribute("role")=="region" and bool(history.get_attribute("aria-label"))
                                focusable=history.get_attribute("tabindex")=="0"
                                if focusable:
                                    history.focus()
                                    expect(history).to_be_focused()
                                    if width==390 and history.evaluate("(e)=>e.scrollWidth>e.clientWidth"):
                                        history.evaluate("(e)=>e.scrollLeft=0")
                                        page.keyboard.press("ArrowRight")
                                        page.wait_for_function("()=>document.querySelector('#result-sessions > .table-wrap').scrollLeft>0",timeout=1500)
                                        scroll=history.evaluate("(e)=>e.scrollLeft>0")
                                    else:scroll=None
                                else:scroll=False if width==390 else None
                                rows[-1]["history_keyboard"]={"named":named,"focusable":focusable,"scroll":scroll}
                        nav("\u0421\u0440\u0430\u0432\u043d\u0435\u043d\u0438\u0435")
                        expect(page.locator(".nexus-compare-studio")).to_be_visible()
                        expect(page.get_by_role("button",name="\u0421\u043a\u0430\u0447\u0430\u0442\u044c \u0441\u0440\u0430\u0432\u043d\u0435\u043d\u0438\u0435 JSON")).to_be_visible()
                        page.locator(".nexus-compare-studio").get_by_role("button",name="\u041e\u0442\u043a\u0440\u044b\u0442\u044c \u0434\u0435\u0442\u0430\u043b\u0438\u0437\u0430\u0446\u0438\u044e",exact=True).click()
                        expect(page.locator(".nexus-compare-browser .table-wrap").first).to_be_visible()
                        audit("compare")
                        panel=page.locator(".nexus-compare-browser")
                        first=panel.locator(".table-wrap").first.locator("tbody button").first
                        expect(first).to_be_visible()
                        first.click()
                        expect(panel.locator("#compare-finding-detail")).to_be_visible()
                        audit("compare-finding-detail")
                        panel.locator("#compare-finding-detail").get_by_role("button",name="Закрыть",exact=True).click()
                        panel.get_by_role("button",name="Изменения URL",exact=True).click()
                        expect(panel.locator(".table-wrap").first.locator("tbody button").first).to_be_visible()
                        panel.locator(".table-wrap").first.locator("tbody button").first.click()
                        expect(panel.locator("#compare-url-detail")).to_be_visible()
                        audit("compare-url-detail")
                        ctx.close()
            finally:browser.close()
    except Exception as e:fail=type(e).__name__+": "+str(e)
    finally:
        server.should_exit=True;thread.join(timeout=10);listener.close()
    verify()
    result={"app":RELEASE_VERSION,"engine":VERSION,"fixture":rec,"axe_sha256":digest(axe),"rows":rows,"failure":fail,"completed":fail is None and len(rows)==56,"origin_requests":0}
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=True,indent=2)
    print(json.dumps({"completed":result["completed"],"scenarios":len(rows),"failure":fail,"overflow":sum(x["overflow"] for x in rows),"rule_totals":dict(Counter(v["id"] for x in rows for v in x["violations"])),"receipt":digest(out)}),flush=True)
    assert result["completed"],fail
    return result

SCREENS=("settings","overview","jobs","projects","mission","health","findings","explorer","graph","reports","sessions","compare","compare-finding-detail","compare-url-detail")
def require_clean(result):
    rows=result["rows"]
    want={(theme,w,h,screen) for theme in ("light","dark") for w,h in ((1440,900),(390,844)) for screen in SCREENS}
    assert result["completed"] and len(rows)==len(want) and {(x["theme"],*x["viewport"],x["screen"]) for x in rows}==want,"exact matrix population"
    assert all(x["version"]=="4.14.1" and not x["violations"] and not x["overflow"] and not x["browser_errors"] for x in rows),"UI quality violations"
    for row in rows:
        if row["screen"]=="sessions":
            v=row["history_keyboard"]
            assert v["named"] and v["focusable"],"named keyboard history"
            assert v["scroll"] is True if row["viewport"][0]==390 else v["scroll"] is None,"history scroll"
    assert result["origin_requests"]==0,"isolated UI scope"
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--source",type=Path,required=True);a.add_argument("--workspace",type=Path,required=True);a.add_argument("--axe",type=Path);a.add_argument("--output",type=Path);a.add_argument("--prepare",action="store_true");a.add_argument("--require-clean",action="store_true");a.add_argument("--capture-incomplete",action="store_true");a.add_argument("--require-regions",action="store_true");a.add_argument("--scroll-svg-review",action="store_true");p=a.parse_args()
    if p.prepare:prepare(p.source,p.workspace)
    else:
        probe=Path(__file__).with_name("ui_scroll_svg_probe.js").read_text(encoding="utf-8") if p.scroll_svg_review else None
        result=run(p.source,p.workspace,p.axe,p.output,capture_incomplete=p.capture_incomplete or p.scroll_svg_review,require_regions=p.require_regions,supplement_script=probe)
        if p.require_clean:require_clean(result)

