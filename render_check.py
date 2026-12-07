"""Bounded, opt-in comparison of initial HTML and a JavaScript-rendered DOM.

All HTTP requests are made by the supplied, independently configured transport.
The browser gets only previously fetched snapshots and never a network route.
The extended mode discovers typed dependencies over repeated offline replays.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager, nullcontext
import importlib.util
import json
import math
import os
import signal
import socket
import subprocess
import sys
import time
from html_source import SourceHTMLParser, source_attributes
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx

from crawler import Claim, MAX_DOCUMENT_BYTES, REDIRECTS, decode_document_with_encoding, inspect_response, origin, retry_delay
from robots_rfc9309 import RobotsPolicy
from url_resolution import normalize_retrieval_url, resolve_reference, has_url_controls, resolve_html_reference, legacy_html_encoding


MAX_PAGES = 10
MAX_REQUESTS = 100
MAX_SCRIPTS_PER_PAGE = 16
MAX_ASSETS_PER_PAGE = 40
MAX_ASSET_BYTES_PER_PAGE = 8 * 1024 * 1024
MAX_REPLAY_PASSES = 6
MAX_EVENTS = 100
PRODUCT_TOKEN = "SeoAuditCrawler"

# Check both the requested resource type and the response Content-Type. These
# extensions intentionally exclude API endpoints and extensionless scripts.
_ASSET_TYPES = {
    "script": ({".js", ".mjs"}, {"application/javascript", "text/javascript",
                                 "application/ecmascript", "text/ecmascript",
                                 "application/x-javascript"}),
    "stylesheet": ({".css"}, {"text/css"}),
    "image": ({".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg", ".ico"},
              {"image/png", "image/jpeg", "image/gif", "image/webp", "image/avif",
               "image/svg+xml", "image/x-icon", "image/vnd.microsoft.icon"}),
    "font": ({".woff", ".woff2", ".ttf", ".otf"},
             {"font/woff", "font/woff2", "font/ttf", "font/otf", "application/font-woff",
              "application/x-font-woff", "application/x-font-ttf", "application/vnd.ms-opentype"}),
}


def select_sample(seed: str, paths=None, crawl_report=None, limit: int = 3) -> list[str]:
    """Choose explicit paths, or lexically sorted observed HTML pages, deterministically."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_PAGES:
        raise ValueError(f"limit must be between 1 and {MAX_PAGES}")
    seed = normalize_retrieval_url(seed)
    scope = origin(seed)
    if scope is None:
        raise ValueError("seed must be a single HTTP(S) origin without credentials")
    if paths:
        candidates = [resolve_reference(seed, path) for path in paths]
    elif crawl_report is not None:
        if not isinstance(crawl_report, dict) or not isinstance(crawl_report.get("tasks"), list):
            raise ValueError("crawl report must contain tasks")
        report_seed = crawl_report.get("profile", {}).get("seed", "")
        if origin(report_seed) != scope:
            raise ValueError("crawl report origin differs from seed")
        candidates = sorted({normalize_retrieval_url(row.get("url", ""))
                             for row in crawl_report["tasks"] if isinstance(row, dict)
                             and row.get("kind") == "page" and row.get("state") == "done"
                             and row.get("reason") == "html"})
    else:
        candidates = [seed]
    selected = []
    for url in candidates:
        if origin(url) != scope:
            raise ValueError("every selected URL must have the seed origin")
        if url not in selected:
            selected.append(url)
    return selected[:limit]


class _SourceScripts(SourceHTMLParser):
    """Only script tags present in the original document can cause a fetch."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.base = None
        self.scripts = []
        self.png_icons = []
        self.icons_truncated = False
        self.inactive = []

    def handle_starttag(self, tag, attrs):
        attrs = source_attributes(self, attrs, tag)
        attrs = dict(attrs)
        if tag in {"template", "noscript", "svg", "math"}:
            self.inactive.append(tag)
        if self.inactive:
            return
        if tag == "base" and self.base is None and "href" in attrs:
            self.base = attrs.get("href") or ""
        if tag=="link" and attrs.get("href") and "icon" in (attrs.get("rel") or "").lower().split():
            if len(self.png_icons)<MAX_EVENTS:
                self.png_icons.append(attrs["href"])
            else:
                self.icons_truncated=True
        if tag != "script" or not attrs.get("src"):
            return
        script_type = (attrs.get("type") or "").strip().lower().split(";", 1)[0]
        if script_type in {"", "module", "text/javascript", "application/javascript",
                           "text/ecmascript", "application/ecmascript", "text/jscript",
                           "application/x-javascript"}:
            self.scripts.append(attrs["src"])

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if self.inactive and tag == self.inactive[-1]:
            self.inactive.pop()


def _wire_url(url: str) -> str:
    """Match Chromium's percent-encoded wire URLs without folding query variants."""
    if has_url_controls(url):return ""
    try:
        return str(httpx.URL(normalize_retrieval_url(url)))
    except (httpx.InvalidURL, ValueError):
        return ""


def _headers(response) -> dict:
    # The transport already decoded the body. Do not replay content-length,
    # encoding, cookies, redirects, or other ambient state into the browser.
    names = ("content-type", "content-security-policy", "x-content-type-options")
    return {name: response.header(name) for name in names if response.header(name)}


def _entry(url: str, response) -> dict:
    return {"url": _wire_url(url), "body": base64.b64encode(response.body).decode("ascii"),
            "headers": _headers(response)}


class _Budget:
    def __init__(self, fetch, max_requests, interval, max_seconds):
        self.fetch = fetch
        self.max_requests = max_requests
        self.interval = interval
        self.deadline = time.monotonic() + max_seconds
        self.next_start = 0.0
        self.requests = []

    def remaining(self):
        return max(0.0, self.deadline - time.monotonic())

    def get(self, kind, url):
        if len(self.requests) >= self.max_requests:
            return None, "request_budget"
        delay = max(0.0, self.next_start - time.monotonic())
        if delay >= self.remaining():
            return None, "time_budget"
        if delay:
            time.sleep(delay)
        remaining = self.remaining()
        if remaining <= 0:
            return None, "time_budget"
        claim = Claim(len(self.requests) + 1, kind, url, 1, "render-check")
        started = time.monotonic()
        self.next_start = started + self.interval
        try:
            response = self.fetch(claim, deadline_seconds=remaining)
        except Exception as exc:
            self.requests.append({"kind": kind, "url": url, "status": None,
                                  "error": "transport_exception:" + type(exc).__name__})
            return None, "transport_exception"
        self.requests.append({"kind": kind, "url": url, "status": response.status,
                              "error": response.error})
        if response.status in {429, 503}:
            retry_after = response.header("retry-after")
            if retry_after:
                self.next_start = max(self.next_start,
                                      time.monotonic() + retry_delay(retry_after, time.time(), 1))
        return response, response.error


