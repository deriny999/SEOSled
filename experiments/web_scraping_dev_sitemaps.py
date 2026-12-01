"""Bounded read-only sitemap inventory of the approved public test site.

Collect robots, seed, two declared maps and exactly one level of child maps.
Never request the URLs listed inside a urlset. Reconstruct the actual durable
Spider queue offline with a one-page budget; compare every sitemap edge and
preserved deferred URL to an independent strict XML reference.
"""
from collections import Counter
from hashlib import sha256
import argparse
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Crawl, Profile, Response
from crawl_runner import run_crawl
from crawler_cli import VERSION
from experiments.web_scraping_dev_pilot import map_reference
from lxml import etree
from protego import Protego
import httpx

SEED = "https://web-scraping.dev/"
ROBOTS = SEED + "robots.txt"
INDEX = SEED + "sitemap-index.xml"
ROOT_MAP = SEED + "sitemap.xml"
TOKEN = "SeoAuditCrawler"
AGENT = TOKEN + "/1.0-evaluation"
CHILDREN = 50
EXPECTED_PER_CHILD = 100
MAX_BODY = 2 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_SECONDS = 300
INTERVAL = 2.5
HEADERS = ("content-type", "location", "link", "x-robots-tag", "refresh")
MAP_PATH = re.compile(r"/sitemap[A-Za-z0-9_/-]{0,90}\.xml(?:\.gz)?\Z")


def digest(data):
    return sha256(data).hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2)


def same_origin(url):
    try:
        p = urlsplit(url)
        return p.scheme == "https" and p.netloc == "web-scraping.dev" and not p.fragment
    except ValueError:
        return False


def child_map(url):
    p = urlsplit(url)
    return (same_origin(url) and not p.query and url == SEED.rstrip("/") + p.path
            and bool(MAP_PATH.fullmatch(p.path)) and "//" not in p.path
            and url not in (INDEX, ROOT_MAP))


def index_children(body):
    kind, children = map_reference(body)
    if (kind != "sitemapindex" or len(children) != CHILDREN
            or len(set(children)) != CHILDREN or not all(child_map(u) for u in children)):
        raise ValueError("unexpected child-map inventory; do not expand")
    return children


def collect(root):
    root.mkdir(parents=True, exist_ok=False)
    (root / "bodies").mkdir()
    started = time.monotonic()
    deadline = started + MAX_SECONDS
    previous = None
    interval = INTERVAL
    total = 0
    manifest = {"seed": SEED, "responses": [], "children": [], "halt": None}
    allowed = {ROBOTS, SEED, INDEX, ROOT_MAP}
    with httpx.Client(follow_redirects=False, trust_env=False, timeout=8,
                      headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}) as client:
        def get(url, kind):
            nonlocal previous, total
            if url not in allowed or not same_origin(url):
                raise ValueError("out-of-scope request")
            if len(manifest["responses"]) >= CHILDREN + 4:
                raise ValueError("request budget")
            if previous is not None:
                time.sleep(max(0, previous + interval - time.monotonic()))
            if time.monotonic() >= deadline:
                raise TimeoutError("collection time budget")
            client.cookies.clear()
            try:
                with client.stream("GET", url) as response:
                    if str(response.url) != url or response.status_code != 200:
                        raise ValueError("unexpected HTTP response " + str(response.status_code))
                    body = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        if time.monotonic() >= deadline:
                            raise TimeoutError("collection time budget")
                        if len(body)+len(chunk)>MAX_BODY or total+len(body)+len(chunk)>MAX_TOTAL:
                            raise ValueError("body/corpus budget")
                        body.extend(chunk)
                    headers = {h: response.headers.get_list(h) for h in HEADERS if h in response.headers}
                raw = bytes(body)
                name = f"bodies/{len(manifest['responses']):03d}.body"
                (root/name).write_bytes(raw)
                manifest["responses"].append({"url":url,"kind":kind,"status":200,
                    "headers":headers,"body":name,"bytes":len(raw),"sha256":digest(raw)})
                total += len(raw)
                return raw, headers
            finally:
                previous = time.monotonic()

        try:
            body, headers = get(ROBOTS, "robots")
            if "html" in ",".join(headers.get("content-type",[])).lower():
                raise ValueError("robots not text")
            text = body.decode("utf-8-sig")
            if not re.search(r"(?im)^\s*user-agent\s*:",text) or re.search(r"(?im)^\s*request-rate\s*:",text):
                raise ValueError("unexpected robots policy")
            policy = Protego.parse(text)
            if policy.can_fetch(SEED+"robots-disallowed",TOKEN):
                raise ValueError("robots fixture changed")
            declared = {m.strip() for m in re.findall(r"(?im)^\s*sitemap\s*:\s*([^#\r\n]+)",text)}
            if declared != {INDEX, ROOT_MAP}:
                raise ValueError("unexpected declared sitemap scope")
            interval = max(INTERVAL, policy.crawl_delay(TOKEN) or 0)
            if interval > 10:
                raise ValueError("larger declared interval needs separate review")
            for url in (SEED, INDEX, ROOT_MAP):
                if not policy.can_fetch(url,TOKEN):
                    raise ValueError("robots blocked a required fixture")
            get(SEED,"page")
            index, _ = get(INDEX,"sitemap")
            children = index_children(index)
            manifest["children"] = children
            if not all(policy.can_fetch(url,TOKEN) for url in children):
                raise ValueError("robots blocked a child sitemap")
            allowed.update(children)
            get(ROOT_MAP,"sitemap")
            for url in children:
                get(url,"sitemap")
        except Exception as exc:
            manifest["halt"] = type(exc).__name__ + ": " + str(exc)[:180]
    manifest.update(completed=manifest["halt"] is None, bytes=total,
                    interval_seconds=interval, seconds=round(time.monotonic()-started,3))
    write_json(root/"manifest.json",manifest)
    print(json.dumps({"stage":"sitemap_collection","completed":manifest["completed"],"halt":manifest["halt"],
                      "responses":len(manifest["responses"]),"children":len(manifest["children"]),
                      "bytes":total,"seconds":manifest["seconds"],"interval_seconds":interval}),flush=True)
    return manifest


