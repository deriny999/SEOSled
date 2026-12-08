"""Offline review of actual observed Punctum filter URL captures. No live acquisition."""
from pathlib import Path
import sys,json,hashlib,argparse
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qsl
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root",type=Path,required=True,help="sealed fixture root")
parser.add_argument("--output",type=Path,required=True,help="new review directory")
args=parser.parse_args()
R=args.root.resolve()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiments import next_intl_http_link as c
from crawler import Response
from protego import Protego
from robots_rfc9309 import RobotsPolicy
from collections import Counter
from lxml import html
from experiments.govuk_link_flag_delta import projection
BASE="https://punctumbooks.com";ROBOTS=BASE+"/robots.txt"
admission=R/"punctum-catalog-admission-dev29-20261207"
w=R/"punctum-offline-filter-witness-dev29-20261207"/"receipt.json"
assert hashlib.sha256(w.read_bytes()).hexdigest()=="907851921f538eb8a449325cdabc4e293ebb4f5d265c19720ad3c0c123759e18"
witness=json.loads(w.read_bytes());assert witness["network_replay"]==0
PAGES=tuple(row["url"] for row in witness["observations"][1:])
assert len(PAGES)==3 and len(set(PAGES))==3
assert all(urlsplit(u).scheme=="https" and urlsplit(u).netloc=="punctumbooks.com" and urlsplit(u).path=="/" and not urlsplit(u).fragment for u in PAGES)
assert [tuple(k for k,v in parse_qsl(urlsplit(u).query)) for u in PAGES]==[("subjects",),("subjects",),("subjects","status")]
known=json.loads((admission/"manifest.json").read_bytes());assert hashlib.sha256((admission/"manifest.json").read_bytes()).hexdigest()=="0ae8f5704e7b105399fe6930a0a8f3c895a7affb6ca67b4482a5a56538bc0608"
robot=(admission/known["responses"][0]["body"]).read_bytes()
assert hashlib.sha256(robot).hexdigest()==known["responses"][0]["sha256"]
CAPTURE=R/"punctum-observed-facets-dev29-20261207"
def policy(status,body,headers):
 c.require(status==200 and body==robot and headers.get("content-type",[""])[0].split(";")[0].strip().lower()=="text/plain" and not headers.get("retry-after"),"fresh robots unavailable or changed")
 text=body.decode("utf-8-sig");a=Protego.parse(text);b=RobotsPolicy.parse(text,c.TOKEN)
 c.require(all(a.can_fetch(u,c.TOKEN) and b.can_fetch(u) for u in PAGES),"robots denied/disagreement")
 delay=max(8.,float(a.crawl_delay(c.TOKEN) or 0));c.require(delay<=15,"pacing cap")
 return delay
@contextmanager
def scope():
 with patch.multiple(c,BASE=BASE,ROBOTS=ROBOTS,PAGES=PAGES,MAX_BODY=2*1024**2,MAX_TOTAL=7*1024**2,MAX_SECONDS=100,INTERVAL=8.,policy=policy):
  yield
def replay(out):
 from experiments import govuk_p2_pilot as review
 from experiments.scrapy_public_reference import extraction
 from scrapy.http import HtmlResponse
 from urllib.parse import urljoin
 from url_resolution import normalize_retrieval_url
 from experiments.usgs_content_review import review as content_review
 with scope():records=c.load(CAPTURE)
 m=json.loads((CAPTURE/"manifest.json").read_bytes())
 corpus={u:Response(status,b,{k:", ".join(v) for k,v in h.items()},header_lines={k:tuple(v) for k,v in h.items()}) for u,(status,b,h) in records.items()}
 source_url=BASE+"/";old=known["responses"][1];b=(admission/old["body"]).read_bytes()
 assert hashlib.sha256(b).hexdigest()==old["sha256"] and old["url"]==source_url and old["status"]==200
 h={k:tuple(v) for k,v in old["headers"].items()};corpus[source_url]=Response(200,b,{k:", ".join(v) for k,v in h.items()},header_lines=h)
 pages=(source_url,*PAGES)
 with patch.multiple(review,SEED=BASE+"/",ROBOTS=ROBOTS,URLS=pages,load=lambda _:(m,corpus,set())):
  review.replay(CAPTURE,out)
 summary=json.loads((out/"summary.json").read_bytes())
 tasks,edges,attempts=projection(out/"crawl.sqlite")
 content=content_review(corpus,pages,out/"crawl.sqlite")
 result=[]
 for u in pages:
  doc=html.fromstring(corpus[u].body,parser=html.HTMLParser(encoding="utf-8",no_network=True))
  hrefs=[urljoin(u,x) for x in doc.xpath('//main//li//a[@href]/@href')]
  def product(v):
   q=urlsplit(v)
   return q.scheme=="https" and q.netloc=="punctumbooks.com" and q.path.startswith("/catalog/") and not q.query and not q.fragment
  a=Counter(v for v in hrefs if product(v))
  native=Counter(e[5] for e in edges if e[0]=="page" and e[1]==u and e[3]=="link" and product(e[5]))
  # Compare source product identities independently with Scrapy and durable edges.
  _,ref=extraction(HtmlResponse(url=u,status=200,body=corpus[u].body,headers=dict(corpus[u].header_lines)))
  independent=Counter(v for v in ref["links"] if product(v))
  assert a==native==independent,(u,len(a),len(native),len(independent))
  digest=hashlib.sha256("\n".join(sorted(urlsplit(v).path for v in a)).encode()).hexdigest()
  state=next(row for row in witness["observations"] if row["url"]==u)
  pressed=[" ".join(x.text_content().split()) for x in doc.xpath('//button[@aria-pressed="true"]')]
  result.append({"url":u,"products":len(a),"product_occurrences":sum(a.values()),"source_identity_sha256":digest,"ui_witness_count":state["count"],"ui_witness_same_set":digest==state["identity_sha256"],"source_pressed":pressed,"metadata":{ "title":len(doc.xpath("//title")),"h1":len(doc.xpath("//h1")),"canonical":[x.get("href") for x in doc.xpath('//link[@rel="canonical"]')]}})
 receipt={"engine":"0.6.0-dev.29","source_manifest":hashlib.sha256((admission/"manifest.json").read_bytes()).hexdigest(),"facet_manifest":hashlib.sha256((CAPTURE/"manifest.json").read_bytes()).hexdigest(),"ui_witness_sha256":hashlib.sha256(w.read_bytes()).hexdigest(),"pages":result,"links":summary["links"],"direct_differences":summary["direct_differences"],"stored_differences":summary["stored_differences"],"content_checks":content["summary"]["content_checks"],"markup_checks":content["summary"]["markup_checks"],"network_replay":0,"scope":"real publisher: actual UI-emitted distinct URLs, direct HTML replay, two capture batches; no complete site inventory"}
 raw=json.dumps(receipt,sort_keys=True,indent=2,ensure_ascii=True).encode();(out/"acceptance.json").write_bytes(raw)
 print("FACET_REVIEW",json.dumps(receipt,ensure_ascii=True),flush=True);print("RECEIPT_SHA256",hashlib.sha256(raw).hexdigest(),flush=True)
 assert summary["direct_differences"]==summary["stored_differences"]==0 and summary["links"]["equal_pages"]==len(pages),"metadata/link discrepancy"
 assert all(x["different"]==0 and x["unavailable"]==0 for x in content["summary"]["content_checks"].values()),"content discrepancy"
 assert all(x["different"]==0 and x["unavailable"]==0 for x in content["summary"]["markup_checks"].values()),"markup discrepancy"
if __name__=="__main__":
 replay(args.output.resolve())