def _robots(seed, budget, product_token):
    current = resolve_reference(seed, "/robots.txt")
    seen = set()
    for _ in range(6):
        if current in seen:
            return None, {"status": "failed", "reason": "robots_redirect_loop", "url": current}
        seen.add(current)
        response, error = budget.get("robots", current)
        if response is None or error:
            return None, {"status": "failed", "reason": error or "robots_unavailable", "url": current}
        if response.status in REDIRECTS:
            target = resolve_reference(current, response.header("location"))
            if not response.header("location").strip() or origin(target) != origin(seed):
                return None, {"status": "failed", "reason": "robots_redirect_out_of_scope", "url": current}
            current = target
            continue
        observation = inspect_response(Claim(0, "robots", current, 1, ""), response)
        if observation.state != "done":
            return None, {"status": "failed", "reason": observation.reason, "url": current,
                          "http_status": response.status}
        policy = RobotsPolicy.parse(observation.data["robots"], product_token)
        return policy, {"status": "ok", "reason": observation.reason, "url": current,
                        "http_status": response.status}
    return None, {"status": "failed", "reason": "robots_redirect_limit", "url": current}


def _prepare_scripts(page_url, response, policy, budget):
    parser = _SourceScripts()
    parser.html_syntax=response.header("content-type").split(";",1)[0].strip().lower()=="text/html"
    html, query_encoding = decode_document_with_encoding(response.body, response.header("content-type"))
    parser.feed(html)
    parser.close()
    base = resolve_html_reference(page_url, parser.base, query_encoding) if parser.base is not None else page_url
    if origin(base) is None:
        base = page_url
    scripts, blocked, seen = [], [], set()
    attempts = 0
    for raw in parser.scripts:
        url = resolve_html_reference(base, raw, query_encoding)
        wire_url = _wire_url(url)
        if wire_url in seen:
            continue
        seen.add(wire_url)
        if origin(url) != origin(page_url):
            blocked.append({"url": url, "type": "script", "reason": "out_of_scope"})
        elif not urlsplit(url).path.lower().endswith((".js", ".mjs")):
            blocked.append({"url": url, "type": "script", "reason": "script_extension"})
        elif not policy.can_fetch(url):
            blocked.append({"url": url, "type": "script", "reason": "robots"})
        elif attempts >= MAX_SCRIPTS_PER_PAGE:
            blocked.append({"url": url, "type": "script", "reason": "script_limit"})
        else:
            attempts += 1
            script_response, error = budget.get("script", url)
            if script_response is None or error:
                blocked.append({"url": url, "type": "script", "reason": error or "fetch_error"})
            elif script_response.status != 200:
                blocked.append({"url": url, "type": "script", "reason": "http_status",
                                "http_status": script_response.status})
            elif len(script_response.body) > MAX_DOCUMENT_BYTES:
                blocked.append({"url": url, "type": "script", "reason": "response_too_large"})
            else:
                scripts.append(_entry(url, script_response))
    return scripts, blocked[:MAX_EVENTS], len(blocked) > MAX_EVENTS


def _windows_job(process):
    """Kill every browser descendant when the handle is closed, including on timeout."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in
                    ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                     "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
    info = Extended()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            or not kernel.AssignProcessToJobObject(job, wintypes.HANDLE(int(process._handle)))):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise OSError(error, "Unable to contain browser process")
    closed = [False]

    def close():
        if not closed[0]:
            closed[0] = True
            kernel.CloseHandle(job)

    return close


def _run_browser(payload, timeout):
    if timeout <= 0:
        return None, "time_budget"
    options = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    if os.name != "nt":
        options["start_new_session"] = True
    process = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--worker"], **options)
    try:
        if os.name == "nt":
            try:
                close_tree = _windows_job(process)
            except Exception:
                process.kill()
                process.communicate()
                return None, "browser_process_isolation_unavailable"
        else:
            def close_tree():
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        try:
            data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
            stdout, _stderr = process.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            close_tree()
            process.communicate()
            return None, "browser_timeout"
        finally:
            close_tree()
        if process.returncode:
            return None, "browser_worker_failed"
        try:
            return json.loads(stdout.decode("utf-8")), ""
        except (ValueError, UnicodeError):
            return None, "browser_worker_invalid_output"
    except BaseException:
        if process.poll() is None:
            process.kill()
            process.communicate()
        raise


def _declared_media_urls(page_url, response):
    """Collect exact image declarations using the document's effective base."""
    from resource_audit import extract_html_resources

    html, query_encoding = decode_document_with_encoding(response.body, response.header("content-type"))
    parser = _SourceScripts()
    parser.html_syntax=response.header("content-type").split(";",1)[0].strip().lower()=="text/html"
    parser.feed(html)
    parser.close()
    base = resolve_html_reference(page_url, parser.base, query_encoding) if parser.base is not None else page_url
    if origin(base) is None:
        base = page_url
    found, truncated = extract_html_resources(html, base,html_syntax=parser.html_syntax,query_encoding=query_encoding)
    images = {_wire_url(target) for _, target, context in found
              if context.get("resource_role") == "image" and context.get("html_tag") in {"img", "source"}
              and context.get("attribute") in {"src", "srcset"} and len(target) <= 4096}
    # Only explicitly declared link/image ICO addresses from the original
    # HTML. An arbitrary Chromium "other" request is never a fetch candidate.
    icons={_wire_url(target) for _,target,context in found
           if context.get("resource_role")=="image" and context.get("html_tag")=="link"
           and context.get("attribute")=="href" and len(target)<=4096
           and origin(target)==origin(page_url) and urlsplit(target).path.lower().endswith(".ico")}
    # Add only PNG addresses explicitly declared as active rel=icon.
    # Preserve exact query variants and the existing ICO policy.
    for raw in parser.png_icons:
        if len(raw)>4096 or has_url_controls(raw):continue
        try:target=resolve_html_reference(base,raw,query_encoding)
        except (ValueError,UnicodeError):continue
        if origin(target)==origin(page_url) and urlsplit(target).path.lower().endswith(".png"):
            wire=_wire_url(target)
            if wire:icons.add(wire)
    return images,icons,truncated or parser.icons_truncated

def _declared_image_urls(page_url,response):
    images,_,truncated=_declared_media_urls(page_url,response)
    return images,truncated


def _next_image_source(url):
    """Accept only the common local Next image-optimizer shape, without remote URLs."""
    try:
        parts = urlsplit(url)
        if parts.path != "/_next/image" or parts.fragment:
            return ""
        pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
        if len(pairs) != 3 or {key for key, _ in pairs} != {"url", "w", "q"}:
            return ""
        params = dict(pairs)
        if (not params["w"].isascii() or not params["w"].isdecimal() or len(params["w"]) > 4
                or not 1 <= int(params["w"]) <= 4096 or not params["q"].isascii()
                or not params["q"].isdecimal() or len(params["q"]) > 3
                or not 1 <= int(params["q"]) <= 100):
            return ""
        source = params["url"]
        if (not source.startswith("/") or source.startswith("//") or any(c in source for c in "\\%?#")
                or any(ord(c) < 32 or ord(c) == 127 for c in source)
                or any(part in {".", ".."} for part in source.split("/"))):
            return ""
        extensions = _ASSET_TYPES["image"][0]
        if not any(source.lower().endswith(extension) for extension in extensions):
            return ""
        return source
    except (ValueError, UnicodeError):
        return ""


