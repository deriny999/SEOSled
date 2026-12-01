"""Optional, offline quality evidence; this module makes no network requests.

Lighthouse results are imported, not generated or authenticated. Accessibility
checks inspect a supplied HTML/DOM serialization and are deliberately limited
heuristics, not an accessibility engine or a WCAG conformance assessment.
"""
from __future__ import annotations

import math
import re
from html_source import SourceHTMLParser, source_attributes
from urllib.parse import urlsplit, urlunsplit


MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_ELEMENTS = 20_000
MAX_DEPTH = 256
MAX_EXAMPLES = 10
MAX_CATEGORIES = 40

_IDENTIFIER = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
_VERSION = re.compile(r"^\d+(?:\.\d+){1,3}(?:[-+][A-Za-z0-9.-]{1,40})?$")
_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
_TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|[+-]\d\d:\d\d)$")
_METRICS = ("first-contentful-paint", "largest-contentful-paint", "speed-index",
            "total-blocking-time", "cumulative-layout-shift", "interactive")
_SCORE_MODES = {"binary", "numeric", "metricSavings", "manual", "informative", "notApplicable", "error"}
_UNSCORED_MODES = {"manual", "informative", "notApplicable", "error"}
_SOURCES = {"rendered_dom", "isolated_rendered_dom", "source_html"}


def _number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _score(value):
    return value if _number(value) and 0 <= value <= 1 else None


def _token(value):
    return value if isinstance(value, str) and _SAFE_TOKEN.fullmatch(value) else None


def _safe_url(value):
    """Retain page identity but never copy URL userinfo, query or fragment."""
    if not isinstance(value, str) or len(value) > 8192:
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            return None
        host = parts.hostname
        if any(ord(char) < 33 or ord(char) == 127 for char in host + parts.path):
            return None
        host = f"[{host}]" if ":" in host else host
        port = f":{parts.port}" if parts.port is not None else ""
        return urlunsplit((parts.scheme.lower(), host + port, parts.path, "", ""))
    except ValueError:
        return None


def summarize_lighthouse(data: dict) -> dict:
    """Summarize a supplied Lighthouse Result (LHR), or a Node ``{lhr: ...}``.

    This does not execute Lighthouse, fetch a URL, verify authorship, or know
    whether the run measured the production site. Scores remain in [0, 1];
    missing/unscored/failed values never become zero. Full LHR text, screenshots,
    warnings, detail items, URL query strings and credentials are not copied.
    """
    if not isinstance(data, dict):
        raise ValueError("Lighthouse input must be a JSON object")
    lhr = data.get("lhr") if "lhr" in data else data
    if not isinstance(lhr, dict):
        raise ValueError("Lighthouse lhr must be an object")
    version = lhr.get("lighthouseVersion")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValueError("Lighthouse lighthouseVersion is missing or invalid")
    if not isinstance(lhr.get("audits"), dict):
        raise ValueError("Lighthouse audits must be an object")

    issues = []
    categories = lhr.get("categories")
    if categories is None:
        categories = {}
        issues.append("categories_unavailable")
    elif not isinstance(categories, dict):
        raise ValueError("Lighthouse categories must be an object when present")
    elif not categories:
        issues.append("categories_unavailable")
    if len(categories) > MAX_CATEGORIES:
        raise ValueError(f"Lighthouse categories exceed {MAX_CATEGORIES}")
    category_results = {}
    for name, category in categories.items():
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name) or not isinstance(category, dict):
            issues.append("invalid_category")
            continue
        value = category.get("score")
        score = _score(value)
        if score is None:
            issues.append("category_score_unavailable:" + name)
        category_results[name] = {"score": score}

    metrics = {}
    for name in _METRICS:
        audit = lhr["audits"].get(name)
        if audit is None:
            continue
        if not isinstance(audit, dict):
            issues.append("invalid_metric:" + name)
            continue
        mode = audit.get("scoreDisplayMode")
        if not isinstance(mode, str) or mode not in _SCORE_MODES:
            issues.append("metric_mode_unavailable:" + name)
            mode = None
        value = audit.get("numericValue")
        if value is not None and not _number(value):
            issues.append("invalid_metric_value:" + name)
            value = None
        if mode in _UNSCORED_MODES or mode is None:
            # Informative audits may legitimately contain numeric values, but
            # an error/manual/not-applicable result is not a measured metric.
            if mode != "informative":
                value = None
        audit_score = audit.get("score")
        score = _score(audit_score)
        if mode in _UNSCORED_MODES or mode is None:
            score = None
        elif score is None:
            issues.append("metric_score_unavailable:" + name)
        if mode == "error":
            issues.append("metric_error:" + name)
        warnings = audit.get("warnings", [])
        if not isinstance(warnings, list):
            warnings = []
            issues.append("invalid_metric_warnings:" + name)
        elif warnings:
            issues.append("metric_warnings:" + name)
        metrics[name] = {"numeric_value": value, "numeric_unit": _token(audit.get("numericUnit")),
                         "score": score, "score_display_mode": mode,
                         "warnings_count": len(warnings)}

    runtime_error = lhr.get("runtimeError")
    failed = runtime_error is not None
    if failed:
        issues.append("runtime_error")
    warnings = lhr.get("runWarnings", [])
    if not isinstance(warnings, list):
        warnings = []
        issues.append("invalid_run_warnings")
    elif warnings:
        issues.append("run_warnings")
    fetch_time = lhr.get("fetchTime")
    if not isinstance(fetch_time, str) or not _TIMESTAMP.fullmatch(fetch_time):
        fetch_time = None
        issues.append("fetch_time_unavailable")
    requested_url = _safe_url(lhr.get("requestedUrl"))
    final_url = _safe_url(lhr.get("finalDisplayedUrl") or lhr.get("finalUrl"))
    if requested_url is None:
        issues.append("requested_url_unavailable")
    if final_url is None:
        issues.append("final_url_unavailable")
    config = lhr.get("configSettings")
    config = config if isinstance(config, dict) else {}
    return {
        "kind": "lighthouse_import", "status": "failed" if failed else ("partial" if issues else "complete"),
        "provenance": {"source": "user_supplied_lighthouse_json", "authenticity_verified": False,
                       "run_environment_verified": False, "lighthouse_version": version,
                       "fetch_time": fetch_time, "requested_url_without_query": requested_url,
                       "final_url_without_query": final_url,
                       "form_factor": _token(config.get("formFactor")),
                       "throttling_method": _token(config.get("throttlingMethod"))},
        "usable": not failed, "score_scale": "0..1", "categories": category_results, "metrics": metrics,
        "unavailable_metrics": [name for name in _METRICS if name not in metrics],
        "runtime_error_code": _token(runtime_error.get("code")) if isinstance(runtime_error, dict) else None,
        "run_warnings_count": len(warnings), "issues": issues,
        "limitations": ["Imported results are not independently verified and do not establish when, where or how the site was measured.",
                        "Lighthouse lab measurements reflect the supplied run and are not field-user experience or automatic evidence about production.",
                        "Raw audit details, messages and URL query strings are omitted; consult the original report for diagnostics."],
    }


