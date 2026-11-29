"""Read-only, bounded access to crawl state for CLI and future local UI."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from crawler import APPLICATION_ID

_STATES = ("pending", "leased", "done", "skipped", "failed")


@contextmanager
def open_crawl_readonly(path: Path):
    # mode=ro never creates an empty DB or migrates an active one.
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("file is not a crawl database")
        db.execute("BEGIN")
        yield db
    finally:
        db.close()


def progress_from_db(db: sqlite3.Connection) -> dict:
    run = db.execute("SELECT * FROM run WHERE id = 1").fetchone()
    if run is None:
        raise ValueError("crawl database has no run")
    keys = set(run.keys())
    groups = {}
    counts = dict.fromkeys(_STATES, 0)
    for row in db.execute("SELECT kind, state, COUNT(*) AS n FROM task GROUP BY kind, state"):
        groups.setdefault(row["kind"], dict.fromkeys(_STATES, 0))[row["state"]] = row["n"]
        counts[row["state"]] = counts.get(row["state"], 0) + row["n"]
    columns = {row["name"] for row in db.execute("PRAGMA table_info(attempt)")}
    if "reused_from" in columns:
        attempts = db.execute("SELECT COUNT(*) AS total, COUNT(reused_from) AS reused FROM attempt").fetchone()
        network_attempts, reused = attempts["total"] - attempts["reused"], attempts["reused"]
    else:
        network_attempts, reused = db.execute("SELECT COUNT(*) FROM attempt").fetchone()[0], 0
    render_count=render_reused=render_unfinished=0
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='render_request'").fetchone():
        extra=db.execute("""SELECT COUNT(finished),COUNT(reused_from),
                         COUNT(*)-COUNT(finished) FROM render_request""").fetchone()
        render_count,render_reused,render_unfinished=extra[0]-extra[1],extra[1],extra[2]
        network_attempts+=render_count
        reused+=render_reused
    deferred_by_kind = ({r["kind"]:r["n"] for r in db.execute("SELECT kind,COUNT(*) AS n FROM deferred_task GROUP BY kind")}
                        if "discovery_lost" in keys else {})
    deferred = sum(deferred_by_kind.values())
    active=[dict(row) for row in db.execute("SELECT kind,url,attempts,lease_until FROM task WHERE state='leased' ORDER BY id LIMIT 8")]
    dispatch_summary=({row["state"]:row["n"] for row in db.execute("SELECT state,COUNT(*) AS n FROM dispatch GROUP BY state")}
                      if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dispatch'").fetchone() else {})
    stage="a.failure_stage" if "failure_stage" in columns else "NULL AS failure_stage"
    last_error=db.execute(f"""SELECT t.url,t.kind,a.error,{stage},a.number
        FROM attempt a JOIN task t ON t.id=a.task_id WHERE a.error!=''
        ORDER BY a.rowid DESC LIMIT 1""").fetchone()
    probe=(db.execute("SELECT kind,url FROM task WHERE id=?",(run["recovery_task_id"],)).fetchone()
           if "recovery_task_id" in keys and run["recovery_task_id"] is not None else None)
    return {
        "schema_version": 1, "profile": json.loads(run["profile"]),
        "active_task":active[0] if active else None,
        "active_tasks":active,"dispatch_summary":dispatch_summary,
        "last_transport_error":dict(last_error) if last_error else None,
        "recovery_probe":dict(probe) if probe else None,
        "counts": counts, "by_kind": groups, "known_tasks": sum(counts.values()),
        "terminal_tasks": sum(counts[state] for state in ("done", "skipped", "failed")),
        "pending_tasks": counts["pending"] + counts["leased"],
        "queue_drained": not (counts["pending"] or counts["leased"]),
        "network_attempts": network_attempts, "reused_observations": reused,
        "render_network_attempts":render_count,"render_reused_observations":render_reused,
        "render_unfinished_reservations":render_unfinished,
        "discovery_limited": bool(run["discovery_limited"]) if "discovery_limited" in keys else None,
        "deferred_tasks": deferred, "deferred_by_kind":deferred_by_kind, "discovery_lost": bool(run["discovery_lost"]) if "discovery_lost" in keys else None,
        "ready_at": run["ready_at"],
        "recovery_state": run["recovery_state"] if "recovery_state" in keys else None,
        "recovery_pause_until": run["recovery_pause_until"] if "recovery_pause_until" in keys else None,
    }


def read_progress(path: Path) -> dict:
    with open_crawl_readonly(path) as db:
        return progress_from_db(db)


def read_tasks(path: Path, *, after_id: int = 0, limit: int = 200, kind: str | None = None) -> dict:
    if type(after_id) is not int or after_id < 0 or type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("invalid task pagination")
    if kind is not None and kind not in {"page", "asset", "robots", "sitemap"}:
        raise ValueError("invalid task kind")
    with open_crawl_readonly(path) as db:
        rows = db.execute(
            """SELECT id, kind, url, state, attempts, http_status, reason
               FROM task WHERE id > ? AND (? IS NULL OR kind = ?) ORDER BY id LIMIT ?""",
            (after_id, kind, kind, limit + 1),
        ).fetchall()
        result = [dict(row) for row in rows[:limit]]
    return {"schema_version": 1, "tasks": result, "has_more": len(rows) > limit,
            "next_after_id": result[-1]["id"] if result else after_id}