def _asset_url_reason(page_url, url, resource_type, declared_images=frozenset()):
    if resource_type not in _ASSET_TYPES:
        return "asset_type"
    if not isinstance(url, str) or not url or len(url) > 4096 or not _wire_url(url):
        return "invalid_asset_url"
    if origin(url) != origin(page_url):
        return "out_of_scope"
    extensions, _ = _ASSET_TYPES[resource_type]
    if resource_type == "image" and urlsplit(url).path == "/_next/image":
        if _wire_url(url) not in declared_images:
            return "optimizer_not_declared"
        return "" if _next_image_source(url) else "optimizer_parameters"
    if not any(urlsplit(url).path.lower().endswith(extension) for extension in extensions):
        return "asset_extension"
    return ""


def _valid_script_data_body(body):
    # A declared JS MIME is necessary, not sufficient. Reject empty, binary
    # or clearly HTML responses. This is not a JS validator; execution stays
    # in the existing isolated Chromium worker.
    if not body or b"\0" in body:return False
    try:text=body.decode("utf-8-sig").lstrip()
    except UnicodeError:return False
    return bool(text) and not text.startswith("<")

def _valid_svg_data_body(body):
    """Bounded XML/SVG sanity gate, not a general SVG sanitizer.

    No tree is retained or external entities resolved in the parent.
    DTD, PI, scripts, foreignObject and event attributes are rejected.
    Other content remains subject to the existing isolated browser.
    """
    from xml.parsers import expat
    if not body or len(body)>4*1024*1024 or b"\0" in body:return False
    parser=expat.ParserCreate("UTF-8", "}")
    depth=nodes=0
    def reject(*args):
        raise ValueError("unsafe SVG")
    def start(name,attrs):
        nonlocal depth,nodes
        nodes+=1
        depth+=1
        if depth==1 and name!="http://www.w3.org/2000/svg}svg":reject()
        if depth>128 or nodes>100000:reject()
        if name.rsplit("}",1)[-1].lower() in {"script","foreignobject"}:reject()
        for attr,value in attrs.items():
            local=attr.rsplit("}",1)[-1].lower()
            if local.startswith("on") or (local=="href" and value.lstrip().lower().startswith(("javascript:","data:text/html"))):
                reject()
    def end(name):
        nonlocal depth
        depth-=1
    parser.StartDoctypeDeclHandler=reject
    parser.EntityDeclHandler=reject
    parser.ExternalEntityRefHandler=reject
    parser.ProcessingInstructionHandler=reject
    parser.StartElementHandler=start
    parser.EndElementHandler=end
    try:
        body.decode("utf-8-sig")
        parser.Parse(body,True)
        return nodes>0 and depth==0
    except (ValueError,UnicodeError,expat.ExpatError):
        return False

def _png_icon_body(body):
    # PNG signature + first IHDR chunk and plausible bounded dimensions.
    # Do not decode or execute a response in the parent process.
    return (len(body)>=33 and body[:8]==b"\x89PNG\r\n\x1a\n"
            and body[8:16]==b"\x00\x00\x00\x0dIHDR"
            and 1<=int.from_bytes(body[16:20],"big")<=4096
            and 1<=int.from_bytes(body[20:24],"big")<=4096)

def _dependency_order(item):
    # Stable sort inside each pass. This does not authorize requests or
    # assert actual SEO impact; all candidates still pass parent checks.
    kind=item.get("type") if isinstance(item,dict) else None
    if kind in ("script","xhr","fetch"):return 0
    if kind=="stylesheet":return 1
    if kind in ("font","image","media"):return 2
    return 3


def _verified_replay(result, document_url):
    if not isinstance(result,dict) or result.get("error"):
        return False
    capture=result.get("capture")
    html=result.get("rendered_html")
    if not isinstance(capture,dict) or capture.get("reason")!="captured" or capture.get("final_url")!=document_url:
        return False
    try:return isinstance(html,str) and bool(html) and len(html.encode("utf-8"))<=MAX_DOCUMENT_BYTES
    except UnicodeError:return False


