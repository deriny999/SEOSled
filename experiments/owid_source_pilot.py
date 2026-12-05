"""Read-only independent comparison of a sealed three-page OWID pilot."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Response
from robots_rfc9309 import RobotsPolicy
from experiments.kubernetes_sitemap_hreflang import TOKEN

BASE = "https://ourworldindata.org"
ROBOTS = BASE + "/robots.txt"
PAGES = tuple(BASE + path for path in ("/grapher/population-unwpp", "/grapher/child-mortality", "/co2-and-greenhouse-gas-emissions"))
MAX_BODY = 2 * 1024**2

def load(root):
    from protego import Protego
    raw = (root / "manifest.json").read_bytes()
    if len(raw) > 65536:
        raise ValueError("manifest bound")
    m = json.loads(raw)
    if m["halt"] is not None or tuple(r["url"] for r in m["requests"]) != (ROBOTS, *PAGES):
        raise ValueError("capture scope")
    corpus = {}
    for i, r in enumerate(m["requests"], 1):
        expected_name = f"{i:02d}.body"
        p = (root / r["body"]).resolve()
        if r["body"] != expected_name or p.parent != root.resolve() or p.stat().st_size > MAX_BODY:
            raise ValueError("body path or bound")
        b = p.read_bytes()
        if len(b) != r["bytes"] or hashlib.sha256(b).hexdigest() != r["sha256"] or r["status"] != 200:
            raise ValueError("body receipt")
        h = {k: tuple(v) for k,v in r["headers"].items()}
        mime = h.get("content-type", ("",))[0].split(";")[0].strip().lower()
        if h.get("retry-after") or h.get("content-encoding", ("identity",)) != ("identity",) or mime != ("text/plain" if i == 1 else "text/html"):
            raise ValueError("response policy")
        corpus[r["url"]] = Response(200, b, {k:", ".join(v) for k,v in h.items()}, header_lines=h)
    rt = corpus[ROBOTS].body.decode("utf-8-sig")
    a, b = Protego.parse(rt), RobotsPolicy.parse(rt, TOKEN)
    delay = max(5.0, float(a.crawl_delay(TOKEN) or 0))
    if not 5 <= m["robots"]["delay"] <= 10 or m["robots"]["delay"] < delay or not all(a.can_fetch(u,TOKEN) and b.can_fetch(u) for u in PAGES):
        raise ValueError("robots scope")
    return m, corpus, set()

def dependency_inventory(corpus):
    from lxml import html
    rows = {}
    for u in PAGES:
        doc = html.fromstring(corpus[u].body, parser=html.HTMLParser(encoding="utf-8", no_network=True))
        declarations = []
        for node in doc.xpath("//script[@src] | //link[@href]"):
            rel = node.get("rel","").lower().split()
            if node.tag == "script":
                kind, raw = "script", node.get("src")
            elif set(rel) & {"stylesheet","modulepreload","preload","icon"}:
                kind, raw = ("+".join(rel), node.get("as","")), node.get("href")
                kind = ":".join(kind)
            else:
                continue
            target = urljoin(u, raw)
            declarations.append((kind,target,urlsplit(target).netloc==urlsplit(BASE).netloc))
        rows[u] = {"declared":len(declarations),"same_origin":sum(x[2] for x in declarations),
                   "cross_origin":sum(not x[2] for x in declarations),
                   "script_sources":sum(x[0]=="script" for x in declarations),
                   "external_hosts":sorted({urlsplit(x[1]).netloc for x in declarations if not x[2]}),
                   "render_claim": "not_tested"}
    return rows

def replay(root, out):
    from experiments import govuk_p2_pilot as pilot
    m, corpus, blocked = load(root)
    # The established GOV.UK independent Scrapy/List replay is reused only with
    # this checked immutable in-memory scope; no live fetch is available.
    with patch.multiple(pilot,SEED=BASE+"/",ROBOTS=ROBOTS,URLS=PAGES,
                        TOKEN=TOKEN,load=lambda source:(m,corpus,blocked)):
        pilot.replay(root,out)
    (out/"dependency-inventory.json").write_text(json.dumps(dependency_inventory(corpus),indent=2),encoding="utf-8")

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    replay(args.root,args.output)
