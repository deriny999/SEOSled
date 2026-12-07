"""Native Dev.29 vs independent browser on actual Punctum filter URL captures.
No external network, no interaction in native crawl, no server endpoint calls.
"""
from pathlib import Path
from collections import Counter
from hashlib import sha256
from unittest.mock import patch
from urllib.parse import urlsplit,urljoin,parse_qsl
import json,sys,time
import argparse
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root",type=Path,required=True,help="sealed fixture root")
parser.add_argument("--installed-app",type=Path,required=True,help="accepted installed application directory")
parser.add_argument("--output",type=Path,required=True,help="new review directory")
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
import crawl_render
if args.reference_site_packages:
 sys.path.append(str(args.reference_site_packages.resolve()))
from lxml import html
BASE="https://punctumbooks.com";HOME=BASE+"/";ROBOTS=BASE+"/robots.txt"
OUT=args.output.resolve()
records={};assets={};pages=[HOME];manifests=[]
def require(ok,msg):
 if not ok:raise ValueError(msg)
for name,expected in (("punctum-catalog-admission-dev29-20261207","0ae8f5704e7b105399fe6930a0a8f3c895a7affb6ca67b4482a5a56538bc0608"),("punctum-declared-assets-dev29-20261207","80ef25ed5d8ad621921a61a1deee595a0c9119f57b649c24c45d80eb46247de0"),("punctum-observed-facets-dev29-20261207","3e82c2b0fa77180e818a569e13f7773dd6f45a07f090a97ea24f507951c768dd")):
 root=R/name;raw=(root/"manifest.json").read_bytes();require(sha256(raw).hexdigest()==expected,"manifest binding");m=json.loads(raw)
 require(m["complete"] and not m["halt"] and m["attempts"]==[r["url"] for r in m["responses"]],"capture complete")
 manifests.append(expected);assets.update(m.get("assets",{}))
 if name.startswith("punctum-observed"):pages.extend(m["pages"])
 for row in m["responses"]:
  p=(root/row["body"]).resolve();require(p.parent==(root/"bodies").resolve(),"body scope")
  b=p.read_bytes();require(sha256(b).hexdigest()==row["sha256"] and len(b)==row["bytes"] and row["status"]==200,"body receipt")
  h={k:tuple(v) for k,v in row["headers"].items()}
  if row["url"] in records:require(row["url"]==ROBOTS and b==records[ROBOTS].body,"unexpected duplicate")
  records[row["url"]]=Response(200,b,{k:", ".join(v) for k,v in h.items()},header_lines=h)
require(VERSION=="0.6.0-dev.29" and set(records)=={ROBOTS,*pages,*assets},"sealed population")
require(len(pages)==4 and len(assets)==6,"fixed population")
require(all((SOURCE/f).read_bytes()==(args.installed_app.resolve()/f).read_bytes() for f in ("crawler.py","crawl_render.py","render_check.py","crawl_runner.py")),"accepted runtime identity")
from robots_rfc9309 import RobotsPolicy
from protego import Protego
rt=records[ROBOTS].body.decode("utf-8-sig");a=Protego.parse(rt);b=RobotsPolicy.parse(rt,"SeoAuditCrawler")
require(all(a.can_fetch(u,"SeoAuditCrawler") and b.can_fetch(u) for u in [*pages,*assets]),"policy")
OUT.mkdir(exist_ok=False)
def write(name,v):
 with (OUT/name).open("x",encoding="utf8") as f:json.dump(v,f,indent=2,ensure_ascii=True)
def product(v):
 p=urlsplit(v);return p.scheme=="https" and p.netloc=="punctumbooks.com" and p.path.startswith("/catalog/") and not p.query and not p.fragment