def _render_with_assets(payload, policy, budget, declared_images=frozenset(), *, browser_call=None):
    """Discover offline, fetch through the parent, then start a fresh replay.

    No request from the worker is forwarded; worker output is merely a list
    of candidate URLs and types, all of which are checked again here.
    """
    assets, seen, discoveries, denied = [], set(), [], []
    approved_icons=set(payload.get("icon_urls",[])) if payload.get("full_crawl") is True else set()
    icon_types={"image/x-icon","image/vnd.microsoft.icon","image/ico"}
    total_bytes = 0
    attempts = 0
    truncated = False
    browser_result = None
    last_verified=None
    last_verified_pass=0
    full_crawl=payload.get("full_crawl") is True
    # Pending rows already occupy the shared event budget. A pending URL
    # is never fetched just because an earlier replay requested it: it
    # must be rediscovered in a later verified pass.
    pending={}
    def finish(result,error,pass_number,pending_reason):
        for row in pending.values():
            row.update(status="blocked",reason=pending_reason)
            denied.append({"url":row["url"],"type":row["type"],"reason":pending_reason})
        pending.clear()
        return result,error,discoveries,denied,truncated,pass_number
    def failed_replay(reason,pass_number):
        # Only a transport/worker failure without a newer document capture
        # may retain the previous verified DOM. Never recover an explicit
        # wrong-address capture or mislabel the retained DOM as final.
        if full_crawl and last_verified is not None:
            recovered={**last_verified,"replay_recovery":{"captured_pass":last_verified_pass,
                "failed_pass":pass_number,"reason":reason}}
            return finish(recovered,"",pass_number,"replay_interrupted")
        return finish(None,reason,pass_number,"replay_interrupted")
    for pass_number in range(1, MAX_REPLAY_PASSES + 1):
        payload["assets"] = assets
        try:
            browser_result, error = (browser_call or _run_browser)(payload, budget.remaining())
        except Exception as exc:
            if not full_crawl:
                raise
            # Preserve the existing source fallback for unexpected exceptions
            # while retaining the terminal evidence of deferred candidates.
            return finish(None,"browser_error:"+type(exc).__name__,pass_number,"replay_interrupted")
        if error:
            return failed_replay(error,pass_number)
        if not isinstance(browser_result, dict) or browser_result.get("error"):
            error = (browser_result.get("error", "browser_worker_invalid_output")
                     if isinstance(browser_result, dict) else "browser_worker_invalid_output")
            return failed_replay(error,pass_number)
        truncated = truncated or bool(browser_result.get("events_truncated"))
        verified_pass=False
        if full_crawl:
            capture=browser_result.get("capture")
            verified_pass=_verified_replay(browser_result,payload["document"]["url"])
            if verified_pass:
                last_verified=browser_result
                last_verified_pass=pass_number
            elif isinstance(capture,dict) or pending:
                # A deferred resource requires a verified current capture.
                # Explicit failed/moved/oversized capture is a new observation;
                # do not retry dependencies or substitute an earlier document.
                return finish(browser_result,"",pass_number,"replay_interrupted")
        added = 0
        critical_added=False
        handled_pending=set()
        candidates=browser_result.get("discovered_resources",[])
        if not isinstance(candidates,list):
            candidates=[]
            truncated=True
        if full_crawl:candidates=sorted(candidates,key=_dependency_order)
        for item in candidates:
            if not isinstance(item, dict):
                truncated = True
                continue
            raw_url, resource_type = item.get("url"), item.get("type")
            if not isinstance(raw_url, str) or not isinstance(resource_type, str):
                truncated = True
                continue
            url = _wire_url(raw_url)
            key = (url or raw_url, resource_type)
            if key in pending:
                if key in handled_pending:
                    continue
                row=pending.pop(key)
                handled_pending.add(key)
            else:
                if key in seen:
                    continue
                seen.add(key)
                row = {"url": raw_url[:4096], "type": resource_type, "first_seen_pass": pass_number,
                       "phase": item.get("phase", ""), "status": "blocked", "reason": ""}
                if len(discoveries) < MAX_EVENTS:
                    discoveries.append(row)
                else:
                    truncated = True
                    # Do not fetch candidates we cannot describe in the report.
                    continue
            data_request = (payload.get("full_crawl") is True and resource_type in {"fetch","xhr"}
                            and url in set(payload.get("data_urls",[])))
            script_data_request=(full_crawl and resource_type in {"fetch","xhr"}
                                 and url in set(payload.get("script_data_urls",[])))
            svg_data_request=(full_crawl and resource_type in {"fetch","xhr"}
                              and url in set(payload.get("svg_data_urls",[])))
            if svg_data_request:
                row["approval_type"]="svg_data"
            elif script_data_request:
                row["approval_type"]="script_data"
            elif data_request:
                row["approval_type"]="json"
            icon_request=(resource_type=="other" and url in approved_icons and isinstance(url,str)
                          and origin(url)==origin(payload["document"]["url"])
                          and urlsplit(url).path.lower().endswith((".ico",".png")))
            reason = (("" if origin(raw_url)==origin(payload["document"]["url"])
                        and urlsplit(url).path.lower().endswith(".svg") else "svg_data_url")
                      if svg_data_request
                      else _asset_url_reason(payload["document"]["url"],raw_url,"script") if script_data_request
                      else "" if (data_request and origin(raw_url)==origin(payload["document"]["url"])) or icon_request
                      else _asset_url_reason(payload["document"]["url"], raw_url, resource_type, declared_images))
            if not reason and not policy.can_fetch(raw_url):
                reason = "robots"
            if not reason and resource_type == "image" and urlsplit(raw_url).path == "/_next/image":
                source = _next_image_source(raw_url)
                if not policy.can_fetch(resolve_reference(payload["document"]["url"], source)):
                    reason = "robots"
            if not reason and attempts >= MAX_ASSETS_PER_PAGE:
                reason = "asset_limit"
            if not reason and pass_number == MAX_REPLAY_PASSES:
                reason = "replay_limit"
            if not reason and total_bytes >= MAX_ASSET_BYTES_PER_PAGE:
                reason = "asset_bytes_limit"
            if (not reason and verified_pass and critical_added and _dependency_order(item)>=2
                    and pass_number<MAX_REPLAY_PASSES-1):
                # Spend remaining attempts after the critical chain has had
                # a chance to discover its next layer. Leave at least one
                # usable pass to consider still-requested lower-priority
                # assets. Policy/budget checks run again on rediscovery.
                row.update(status="deferred",reason="priority_deferred")
                pending[key]=row
                handled_pending.add(key)
                continue
            row.update(status="blocked",reason="")
            if not reason:
                attempts += 1
                kind=("render_data" if data_request or script_data_request or svg_data_request else "render_asset") if payload.get("full_crawl") else "asset"
                try:
                    response, transport_error = budget.get(kind, raw_url)
                except Exception as exc:
                    if not full_crawl:
                        raise
                    row["reason"]="dependency_interrupted"
                    denied.append({"url":row["url"],"type":resource_type,"reason":row["reason"]})
                    return finish(None,"browser_error:"+type(exc).__name__,pass_number,"replay_interrupted")
                if response is None or transport_error:
                    reason = transport_error or "fetch_error"
                elif response.status != 200:
                    reason = "http_status"
                    row["http_status"] = response.status
                elif len(response.body) > MAX_ASSET_BYTES_PER_PAGE:
                    reason = "response_too_large"
                elif total_bytes + len(response.body) > MAX_ASSET_BYTES_PER_PAGE:
                    reason = "asset_bytes_limit"
                elif data_request and response.header("content-type").split(";",1)[0].strip().lower() not in {"application/json","application/ld+json"}:
                    reason = "data_content_type"
                elif script_data_request and response.header("content-type").split(";",1)[0].strip().lower() not in _ASSET_TYPES["script"][1]:
                    reason = "script_data_content_type"
                elif svg_data_request and response.header("content-type").split(";",1)[0].strip().lower()!="image/svg+xml":
                    reason = "svg_data_content_type"
                elif svg_data_request and not _valid_svg_data_body(response.body):
                    reason = "svg_data_body"
                elif script_data_request and not _valid_script_data_body(response.body):
                    reason = "script_data_body"
                elif icon_request and response.header("content-type").split(";",1)[0].strip().lower() not in (
                        {"image/png"} if urlsplit(url).path.lower().endswith(".png") else icon_types):
                    reason = "asset_content_type"
                elif icon_request and urlsplit(url).path.lower().endswith(".png") and not _png_icon_body(response.body):
                    reason = "icon_body"
                elif not data_request and not script_data_request and not svg_data_request and not icon_request and response.header("content-type").split(";", 1)[0].strip().lower() not in _ASSET_TYPES[resource_type][1]:
                    reason = "asset_content_type"
                else:
                    entry = _entry(raw_url, response)
                    entry["type"] = resource_type
                    assets.append(entry)
                    total_bytes += len(response.body)
                    row.update(status="fetched", reason="", bytes=len(response.body))
                    added += 1
                    if full_crawl and _dependency_order(item)<2:
                        critical_added=True
            if reason:
                row["reason"] = reason
                denied.append({"url": row["url"], "type": resource_type, "reason": reason})
        if not added:
            return finish(browser_result,"",pass_number,"dependency_not_rediscovered")
    return finish(browser_result,"",MAX_REPLAY_PASSES,"replay_limit")


