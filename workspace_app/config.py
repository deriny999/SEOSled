"""Frozen crawl settings and local workspace path policy."""
from __future__ import annotations

import ipaddress
import json
import math
import os
import sys
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from crawler import Profile, origin, MAX_DOCUMENT_BYTES, DOCUMENT_LIMITS
from crawler_cli import DEFAULT_ASSET_BYTES, PRODUCT_TOKEN, VERSION
from release_version import RELEASE_VERSION
from url_resolution import normalize_retrieval_url, resolve_reference, has_url_controls

SOURCE = Path(__file__).resolve().parents[1]
ENGINE_VERSION = VERSION
APP_VERSION = RELEASE_VERSION
ANALYSIS_PROFILES = {"quick", "standard", "deep"}


def default_workspace() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "SEOSled" / "data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "SEOSled"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "seosled"


def workspace_path(path: Path | str) -> Path:
    root = Path(path).expanduser().resolve()
    if root == SOURCE or SOURCE in root.parents or root in SOURCE.parents:
        raise ValueError("workspace must be separate from the source tree")
    if str(root).startswith(("\\\\", "//")):
        raise ValueError("use a local disk, not a network workspace")
    return root


def uid(value: str) -> str:
    try:
        result = UUID(value).hex
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("invalid identifier") from exc
    if value not in {result, str(UUID(result))}:
        raise ValueError("invalid identifier")
    return result


