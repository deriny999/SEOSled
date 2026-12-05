"""Offline content and literal markup parity for sealed USGS source pages.

Input corpus validation/provenance belongs to the capture loader. This review
reads an existing durable database, performs no collection, and preserves the
distinction between positive observations and matching absence. It does not
test JavaScript execution, canonical rules, Schema.org semantics or a site graph.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
import re

CONTENT_FIELDS = (
    "h2_count", "image_count", "image_alt_missing",
    "word_count", "content_source", "text_sha256",
)
MARKUP_FIELDS = ("json_ld_scripts", "json_ld_types", "html_hreflang")
MAX_BODY = 2 * 1024**2


def review(corpus, pages, database):
    """Return {summary, pages}; reject missing evidence or any disagreement.

    Per-page records contain URL/body hashes and bounded content statistics,
    not raw HTML or extracted text. Two absent text fingerprints are marked
    unavailable, never counted as a successful fingerprint comparison.
    """
    from experiments.govuk_link_flag_delta import projection
    from experiments.govuk_markup_replay import independent_markup, stored_markup
    from experiments.wcxb_review import independent

    pages = tuple(pages)
    if (not pages or any(not isinstance(u, str) or not u for u in pages)
            or len(set(pages)) != len(pages)):
        raise ValueError("invalid review page population")
    tasks, _, _ = projection(Path(database))
    page_tasks = [t for t in tasks if t["kind"] == "page"]
    saved = {t["url"]: t for t in page_tasks}
    if len(page_tasks) != len(pages) or set(saved) != set(pages):
        raise ValueError("saved review page population")

    checks = {k: Counter(match=0, different=0, unavailable=0)
              for k in (*CONTENT_FIELDS, *MARKUP_FIELDS)}
    totals = Counter(h2=0, images=0, missing_alt=0, words=0,
                     json_ld_scripts=0, valid_json_ld_scripts=0,
                     invalid_json_ld_scripts=0, html_hreflang_occurrences=0)
    positive = Counter(h2=0, images=0, text=0, json_ld=0, html_hreflang=0)
    sources = Counter()
    rows, differences = [], []

    for url in pages:
        response = corpus.get(url)
        task = saved[url]
        if (response is None or response.status != 200
                or task["state"] != "done" or task["reason"] != "html"
                or task["http_status"] != 200):
            raise ValueError("review requires observed HTML 200 pages")
        mime = response.headers.get("content-type", "")
        if (mime.split(";", 1)[0].strip().lower() != "text/html"
                or not re.search(r'(?:^|;)\s*charset\s*=\s*(?:"utf-8"|utf-8)\s*(?:;|$)', mime, re.I)):
            raise ValueError("review requires declared UTF-8 HTML")
        body = response.body
        if not isinstance(body, bytes) or len(body) > MAX_BODY:
            raise ValueError("review body bound")
        body.decode("utf-8", errors="strict")
        data = task["observation"]
        if not isinstance(data, dict) or "rendering" in data:
            raise ValueError("review requires static source observations")
        ref = independent(url, body)
        scripts, alternates = independent_markup(url, body, dict(response.header_lines))
        try:
            c = data["content"]
            native = {
                "h2_count": c["h2"]["count"],
                "image_count": c["images"]["count"],
                "image_alt_missing": c["images"]["alt_missing"],
                "word_count": c["text"]["word_count"],
                "content_source": c["text"]["source"],
                "text_sha256": c["text"]["fingerprint_sha256"],
            }
            native_scripts, native_alternates = stored_markup(data)
            native_types = data["markup"]["json_ld"]["types"]
        except (KeyError, TypeError) as exc:
            raise ValueError("missing native content or markup evidence") from exc
        reference = {k: ref[k] for k in CONTENT_FIELDS}
        reference.update(
            json_ld_scripts=scripts,
            json_ld_types=sorted({t for s in scripts for t in s["types"]}),
            html_hreflang=alternates,
        )
        native.update(json_ld_scripts=native_scripts, json_ld_types=native_types,
                      html_hreflang=native_alternates)
        address_hash = sha256(url.encode("utf-8")).hexdigest()
        states = {}
        for field in checks:
            left, right = native[field], reference[field]
            equal = type(left) is type(right) and left == right
            state = ("unavailable" if field == "text_sha256" and left is right is None
                     else "match" if equal else "different")
            checks[field][state] += 1
            states[field] = state
            if state == "different":
                differences.append({"url_sha256": address_hash, "field": field})

        totals.update(h2=ref["h2_count"], images=ref["image_count"],
                      missing_alt=ref["image_alt_missing"], words=ref["word_count"],
                      json_ld_scripts=len(scripts),
                      valid_json_ld_scripts=sum(s["valid_json"] for s in scripts),
                      invalid_json_ld_scripts=sum(not s["valid_json"] for s in scripts),
                      html_hreflang_occurrences=sum(alternates.values()))
        positive.update(h2=bool(ref["h2_count"]), images=bool(ref["image_count"]),
                        text=bool(ref["word_count"]), json_ld=bool(scripts),
                        html_hreflang=bool(alternates))
        sources[ref["content_source"]] += 1
        rows.append({
            "url_sha256": address_hash, "body_sha256": sha256(body).hexdigest(),
            "content": {k: ref[k] for k in CONTENT_FIELDS},
            "json_ld_scripts": len(scripts),
            "json_ld_types": reference["json_ld_types"],
            "html_hreflang_occurrences": sum(alternates.values()), "checks": states,
        })

    summary = {
        "page_count": len(pages),
        "content_checks": {k: dict(checks[k]) for k in CONTENT_FIELDS},
        "markup_checks": {k: dict(checks[k]) for k in MARKUP_FIELDS},
        "totals": dict(totals), "positive_pages": dict(positive),
        "text_sources": dict(sorted(sources.items())),
        "absence_only": {"json_ld": positive["json_ld"] == 0,
                         "html_hreflang": positive["html_hreflang"] == 0},
        "differences": len(differences), "network_requests": 0,
    }
    if differences:
        names = ", ".join(sorted({d["field"] for d in differences}))
        raise ValueError(f"comparison differences: {len(differences)} ({names})")
    return {"summary": summary, "pages": rows}