def render_check(seed: str, urls, fetch, *, max_requests=40, interval=1.05,
                 max_seconds=120.0, wait_seconds=1.0, browser_executable=None,
                 product_token=PRODUCT_TOKEN, mode="scripts", accessibility=False) -> dict:
    """Compare a small, selected sample; the trusted fetcher enforces direct routing.

    ``fetch`` must implement HttpTransport's Claim/deadline_seconds contract.
    Each transport call and the complete browser subprocess share a total budget.
    """
    seed = normalize_retrieval_url(seed)
    scope = origin(seed)
    if scope is None:
        raise ValueError("invalid seed")
    if (not isinstance(max_requests, int) or isinstance(max_requests, bool)
            or not 1 <= max_requests <= MAX_REQUESTS):
        raise ValueError(f"max_requests must be between 1 and {MAX_REQUESTS}")
    if (not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                for v in (interval, max_seconds, wait_seconds))
            or interval <= 0 or not 0 < max_seconds <= 600 or not 0 <= wait_seconds <= 10):
        raise ValueError("invalid time limits")
    if not isinstance(product_token, str) or not product_token:
        raise ValueError("product_token is required")
    if mode not in {"scripts", "browser"}:
        raise ValueError("mode must be scripts or browser")
    if not isinstance(accessibility, bool):
        raise ValueError("accessibility must be a boolean")
    urls = list(urls)
    if not urls or len(urls) > MAX_PAGES or len(set(urls)) != len(urls):
        raise ValueError(f"select between 1 and {MAX_PAGES} unique URLs")
    if any(origin(url) != scope for url in urls):
        raise ValueError("selected URL is outside the seed origin")
    budget = _Budget(fetch, max_requests, interval, max_seconds)
    if importlib.util.find_spec("playwright") is None:
        policy, robots = None, {"status": "skipped", "reason": "playwright_not_installed"}
    else:
        policy, robots = _robots(seed, budget, product_token)
    result = {"kind": "javascript_comparison", "scope": seed, "status": "failed", "complete": False,
              "mode": mode,
              "selection": {"urls": urls, "count": len(urls)},
              "limits": {"max_requests": max_requests, "interval_seconds": interval,
                         "max_seconds": max_seconds, "wait_seconds": wait_seconds,
                         "max_scripts_per_page": MAX_SCRIPTS_PER_PAGE},
              "robots": robots, "requests": budget.requests, "pages": [],
              "limitations": ["Coverage applies only to the selected URLs, not the whole site.",
                              "Only scripts in the original HTML with .js or .mjs paths are fetched.",
                              "Other resources and browser network APIs are blocked; dynamic modules may be missing.",
                              "SEO fields are read from the document DOM, excluding shadow roots."]}
    if mode == "browser":
        result["limits"].update(max_assets_per_page=MAX_ASSETS_PER_PAGE,
                                max_asset_bytes_per_page=MAX_ASSET_BYTES_PER_PAGE,
                                max_replay_passes=MAX_REPLAY_PASSES)
        result["limitations"] = [
            "Coverage applies only to the selected URLs, not the whole site.",
            "Offline replay fetches only typed same-origin script, stylesheet, image and font URLs allowed by robots.txt; redirects, extensionless resources and other types are blocked, except narrowly validated Next image URLs declared in the original HTML.",
            "A GET for a typed asset can still have server-side effects; this mode does not prove that asset URLs are side-effect-free.",
            "Fetch/XHR, API calls, frames, navigation, service workers and sockets are blocked; many applications need them to render.",
            "Dynamic assets are discovered by bounded replays, so delayed, conditional or interaction-dependent resources may be missed.",
            "SEO fields are read from the document DOM, excluding shadow roots; DOM-only links are suggestions and are not automatically crawled.",
            "Body text length and the non-cryptographic FNV-1a fingerprint use normalized visible innerText; the fingerprint is capped at 1,000,000 UTF-16 code units.",
        ]
    for url in urls:
        page = {"url": url, "status": "error", "reason": "", "static": None, "rendered": None,
                "changes": [], "blocked_resources": [], "errors": []}
        result["pages"].append(page)
        if policy is None:
            page["reason"] = ("playwright_not_installed" if robots["status"] == "skipped"
                              else "robots_unavailable")
            continue
        if not policy.can_fetch(url):
            page["reason"] = "robots"
            continue
        response, error = budget.get("page", url)
        if response is None or error:
            page["reason"] = error or "fetch_error"
            continue
        if response.status != 200:
            page["reason"] = "http_status"
            page["http_status"] = response.status
            continue
        content_type = response.header("content-type").split(";", 1)[0].strip().lower()
        if content_type not in {"text/html", "application/xhtml+xml"}:
            page["reason"] = "non_html"
            continue
        if len(response.body) > MAX_DOCUMENT_BYTES:
            page["reason"] = "response_too_large"
            continue
        if mode == "scripts":
            scripts, blocked, truncated = _prepare_scripts(url, response, policy, budget)
        else:
            scripts, blocked, truncated = [], [], False
        page["blocked_resources"] = blocked
        page["events_truncated"] = truncated
        payload = {"document": _entry(url, response), "scripts": scripts,
                   "wait_seconds": wait_seconds, "browser_executable": browser_executable,
                   "user_agent": getattr(fetch, "user_agent", "SeoAuditCrawler"),
                   "mode": mode, "accessibility": accessibility}
        if mode == "browser":
            declared_images, references_truncated = _declared_image_urls(url, response)
            page["events_truncated"] = page["events_truncated"] or references_truncated
            browser_result, browser_error, discoveries, denied, more_truncated, passes = _render_with_assets(
                payload, policy, budget, declared_images)
            page["asset_discoveries"] = discoveries
            page["replay_passes"] = passes
            page["blocked_resources"].extend(denied)
            page["events_truncated"] = page["events_truncated"] or more_truncated
        else:
            browser_result, browser_error = _run_browser(payload, budget.remaining())
        if browser_error:
            page["reason"] = browser_error
            continue
        page["blocked_resources"].extend(browser_result.get("blocked_resources", []))
        page["errors"] = browser_result.get("errors", [])
        page["events_truncated"] = page["events_truncated"] or browser_result.get("events_truncated", False)
        if browser_result.get("error"):
            page["reason"] = browser_result["error"]
            continue
        page["static"] = browser_result["static"]
        page["rendered"] = browser_result["rendered"]
        if mode == "browser":
            page["dom_only_links"] = sorted(set(page["rendered"]["same_origin_links"])
                                           - set(page["static"]["same_origin_links"]))
        if accessibility:
            page["accessibility"] = browser_result.get("accessibility", {
                "status": "failed", "reason": "accessibility_result_missing"})
            if (not isinstance(page["accessibility"], dict)
                    or page["accessibility"].get("status") != "complete"):
                page["errors"].append({"phase": "rendered", "type": "accessibility",
                                       "message": "accessibility_check_incomplete"})
        fields = ("title", "descriptions", "h1", "canonical", "meta_robots", "same_origin_links")
        if mode == "browser":
            fields += ("h2", "image_count", "body_text_length", "body_text_fnv1a32")
        for key in fields:
            if page["static"].get(key) != page["rendered"].get(key):
                page["changes"].append({"field": key, "static": page["static"].get(key),
                                        "rendered": page["rendered"].get(key)})
        if page["blocked_resources"] or page["errors"] or page["events_truncated"]:
            page["status"], page["reason"] = "partial", "blocked_resources_or_errors"
        else:
            page["status"], page["reason"] = "ok", "compared"
    compared = sum(page["static"] is not None and page["rendered"] is not None for page in result["pages"])
    if compared:
        result["status"] = "complete" if all(page["status"] == "ok" for page in result["pages"]) else "partial"
    result["complete"] = result["status"] == "complete"
    return result