def load(root):
    manifest = json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    if not manifest["completed"] or manifest["seed"] != SEED:
        raise ValueError("incomplete or unexpected corpus")
    corpus = {}
    for row in manifest["responses"]:
        file = (root/row["body"]).resolve()
        if file.parent != (root/"bodies").resolve() or file.stat().st_size > MAX_BODY:
            raise ValueError("unsafe corpus body path or size")
        body = file.read_bytes()
        if len(body)!=row["bytes"] or digest(body)!=row["sha256"] or row["url"] in corpus:
            raise ValueError("invalid corpus body hash/identity")
        headers={k:tuple(v) for k,v in row["headers"].items()}
        corpus[row["url"]]=Response(row["status"],body,{k:", ".join(v) for k,v in headers.items()},
                                    header_lines=headers)
    children=index_children(corpus[INDEX].body)
    if children!=manifest["children"] or set(corpus)!={ROBOTS,SEED,INDEX,ROOT_MAP,*children}:
        raise ValueError("corpus inventory differs")
    if sum(len(r.body) for r in corpus.values())!=manifest["bytes"] or manifest["bytes"]>MAX_TOTAL:
        raise ValueError("corpus byte budget mismatch")
    policy=Protego.parse(corpus[ROBOTS].body.decode("utf-8-sig"))
    if not all(policy.can_fetch(u,TOKEN) for u in corpus if u!=ROBOTS):
        raise ValueError("corpus includes a robots-denied URL")
    return manifest,corpus,children


def strict_reference(body):
    try:
        kind, locations=map_reference(body)
        return {"state":kind,"locations":locations}
    except etree.XMLSyntaxError:
        # Diagnose, but do not admit invalid XML into the strict reference.
        trimmed=body.lstrip(b" \t\r\n")
        repair=None
        if trimmed!=body and trimmed.startswith(b"<?xml "):
            try:
                kind,locs=map_reference(trimmed)
                repair={"kind":kind,"entries":len(locs)}
            except (ValueError,etree.XMLSyntaxError,OSError,EOFError):
                pass
        return {"state":"invalid_sitemap","locations":[],"whitespace_repair_diagnostic":repair}
    except (ValueError,OSError,EOFError):
        return {"state":"reference_unavailable","locations":[]}