def clean_name(value: str, limit: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or any(ord(c) < 32 for c in value):
        raise ValueError("invalid name")
    return value.strip()


def checked_seed(value: str) -> str:
    if not isinstance(value, str) or len(value) > 8192 or not value.strip():
        raise ValueError("invalid site URL")
    if has_url_controls(value):raise ValueError("invalid site URL")
    value = value.strip()
    if any(ord(c) < 33 or ord(c) == 127 for c in value) or "\\" in value:
        raise ValueError("invalid site URL")
    result = resolve_reference(value, value)
    scope = origin(result)
    if scope is None or urlsplit(result).username is not None:
        raise ValueError("provide an explicit public http:// or https:// URL")
    host = scope[1].rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("localhost is not a crawl target")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:
            raise ValueError("provide a public domain")
    else:
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError("private or special addresses are not allowed")
    return result


def _number(value, label, low, high, *, integer=False):
    if integer:
        if type(value) is not int or not low <= value <= high:
            raise ValueError(label + " is outside its supported range")
    elif type(value) not in {int, float} or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(label + " is outside its supported range")
    return value


def make_config(seed: str, options: dict | None = None) -> dict:
    seed = checked_seed(seed)
    options = dict(options or {})
    defaults = {
        "mode": "spider", "entry_urls": [], "sitemap_urls": [],
        "resources": False, "probe_sitemap": True, "canonical_targets": True, "page_first": True,
        "request_interval": 1.05, "timeout_seconds": 10.0, "max_attempts": 3, "max_discovered": 25000,
        "max_requests": 100000, "max_seconds": 86400, "max_asset_bytes": DEFAULT_ASSET_BYTES,
        "max_pages":None,"max_assets":None,
        "rendering":"static","render_strategy":"full","render_timeout":60.0,"render_wait":1.0,"render_max_requests":40,"render_data_urls":[],"render_script_data_urls":[],"render_svg_data_urls":[],
        "analysis_profile": "standard", "reuse_connections": True, "reuse_responses": True,
        "concurrency":1, "max_document_bytes":MAX_DOCUMENT_BYTES,
    }
    if set(options) - set(defaults):
        raise ValueError("unknown crawl configuration field")
    config = {**defaults, **options}
    if config["mode"] not in {"spider", "list"} or config["analysis_profile"] not in ANALYSIS_PROFILES:
        raise ValueError("invalid crawl or analysis profile")
    if config["rendering"] not in {"static","javascript"} or config["render_strategy"] not in {"full","adaptive"} or (config["rendering"]!="javascript" and config["render_strategy"]!="full"):
        raise ValueError("invalid rendering mode")
    _number(config["concurrency"],"concurrency",1,8,integer=True)
    if config["rendering"]=="javascript" and config["concurrency"]>2:
        raise ValueError("JavaScript mode supports at most two browser lanes")
    if type(config["max_document_bytes"]) is not int or config["max_document_bytes"] not in DOCUMENT_LIMITS:
        raise ValueError("unsupported document limit")
    if config["max_document_bytes"]>MAX_DOCUMENT_BYTES and (config["rendering"]!="static" or config["concurrency"]>2):
        raise ValueError("large documents require static mode and at most two lanes")
    _number(config["render_timeout"],"render_timeout",1,180)
    _number(config["render_wait"],"render_wait",0,10)
    _number(config["render_max_requests"],"render_max_requests",0,100,integer=True)
    config["render_timeout"]=float(config["render_timeout"])
    config["render_wait"]=float(config["render_wait"])
    if not isinstance(config["render_data_urls"],list) or len(config["render_data_urls"])>100:
        raise ValueError("render_data_urls must contain up to 100 exact URLs")
    approved=[]
    for url in config["render_data_urls"]:
        if not isinstance(url,str) or not url.strip() or len(url)>4096 or "#" in url or "\\" in url or any(ord(c)<32 for c in url):
            raise ValueError("invalid approved JSON URL")
        value=resolve_reference(seed,url.strip())
        if origin(value)!=origin(seed):
            raise ValueError("approved JSON URLs must stay on the selected origin")
        approved.append(value)
    config["render_data_urls"]=list(dict.fromkeys(approved))
    if not isinstance(config["render_script_data_urls"],list) or len(config["render_script_data_urls"])>100:
        raise ValueError("render_script_data_urls must contain up to 100 exact URLs")
    scripts=[]
    for url in config["render_script_data_urls"]:
        if not isinstance(url,str) or not url or len(url)>4096 or "#" in url or "\\" in url or any(c.isspace() for c in url) or has_url_controls(url):
            raise ValueError("invalid approved script data URL")
        value=resolve_reference(seed,url)
        if origin(value)!=origin(seed) or not urlsplit(value).path.lower().endswith((".js",".mjs")):
            raise ValueError("approved script data URLs must be exact same-origin .js/.mjs files")
        scripts.append(value)
    config["render_script_data_urls"]=list(dict.fromkeys(scripts))
    if scripts:
        from render_check import _wire_url
        script_wire={_wire_url(url) for url in scripts}
        if "" in script_wire or script_wire.intersection(_wire_url(url) for url in approved):
            raise ValueError("overlapping or invalid typed dependency URLs")
    if not isinstance(config["render_svg_data_urls"],list) or len(config["render_svg_data_urls"])>100:
        raise ValueError("render_svg_data_urls must contain up to 100 exact URLs")
    svgs=[]
    for url in config["render_svg_data_urls"]:
        if not isinstance(url,str) or not url or len(url)>4096 or "#" in url or "\\" in url or any(c.isspace() for c in url) or has_url_controls(url):
            raise ValueError("invalid approved SVG data URL")
        value=resolve_reference(seed,url)
        if origin(value)!=origin(seed) or not urlsplit(value).path.lower().endswith(".svg"):
            raise ValueError("approved SVG data URLs must be exact same-origin .svg files")
        svgs.append(value)
    config["render_svg_data_urls"]=list(dict.fromkeys(svgs))
    if svgs:
        from render_check import _wire_url
        svg_wire={_wire_url(url) for url in svgs}
        if "" in svg_wire or svg_wire.intersection(_wire_url(url) for url in (*approved,*scripts)):
            raise ValueError("overlapping or invalid typed dependency URLs")
    for name in ("resources", "probe_sitemap", "canonical_targets", "page_first", "reuse_connections", "reuse_responses"):
        if type(config[name]) is not bool:
            raise ValueError(name + " must be boolean")
    for name, low, high in (
        ("max_discovered", 7, 5000000), ("max_requests", 1, 10000000),
        ("max_attempts", 1, 10), ("max_asset_bytes", 1024, 50*1024*1024),
    ):
        _number(config[name], name, low, high, integer=True)
    for name in ("max_pages","max_assets"):
        if config[name] is not None:
            _number(config[name],name,1,5000000,integer=True)
    for name, low, high in (("request_interval", 0.1, 120), ("timeout_seconds", 1, 120), ("max_seconds", 1, 604800)):
        config[name] = float(_number(config[name], name, low, high))
    for name in ("entry_urls", "sitemap_urls"):
        items = config[name]
        if not isinstance(items, list) or len(items) > 50000:
            raise ValueError(name + " must be a bounded URL list")
        resolved = []
        for item in items:
            if not isinstance(item, str) or not item.strip() or len(item) > 8192 or "\\" in item or any(ord(c) < 32 for c in item):
                raise ValueError("invalid entry URL")
            target = resolve_reference(seed, item.strip())
            if origin(target) != origin(seed):
                raise ValueError("entries must be on the selected site's origin")
            resolved.append(target)
        config[name] = list(dict.fromkeys(resolved))
    if config["mode"] == "list":
        if not config["entry_urls"] or config["sitemap_urls"]:
            raise ValueError("list mode needs explicit URLs and no sitemap list")
        config["probe_sitemap"] = False
    if len(config["entry_urls"]) + len(config["sitemap_urls"]) > 50000:
        raise ValueError("too many initial URLs")
    return config


def profile_for(seed: str, config: dict) -> Profile:
    return Profile(
        seed=seed, product_token=PRODUCT_TOKEN,
        lease_seconds=max(30,config["timeout_seconds"]+15+
                          (config.get("render_timeout",60.0) if config.get("rendering","static")=="javascript" else 0)) ,
        request_interval=config["request_interval"], max_attempts=config["max_attempts"],
        max_discovered=config["max_discovered"], entry_urls=tuple(config["entry_urls"]),
        resources=config["resources"], sitemap_urls=tuple(config["sitemap_urls"]),
        probe_sitemap=config["probe_sitemap"], canonical_targets=config["canonical_targets"],
        mode=config["mode"], page_first=config["page_first"],
        max_pages=config.get("max_pages"),max_assets=config.get("max_assets"),
        rendering=config.get("rendering","static"),render_strategy=config.get("render_strategy","full"),render_timeout=config.get("render_timeout",60.0),
        render_wait=config.get("render_wait",1.0),render_max_requests=config.get("render_max_requests",40),
        render_data_urls=tuple(config.get("render_data_urls",[])),render_script_data_urls=tuple(config.get("render_script_data_urls",[])),render_svg_data_urls=tuple(config.get("render_svg_data_urls",[])),concurrency=config.get("concurrency",1),
        max_document_bytes=config.get("max_document_bytes",MAX_DOCUMENT_BYTES),
    )


def json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