_INIT_SCRIPT = r"""(() => {
  const report = console.debug.bind(console);
  const disable = name => {
    try {
      Object.defineProperty(globalThis, name, {configurable: false, writable: false,
        value: function (...args) {
          report('__seo_blocked__' + JSON.stringify({type: name, url: String(args[0] || '').slice(0, 512)}));
          throw new DOMException('Blocked by the SEO comparison', 'SecurityError');
        }});
    } catch (_) {}
  };
  for (const name of ['WebSocket', 'WebTransport', 'RTCPeerConnection',
    'webkitRTCPeerConnection', 'Worker', 'SharedWorker']) disable(name);
})();"""

_INIT_BROWSER_SCRIPT = _INIT_SCRIPT + r"""(() => {
  const report = (name, url = '') => console.debug('__seo_blocked__' + JSON.stringify(
    {type: name, url: String(url).slice(0, 512)}));
  try { Object.defineProperty(globalThis, 'fetch', {configurable: false, writable: false,
    value: (url) => { report('fetch', url); return Promise.reject(new DOMException('Blocked', 'SecurityError')); }}); } catch (_) {}
  for (const name of ['XMLHttpRequest', 'EventSource']) {
    try { Object.defineProperty(globalThis, name, {configurable: false, writable: false,
      value: function (url) { report(name, url); throw new DOMException('Blocked', 'SecurityError'); }}); } catch (_) {}
  }
  try { Object.defineProperty(navigator, 'sendBeacon', {configurable: false, writable: false,
    value: (url) => { report('sendBeacon', url); return false; }}); } catch (_) {}
  try { Object.defineProperty(globalThis, 'open', {configurable: false, writable: false,
    value: (url) => { report('window.open', url); return null; }}); } catch (_) {}
  for (const name of ['submit', 'requestSubmit']) {
    try { Object.defineProperty(HTMLFormElement.prototype, name, {configurable: false, writable: false,
      value: function () { report('form.' + name, this.action); }}); } catch (_) {}
  }
  addEventListener('submit', event => { event.preventDefault(); report('form.submit', event.target.action); }, true);
})();"""

# Keep non-network side effects disabled. Fetch/XHR are left to the
# offline route interceptor only in explicitly configured full-crawl replay.
_INIT_CRAWL_SCRIPT = _INIT_SCRIPT + r"""(() => {
  const report = (name, url = '') => console.debug('__seo_blocked__' + JSON.stringify(
    {type: name, url: String(url).slice(0,512)}));
  for (const name of ['EventSource']) {
    try { Object.defineProperty(globalThis,name,{configurable:false,writable:false,
      value:function(url){report(name,url);throw new DOMException('Blocked','SecurityError');}}); } catch (_) {}
  }
  try { Object.defineProperty(navigator,'sendBeacon',{configurable:false,writable:false,
    value:(url)=>{report('sendBeacon',url);return false;}}); } catch (_) {}
  try { Object.defineProperty(globalThis,'open',{configurable:false,writable:false,
    value:(url)=>{report('window.open',url);return null;}}); } catch (_) {}
  for (const name of ['submit','requestSubmit']) {
    try { Object.defineProperty(HTMLFormElement.prototype,name,{configurable:false,writable:false,
      value:function(){report('form.'+name,this.action);}}); } catch (_) {}
  }
  addEventListener('submit',event=>{event.preventDefault();report('form.submit',event.target.action);},true);
})();"""


_EXTRACT_SCRIPT = r"""extended => {
  let truncated = false;
  const clean = value => {
    value = String(value || '').replace(/\s+/g, ' ').trim();
    if (value.length > 4096) truncated = true;
    return value.slice(0, 4096);
  };
  const take = nodes => { if (nodes.length > 1000) truncated = true; return nodes.slice(0, 1000); };
  const named = name => take(Array.from(document.querySelectorAll('meta')).filter(
      node => (node.getAttribute('name') || '').trim().toLowerCase() === name))
      .filter(node => node.hasAttribute('content')).map(node => clean(node.getAttribute('content')));
  const canonicals = take(Array.from(document.querySelectorAll('link[href]')).filter(node =>
      (node.getAttribute('rel') || '').toLowerCase().split(/\s+/).includes('canonical')))
      .map(node => clean(node.href)).filter(Boolean);
  const links = take(Array.from(document.querySelectorAll('a[href]'))).map(node => clean(node.href)).filter(Boolean);
  const headings = take(Array.from(document.querySelectorAll('h1'))).map(node => clean(node.textContent));
  const title = clean(document.title);
  if (document.title.length > 4096 || headings.some(x => x.length === 4096) ||
      canonicals.some(x => x.length > 4096) || links.some(x => x.length > 4096)) truncated = true;
  const result = {title, descriptions: named('description'), h1: headings, canonical: canonicals,
                  meta_robots: named('robots'), links, truncated};
  if (extended) {
    result.h2 = take(Array.from(document.querySelectorAll('h2'))).map(node => clean(node.textContent));
    result.image_count = document.querySelectorAll('img').length;
    const body = String(document.body?.innerText || '').replace(/\s+/g, ' ').trim();
    result.body_text_length = body.length;
    // FNV-1a is a compact comparison fingerprint, not a cryptographic hash.
    let hash = 2166136261;
    const maxText = 1000000;
    if (body.length > maxText) truncated = true;
    for (let i = 0; i < Math.min(body.length, maxText); i++) {
      hash ^= body.charCodeAt(i);
      hash = Math.imul(hash, 16777619);
    }
    result.body_text_fnv1a32 = (hash >>> 0).toString(16).padStart(8, '0');
    result.truncated = truncated;
  }
  return result;
}"""


def _trusted_linux_chrome(path):
    # Fixed package location only. Refuse symlinks, non-root ownership,
    # writable path components and non-executable/non-regular targets.
    # This is path admission, not a substitute for OS package verification.
    import stat
    try:
        for member in (path, *path.parents):
            info=member.lstat()
            if info.st_uid!=0 or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                return False
            if member==path:
                if not stat.S_ISREG(info.st_mode) or not info.st_mode & stat.S_IXUSR:
                    return False
            elif not stat.S_ISDIR(info.st_mode):
                return False
        return True
    except OSError:
        return False


def _browser_executable(value):
    if value:
        return str(value)
    if sys.platform=="linux" and os.environ.get("SEOSLED_LINUX_CHROME")=="1":
        path=Path("/opt/google/chrome/chrome")
        if _trusted_linux_chrome(path):
            return str(path)
        # Never launch an untrusted system path. Keep the protected
        # Playwright default; there is no sandbox-relaxing retry.
        return None
    if sys.platform=="win32":
        for path in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                     r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                     r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
            if Path(path).is_file():
                return path
    return None  # An installed Playwright Chromium may be available on other systems.


def _snapshot(raw, page_url):
    scope = origin(page_url)
    canonical = []
    for url in raw["canonical"]:
        url = normalize_retrieval_url(url)
        if origin(url) is not None and url not in canonical:
            canonical.append(url)
    links = sorted({normalize_retrieval_url(url) for url in raw["links"] if origin(url) == scope})
    result = {"title": raw["title"], "descriptions": raw["descriptions"], "h1": raw["h1"],
              "canonical": canonical, "meta_robots": raw["meta_robots"], "same_origin_links": links}
    for key in ("h2", "image_count", "body_text_length", "body_text_fnv1a32"):
        if key in raw:
            result[key] = raw[key]
    return result


