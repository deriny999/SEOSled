"""Command-line entry point for the read-only SEO crawler."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, sleep, time

from crawler import Crawl, MAX_DOCUMENT_BYTES, Profile, origin
from crawl_runner import run_crawl
from crawl_status import read_progress, read_tasks
from url_resolution import normalize_retrieval_url


VERSION = "0.6.0-dev.22"
PRODUCT_TOKEN = "SeoAuditCrawler"
DEFAULT_ASSET_BYTES = 8 * 1024 * 1024


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def positive_seconds(value: str) -> float:
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("expected a positive finite number of seconds")
    return seconds


@contextmanager
def atomic_text_output(path: Path, *, encoding: str = "utf-8", newline: str = "\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding=encoding, newline=newline, dir=path.parent, prefix=".crawl-", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            yield stream
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_json(path: Path | None, document: dict) -> None:
    if path is None:
        print(json.dumps(document, indent=2, ensure_ascii=True, allow_nan=False))
        return
    with atomic_text_output(path) as stream:
        json.dump(document, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def dom_entries(report: dict, seed: str, limit: int) -> list[str]:
    """Import positive same-origin DOM links from an explicit browser report."""
    scope = origin(seed)
    if (
        not isinstance(report, dict) or report.get("kind") != "javascript_comparison"
        or not isinstance(report.get("scope"), str) or scope is None or origin(report["scope"]) != scope
        or not isinstance(report.get("pages"), list)
    ):
        raise ValueError("DOM report must describe the crawl origin")
    entries: set[str] = set()
    for page in report["pages"]:
        if not isinstance(page, dict) or not isinstance(page.get("dom_only_links"), list):
            continue
        if not isinstance(page.get("url"), str) or origin(page["url"]) != scope or not page.get("rendered"):
            continue
        for value in page["dom_only_links"]:
            if not isinstance(value, str) or origin(value) != scope:
                raise ValueError("DOM report contains an invalid or out-of-origin URL")
            entries.add(normalize_retrieval_url(value))
    return sorted(entries)[:limit]


def load_entries(path: Path) -> list[str]:
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("URL list exceeds 8 MiB")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".csv":
            rows = csv.DictReader(stream)
            names = {name.strip().lower(): name for name in rows.fieldnames or []}
            column = names.get("url") or names.get("address")
            if not column:
                raise ValueError("CSV needs a URL or Address column")
            return [row[column].strip() for row in rows if row.get(column) and row[column].strip()]
        return [line.strip() for line in stream if line.strip() and not line.lstrip().startswith("#")]


def run_live(args: argparse.Namespace) -> int:
    from http_transport import HttpTransport

    bind_address = getattr(args, "bind_address", None)
    if args.output is not None:
        state_paths = [args.db, Path(str(args.db) + "-wal"), Path(str(args.db) + "-shm")]
        if args.output.resolve() in {path.resolve() for path in state_paths}:
            raise ValueError("crawl output must be separate from SQLite state")
    extra_entries = []
    for path in getattr(args, "url_file", []):
        if path.resolve() == args.db.resolve() or (args.output is not None and path.resolve() == args.output.resolve()):
            raise ValueError("URL input must be separate from database and output")
        extra_entries.extend(load_entries(path))
    imported_from_files = len(extra_entries)
    dom_report = getattr(args, "dom_report", None)
    if dom_report is not None:
        if args.output is not None and args.output.resolve() == dom_report.resolve():
            raise ValueError("crawl output must be separate from the DOM report")
        notes = json.loads(dom_report.read_text(encoding="utf-8-sig"))
        extra_entries.extend(dom_entries(notes, args.seed, args.dom_entry_limit))
    max_asset_bytes = getattr(args, "max_asset_bytes", DEFAULT_ASSET_BYTES)
    rendering=getattr(args,"rendering","static")
    render_timeout=getattr(args,"render_timeout",60.0)
    from url_resolution import resolve_reference
    approved=getattr(args,"render_data_url",[])
    if any(not url.strip() or "#" in url or "\\" in url or len(url)>4096 for url in approved):
        raise ValueError("invalid exact JSON URL")
    data_urls=tuple(dict.fromkeys(resolve_reference(args.seed,url) for url in approved))
    approved_scripts=getattr(args,"render_script_data_url",[])
    if any(not url.strip() or "#" in url or "\\" in url or len(url)>4096 or any(c.isspace() for c in url) for url in approved_scripts):
        raise ValueError("invalid exact script data URL")
    script_data_urls=tuple(dict.fromkeys(resolve_reference(args.seed,url) for url in approved_scripts))
    approved_svgs=getattr(args,"render_svg_data_url",[])
    if any(not url.strip() or "#" in url or "\\" in url or len(url)>4096 or any(c.isspace() for c in url) for url in approved_svgs):
        raise ValueError("invalid exact SVG data URL")
    svg_data_urls=tuple(dict.fromkeys(resolve_reference(args.seed,url) for url in approved_svgs))
    profile = Profile(
        seed=args.seed,
        product_token=PRODUCT_TOKEN,
        lease_seconds=max(30,args.timeout+15+(render_timeout if rendering=="javascript" else 0)),
        request_interval=args.interval,
        max_attempts=args.max_attempts,
        max_discovered=args.max_discovered,
        entry_urls=(*args.entry, *extra_entries),
        resources=getattr(args, "resources", False),
        sitemap_urls=tuple(getattr(args, "sitemap", [])),
        probe_sitemap=getattr(args, "probe_sitemap", False),
        canonical_targets=getattr(args, "check_canonical_targets", False),
        mode=getattr(args, "mode", "spider"),
        page_first=not getattr(args, "resources_first", False),
        max_pages=getattr(args,"max_pages",None),max_assets=getattr(args,"max_assets",None),
        rendering=rendering,render_strategy=getattr(args,"render_strategy","full"),render_timeout=render_timeout,render_wait=getattr(args,"render_wait",1.0),
        render_max_requests=getattr(args,"render_max_requests",40),render_data_urls=data_urls,render_script_data_urls=script_data_urls,render_svg_data_urls=svg_data_urls,
        concurrency=getattr(args,"concurrency",1),
        max_document_bytes=getattr(args,"document_limit_mib",2)*1024*1024,
    )
    args.db.parent.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now(timezone.utc).isoformat()
    deadline = monotonic() + args.max_seconds
    with Crawl(args.db, profile, allow_operational_changes=getattr(args, "adjust_run_limits", False)) as crawl:
        def factory():
            return HttpTransport(
                crawl.seed,
                user_agent=f"{PRODUCT_TOKEN}/{VERSION}",
                timeout_seconds=args.timeout,connect_timeout_seconds=min(5,args.timeout),
                total_deadline_seconds=args.timeout,
                max_response_bytes=MAX_DOCUMENT_BYTES,max_page_bytes=profile.max_document_bytes,
                max_asset_bytes=max_asset_bytes,
                local_address=bind_address,
                reuse_connections=not getattr(args,"fresh_connections",False),
                reuse_responses=not getattr(args,"no_response_reuse",False),
            )
        if getattr(args,"resume_after_outage",False):
            crawl.resume_after_outage()
        def publish(progress):
            print(json.dumps(progress,ensure_ascii=True),file=sys.stderr,flush=True)
        options={"max_requests":args.max_requests,"deadline":deadline,
                 "on_progress":publish if getattr(args,"progress_json",False) else None}
        if profile.concurrency>1:
            from concurrent_runner import run_concurrent
            result=run_concurrent(crawl,factory,**options)
        else:
            with factory() as fetch:
                result=run_crawl(crawl,fetch,wall_clock=time,monotonic_clock=monotonic,wait=sleep,**options)
        report = crawl.report()
    attempts = result.network_attempts
    stop_reason = result.stop_reason
    coverage = report["coverage"]
    coverage["invocation_requests"] = attempts
    coverage["invocation_reused_observations"] = result.reused_observations
    coverage["invocation_processed_tasks"] = result.processed_tasks
    coverage["request_budget"] = args.max_requests
    if report["recovery"]["state"] == "exhausted":
        stop_reason = "outage_probe_budget"
    outstanding = any(report["counts"][key] for key in ("pending", "leased"))
    if outstanding and stop_reason is not None:
        coverage["reasons"].append(stop_reason)
        coverage["limited"] = True
    report["crawler_version"] = VERSION
    report["invocation"] = {
        "started_at": started_at, "finished_at": datetime.now(timezone.utc).isoformat(),
        "timeout_seconds": args.timeout, "max_seconds": args.max_seconds,
        "routing": "source_bound" if bind_address else "os_default",
        "max_asset_bytes": max_asset_bytes if profile.resources else None,
        "dom_entries_imported": len(extra_entries) - imported_from_files,
        "file_entries_imported": imported_from_files,
        "connection_reuse": not getattr(args, "fresh_connections", False),
        "response_reuse": not getattr(args, "no_response_reuse", False),
    }
    write_json(args.output, report)
    if args.output is not None:
        counts = report["counts"]
        print(
            f"{attempts} requests, {report['html_pages']} HTML pages, "
            f"{counts['pending']} pending, {counts['failed']} failed, complete={report['complete']}",
            file=sys.stderr,
        )
        recovery = report["recovery"]
        if recovery["state"] != "normal":
            print(f"network recovery: {recovery['state']}, {recovery['probes']} probes", file=sys.stderr)
    bounded = outstanding and stop_reason in {"request_budget", "time_budget"} and not report["counts"]["failed"]
    return 0 if report["complete"] or bounded else 2


def run_comparison(args: argparse.Namespace) -> int:
    from compare import compare_reports

    if args.output is not None and args.output.resolve() in {args.before.resolve(), args.after.resolve()}:
        raise ValueError("comparison output must be separate from the input reports")
    before = json.loads(args.before.read_text(encoding="utf-8-sig"))
    after = json.loads(args.after.read_text(encoding="utf-8-sig"))
    result = compare_reports(before, after)
    write_json(args.output, result)
    if args.output is not None:
        pages = result["pages"]
        print(
            f"{pages['shared_observed_count']} URLs checked in both, {len(pages['changes'])} changed, "
            f"{len(pages['first_observed'])} first checked, {len(pages['not_observed_after'])} not checked again",
            file=sys.stderr,
        )
    return 0


def run_audit(args: argparse.Namespace) -> int:
    from audit import audit_report

    if args.output is not None and args.output.resolve() == args.report.resolve():
        raise ValueError("audit output must be separate from the input report")
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    result = audit_report(report, profile=getattr(args, "analysis_profile", "deep"))
    write_json(args.output, result)
    return 0


def run_render(args: argparse.Namespace) -> int:
    from http_transport import HttpTransport
    from render_check import render_check, select_sample

    if args.report is not None and args.output is not None and args.output.resolve() == args.report.resolve():
        raise ValueError("render output must be separate from the input report")
    report = json.loads(args.report.read_text(encoding="utf-8-sig")) if args.report is not None else None
    urls = select_sample(args.seed, paths=args.url, crawl_report=report, limit=args.sample_size)
    with HttpTransport(
        args.seed, user_agent=f"{PRODUCT_TOKEN}/{VERSION}",
        timeout_seconds=args.timeout, connect_timeout_seconds=min(5,args.timeout), total_deadline_seconds=args.timeout,
        max_response_bytes=MAX_DOCUMENT_BYTES, local_address=args.bind_address,
        max_asset_bytes=args.max_asset_bytes,
    ) as fetch:
        result = render_check(
            args.seed, urls, fetch, max_requests=args.max_requests, interval=args.interval,
            max_seconds=args.max_seconds, wait_seconds=args.wait,
            browser_executable=str(args.browser_executable) if args.browser_executable is not None else None,
            mode=args.mode, accessibility=args.accessibility,
        )
    result["crawler_version"] = VERSION
    result["routing"] = "source_bound" if args.bind_address else "os_default"
    result["asset_body_limit_bytes"] = args.max_asset_bytes
    write_json(args.output, result)
    if args.output is not None:
        print(f"render check: {result['status']}", file=sys.stderr)
    return 2 if result["status"] == "failed" else 0


def run_lighthouse(args: argparse.Namespace) -> int:
    from web_quality import summarize_lighthouse

    if args.output is not None and args.output.resolve() == args.report.resolve():
        raise ValueError("summary output must be separate from the Lighthouse report")
    if args.report.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Lighthouse report exceeds 64 MiB")
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    result = summarize_lighthouse(report)
    write_json(args.output, result)
    return 0


def run_export(args: argparse.Namespace) -> int:
    from report_export import write_table

    if args.report.resolve() == args.output.resolve():
        raise ValueError("CSV output must be separate from the input report")
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    with atomic_text_output(args.output, encoding="utf-8-sig", newline="") as stream:
        count = write_table(stream, report, args.table)
    print(f"{count} rows exported", file=sys.stderr)
    return 0


def run_dashboard(args: argparse.Namespace) -> int:
    from audit import audit_report
    from dashboard import build_dashboard

    if args.report.resolve() == args.output.resolve():
        raise ValueError("dashboard output must be separate from the input report")
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    with atomic_text_output(args.output) as stream:
        stream.write(build_dashboard(report, audit_report(report, profile=getattr(args, "analysis_profile", "deep"))))
    return 0


def run_sitemap(args: argparse.Namespace) -> int:
    from sitemap_export import build_sitemap

    if args.report.resolve() == args.output.resolve():
        raise ValueError("sitemap output must be separate from the input report")
    report = json.loads(args.report.read_text(encoding="utf-8-sig"))
    xml, count, coverage = build_sitemap(report)
    with atomic_text_output(args.output) as stream:
        stream.write(xml)
    print(f"{count} sitemap URLs, source coverage={coverage}", file=sys.stderr)
    return 0


def run_bundle(args: argparse.Namespace) -> int:
    from report_bundle import build_bundle
    manifest = build_bundle(args.report, args.directory, profile=args.analysis_profile, engine_version=VERSION)
    write_json(None, manifest)
    return 0


def run_status(args: argparse.Namespace) -> int:
    write_json(None, read_progress(args.db))
    return 0


def run_tasks(args: argparse.Namespace) -> int:
    write_json(None, read_tasks(args.db, after_id=args.after_id, limit=args.limit, kind=args.kind))
    return 0


def main() -> int:
    from report_export import COLUMNS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    crawl = commands.add_parser("crawl", help="Crawl or resume a single public origin.")
    crawl.add_argument("seed")
    crawl.add_argument("--db", type=Path, required=True)
    crawl.add_argument("--output", type=Path)
    crawl.add_argument("--entry", action="append", default=[], help="Same-origin priority URL or path.")
    crawl.add_argument("--mode", choices=("spider", "list"), default="spider")
    crawl.add_argument("--rendering",choices=("static","javascript"),default="static")
    crawl.add_argument("--render-strategy",choices=("full","adaptive"),default="full",help="Experimental adaptive source triage; skipped DOM remains unverified (requires JavaScript mode).")
    crawl.add_argument("--concurrency",type=int,choices=range(1,9),default=1,
                       help="Experimental concurrent lanes: up to 8 static or 2 JavaScript. Shared pacing; default 1.")
    crawl.add_argument("--render-timeout",type=float,default=60.0,help="Per-page isolated browser deadline (seconds).")
    crawl.add_argument("--render-wait",type=float,default=1.0,help="DOM stabilization wait (seconds).")
    crawl.add_argument("--render-max-requests",type=int,default=40,help="Maximum dependency requests per rendered page.")
    crawl.add_argument("--render-data-url",action="append",default=[],help="Explicit exact same-origin JSON GET URL; repeatable.")
    crawl.add_argument("--render-script-data-url",action="append",default=[],help="Explicit exact same-origin .js/.mjs GET URL for fetch/XHR; repeatable, opt-in.")
    crawl.add_argument("--render-svg-data-url",action="append",default=[],help="Explicit exact same-origin .svg GET URL for fetch/XHR; repeatable, opt-in; bounded XML without DTD.")
    crawl.add_argument("--url-file", action="append", type=Path, default=[], help="UTF-8 TXT or CSV with URL/Address column.")
    crawl.add_argument("--resources-first", action="store_true", help="Use resource-first queue ordering.")
    crawl.add_argument("--adjust-run-limits", action="store_true", help="Explicitly increase discovery budget or adjust pacing/lease/order when no task is leased.")
    crawl.add_argument("--fresh-connections", action="store_true", help="Disable persistent HTTP connections.")
    crawl.add_argument("--no-response-reuse", action="store_true", help="Disable bounded same-wire response reuse.")
    crawl.add_argument("--progress-json", action="store_true", help="Emit periodic progress JSON to stderr.")
    crawl.add_argument("--max-requests", type=positive_int, default=200, help="Request budget for this invocation.")
    crawl.add_argument("--max-seconds", type=positive_seconds, default=600)
    crawl.add_argument("--interval", type=positive_seconds, default=1.05)
    crawl.add_argument("--timeout", type=positive_seconds, default=10)
    crawl.add_argument("--max-attempts", type=positive_int, default=3)
    crawl.add_argument("--max-discovered", type=positive_int, default=25_000)
    crawl.add_argument("--max-pages",type=positive_int,help="Optional separate page task budget.")
    crawl.add_argument("--max-assets",type=positive_int,help="Optional separate resource task budget.")
    crawl.add_argument("--bind-address", help="Local address of the intended network interface.")
    crawl.add_argument("--resources", action="store_true", help="Discover and crawl same-origin CSS, scripts and images.")
    crawl.add_argument("--sitemap", action="append", default=[], help="Explicit same-origin sitemap URL or path (repeatable).")
    crawl.add_argument("--probe-sitemap", action="store_true", help="Check /sitemap.xml if robots.txt declares none and no explicit sitemap is set.")
    crawl.add_argument("--check-canonical-targets", action="store_true", help="Discover applicable same-origin canonical targets.")
    crawl.add_argument("--document-limit-mib",type=int,choices=(2,4,8),default=2,
                       help="Static page response/decoded HTML limit; >2 MiB requires at most two lanes and a new crawl")
    crawl.add_argument("--max-asset-bytes", type=positive_int, default=DEFAULT_ASSET_BYTES)
    crawl.add_argument("--dom-report", type=Path, help="Import new same-origin links from a browser report.")
    crawl.add_argument("--dom-entry-limit", type=positive_int, default=200)
    crawl.add_argument("--resume-after-outage", action="store_true", help="Reset the exhausted outage probe budget.")
    crawl.set_defaults(handler=run_live)
    status = commands.add_parser("status", help="Read lightweight crawl progress from SQLite without migration.")
    status.add_argument("--db", type=Path, required=True)
    status.set_defaults(handler=run_status)
    tasks = commands.add_parser("tasks", help="Read one bounded page of tasks from SQLite.")
    tasks.add_argument("--db", type=Path, required=True)
    tasks.add_argument("--after-id", type=int, default=0)
    tasks.add_argument("--limit", type=positive_int, default=200)
    tasks.add_argument("--kind", choices=("page", "asset", "robots", "sitemap"))
    tasks.set_defaults(handler=run_tasks)
    compare = commands.add_parser("compare", help="Compare two JSON crawl reports.")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.add_argument("--output", type=Path)
    compare.set_defaults(handler=run_comparison)
    audit = commands.add_parser("audit", help="Group link and SEO findings from a saved crawl report.")
    audit.add_argument("report", type=Path)
    audit.add_argument("--output", type=Path)
    audit.add_argument("--analysis-profile", choices=("quick", "standard", "deep"), default="deep")
    audit.set_defaults(handler=run_audit)
    export = commands.add_parser("export", help="Export a table from a saved crawl report as CSV.")
    export.add_argument("report", type=Path)
    export.add_argument("--table", choices=tuple(COLUMNS), required=True)
    export.add_argument("--output", type=Path, required=True)
    export.set_defaults(handler=run_export)
    dashboard = commands.add_parser("dashboard", help="Build an offline HTML summary from a saved crawl report.")
    dashboard.add_argument("report", type=Path)
    dashboard.add_argument("--output", type=Path, required=True)
    dashboard.add_argument("--analysis-profile", choices=("quick", "standard", "deep"), default="deep")
    dashboard.set_defaults(handler=run_dashboard)
    bundle = commands.add_parser("bundle", help="Calculate analysis once and build JSON, HTML and CSV exports.")
    bundle.add_argument("report", type=Path)
    bundle.add_argument("--directory", type=Path, required=True)
    bundle.add_argument("--analysis-profile", choices=("quick", "standard", "deep"), default="deep")
    bundle.set_defaults(handler=run_bundle)
    sitemap = commands.add_parser("sitemap", help="Generate a local sitemap from eligible HTML in a saved crawl.")
    sitemap.add_argument("report", type=Path)
    sitemap.add_argument("--output", type=Path, required=True)
    sitemap.set_defaults(handler=run_sitemap)
    lighthouse = commands.add_parser("lighthouse", help="Summarize a genuine Lighthouse JSON report offline.")
    lighthouse.add_argument("report", type=Path)
    lighthouse.add_argument("--output", type=Path)
    lighthouse.set_defaults(handler=run_lighthouse)
    render = commands.add_parser("render", help="Compare static HTML with Chromium on a sample of pages.")
    render.add_argument("seed")
    render.add_argument("--url", action="append", default=[], help="Same-origin URL or path to sample.")
    render.add_argument("--report", type=Path, help="Select from a saved crawl report.")
    render.add_argument("--sample-size", type=positive_int, default=3)
    render.add_argument("--max-requests", type=positive_int, default=60)
    render.add_argument("--max-seconds", type=positive_seconds, default=180)
    render.add_argument("--interval", type=positive_seconds, default=1.05)
    render.add_argument("--timeout", type=positive_seconds, default=10)
    render.add_argument("--wait", type=positive_seconds, default=0.5, help="Seconds to allow for DOM updates.")
    render.add_argument("--browser-executable", type=Path)
    render.add_argument("--bind-address", help="Local address of the intended network interface.")
    render.add_argument("--mode", choices=("scripts", "browser"), default="scripts")
    render.add_argument("--accessibility", action="store_true", help="Audit selected accessibility signals in the DOM.")
    render.add_argument("--max-asset-bytes", type=positive_int, default=DEFAULT_ASSET_BYTES)
    render.add_argument("--output", type=Path)
    render.set_defaults(handler=run_render)
    args = parser.parse_args()
    try:
        return args.handler(args)
    except (OSError, ValueError) as error:
        parser.exit(2, f"error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