def projection_dom(body,u):
 doc=html.fromstring(body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
 return Counter(urljoin(u,v) for v in doc.xpath('//main//li//a[@href]/@href') if product(urljoin(u,v)))
def digest_ids(ids):
 return sha256("\n".join(sorted(urlsplit(x).path for x in ids)).encode()).hexdigest()
ref={};ref_products={};ref_pressed={};ref_diagnostics={}
UA="SeoAuditCrawler/1.0-evaluation"
with _browser_session({"browser_executable":_browser_executable(None)}) as browser:
 for u in pages:
  ctx=browser.new_context(offline=True,service_workers="block",accept_downloads=False,user_agent=UA,viewport={"width":1440,"height":1000})
  errors=[];blocked=[];served=Counter()
  try:
   ctx.route_web_socket("**/*",lambda ws:ws.close())
   page=ctx.new_page()
   def route(rt):
    q=rt.request;t=q.url
    permitted=q.method=="GET" and ((q.is_navigation_request() and q.frame==page.main_frame and t==u and not served[t]) or (not q.is_navigation_request() and t in assets and q.resource_type==assets[t]))
    if permitted:
     served[t]+=1;v=records[t];rt.fulfill(status=v.status,headers=_headers(v),body=v.body)
    else:
     blocked.append({"url":t[:4096],"type":q.resource_type});rt.abort("blockedbyclient")
   ctx.route("**/*",route);page.on("pageerror",lambda e:errors.append(str(e)[:300]))
   page.goto(u,wait_until="domcontentloaded",timeout=20000);page.wait_for_timeout(1500)
   require(page.url==u and served[u]==1,"reference document identity")
   fields=page.evaluate(review.PROJECT)
   links=page.locator("main li a[href]").evaluate_all("els=>els.map(e=>e.href)")
   ref_products[u]=Counter(v for v in links if product(v))
   ref_pressed[u]=page.locator('button[aria-pressed="true"]').evaluate_all("els=>els.map(e=>e.innerText.trim())")
   ref[u]={"address_verified":True,"fields":fields,"blocked":list(blocked),"errors":list(errors),"served":dict(served),"browser_version":browser.version}
   ref_diagnostics[u]={"react":fields["react_attached"],"blocked_types":dict(Counter(x["type"] for x in blocked)),"errors":len(errors)}
   print("REFERENCE",json.dumps({"url":u,"products":len(ref_products[u]),"pressed":ref_pressed[u],**ref_diagnostics[u]},ensure_ascii=True),flush=True)
  finally:ctx.close()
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
 if c.kind=="render_asset" and c.url in assets:return records[c.url]
 if c.kind=="render_asset":return Response(None,error="dependency_unavailable",failure_stage="local_dependency",retryable=False)
 raise AssertionError("unapproved fixture request: "+c.kind)
fetch.user_agent=UA
with patch.object(crawl_render,"render_page",observe):
 with Crawl(OUT/"crawl.sqlite",Profile(BASE+"/",mode="list",entry_urls=tuple(pages),product_token="SeoAuditCrawler",rendering="javascript",render_wait=1.5,render_timeout=50,lease_seconds=90,render_max_requests=40,request_interval=0,max_attempts=1,max_discovered=50,resources=False,probe_sitemap=False,canonical_targets=False)) as c:
  outcome=run_crawl(c,fetch,max_requests=180,deadline=time.monotonic()+240)
  snapshot=c.report();require(c.db.execute("PRAGMA quick_check").fetchone()[0]=="ok" and not c.db.execute("PRAGMA foreign_key_check").fetchone(),"native integrity")
require(outcome.stop_reason is None and calls["page"]==len(pages) and calls["robots"]==1,"native fixture population")
with patch.multiple(review,BASE=BASE,ROBOTS=ROBOTS):
 rows,stats=review.compare(records,pages,ref,snapshot)
write("rows.json",rows);write("snapshot.json",snapshot)
tasks={t["url"]:t for t in snapshot["tasks"] if t["kind"]=="page"}
results=[]
w=json.loads((R/"punctum-offline-filter-witness-dev29-20261207"/"receipt.json").read_bytes())
for u in pages:
 source=projection_dom(records[u].body,u)
 native=projection_dom(captured[u],u) if u in captured else None
 o=tasks[u]["observation"];info=o.get("rendering",{})
 ui=next(v for v in w["observations"] if v["url"]==u)
 r={"url":u,"source_products":len(source),"reference_products":len(ref_products[u]),"native_products":len(native) if native is not None else None,"native_reference_equal":native==ref_products[u],"source_reference_equal":source==ref_products[u],"reference_ui_same_set":digest_ids(ref_products[u])==ui["identity_sha256"],"reference_pressed":ref_pressed[u],"reference_react":ref_diagnostics[u]["react"],"native_status":info.get("status"),"native_reason":info.get("reason"),"reference_identity_sha256":digest_ids(ref_products[u]),"native_identity_sha256":digest_ids(native) if native is not None else None,"reference_errors":ref_diagnostics[u]["errors"]}
 results.append(r)
result={"engine":VERSION,"manifests":manifests,"pages":len(pages),"sealed_assets":len(assets),"results":results,"comparison":stats,"calls":dict(calls),"network_replay":0,"scope":"actual public publisher filter URL HTML and matched sealed offline DOM; unobserved server-driven facets and complete browser hydration withheld"}
write("summary.json",result)
print("PUNCTUM_BROWSER_REVIEW",json.dumps(result,ensure_ascii=True),flush=True)
print("SUMMARY_SHA256",sha256((OUT/"summary.json").read_bytes()).hexdigest(),flush=True)
require(stats["different_pages"]==0 and stats["counts"].get("native_verified")==len(pages) and all(stats["counts"].get(f+":match")==len(pages) for f in review.FIELDS),"native SEO comparison discrepancy")
require(all(r["native_reference_equal"] for r in results),"native product membership discrepancy")
print("PUNCTUM_MATCHED_DOM_ACCEPTANCE_PASS",flush=True)