@contextmanager
def _browser_session(payload):
    from playwright.sync_api import sync_playwright
    # Reserve a port without listening. Chromium's proxy has nowhere to connect;
    # <-loopback> removes Chromium's implicit local-address proxy bypass.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as dead_proxy:
        dead_proxy.bind(("127.0.0.1", 0))
        proxy = f"http://127.0.0.1:{dead_proxy.getsockname()[1]}"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True, chromium_sandbox=True,
                executable_path=_browser_executable(payload.get("browser_executable")),
                proxy={"server": proxy, "bypass": "<-loopback>"},
                args=["--disable-background-networking", "--disable-component-update",
                      "--disable-domain-reliability", "--disable-features=WebTransport,OptimizationHints,MediaRouter",
                      "--disable-quic", "--disable-sync", "--no-pings", "--no-first-run",
                      "--host-resolver-rules=MAP * ~NOTFOUND",
                      "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
            )
            try:
                yield browser
            finally:
                browser.close()


def _inline_frame_metrics(page):
    frames=[f for f in page.frames if f!=page.main_frame and f.url=="about:srcdoc"]
    result={"observed":len(frames),"items":[],"truncated":len(frames)>8}
    for frame in frames[:8]:
        try:
            canvas=frame.locator("canvas").count()
            svg=frame.locator("svg").count()
            if frame.url!="about:srcdoc":
                result["items"].append({"status":"unavailable"})
                continue
            result["items"].append({"status":"observed","canvas_count":min(canvas,10000),
                                    "svg_count":min(svg,10000),"truncated":canvas>10000 or svg>10000})
        except Exception:
            result["items"].append({"status":"unavailable"})
    return result

def _navigation_capture_failure(page,document_url,blocked_main):
    # The attempted target is reported in blocked_resources, never
    # substituted for the actual observed browser address.
    address=page.url
    if address!=document_url:
        return {"final_url":address[:4096],"reason":"document_url_changed"}
    if blocked_main:
        return {"final_url":address[:4096],"reason":"document_navigation_blocked"}
    return None


def _navigate_full_document(page,document_url,wait_seconds,blocked_main,*,error_type,timeout_type):
    """Wait for source readiness or a terminal, observed navigation block.

    A blocked navigation can supersede the initial document before its
    DOMContentLoaded event, leaving a lifecycle wait or DOM evaluation
    waiting for a document we deliberately refused. Register readiness
    before navigation, wait for commit, then pump events in short slices.
    Keep the existing 30s navigation ceiling and parent process deadline.
    Do not substitute an attempted target for the browser's actual URL.
    """
    ready=[False]
    page.on("domcontentloaded",lambda *_:ready.__setitem__(0,True))
    deadline=time.monotonic()+30
    try:
        page.goto(document_url,wait_until="commit",timeout=30_000)
        while True:
            if blocked_main():return _navigation_capture_failure(page,document_url,True)
            if ready[0]:break
            remaining=deadline-time.monotonic()
            if remaining<=0:raise timeout_type("source document readiness deadline")
            page.wait_for_timeout(min(20,remaining*1000))
        # Wait the configured post-DOM delay, while retaining the ability
        # to stop on a newly blocked main-document navigation.
        end=time.monotonic()+wait_seconds
        while True:
            if blocked_main():return _navigation_capture_failure(page,document_url,True)
            remaining=end-time.monotonic()
            # Same-document History API changes may be temporary during
            # hydration. Preserve the final-address check at the end of
            # the configured wait, as in the original renderer.
            if remaining<=0:return _navigation_capture_failure(page,document_url,False)
            page.wait_for_timeout(min(20,remaining*1000))
    except error_type:
        # Only a positively observed blocked main request authorizes
        # recovery from a navigation exception. All unrelated errors
        # retain the existing failure path.
        if blocked_main():
            return _navigation_capture_failure(page,document_url,True)
        raise


