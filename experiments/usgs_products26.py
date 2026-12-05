"""Frozen, bounded USGS product extension and strict offline acceptance.

The 26 URLs come only from the accepted six-page pilot. This experiment does
not expand discovery, fetch query URLs, or claim representative commerce.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawler import Response
from experiments import usgs_catalog_pilot as pilot
from experiments import next_intl_http_link as collector

PILOT_SHA = "686b8c21a4db69478101298f867b0406f8e99fca271799427cfd41938ae422c8"
CANDIDATE_SHA = "17c9af2ddda7e7a7efe10af292fa64262eaacd25922820f79702ab5eedd5849c"
COUNT = 26
MAX_TOTAL = 64 * 1024**2
MAX_SECONDS = 600
FAMILIES = ("titles", "descriptions", "h1", "meta_robots", "x_robots_tag",
            "html_canonicals", "http_canonicals")
FIELDS = ("http_status", "title_first", "description_first", "h1_first",
          "html_canonical_first", "http_canonical_first", "meta_robots_first",
          "x_robots_first")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, indent=2, ensure_ascii=True).encode("utf-8")


def acceptance(summary, count, manifest_sha):
    """Fail on disagreement, unavailable evidence, or incomplete population."""
    require(summary["manifest_sha256"] == manifest_sha, "summary manifest binding")
    for key in ("requested", "html", "saved", "saved_html"):
        require(summary[key] == count, "acceptance population: " + key)
    require(summary["blocked"] == 0 and summary["statuses"] == {"200": count},
            "acceptance observed statuses")
    require(summary["fixture_attempts"] == count + 1
            and summary["network_replay"] == 0 and summary["stop"] is None,
            "acceptance request ledger")
    require(summary["integrity"] == "ok" and summary["foreign_key_errors"] == 0,
            "acceptance integrity")
    matched = {"match": count, "different": 0, "unavailable": 0, "not_applicable": 0}
    not_applicable = {"match": 0, "different": 0, "unavailable": 0,
                      "not_applicable": count}
    expected_fields = {field: matched for field in FIELDS}
    expected_fields["redirect_target"] = not_applicable
    expected_families = {field + ":match": count for field in FAMILIES}
    for mode in ("direct", "stored"):
        require(summary[mode + "_differences"] == 0, "acceptance differences: " + mode)
        require(summary[mode + "_fields"] == expected_fields,
                "acceptance fields: " + mode)
        require(summary[mode + "_families"] == expected_families,
                "acceptance families: " + mode)
    links = summary["links"]
    require(links["equal_pages"] == count and links["native"] == links["reference"]
            and isinstance(links["native"], int) and links["native"] >= 0,
            "acceptance links")


def make_plan(candidates, candidate_text=None):
    return {
        "schema": "usgs-products26-v1",
        "pilot_manifest_sha256": PILOT_SHA,
        "candidate_inventory_sha256": CANDIDATE_SHA,
        "candidate_inventory": candidates,
        "candidate_inventory_text": (encoded(candidates).decode("utf-8")
                                     if candidate_text is None else candidate_text),
        "pages": candidates["allowed"],
        "agent": collector.AGENT,
        "request_limit": COUNT + 1,
        "minimum_interval": collector.INTERVAL,
        "max_body": collector.MAX_BODY,
        "max_total": MAX_TOTAL,
        "max_seconds": MAX_SECONDS,
    }


def validate_plan(plan):
    candidates = plan["candidate_inventory"]
    candidate_text = plan["candidate_inventory_text"]
    require(sha256(candidate_text.encode("utf-8")).hexdigest() == CANDIDATE_SHA
            and json.loads(candidate_text) == candidates, "candidate inventory binding")
    pages = candidates["allowed"]
    require(candidates == {"allowed": pages, "blocked": [], "discovered": COUNT,
                           "native_matches": True, "live_requests": 0},
            "candidate inventory contract")
    require(pages == sorted(set(pages)) and len(pages) == COUNT
            and all(pilot.product_url(url) for url in pages)
            and not set(pages).intersection(pilot.PAGES), "fixed product scope")
    require(plan == make_plan(candidates, candidate_text), "plan contract")
    return tuple(pages)


def prepare(pilot_root, review_root, destination):
    require(sha256((pilot_root / "manifest.json").read_bytes()).hexdigest() == PILOT_SHA,
            "pilot manifest binding")
    _, corpus = pilot.load(pilot_root)
    candidates_raw = (review_root / "candidate-inventory.json").read_bytes()
    require(sha256(candidates_raw).hexdigest() == CANDIDATE_SHA,
            "candidate receipt binding")
    candidates = json.loads(candidates_raw)
    acceptance(json.loads((review_root / "summary.json").read_bytes()),
               len(pilot.PAGES), PILOT_SHA)
    rebuilt = pilot.candidate_inventory(corpus, pilot.inventory(corpus),
                                        review_root / "crawl.sqlite")
    require(rebuilt == candidates, "independent/native discovery binding")
    plan = make_plan(candidates, candidates_raw.decode("utf-8"))
    validate_plan(plan)
    with destination.open("xb") as stream:
        stream.write(encoded(plan))
    print(json.dumps({"prepared": COUNT, "live_requests": 0,
                      "plan_sha256": sha256(encoded(plan)).hexdigest()}), flush=True)


@contextmanager
def scoped(pages):
    with patch.multiple(collector, BASE=pilot.BASE, ROBOTS=pilot.ROBOTS,
                        PAGES=pages, MAX_TOTAL=MAX_TOTAL, MAX_SECONDS=MAX_SECONDS):
        yield


def capture(plan_path, out):
    plan_raw = plan_path.read_bytes()
    pages = validate_plan(json.loads(plan_raw))
    plan_sha = sha256(plan_raw).hexdigest()
    original_atomic = collector.atomic

    def bound_atomic(path, value):
        # The fixed plan is persisted before the first actual attempt.
        scope = out / "scope.json"
        if not scope.exists():
            with scope.open("xb") as stream:
                stream.write(plan_raw)
        require(scope.read_bytes() == plan_raw, "capture scope changed")
        original_atomic(path, dict(value, scope_sha256=plan_sha,
                                   pilot_manifest_sha256=PILOT_SHA,
                                   candidate_inventory_sha256=CANDIDATE_SHA))

    with scoped(pages), patch.object(collector, "atomic", bound_atomic):
        collector.capture(out)


def load(root):
    plan_raw = (root / "scope.json").read_bytes()
    pages = validate_plan(json.loads(plan_raw))
    manifest = json.loads((root / "manifest.json").read_bytes())
    require(manifest["scope_sha256"] == sha256(plan_raw).hexdigest()
            and manifest["pilot_manifest_sha256"] == PILOT_SHA
            and manifest["candidate_inventory_sha256"] == CANDIDATE_SHA,
            "capture scope binding")
    with scoped(pages):
        records = collector.load(root)
    require(0 <= manifest["seconds"] <= MAX_SECONDS, "capture elapsed budget")
    corpus = {url: Response(status, body, {k: ", ".join(v) for k, v in headers.items()},
                            header_lines={k: tuple(v) for k, v in headers.items()})
              for url, (status, body, headers) in records.items()}
    return manifest, corpus, pages


def replay(root, out):
    from experiments import govuk_p2_pilot as review
    manifest, corpus, pages = load(root)
    with patch.multiple(review, SEED=pilot.BASE + "/", ROBOTS=pilot.ROBOTS, URLS=pages,
                        load=lambda source: (manifest, corpus, set())):
        review.replay(root, out)
    summary = json.loads((out / "summary.json").read_bytes())
    manifest_sha = sha256((root / "manifest.json").read_bytes()).hexdigest()
    acceptance(summary, len(pages), manifest_sha)
    from experiments.usgs_content_review import review as content_review
    content = content_review(corpus, pages, out / "crawl.sqlite")
    for fields in ("content_checks", "markup_checks"):
        require(all(value == {"match": len(pages), "different": 0, "unavailable": 0}
                    for value in content["summary"][fields].values()),
                "content acceptance incomplete: " + fields)
    content_raw = encoded(content)
    (out / "content-review.json").write_bytes(content_raw)
    with patch.object(pilot, "PAGES", pages):
        rows = pilot.inventory(corpus)
    (out / "catalog-inventory.json").write_bytes(encoded(rows))
    receipt = {"accepted": True, "scope_sha256": manifest["scope_sha256"],
               "manifest_sha256": manifest_sha, "pilot_manifest_sha256": PILOT_SHA,
               "candidate_inventory_sha256": CANDIDATE_SHA,
               "summary_sha256": sha256((out / "summary.json").read_bytes()).hexdigest(),
               "content_review_sha256": sha256(content_raw).hexdigest(),
               "content_field_checks": len(pages) * 6,
               "markup_family_checks": len(pages) * 3,
               "markup_absence_only": content["summary"]["absence_only"],
               "html": len(pages), "metadata_family_checks_per_mode": len(pages) * 7,
               "applicable_field_checks_per_mode": len(pages) * 8,
               "internal_anchor_occurrences": summary["links"]["native"],
               "network_replay": 0, "render_claim": "not_tested"}
    (out / "acceptance.json").write_bytes(encoded(receipt))
    print(json.dumps(receipt), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--pilot", type=Path, required=True)
    p.add_argument("--review", type=Path, required=True)
    p.add_argument("--plan", type=Path, required=True)
    p = sub.add_parser("capture")
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--live", action="store_true")
    p = sub.add_parser("replay")
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.pilot, args.review, args.plan)
    elif args.mode == "capture":
        if not args.live:
            parser.error("capture requires explicit --live")
        capture(args.plan, args.root)
    else:
        replay(args.root, args.output)


if __name__ == "__main__":
    main()
