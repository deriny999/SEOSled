"""Bounded declared React assets for offline browser replay; no discovery.

Only an explicitly checksummed source capture can define this fixed scope.
The live phase requests fresh robots and declared typed static assets, never
HTML pages. Rejected headers and partial bodies remain incomplete observations.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import time

from crawler import Response
from experiments import react_docs_pilot as source
from experiments.kubernetes_html_clusters import atomic

AGENT = source.collector.AGENT
TOKEN = source.collector.TOKEN
INTERVAL = 5.0
MAX_ASSETS = 32
MAX_BODY = 2 * 1024**2
MAX_TOTAL = 32 * 1024**2
MAX_SECONDS = 600
TIMEOUT = 12
MAX_MANIFEST = 2 * 1024**2
HEADERS = (*source.HEADERS, "content-length")
MIME = {
    "robots": {"text/plain"},
    "script": {"text/javascript", "application/javascript", "application/x-javascript"},
    "stylesheet": {"text/css"},
    "font": {"font/woff", "font/woff2", "application/font-woff",
             "font/ttf", "font/otf"},
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return sha256(value).hexdigest()


def encoded(value):
    return json.dumps(value, indent=2, ensure_ascii=True).encode("utf-8")


def bounded(path, limit):
    require(path.stat().st_size <= limit, "input file bound")
    return path.read_bytes()


def sealed_source(root, expected):
    require(isinstance(expected, str) and re.fullmatch(r"[0-9a-f]{64}", expected),
            "explicit source SHA-256 required")
    path = Path(root) / "manifest.json"
    raw = bounded(path, MAX_MANIFEST)
    require(digest(raw) == expected, "source manifest checksum")
    _, corpus = source.load(Path(root))
    require(path.read_bytes() == raw, "source manifest changed")
    assets = source.dependency_inventory(corpus)["eligible"]
    require(0 < len(assets) <= MAX_ASSETS
            and all(source.asset_kind(u) == kind and kind in MIME for u, kind in assets.items()),
            "declared typed asset scope")
    return corpus, tuple(source.PAGES), dict(sorted(assets.items()))


def scope(expected, pages, assets):
    return {
        "schema": "react-docs-assets-v1", "source_manifest_sha256": expected,
        "agent": AGENT, "pages": list(pages), "assets": assets,
        "request_limit": len(assets) + 1, "max_assets": MAX_ASSETS,
        "minimum_interval": INTERVAL, "timeout": TIMEOUT,
        "max_body": MAX_BODY, "max_total": MAX_TOTAL, "max_seconds": MAX_SECONDS,
    }


def valid_headers(kind, status, headers):
    require(kind in MIME and status == 200, "unaccepted HTTP status or kind")
    require(isinstance(headers, dict) and not set(headers) - set(HEADERS)
            and all(isinstance(v, list) and v and all(isinstance(s, str) for s in v)
                    for v in headers.values()), "header receipt")
    require(not headers.get("retry-after"), "retry-after")
    encoding = headers.get("content-encoding", ["identity"])
    require(len(encoding) == 1 and encoding[0].strip().lower() == "identity",
            "unexpected encoding")
    types = headers.get("content-type", [])
    require(len(types) == 1 and types[0].split(";", 1)[0].strip().lower() in MIME[kind],
            "unexpected asset MIME")
    if "content-length" in headers:
        values = headers["content-length"]
        require(len(values) == 1 and values[0].isascii() and values[0].isdigit()
                and int(values[0]) <= MAX_BODY, "declared body bound")


def robots(body, urls):
    from protego import Protego
    from robots_rfc9309 import RobotsPolicy

    text = body.decode("utf-8-sig", errors="strict")
    require(re.search(r"(?im)^\s*user-agent\s*:", text)
            and not re.search(r"(?im)^\s*request-rate\s*:", text)
            and not text.lstrip().lower().startswith(("<html", "<!doctype html")),
            "unexpected robots policy")
    independent, native = Protego.parse(text), RobotsPolicy.parse(text, TOKEN)
    require(all(independent.can_fetch(u, TOKEN) and native.can_fetch(u) for u in urls),
            "robots denial or disagreement")
    delay = max(INTERVAL, float(independent.crawl_delay(TOKEN) or 0))
    require(math.isfinite(delay) and delay * (len(urls) - len(source.PAGES)) < MAX_SECONDS,
            "robots pacing exceeds budget")
    return delay


def capture(source_root, out, expected_source_sha):
    import httpx

    _, pages, assets = sealed_source(source_root, expected_source_sha)
    plan_raw = encoded(scope(expected_source_sha, pages, assets))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / "bodies").mkdir()
    with (out / "scope.json").open("xb") as stream:
        stream.write(plan_raw)
        stream.flush()
        os.fsync(stream.fileno())
    path = out / "manifest.json"
    manifest = {
        "source_manifest_sha256": expected_source_sha, "scope_sha256": digest(plan_raw),
        "agent": AGENT, "pages": list(pages), "assets": assets,
        "attempts": [], "attempt_started": [], "responses": [],
        "complete": False, "halt": None,
    }
    atomic(path, manifest)
    total, last, delay = 0, None, INTERVAL
    started = time.monotonic()
    try:
        with httpx.Client(timeout=TIMEOUT, trust_env=False, follow_redirects=False,
                          headers={"User-Agent": AGENT, "Accept-Encoding": "identity"}) as client:
            for url, kind in [(source.ROBOTS, "robots"), *assets.items()]:
                require((out / "scope.json").read_bytes() == plan_raw, "scope changed")
                if last is not None:
                    time.sleep(max(0, last + delay - time.monotonic()))
                elapsed = time.monotonic() - started
                require(elapsed < MAX_SECONDS, "collection time budget")
                manifest["attempts"].append(url)
                manifest["attempt_started"].append(elapsed)
                atomic(path, manifest)
                client.cookies.clear()
                try:
                    with client.stream("GET", url, timeout=min(TIMEOUT, MAX_SECONDS-elapsed)) as response:
                        row = {
                            "url": url, "response_url": str(response.url), "kind": kind,
                            "status": response.status_code,
                            "headers": {k: response.headers.get_list(k) for k in HEADERS if k in response.headers},
                            "body": None, "bytes": 0, "sha256": None, "body_complete": False,
                            "finished": None,
                        }
                        manifest["responses"].append(row)
                        atomic(path, manifest)
                        body = bytearray()
                        try:
                            require(str(response.url) == url, "response address mismatch")
                            valid_headers(kind, row["status"], row["headers"])
                            for chunk in response.iter_bytes():
                                require(len(body)+len(chunk) <= MAX_BODY
                                        and total+len(body)+len(chunk) <= MAX_TOTAL
                                        and time.monotonic()-started < MAX_SECONDS, "body/time budget")
                                body.extend(chunk)
                            length = row["headers"].get("content-length")
                            require(length is None or int(length[0]) == len(body), "body length")
                            row["body_complete"] = True
                        finally:
                            if body or row["body_complete"]:
                                name = f"bodies/{len(manifest['responses'])-1:03d}.body"
                                with (out / name).open("xb") as stream:
                                    stream.write(body)
                                    stream.flush()
                                    os.fsync(stream.fileno())
                                row.update(body=name, bytes=len(body), sha256=digest(body))
                                total += len(body)
                            row["finished"] = time.monotonic() - started
                            atomic(path, manifest)
                        if kind == "robots":
                            delay = robots(bytes(body), [*pages, *assets])
                finally:
                    last = time.monotonic()
            manifest["complete"] = True
    except Exception as exc:
        manifest["halt"] = type(exc).__name__ + ": " + str(exc)[:180]
    finally:
        manifest.update(bytes=total, interval=delay, seconds=time.monotonic()-started)
        atomic(path, manifest)
    print(json.dumps({
        "attempts": len(manifest["attempts"]), "responses": len(manifest["responses"]),
        "assets": len(assets), "complete": manifest["complete"], "halt": manifest["halt"],
        "bytes": total, "seconds": round(manifest["seconds"], 3),
        "manifest_sha256": digest(path.read_bytes()),
    }), flush=True)
    require(manifest["complete"], "asset capture incomplete: " + str(manifest["halt"]))


def load(source_root, assets_root, expected_source_sha, expected_assets_sha):
    """Return original pages, fresh robots and exact typed asset Responses."""
    corpus, pages, assets = sealed_source(source_root, expected_source_sha)
    assets_root = Path(assets_root)
    raw = bounded(assets_root / "manifest.json", MAX_MANIFEST)
    require(isinstance(expected_assets_sha, str)
            and digest(raw) == expected_assets_sha, "asset manifest checksum")
    manifest = json.loads(raw)
    plan_raw = bounded(assets_root / "scope.json", MAX_MANIFEST)
    require(json.loads(plan_raw) == scope(expected_source_sha, pages, assets)
            and manifest["scope_sha256"] == digest(plan_raw)
            and manifest["source_manifest_sha256"] == expected_source_sha, "asset scope binding")
    urls = [source.ROBOTS, *assets]
    require(manifest["complete"] is True and manifest["halt"] is None
            and manifest["agent"] == AGENT and manifest["pages"] == list(pages)
            and manifest["assets"] == assets and manifest["attempts"] == urls
            and [r["url"] for r in manifest["responses"]] == urls
            and len(manifest["attempt_started"]) == len(urls), "asset capture history")
    require(0 <= manifest["seconds"] <= MAX_SECONDS, "elapsed budget")
    captured, total = {}, 0
    for index, row in enumerate(manifest["responses"]):
        url = urls[index]
        kind = "robots" if index == 0 else assets[url]
        require(row["kind"] == kind and row["response_url"] == url
                and row["body_complete"] is True
                and row["body"] == f"bodies/{index:03d}.body", "asset response identity/type")
        valid_headers(kind, row["status"], row["headers"])
        body_path = (assets_root / row["body"]).resolve()
        require(body_path.parent == (assets_root / "bodies").resolve(), "body location")
        body = bounded(body_path, MAX_BODY)
        require(len(body) == row["bytes"] and digest(body) == row["sha256"], "asset body receipt")
        length = row["headers"].get("content-length")
        require(length is None or int(length[0]) == len(body), "body length receipt")
        total += len(body)
        headers = {k: tuple(v) for k, v in row["headers"].items()}
        captured[url] = Response(200, body, {k: ", ".join(v) for k, v in headers.items()},
                                 header_lines=headers)
        begin, end = manifest["attempt_started"][index], row["finished"]
        require(type(begin) in (int, float) and type(end) in (int, float)
                and 0 <= begin <= end <= manifest["seconds"], "response timing receipt")
        if index:
            require(begin - manifest["responses"][index-1]["finished"] >= manifest["interval"],
                    "request spacing receipt")
    require(total == manifest["bytes"] and total <= MAX_TOTAL, "asset total bytes")
    required_delay = robots(captured[source.ROBOTS].body, [*pages, *assets])
    require(math.isfinite(manifest["interval"]) and manifest["interval"] >= required_delay,
            "robots pacing receipt")
    records = {u: corpus[u] for u in pages}
    records.update(captured)
    return records, pages, assets


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        parser.error("capture requires explicit --live")
    capture(args.source, args.root, args.source_sha256)
