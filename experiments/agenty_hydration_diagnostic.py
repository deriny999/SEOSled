"""Read-only locale/timezone diagnostic for the sealed Agenty product pilot."""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments.agenty_browser_review import load,dump,WAIT
from experiments.agenty_capture import UA,require
from render_check import _browser_session,_browser_executable,_headers

WITNESS="""() => {
 const label = [...document.querySelectorAll('span')].find(x=>x.textContent.trim()==='Scraped');
 return {date:label?.parentElement?.nextElementSibling?.textContent.trim() ?? null,
  locale:Intl.DateTimeFormat().resolvedOptions().locale,
  timezone:Intl.DateTimeFormat().resolvedOptions().timeZone};
}"""

def run(root,out):
    from lxml import html
    records,pages,assets=load(root);rows=[]
    with _browser_session({"browser_executable":_browser_executable(None)}) as browser:
        for u in pages[1:]:
            doc=html.fromstring(records[u].body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
            source=doc.xpath("//span[normalize-space(text())='Scraped']/parent::div/following-sibling::span[1]/text()")
            require(len(source)==1,"source date witness")
            for name,opts in (("default",{}),("en-US",{"locale":"en-US"}),("UTC",{"timezone_id":"UTC"}),("en-US-UTC",{"locale":"en-US","timezone_id":"UTC"})):
                context=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent=UA,**opts)
                errors=[];served=Counter();blocked=Counter()
                try:
                    context.route_web_socket("**/*",lambda ws:ws.close())
                    page=context.new_page()
                    def route(rt):
                        q=rt.request;t=q.url
                        allowed=q.method=="GET" and ((q.is_navigation_request() and q.frame==page.main_frame and t==u and not served[u])
                                 or (not q.is_navigation_request() and t in assets and q.resource_type==assets[t]))
                        if allowed:
                            served[t]+=1;v=records[t];rt.fulfill(status=v.status,headers=_headers(v),body=v.body)
                        else:blocked[q.resource_type]+=1;rt.abort("blockedbyclient")
                    context.route("**/*",route)
                    page.on("pageerror",lambda e:errors.append(str(e)[:300]))
                    page.goto(u,wait_until="domcontentloaded",timeout=20000)
                    page.wait_for_timeout(int(WAIT*1000))
                    require(page.url==u and served[u]==1,"document identity")
                    witness=page.evaluate(WITNESS)
                    row={"url":u,"case":name,"source_date":source[0].strip(),**witness,
                         "errors":errors,"blocked":dict(blocked),"served":dict(served)}
                    rows.append(row)
                    print(json.dumps({k:v for k,v in row.items() if k!="served"}),flush=True)
                finally:context.close()
    result={"rows":rows,"live_requests":0}
    dump(out,result)
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    run(a.root,a.output)
