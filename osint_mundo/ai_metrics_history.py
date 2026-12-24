"""Private, aggregate-only history of local AI quality metrics.

One row per intelligence cycle lets synthesis/dossier quality be read as a
trend instead of a snapshot. Rows contain only the numeric aggregates from
``ai_quality.report`` — never headlines, claims, titles or URLs.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .forecast_eval import timestamp

HISTORY_NAME = "mimir-ai-metrics.jsonl"
RETENTION_DAYS = 90
MAX_ROWS = 5000
MAX_BYTES = 8 * 1024 * 1024


def _path(cache):
    return Path(cache).with_name(HISTORY_NAME)


def _rows(cache):
    path = _path(cache)
    if not path.exists():
        return []
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("oversized ai metrics history")
    rows = []
    for line in raw.decode("utf-8", "replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and timestamp(row.get("recorded_at")):
            rows.append(row)
    return rows


def _key(row):
    dossiers = row.get("dossiers") or {}
    synthesis = row.get("synthesis") or {}
    return (dossiers.get("as_of"), dossiers.get("status"),
            synthesis.get("created"), synthesis.get("status"))


def record(cache, report=None, now=None):
    """Append one aggregate row; identical cycle keys are recorded once."""
    if report is None:
        from .ai_quality import report as build_report
        report = build_report(Path(cache))
    now = now or datetime.now(timezone.utc)
    row = {"version": 1, "recorded_at": now.isoformat(),
           "factual_verification": False, "affects_risk": False,
           "dossiers": report.get("dossiers") or {"status": "unavailable"},
           "synthesis": report.get("synthesis") or {"status": "unavailable"}}
    rows = _rows(cache)
    if rows and _key(rows[-1]) == _key(row):
        return False
    cutoff = now - timedelta(days=RETENTION_DAYS)
    rows = [old for old in rows if timestamp(old["recorded_at"]) >= cutoff]
    rows.append(row)
    rows = rows[-MAX_ROWS:]
    path = _path(cache)
    with NamedTemporaryFile(dir=path.parent, prefix=".ai-metrics-", delete=False,
                            mode="w", encoding="utf-8") as tmp:
        name = Path(tmp.name)
        try:
            for old in rows:
                tmp.write(json.dumps(old, sort_keys=True, allow_nan=False) + "\n")
            tmp.close()
            os.replace(name, path)
        finally:
            name.unlink(missing_ok=True)
    return True


def _trend(rows, section, fields):
    values = {field: [row[section][field] for row in rows
                      if isinstance(row.get(section), dict)
                      and isinstance(row[section].get(field), (int, float))
                      and not isinstance(row[section].get(field), bool)]
              for field in fields}
    return {field: {"latest": series[-1], "previous": series[-2] if len(series) > 1 else None,
                    "mean": round(sum(series) / len(series), 4), "samples": len(series)}
            for field, series in values.items() if series}


def summary(cache):
    """Aggregate trend over recorded cycles; no free text leaves this module."""
    try:
        rows = _rows(cache)
    except (OSError, ValueError):
        return {"status": "unavailable"}
    if not rows:
        return {"status": "empty", "cycles": 0}
    return {"status": "ok", "cycles": len(rows),
            "first_recorded_at": rows[0]["recorded_at"],
            "last_recorded_at": rows[-1]["recorded_at"],
            "synthesis": _trend(rows, "synthesis",
                                ("headlines", "claims", "domains", "largest_domain_share",
                                 "claim_coverage", "overall_coverage")),
            "dossiers": _trend(rows, "dossiers",
                               ("dossiers", "with_ai", "candidates", "candidate_coverage",
                                "unclear"))}