def _worker(payload, shared_browser=None):
    # Lazy import keeps the static crawler usable without Playwright installed.
    try:
        from playwright.sync_api import sync_playwright, Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError
    except ImportError:
        return {"error": "playwright_not_installed"}

    document = payload["document"]
    scripts = {row["url"]: row for row in payload["scripts"]}
    extended = payload.get("mode") == "browser"
    full_crawl = payload.get("full_crawl") is True
    allowed_data = set(payload.get("data_urls",[])) if full_crawl else set()
    if full_crawl:
        allowed_data.update(payload.get("script_data_urls",[]))
        allowed_data.update(payload.get("svg_data_urls",[]))
    allowed_icons = set(payload.get("icon_urls",[])) if full_crawl else set()
    rendered_html = None
    capture = None
    assets = {(row["url"], row["type"]): row for row in payload.get("assets", [])}
    blocked, errors, discovered = [], [], []
    discovered_keys = set()
    truncated = [False]
    accessibility_result = None

    def record(bucket, item):
        if len(blocked) + len(errors) < MAX_EVENTS:
            bucket.append(item)
        else:
            truncated[0] = True

    with (nullcontext(shared_browser) if shared_browser is not None else _browser_session(payload)) as browser:
        snapshots = []
        for enabled in ((True,) if full_crawl else (False, True)):
            phase = "rendered" if enabled else "static"
            context = browser.new_context(java_script_enabled=enabled, offline=True,
                                          service_workers="block", accept_downloads=False,
                                          user_agent=payload["user_agent"])
            try:
                context.add_init_script(_INIT_CRAWL_SCRIPT if full_crawl else _INIT_BROWSER_SCRIPT if extended else _INIT_SCRIPT)

                def on_websocket(ws):
                    record(blocked, {"phase": phase, "url": ws.url[:4096], "type": "websocket",
                                     "reason": "network_disabled"})
                    ws.close()

                context.route_web_socket("**/*", on_websocket)
                page = context.new_page()
                served_document = [False]
                blocked_main = [False]

                def intercept(route):
                    request = route.request
                    url = _wire_url(request.url)
                    if (request.method == "GET" and request.is_navigation_request()
                            and request.frame == page.main_frame and not served_document[0]
                            and url == document["url"]):
                        served_document[0] = True
                        route.fulfill(status=200, headers=document["headers"],
                                      body=base64.b64decode(document["body"]))
                    elif (request.method == "GET" and request.resource_type == "script"
                          and not extended and url in scripts):
                        entry = scripts[url]
                        route.fulfill(status=200, headers=entry["headers"],
                                      body=base64.b64decode(entry["body"]))
                    elif (extended and request.method == "GET" and not request.is_navigation_request()
                          and (url, request.resource_type) in assets
                          and (request.resource_type not in {"fetch","xhr"} or url in allowed_data)):
                        entry = assets[(url, request.resource_type)]
                        route.fulfill(status=200, headers=entry["headers"],
                                      body=base64.b64decode(entry["body"]))
                    else:
                        if (extended and request.method == "GET" and not request.is_navigation_request()
                                and (request.resource_type in _ASSET_TYPES
                                     or (full_crawl and request.resource_type in {"fetch","xhr"} and url in allowed_data)
                                     or (full_crawl and request.resource_type=="other" and url in allowed_icons))):
                            key = (url, request.resource_type)
                            if len(request.url) > 4096:
                                truncated[0] = True
                            elif key not in discovered_keys:
                                discovered_keys.add(key)
                                if len(discovered) < MAX_EVENTS:
                                    discovered.append({"phase": phase, "url": request.url[:4096],
                                                       "type": request.resource_type})
                                else:
                                    truncated[0] = True
                        event={"phase": phase, "url": request.url[:4096],
                               "type": request.resource_type,
                               "method": request.method, "reason": "network_disabled"}
                        if request.is_navigation_request():
                            try:
                                event["navigation_frame"]="main" if request.frame==page.main_frame else "subframe"
                            except Exception:
                                event["navigation_frame"]="unknown"
                        if full_crawl and event.get("navigation_frame")=="main":
                            blocked_main[0]=True
                        record(blocked,event)
                        route.abort("blockedbyclient")

                def on_console(message):
                    text = message.text
                    if text.startswith("__seo_blocked__"):
                        try:
                            item = json.loads(text[len("__seo_blocked__"):])
                            record(blocked, {"phase": phase, "type": item.get("type", "api"),
                                             "url": str(item.get("url", ""))[:4096],
                                             "reason": "network_disabled"})
                        except ValueError:
                            pass
                    elif message.type == "error":
                        # DevTools emits this diagnostic for our route.abort. Keep
                        # it in blocked_resources, but do not mislabel it as a JS
                        # error. A matching console.error from page code stays.
                        location = message.location
                        resource_error = text in {
                            "Failed to load resource: net::ERR_BLOCKED_BY_CLIENT",
                            "Failed to load resource: net::ERR_BLOCKED_BY_CLIENT.Inspector",
                        }
                        is_blocked_resource = (location.get("line", 0) == 0
                            and location.get("column", 0) == 0
                            and any(item.get("phase") == phase and item.get("url") == location.get("url")
                                    for item in blocked))
                        if not (resource_error and is_blocked_resource):
                            record(errors, {"phase": phase, "type": "console", "message": text[:512]})

                context.route("**/*", intercept)
                page.on("console", on_console)
                page.on("pageerror", lambda error: record(
                    errors, {"phase": phase, "type": "javascript", "message": str(error)[:512]}))
                if full_crawl:
                    capture=_navigate_full_document(page,document["url"],payload["wait_seconds"],
                        lambda:blocked_main[0],error_type=PlaywrightError,timeout_type=PlaywrightTimeoutError)
                    if capture is None:
                        # Serialize only a still-attributed document. Check
                        # again after evaluations, because a navigation can
                        # race the capture. A known block is terminal.
                        try:
                            rendered_html = page.evaluate("""limit => {
                                const html = document.documentElement?.outerHTML || '';
                                return html.length <= limit ? html : null;
                            }""",MAX_DOCUMENT_BYTES)
                            capture=_navigation_capture_failure(page,document["url"],blocked_main[0])
                            if capture is None:
                                capture={"final_url":page.url[:4096],"reason":"captured"}
                                if rendered_html is None:
                                    capture["reason"]="document_size_limit"
                                elif not rendered_html:
                                    capture["reason"]="document_empty"
                                else:
                                    capture["inline_frames"]=_inline_frame_metrics(page)
                                    query_encoding=legacy_html_encoding(page.evaluate("()=>document.characterSet"))
                                    if query_encoding:
                                        capture["query_encoding"]=query_encoding
                                    failure=_navigation_capture_failure(page,document["url"],blocked_main[0])
                                    if failure:capture=failure
                        except PlaywrightError:
                            if not blocked_main[0]:raise
                            capture=_navigation_capture_failure(page,document["url"],True)
                    if capture["reason"]!="captured":
                        rendered_html=None
                else:
                    page.goto(document["url"], wait_until="domcontentloaded", timeout=30_000)
                    if enabled and payload["wait_seconds"]:
                        page.wait_for_timeout(payload["wait_seconds"] * 1000)
                    raw = page.evaluate(_EXTRACT_SCRIPT, extended)
                    truncated[0] = truncated[0] or bool(raw["truncated"])
                    snapshots.append(_snapshot(raw, document["url"]))
                if enabled and payload.get("accessibility") and (not full_crawl or capture["reason"]=="captured"):
                    try:
                        from web_quality import audit_accessibility
                        html = page.content()
                        accessibility_result = audit_accessibility(html, source="isolated_rendered_dom")
                    except Exception as exc:
                        accessibility_result = {"status": "failed", "reason":
                                                "accessibility_error:" + type(exc).__name__}
            finally:
                context.close()
    result = {"blocked_resources": blocked,"errors":errors,"events_truncated":truncated[0]}
    if full_crawl:
        result["rendered_html"]=rendered_html
        result["capture"]=capture
        result["event_log_version"]=2
    else:
        result.update(static=snapshots[0],rendered=snapshots[1])
    if extended:
        result["discovered_resources"] = discovered
    if payload.get("accessibility"):
        result["accessibility"] = accessibility_result
    return result


def _worker_main():
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        result = _worker(payload)
    except Exception as exc:
        # Avoid leaking browser environment, paths, or URL query parameters.
        result = {"error": "browser_error:" + type(exc).__name__}
    sys.stdout.write(json.dumps(result, ensure_ascii=True, allow_nan=False))


# JSON-lines protocol, used only by the local parent process. One bounded
# payload/result at a time, fresh browser context on every replay.
_STREAM_LIMIT = 32*1024*1024


def _crawl_worker_main():
    try:
        first=sys.stdin.buffer.readline(_STREAM_LIMIT+1)
        if not first or len(first)>_STREAM_LIMIT:
            return
        payload=json.loads(first)
        if payload.get("full_crawl") is not True:
            return
        with _browser_session(payload) as browser:
            for _ in range(64):
                if payload.get("full_crawl") is not True:
                    return
                result=_worker(payload,shared_browser=browser)
                data=json.dumps(result,ensure_ascii=True,allow_nan=False).encode("utf-8")
                if len(data)>=_STREAM_LIMIT:
                    data=b'{"error":"browser_output_limit"}'
                sys.stdout.buffer.write(data+b"\n")
                sys.stdout.buffer.flush()
                raw=sys.stdin.buffer.readline(_STREAM_LIMIT+1)
                if not raw or len(raw)>_STREAM_LIMIT:
                    return
                payload=json.loads(raw)
    except Exception as exc:
        try:
            sys.stdout.write(json.dumps({"error":"browser_error:"+type(exc).__name__})+"\n")
            sys.stdout.flush()
        except Exception:
            pass


if __name__ == "__main__" and sys.argv[1:] == ["--worker"]:
    _worker_main()
elif __name__ == "__main__" and sys.argv[1:] == ["--crawl-worker"]:
    _crawl_worker_main()
