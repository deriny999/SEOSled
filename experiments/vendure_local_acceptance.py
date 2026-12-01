"""Run a sealed Vendure corpus acceptance on the machine storing it.

No corpus transfer, no live acquisition, no browser/JavaScript claim. Existing
source and durable comparisons are separate processes. Raw evidence and logs
stay in a new private local output directory; only the aggregate receipt is
intended for sharing. Review discrepancies rather than hiding them.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from crawler_cli import VERSION

CASES = {
    "pilot": {
        "sha": "a848f10fa877323ee0921bae44cb4dda8748e5b4e0a688da74a7c29048b65b92",
        "pages": 54, "bytes": 9391002, "strata": None,
    },
    "scale": {
        "sha": "c1486d330170c5bdb58e54f26c127f633f777b60f4641dbf09e411e029c3427a",
        "pages": 2274, "bytes": 367286538,
        "strata": {"home": 2, "product": 2108, "collection": 18,
                   "collection_pagination": 54, "collection_sort": 36,
                   "search_pagination": 14, "search_term": 8, "facet": 24,
                   "facet_combination": 8, "known_missing": 2},
    },
}
FULL_FIELDS = ("titles", "descriptions", "h1", "meta_robots", "x_robots_tag",
               "html_canonicals", "http_canonicals")
FIRST_FIELDS = ("http_status", "title_first", "description_first", "h1_first",
                "html_canonical_first", "http_canonical_first",
                "meta_robots_first", "x_robots_first", "redirect_target")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def manifest_check(corpus, case):
    spec = CASES[case]
    path = corpus / "manifest.json"
    require(sha(path) == spec["sha"], "manifest identity mismatch")
    m = read_json(path)
    require(m["completed"] is True and m["bytes"] == spec["bytes"],
            "incomplete or unexpected manifest")
    rows = m["responses"]
    require(len(rows) == spec["pages"], "sample size mismatch")
    urls, bodies = set(), set()
    total, missing = 0, 0
    kinds = Counter()
    for r in rows:
        u = urlsplit(r["url"])
        require(u.scheme == "http" and u.hostname == "127.0.0.1" and
                u.port == 18766 and not u.fragment and not u.username and
                not u.password and r["status"] == 200 and r["url"] not in urls,
                "unexpected URL/status identity")
        urls.add(r["url"])
        p = (corpus / r["body"]).resolve()
        require(p.parent == (corpus / "bodies").resolve() and p not in bodies
                and p.stat().st_size == r["bytes"] and r["bytes"] <= 2*1024*1024
                and sha(p) == r["sha256"], "body identity/size/hash mismatch")
        bodies.add(p)
        total += r["bytes"]
        missing += int(u.path.endswith("/product/nonexistent-seosled-fixture"))
        kinds[r.get("kind", "pilot")] += 1
    require(total == spec["bytes"] and missing == 2, "corpus totals or controls mismatch")
    require(spec["strata"] is None or dict(kinds) == spec["strata"], "strata mismatch")
    return {"case": case, "manifest_sha256": spec["sha"], "pages": len(rows),
            "bytes": total, "strata": dict(kinds), "known_missing": missing}


def run_stage(script, corpus, manifest, output, timeout):
    cmd = [sys.executable, "-B", str(ROOT / "experiments" / script),
           "--corpus", str(corpus), "--manifest-sha256", manifest,
           "--output", str(output)]
    start = time.monotonic()
    print("Starting " + script, flush=True)
    with output.with_suffix(".log").open("xb") as log:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              timeout=timeout, check=False)
    require(proc.returncode == 0, f"{script} failed; inspect its local log")
    path = output / "summary.json"
    data = read_json(path)
    require(data["engine"] == VERSION and data["manifest_sha256"] == manifest,
            "stage identity mismatch")
    print("Finished " + script, flush=True)
    return data, {"seconds": round(time.monotonic()-start, 3), "summary_sha256": sha(path)}


def summarize(source, durable, n):
    require(source["sample_urls"] == n and source["shared_html"] == n and
            source["population"] == {"shared": n} and
            source["extra_seosled_urls"] == source["extra_external_urls"] == 0,
            "source comparison coverage mismatch")
    require(sum(s["urls"] for s in source["strata"].values()) == n,
            "source strata coverage mismatch")
    require(set(source["field_counts"]) == set(FIRST_FIELDS), "first field set mismatch")
    first = source["field_counts"]
    for field in FIRST_FIELDS:
        counts = first[field]
        require(set(counts) == {"match","different","unavailable","not_applicable"} and
                all(type(v) is int and v >= 0 for v in counts.values()) and
                sum(counts.values()) == n, "first-field denominator mismatch")
    full = {}
    raw = source["all_value_counts"]
    require(set(raw) <= {f"{f}:{state}" for f in FULL_FIELDS for state in ("match","different")},
            "unknown full-value field/state")
    for f in FULL_FIELDS:
        m, d = raw.get(f+":match", 0), raw.get(f+":different", 0)
        require(type(m) is int and type(d) is int and m >= 0 and d >= 0 and m+d <= n,
                "full-value denominator mismatch")
        full[f] = {"match": m, "different": d, "unavailable": n-m-d}
    require(sum(v["different"] for v in full.values()) == source["all_value_difference_count"],
            "full-value discrepancy inventory mismatch")
    links = source["link_occurrences"]
    matched = links.get("matching_pages", 0)
    different = links.get("different_pages", 0)
    require(all(type(v) is int and v >= 0 for v in (matched, different,
                    links.get("native_occurrences"), links.get("reference_occurrences")))
            and matched + different <= n and different == source["link_occurrence_difference_count"],
            "link denominator mismatch")
    require(matched != n or links["native_occurrences"] == links["reference_occurrences"],
            "matching link pages have inconsistent occurrence totals")
    link_summary = {**links, "matching_pages": matched, "different_pages": different,
                    "unavailable_pages": n-matched-different}
    require(durable["pages"] == n and durable["fixture_attempts"] == n+1 and
            durable["complete"] is True and durable["stop"] is None and
            durable["quick_check"] == "ok" and durable["foreign_key_errors"] == 0,
            "durable replay incomplete or failed integrity check")
    rules = durable["rule_states"]
    require(sum(rules["http.page"].values()) == n and rules["http.page"].get("PASS", 0) == n,
            "HTTP rule coverage mismatch")
    require(sum(rules["http.soft404_candidate"].values()) == n, "soft404 rule coverage mismatch")
    missing = [r for r in durable["missing_product_findings"] if r["rule"] == "http.soft404_candidate"]
    require(len(missing) == 2 and len({r["url"] for r in missing}) == 2 and
            all(urlsplit(r["url"]).path.endswith("/product/nonexistent-seosled-fixture")
                for r in missing),
            "missing-product rule evidence incomplete")
    require(all(type(v) is int and v >= 0 for v in rules["http.soft404_candidate"].values()),
            "invalid soft404 rule count")
    detected = sum(r["status"] == "FAIL" for r in missing)
    require(detected <= rules["http.soft404_candidate"].get("FAIL", 0),
            "missing-product and aggregate rule counts disagree")
    # A legitimate unavailable first canonical or scoped robots projection is
    # not a mismatch. Preserve it in the receipt. Full-value coverage is
    # assessed independently and missing evidence never becomes a match.
    disagreement = (sum(v["different"] for v in first.values()) +
                    sum(v["different"] for v in full.values()) + different +
                    source["link_pairs"]["only_seosled"] + source["link_pairs"]["only_external"])
    unavailable = sum(v["unavailable"] for v in full.values()) + link_summary["unavailable_pages"]
    critical_first_unavailable = sum(first[f]["unavailable"] + first[f]["not_applicable"]
                                     for f in ("http_status","title_first","description_first","h1_first"))
    review = bool(disagreement or unavailable or critical_first_unavailable or detected != 2 or
                  rules["http.soft404_candidate"].get("FAIL", 0) != detected or
                  rules["http.soft404_candidate"].get("UNKNOWN", 0))
    return {"state": "review_required" if review else "matched_within_declared_scope",
            "source_first_fields": first, "source_full_fields": full, "link_occurrences": link_summary,
            "link_pairs": source["link_pairs"], "source_strata": source["strata"],
            "durable": {"pages": n, "fixture_attempts": durable["fixture_attempts"],
                        "quick_check": "ok", "foreign_key_errors": 0, "rule_states": rules},
            "known_missing_detected": detected, "known_missing_expected": 2,
            "additional_soft404_candidates": rules["http.soft404_candidate"].get("FAIL", 0)-detected,
            "comparison_discrepancies": disagreement, "unavailable_full_field_or_link_checks": unavailable,
            "limitations": ["same captured HTTP responses", "static List comparison",
                            "synthetic robots for durable replay", "not independent live transport",
                            "not full-site discovery or JavaScript hydration", "not search-index verification"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=CASES, required=True)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    corpus, out = a.corpus.resolve(), a.output.resolve()
    require(out != corpus and corpus not in out.parents and out not in corpus.parents
            and out != ROOT and ROOT not in out.parents and out not in ROOT.parents,
            "output must be separate from input and source")
    evidence = manifest_check(corpus, a.case)
    out.mkdir(parents=True, exist_ok=False)
    try:
        source, s = run_stage("vendure_source_review.py", corpus, evidence["manifest_sha256"],
                              out/"source", 1800)
        durable, d = run_stage("vendure_durable_review.py", corpus, evidence["manifest_sha256"],
                               out/"durable", 1800)
        result = {"engine": VERSION, "input": evidence, "stages": {"source": s, "durable": d},
                  **summarize(source, durable, evidence["pages"])}
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
        # Keep logs and completed stages private and intact. Never fabricate
        # aggregate counts when either phase failed.
        (out/"incomplete.json").write_text(json.dumps({"state": "incomplete",
            "input": evidence, "error_type": type(exc).__name__}, indent=2), encoding="utf-8")
        raise
    (out/"receipt.json").write_text(json.dumps(result, indent=2, ensure_ascii=True), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