def replay(root,out):
    manifest,corpus,children=load(root)
    out.mkdir(parents=True,exist_ok=False)
    reference={url:strict_reference(corpus[url].body) for url in (INDEX,ROOT_MAP,*children)}
    # This public fixture uses absolute same-origin URLs. No independent
    # equality claim is made on an unexpected normalization problem.
    for r in reference.values():
        if any(not same_origin(u) for u in r["locations"]):
            raise ValueError("unexpected sitemap location identity")
    expected=Counter((url,target) for url,r in reference.items() if r["state"] in ("urlset","sitemapindex")
                     for target in r["locations"])
    expected_pages={target for url,r in reference.items() if r["state"]=="urlset" for target in r["locations"]}
    clock=[1000.0]
    calls=[]
    def fetch(claim,**kw):
        if claim.url not in corpus or (claim.kind=="page" and claim.url!=SEED):
            raise ValueError("uncaptured or forbidden replay request")
        calls.append((claim.url,clock[0],claim.kind))
        return corpus[claim.url]
    def wait(seconds):clock[0]+=seconds
    with Crawl(out/"crawl.sqlite",Profile(SEED,product_token=TOKEN,mode="spider",
               sitemap_urls=(INDEX,),probe_sitemap=False,resources=False,
               request_interval=1,max_pages=1,max_discovered=128,lease_seconds=90,max_attempts=1)) as crawl:
        result=run_crawl(crawl,fetch,max_requests=CHILDREN+10,deadline=1600,
                         wall_clock=lambda:clock[0],monotonic_clock=lambda:clock[0],wait=wait)
        snapshot=crawl.report()
        deferred={r[0] for r in crawl.db.execute("SELECT url FROM deferred_task WHERE kind='page'")}
        integrity=crawl.db.execute("PRAGMA quick_check").fetchone()[0]
        foreign_keys=len(crawl.db.execute("PRAGMA foreign_key_check").fetchall())
    tasks={t["url"]:t for t in snapshot["tasks"] if t["kind"]=="sitemap"}
    actual=Counter((e["source"],e["target"]) for e in snapshot["links"] if e["source_kind"]=="sitemap" and e["relation"]=="sitemap_entry")
    states={url:{"reference":r["state"],"native":tasks.get(url,{}).get("reason"),
                 "entries":len(r["locations"]),"whitespace_repair_diagnostic":r.get("whitespace_repair_diagnostic")}
            for url,r in reference.items()}
    state_differences=[u for u,r in states.items() if r["reference"]!=r["native"]]
    page_tasks={t["url"] for t in snapshot["tasks"] if t["kind"]=="page"}
    missing=expected_pages-deferred-page_tasks
    gaps=[b[1]-a[1] for a,b in zip(calls,calls[1:])]
    declared=Protego.parse(corpus[ROBOTS].body.decode("utf-8-sig")).crawl_delay(TOKEN)
    summary={"engine":VERSION,"scope":"actual captured XML inventory; no live target-page crawl",
      "collected_responses":len(corpus),"child_maps":len(children),
      "strict_valid_children":sum(reference[u]["state"]=="urlset" for u in children),
      "strict_invalid_children":sum(reference[u]["state"]=="invalid_sitemap" for u in children),
      "reference_unavailable":sum(r["state"]=="reference_unavailable" for r in reference.values()),
      "strict_child_page_occurrences":sum(len(reference[u]["locations"]) for u in children if reference[u]["state"]=="urlset"),
      "expected_page_occurrences_from_published_fixture":CHILDREN*EXPECTED_PER_CHILD,
      "strict_unique_page_urls":len(expected_pages),
      "whitespace_repair_diagnostic_children":sum(reference[u].get("whitespace_repair_diagnostic") is not None for u in children),
      "whitespace_repair_diagnostic_entries":sum((reference[u].get("whitespace_repair_diagnostic") or {}).get("entries",0) for u in children),
      "reference_sitemap_edges":sum(expected.values()),"native_sitemap_edges":sum(actual.values()),
      "edge_multiset_match":expected==actual,"state_disagreements":len(state_differences),
      "missing_sitemap_page_candidates":len(missing),"deferred_pages":len(deferred),"page_tasks":len(page_tasks),
      "page_fetches":sum(c[2]=="page" for c in calls),"offline_fixture_attempts":len(calls),
      "all_capture_responses_used_once":len(calls)==len(corpus) and {c[0] for c in calls}==set(corpus),
      "sqlite_quick_check":integrity,"foreign_key_errors":foreign_keys,
      "coverage":snapshot["coverage"],"complete":snapshot["complete"],"stop_reason":result.stop_reason,
      "declared_delay":declared,"min_virtual_reservation_gap":min(gaps) if gaps else None,
      "delay_enforced":all(gap>=max(1,declared or 0)-1e-8 for gap in gaps),
      "corpus_manifest_sha256":digest((root/"manifest.json").read_bytes())}
    write_json(out/"summary.json",summary)
    write_json(out/"map-states.json",states)
    print(json.dumps({"stage":"sitemap_inventory",**summary},ensure_ascii=True),flush=True)
    if (integrity!="ok" or foreign_keys or result.stop_reason or not summary["all_capture_responses_used_once"]
            or summary["page_fetches"]!=1 or page_tasks!={SEED} or snapshot["complete"]
            or snapshot["coverage"]["discovery_lost"]):
        raise RuntimeError("durable replay scope or integrity failure")
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("collect","replay"))
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--live",action="store_true")
    a=p.parse_args()
    if a.mode=="collect":
        if not a.live:p.error("explicit --live required")
        if not collect(a.root)["completed"]:raise SystemExit(2)
    else:
        if a.output is None:p.error("output required")
        replay(a.root,a.output)


if __name__=="__main__":
    main()
