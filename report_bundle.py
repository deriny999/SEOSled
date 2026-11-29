"""Build a self-contained set of exports from exactly one analysis calculation."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from audit import audit_report
from compare import _report_parts
from dashboard import build_dashboard
from report_export import COLUMNS, write_table


def build_bundle(source: Path, destination: Path, *, profile: str = "deep", engine_version: str = "unknown") -> dict:
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists():
        raise ValueError("bundle output directory must not exist")
    # Read once; hash exactly the bytes analyzed.
    payload = source.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    report = json.loads(payload.decode("utf-8-sig"))
    del payload
    analysis = audit_report(report, profile=profile)
    parts = _report_parts(report, "report")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".seosled-bundle-", dir=destination.parent))
    try:
        (temporary / "audit.json").write_text(json.dumps(analysis, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
        (temporary / "dashboard.html").write_text(build_dashboard(report, analysis), encoding="utf-8")
        tables = {}
        for table in COLUMNS:
            if table == "resources" and analysis["resources"] is None:
                tables[table] = {"status": "not_run", "rows": None}
                continue
            with (temporary / (table + ".csv")).open("w", encoding="utf-8-sig", newline="") as stream:
                count = write_table(stream, report, table, audit=analysis, parts=parts)
            tables[table] = {"status": "written", "rows": count}
        manifest = {"schema_version": 1, "source_sha256": digest, "engine_version": engine_version,
                    "analysis_schema": analysis["schema_version"], "analysis_profile": profile,
                    "coverage": analysis["coverage"], "modules": analysis["modules"], "tables": tables}
        (temporary / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
        if destination.exists():
            raise ValueError("bundle output directory already exists")
        os.rename(temporary, destination)
        return manifest
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