class _LimitReached(Exception):
    pass


class _AccessibilityParser(SourceHTMLParser):
    _VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
             "param", "source", "track", "wbr"}
    _INACTIVE = {"script", "style", "template", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements = 0
        self.stack = []
        self.html_seen = False
        self.language_missing = False
        self.controls = []
        self.labels_for = set()
        self.findings = {}

    def _add(self, rule, locator):
        item = self.findings.setdefault(rule, {"rule": rule, "count": 0, "examples": []})
        item["count"] += 1
        if len(item["examples"]) < MAX_EXAMPLES:
            item["examples"].append(locator)

    @staticmethod
    def _has_name_hint(attributes):
        return any((attributes.get(name) or "").strip() for name in ("aria-label", "aria-labelledby", "title"))

    def _finish_top(self):
        frame = self.stack.pop()
        if frame["candidate"] and not frame["name_hint"] and not frame["content_hint"]:
            self._add(frame["candidate"], frame["locator"])
        if self.stack and not frame["hidden"]:
            self.stack[-1]["content_hint"] |= frame["name_hint"] or frame["content_hint"]

    def handle_starttag(self, tag, attrs):
        attrs = source_attributes(self, attrs, tag)
        self.elements += 1
        if self.elements > MAX_ELEMENTS or len(self.stack) >= MAX_DEPTH:
            raise _LimitReached
        attributes = {}
        for key, value in attrs:
            attributes.setdefault(key, value)
        line, column = self.getpos()
        locator = {"tag": tag, "line": line, "column": column + 1}
        inherited_hidden = self.stack[-1]["hidden"] if self.stack else False
        hidden = (inherited_hidden or tag in self._INACTIVE or "hidden" in attributes or "inert" in attributes
                  or (attributes.get("aria-hidden") or "").strip().lower() == "true")
        name_hint = self._has_name_hint(attributes)
        candidate = None
        if tag == "html" and not self.html_seen:
            self.html_seen = True
            self.language_missing = not (attributes.get("lang") or "").strip()
        if not hidden:
            if tag == "img" and "alt" not in attributes and (attributes.get("role") or "").lower() not in {"none", "presentation"}:
                self._add("image_missing_alt_attribute", locator)
            if tag == "label" and (attributes.get("for") or "").strip():
                self.labels_for.add(attributes["for"].strip())
            control_type = (attributes.get("type") or "text").strip().lower()
            if tag in {"input", "select", "textarea"} and not (tag == "input" and control_type in {"hidden", "submit", "reset", "button", "image"}):
                implicit_label = any(frame["tag"] == "label" and not frame["hidden"] for frame in self.stack)
                self.controls.append({"locator": locator, "id": (attributes.get("id") or "").strip(),
                                      "name_hint": name_hint, "implicit_label": implicit_label})
            if tag == "input" and control_type == "image" and not name_hint and not (attributes.get("alt") or "").strip():
                self._add("image_input_no_name_hint", locator)
            if tag == "button":
                candidate = "button_no_name_hint"
            if tag == "a" and "href" in attributes:
                candidate = "link_no_name_hint"
        child_hint = name_hint or (tag in {"img", "area"} and bool((attributes.get("alt") or "").strip()))
        if tag in self._VOID:
            if self.stack and not hidden and child_hint:
                self.stack[-1]["content_hint"] = True
            return
        self.stack.append({"tag": tag, "hidden": hidden, "candidate": candidate, "name_hint": name_hint,
                           "content_hint": False, "locator": locator})

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self._VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.stack and not self.stack[-1]["hidden"] and data.strip():
            self.stack[-1]["content_hint"] = True

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        # Serialized browser DOM is normally well-formed; for other input,
        # close nested frames conservatively until the matching tag.
        index = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i]["tag"] == tag), None)
        if index is not None:
            while len(self.stack) > index:
                self._finish_top()

    def finish(self):
        self.close()
        while self.stack:
            self._finish_top()
        if self.html_seen and self.language_missing:
            self._add("document_language_missing", {"tag": "html"})
        for control in self.controls:
            if not (control["name_hint"] or control["implicit_label"] or control["id"] in self.labels_for):
                self._add("form_control_no_name_hint", control["locator"])


