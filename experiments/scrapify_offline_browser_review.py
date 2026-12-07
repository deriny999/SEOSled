"""Offline browser/engine comparison of sealed public practice lab responses."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
from unittest.mock import patch
import json,sys,time
import argparse
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root",type=Path,required=True,help="sealed local capture root")
parser.add_argument("--installed-app",type=Path,required=True,help="accepted installed Dev.37 app directory")
parser.add_argument("--output",type=Path,required=True,help="new local review directory")
parser.add_argument("--reference-site-packages",type=Path,help="optional compatible independent reference dependencies")
args=parser.parse_args()
R=args.root.resolve()
SOURCE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SOURCE))
from crawler import Crawl,Profile,Response
from crawler_cli import VERSION
from crawl_runner import run_crawl
from render_check import _browser_session,_browser_executable,_headers
from experiments import agenty_browser_review as review
if args.reference_site_packages:
 sys.path.append(str(args.reference_site_packages.resolve()))
from lxml import html
import crawl_render
BASE="https://scrapifydatalabs.com";ROBOTS=BASE+"/robots.txt"
A=BASE+"/playground/ecommerce/";D=BASE+"/playground/delayed-content";J=BASE+"/playground/js-rendered"
DATA=BASE+"/data/products.json"
OUT=args.output.resolve();OUT.mkdir(exist_ok=False)
records={};assets={};pages=None;manifests=[]
def require(ok,msg):
 if not ok:raise ValueError(msg)
for name,expected in (("scrapify-pilot-dev29-20261207","58069bf0b8f65723c8028401e3d36fccf07e0a56960225ee8942c4f785bb8648"),("scrapify-extension-dev29-20261207","2fdad92c9083466d66208e40539613bef02d4bd1f774d95f2cba7037c0690e78")):
 root=R/name;raw=(root/"manifest.json").read_bytes();require(sha256(raw).hexdigest()==expected,"manifest binding");m=json.loads(raw);require(m["complete"] and not m["halt"] and m["attempts"]==[r["url"] for r in m["responses"]],"capture complete");manifests.append(expected)
 if "pages" in m:pages=m["pages"]
 assets.update(m["assets"])
 for row in m["responses"]:
  p=(root/row["body"]).resolve();require(p.parent==(root/"bodies").resolve(),"body scope")
  b=p.read_bytes();require(sha256(b).hexdigest()==row["sha256"] and len(b)==row["bytes"] and row["status"]==200,"body receipt")
  hs={k:tuple(v) for k,v in row["headers"].items()}
  if row["url"] in records:require(row["url"]==ROBOTS and b==records[ROBOTS].body,"unexpected duplicate")
  records[row["url"]]=Response(200,b,{k:", ".join(v) for k,v in hs.items()},header_lines=hs)
require(VERSION=="0.6.0-dev.29" and set(records)=={ROBOTS,*pages,*assets},"sealed population")
require(all((SOURCE/f).read_bytes()==(args.installed_app.resolve()/f).read_bytes() for f in ("crawler.py","crawl_render.py","render_check.py","crawl_runner.py")),"installed runtime differs")
products=json.loads(records[DATA].body)["products"];ids=sorted(x["id"] for x in products)
source=html.fromstring(records[A].body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
cards=[dict(x.attrib) for x in source.xpath('//div[contains(concat(" ",normalize-space(@class)," ")," sf-result ")][@data-sku]')]
require(len(cards)==24 and len({c["data-sku"] for c in cards})==24,"fixture SKU count")
ref={};filters=[];witness={}
def filter_cases(page):
 for case in ({},{"department":["Headphones"]},{"brand":["NovaPulse"]},{"department":["Headphones"],"brand":["NovaPulse"]},{"department":["Headphones","Accessories"]},{"department":["Headphones","Accessories"],"condition":["Used"]},{"department":["Headphones"],"condition":["Used"]},{"brand":["WaveBar"],"condition":["Renewed"]},{}):
  for group in ("department","brand","condition"):
   loc=page.locator('#s-refinements input[name="'+group+'"]')
   for i in range(loc.count()):
    node=loc.nth(i);checked=node.get_attribute("value") in case.get(group,[])
    node.set_checked(checked,timeout=2500)
  page.wait_for_timeout(200)
  actual=page.locator('div.sf-result[data-sku]:not([hidden])').evaluate_all("els=>els.map(e=>e.dataset.sku).sort()")
  expected=sorted(c["data-sku"] for c in cards if all(c["data-"+k] in v for k,v in case.items()))
  row={"filters":case,"expected":len(expected),"actual":len(actual),"equal":actual==expected,"same_url":page.url==A}
  filters.append(row);require(row["equal"] and row["same_url"],"client filter witness mismatch")
 with open(OUT/"filter-cases.json","x",encoding="utf8") as f:json.dump(filters,f,indent=2)
with _browser_session({"browser_executable":_browser_executable(None)}) as browser:
 for u in pages:
  ctx=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent="SeoAuditCrawler/1.0-evaluation")
  errors=[];blocked=[];served=Counter()
  try:
   ctx.route_web_socket("**/*",lambda ws:ws.close())
   page=ctx.new_page()
   def route(rt):
    q=rt.request;t=q.url
    permitted=(q.method=="GET" and ((q.is_navigation_request() and q.frame==page.main_frame and t==u and not served[t]) or (not q.is_navigation_request() and t in assets and q.resource_type==assets[t])))
    if permitted:
     served[t]+=1;v=records[t];rt.fulfill(status=v.status,headers=_headers(v),body=v.body)
    else:
     blocked.append({"url":t[:4096],"type":q.resource_type});rt.abort("blockedbyclient")
   ctx.route("**/*",route);page.on("pageerror",lambda e:errors.append(str(e)[:300]))
   page.goto(u,wait_until="domcontentloaded",timeout=15000);page.wait_for_timeout(4200)
   require(page.url==u and served[u]==1,"reference document identity")
   fields=page.evaluate(review.PROJECT)
   ref[u]={"address_verified":True,"fields":fields,"blocked":list(blocked),"errors":list(errors),"served":dict(served),"browser_version":browser.version}
   if u==J:
    v=page.locator("#js-product-list article[data-product-id]").evaluate_all("els=>els.map(e=>e.dataset.productId).sort()")
    witness["reference_products"]=len(v);require(v==ids,"JSON product identity mismatch")
   if u==D:
    n=page.locator("#metrics-table tr[data-metric]").count();witness["reference_metrics"]=n;require(n==5,"delayed metrics not ready")
   if u==A:filter_cases(page)
   print("REFERENCE",json.dumps({"page":u,"blocked":len(blocked),"errors":len(errors)}),flush=True)
  finally:ctx.close()
def write(name,v):
 with (OUT/name).open("x",encoding="utf8") as f:json.dump(v,f,indent=2,ensure_ascii=True)
write("reference.json",ref)
calls=Counter();captured={};original=crawl_render.render_page
def observe(c,claim,response,fetch,**kwargs):
 rr=original(c,claim,response,fetch,**kwargs)
 if rr[0].rendered_html:captured[claim.url]=rr[0].rendered_html
 return rr
def fetch(c,**kwargs):
 calls[c.kind]+=1
 if c.kind=="robots" and c.url==ROBOTS:return records[c.url]
 if c.kind=="page" and c.url in pages:return records[c.url]
 if c.kind=="render_asset" and c.url in assets and assets[c.url] in ("script","stylesheet"):return records[c.url]
 if c.kind=="render_data" and c.url==DATA:return records[c.url]
 if c.kind=="render_asset":return Response(None,error="dependency_unavailable",failure_stage="local_dependency",retryable=False)
 raise AssertionError("unapproved fixture request: "+c.kind)
fetch.user_agent="SeoAuditCrawler/1.0-evaluation"
with patch.object(crawl_render,"render_page",observe):
 with Crawl(OUT/"crawl.sqlite",Profile(BASE+"/",mode="list",entry_urls=tuple(pages),product_token="SeoAuditCrawler",rendering="javascript",render_wait=4.2,render_timeout=55,lease_seconds=90,render_max_requests=40,render_data_urls=(DATA,),request_interval=0,max_attempts=1,max_discovered=50,resources=False,probe_sitemap=False,canonical_targets=False)) as c:
  outcome=run_crawl(c,fetch,max_requests=210,deadline=time.monotonic()+280)
  snapshot=c.report();require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not c.db.execute("PRAGMA foreign_key_check").fetchone(),"native integrity")
require(outcome.stop_reason is None and calls["page"]==len(pages) and calls["robots"]==1,"native fixture population")
with patch.multiple(review,BASE=BASE,ROBOTS=ROBOTS):
 rows,stats=review.compare(records,pages,ref,snapshot)
write("rows.json",rows);write("snapshot.json",snapshot)
for u,k,expr in [(J,"native_products",'//*[@id="js-product-list"]//article/@data-product-id'),(D,"native_metrics",'//*[@id="metrics-table"]//tr/@data-metric')]:
 if u not in captured:witness[k]=None;continue
 dom=html.fromstring(captured[u],parser=html.HTMLParser(encoding="utf-8",no_network=True));v=sorted(dom.xpath(expr));witness[k]=len(v)
 if u==J:witness["native_product_ids_equal"]=v==ids
 else:witness["native_metric_ids_equal"]=v==sorted(["requests","latency","errors","scrapers","cache"])
result={"engine":VERSION,"manifests":manifests,"pages":len(pages),"sealed_assets":len(assets),"filter_states":filters,"dynamic_witness":witness,"comparison":stats,"calls":dict(calls),"network_replay":0,"scope":"explicitly invited synthetic public practice lab; not production merchant","native_filter_interaction":"not executed by crawler"}
write("summary.json",result)
print("BROWSER_REVIEW",json.dumps(result,ensure_ascii=True),flush=True)
print("SUMMARY_SHA256",sha256((OUT/"summary.json").read_bytes()).hexdigest(),flush=True)
require(stats["different_pages"]==0 and stats["counts"].get("native_verified")==len(pages) and all(stats["counts"].get(f+":match")==len(pages) for f in review.FIELDS),"native SEO comparison discrepancy")
require(witness.get("native_product_ids_equal") and witness.get("native_metric_ids_equal"),"native dynamic content missing")
print("SCRAPIFY_OFFLINE_ACCEPTANCE_PASS",flush=True)
