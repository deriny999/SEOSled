"""Three-page React documentation source pilot and declared dependency inventory.

Collection is a fixed opt-in HTML/robots scope. Dependency eligibility is an
offline inventory decision, not permission to fetch assets or a browser claim.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Response
from experiments import next_intl_http_link as collector
from experiments.usgs_products26 import acceptance

BASE = "https://react.dev"
ROBOTS = BASE + "/robots.txt"
PAGES = tuple(BASE + path for path in (
    "/learn/your-first-component", "/reference/react/useState",
    "/reference/react-dom/components/common",
))
MAX_TOTAL = 8 * 1024**2
MAX_SECONDS = 120
HEADERS = (*collector.HEADERS, "content-security-policy",
           "content-security-policy-report-only")
EXTENSIONS = {"script": {".js", ".mjs"}, "stylesheet": {".css"},
              "font": {".woff", ".woff2", ".ttf", ".otf"}}


def encoded(value):
    return json.dumps(value, indent=2, ensure_ascii=True).encode("utf-8")


def scoped():
    return patch.multiple(collector, BASE=BASE, ROBOTS=ROBOTS, PAGES=PAGES,
                          MAX_TOTAL=MAX_TOTAL, MAX_SECONDS=MAX_SECONDS, HEADERS=HEADERS)


def capture(root):
    with scoped():
        collector.capture(root)


def load(root):
    with scoped():
        records = collector.load(root)
    manifest = json.loads((root / "manifest.json").read_bytes())
    if not 0 <= manifest["seconds"] <= MAX_SECONDS:
        raise ValueError("capture elapsed budget")
    corpus = {url: Response(status, body, {k: ", ".join(v) for k, v in headers.items()},
                            header_lines={k: tuple(v) for k, v in headers.items()})
              for url, (status, body, headers) in records.items()}
    return manifest, corpus


def asset_kind(url):
    """Keep exact encoded bracket identities; reject every other percent escape."""
    if (not isinstance(url, str) or any(ord(c) <= 32 for c in url)
            or any(c in url for c in ("\\", "?", "#"))):
        return None
    try:
        parsed = urlsplit(url)
    except (ValueError, TypeError):
        return None
    if (parsed.scheme != "https" or parsed.netloc != "react.dev"
            or parsed.query or parsed.fragment
            or any(part in (".", "..") for part in parsed.path.split("/"))
            or not re.fullmatch(r"/_next/static/(?:[A-Za-z0-9_./-]|%5[BbDd])+", parsed.path)):
        return None
    suffix = Path(parsed.path).suffix.lower()
    return next((kind for kind, extensions in EXTENSIONS.items() if suffix in extensions), None)


def dependency_inventory(corpus):
    """Return page declarations, eligible exact URL -> resource type, exclusions.

    Every HTML script/src, link/href and frame/src occurrence is retained.
    Inline scripts/srcdoc counts are separate; dynamic dependencies are unknown.
    """
    from lxml import html

    rows = {}
    eligible = set()
    exclusions = Counter()
    for page in PAGES:
        body = corpus[page].body
        body.decode("utf-8", errors="strict")
        doc = html.fromstring(body, parser=html.HTMLParser(encoding="utf-8", no_network=True))
        if doc.xpath("//base[@href]"):
            raise ValueError("unexpected document base")
        declarations = []
        for node in doc.xpath("//script[@src] | //link[@href] | //iframe[@src] | //frame[@src]"):
            tag = node.tag
            attribute = "href" if tag == "link" else "src"
            raw = node.get(attribute)
            rel = node.get("rel", "").lower().split()
            as_type = node.get("as", "").strip().lower()
            media_type = node.get("type", "").split(";", 1)[0].strip().lower()
            if tag == "script":
                kind = ("script" if media_type in ("", "module", "text/javascript",
                         "application/javascript", "application/x-javascript") else "data_script")
            elif tag in ("iframe", "frame"):
                kind = "frame"
            else:
                kind = ("stylesheet" if "stylesheet" in rel else "script" if "modulepreload" in rel
                        else {"script": "script", "style": "stylesheet", "font": "font"}.get(as_type)
                        if "preload" in rel else None)
            target = target_origin = None
            same_origin = False
            reason = None
            if not raw or raw != raw.strip() or any(ord(c) < 32 for c in raw) or "\\" in raw:
                reason = "ambiguous_url"
            else:
                try:
                    target = urljoin(page, raw)
                    parsed = urlsplit(target)
                    target_origin = (parsed.scheme + "://" + parsed.netloc
                                     if parsed.scheme and parsed.netloc else None)
                    same_origin = parsed.scheme == "https" and parsed.netloc == "react.dev"
                except ValueError:
                    reason = "invalid_url"
            if reason is None:
                if not same_origin:
                    reason = "outside_origin"
                elif kind not in EXTENSIONS:
                    reason = "unsupported_declaration"
                elif parsed.query or parsed.fragment:
                    reason = "query_or_fragment"
                elif asset_kind(target) is None:
                    reason = "outside_static_asset_scope"
                elif asset_kind(target) != kind:
                    reason = "type_extension_mismatch"
            if reason is None:
                eligible.add((target, kind))
            else:
                exclusions[reason] += 1
            declarations.append({
                "tag": tag, "attribute": attribute, "raw": raw, "url": target,
                "origin": target_origin, "resource_type": kind, "rel": rel,
                "as": as_type, "media_type": media_type, "same_origin": same_origin,
                "eligible": reason is None, "excluded_reason": reason,
            })
        rows[page] = {
            "body_sha256": sha256(body).hexdigest(), "declarations": declarations,
            "declared_occurrences": len(declarations),
            "inline_scripts": len(doc.xpath("//script[not(@src)]")),
            "srcdoc_frames": len(doc.xpath("//iframe[@srcdoc]")),
            "eligible_occurrences": sum(d["eligible"] for d in declarations),
            "render_claim": "not_tested",
        }
    return {
        "pages": rows, "declared_occurrences": sum(r["declared_occurrences"] for r in rows.values()),
        "eligible": dict(sorted(eligible)),
        "excluded_by_reason": dict(sorted(exclusions.items())),
        "assets_fetched": 0, "network_requests": 0, "render_claim": "not_tested",
    }


def replay(root, out):
    from experiments import govuk_p2_pilot as pilot

    manifest, corpus = load(root)
    with patch.multiple(pilot, SEED=BASE + "/", ROBOTS=ROBOTS, URLS=PAGES,
                        load=lambda source: (manifest, corpus, set())):
        pilot.replay(root, out)
    summary = json.loads((out / "summary.json").read_bytes())
    manifest_sha = sha256((root / "manifest.json").read_bytes()).hexdigest()
    acceptance(summary, len(PAGES), manifest_sha)
    inventory = dependency_inventory(corpus)
    inventory_raw = encoded(inventory)
    (out / "dependency-inventory.json").write_bytes(inventory_raw)
    receipt = {
        "accepted": True, "manifest_sha256": manifest_sha,
        "summary_sha256": sha256((out / "summary.json").read_bytes()).hexdigest(),
        "dependency_inventory_sha256": sha256(inventory_raw).hexdigest(),
        "html": len(PAGES), "metadata_family_checks_per_mode": len(PAGES) * 7,
        "applicable_field_checks_per_mode": len(PAGES) * 8,
        "internal_anchor_occurrences": summary["links"]["native"],
        "eligible_unique_dependencies": len(inventory["eligible"]),
        "assets_fetched": 0, "network_replay": 0, "render_claim": "not_tested",
    }
    (out / "acceptance.json").write_bytes(encoded(receipt))
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("capture", "replay"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.mode == "capture":
        if not args.live or args.output:
            parser.error("capture requires --live and no --output")
        capture(args.root)
    else:
        if args.live or args.output is None:
            parser.error("offline replay requires --output and no --live")
        replay(args.root, args.output)