def audit_accessibility(html: str, *, source: str = "rendered_dom") -> dict:
    """Inspect bounded supplied HTML; return evidence without copying the HTML.

    ``source`` records the caller's assertion, not a provenance verification.
    A browser replay has intentionally incomplete resources and must use
    ``isolated_rendered_dom``. This never fetches or runs scripts.
    """
    if not isinstance(html, str):
        raise ValueError("HTML must be a string")
    if not isinstance(source, str) or source not in _SOURCES:
        raise ValueError("unknown accessibility source")
    result = {"kind": "accessibility_heuristics", "status": "partial",
              "provenance": {"source": source, "caller_asserted": True},
              "engine": "bounded_html_heuristics", "wcag_conformance_assessed": False,
              "coverage": {"elements_seen": 0, "document_element_observed": False,
                           "max_html_bytes": MAX_HTML_BYTES, "max_elements": MAX_ELEMENTS,
                           "max_depth": MAX_DEPTH, "max_examples_per_rule": MAX_EXAMPLES},
              "findings": [], "reason": None,
              "manual_checks": ["Check keyboard access, focus order and visible focus.",
                                "Check accessible names and screen-reader output, including dynamic controls and forms.",
                                "Check contrast, zoom, reflow, media alternatives and error handling."],
              "limitations": ["These are potential issues for manual review, not axe-core, Lighthouse or a WCAG conformance test.",
                              "Attribute/name hints are not a full accessible-name computation; referenced labels may be missing or empty.",
                              "Computed CSS visibility, layout, color contrast, shadow DOM, embedded frames and interaction are not assessed.",
                              "An empty findings list does not establish accessibility."]}
    if source == "isolated_rendered_dom":
        result["limitations"].append("Isolated replay may omit resources and scripts; results describe only the supplied replay DOM.")
    if len(html) > MAX_HTML_BYTES or len(html.encode("utf-8", errors="replace")) > MAX_HTML_BYTES:
        result["reason"] = "document_too_large"
        return result
    parser = _AccessibilityParser()
    try:
        parser.feed(html)
        parser.finish()
    except _LimitReached:
        result["reason"] = "element_or_depth_limit"
    result["coverage"].update(elements_seen=min(parser.elements, MAX_ELEMENTS),
                              document_element_observed=parser.html_seen)
    if result["reason"] is None and not parser.html_seen:
        result["reason"] = "document_element_not_observed"
    if result["reason"] is None:
        result["status"] = "complete"
    for finding in parser.findings.values():
        finding["examples_truncated"] = finding["count"] > len(finding["examples"])
        finding["count_is_lower_bound"] = result["status"] != "complete"
    result["findings"] = sorted(parser.findings.values(), key=lambda item: item["rule"])
    return result
