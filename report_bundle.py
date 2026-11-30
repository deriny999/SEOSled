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


def load_bundle_source(source:Path,*,expected_sha256:str|None=None):
    """Decode a frozen report once, rejecting changed or mismatched bytes."""
    source=Path(source).resolve()
    with source.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
        if expected_sha256 is not None and digest!=expected_sha256:
            raise ValueError("snapshot checksum mismatch")
        stream.seek(0)
        report=json.load(stream)
        stream.seek(0)
        if hashlib.file_digest(stream,"sha256").hexdigest()!=digest:
            raise ValueError("source changed while reading")
    return report,digest


def build_bundle(source: Path, destination: Path, *, profile: str = "deep", engine_version: str = "unknown") -> dict:
    source,destination=Path(source).resolve(),Path(destination).resolve()
    if destination.exists():
        raise ValueError("bundle output directory must not exist")
    report,digest=load_bundle_source(source)
    analysis=audit_report(report,profile=profile)
    return write_bundle(report,analysis,destination,digest=digest,profile=profile,engine_version=engine_version)


def write_bundle(report,analysis,destination:Path,*,digest:str,profile:str,engine_version:str)->dict:
    """Publish an already calculated bundle, keeping the same public artifacts.

    Workspace jobs reuse these exact report and audit objects for derived
    indexes. Recovery still reads the published artifacts independently.
    """
    destination=Path(destination).resolve()
    if destination.exists():
        raise ValueError("bundle output directory must not exist")
    if analysis.get("analysis_profile")!=profile:
        raise ValueError("bundle analysis profile mismatch")
    parts = _report_parts(report, "report")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".seosled-bundle-", dir=destination.parent))
    try:
        with (temporary / "audit.json").open("w",encoding="utf-8",newline="\n") as stream:
            json.dump(analysis,stream,ensure_ascii=False,allow_nan=False,separators=(",",":"))
            stream.write("\n")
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
