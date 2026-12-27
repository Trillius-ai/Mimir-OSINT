"""Atomic compatibility cache and durable, transactional risk history."""
import json
import logging
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from .forecast_eval import calibration, finite, timestamp
from .search import (
    ensure_forecast_queue,
    ensure_search_schema,
    index_snapshot,
    open_readonly,
    search_archive,
    search_index_ready,
)

log = logging.getLogger(__name__)


def save_cache(path, snapshot):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".cache-", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def open_db(path):
    conn = sqlite3.connect(path, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS risk_snapshots (
        timestamp TEXT PRIMARY KEY, version INTEGER, score INTEGER,
        coverage REAL, payload TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS forecast_archive (
        id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS forecast_archive_created ON forecast_archive(created)")
    ensure_forecast_queue(conn)
    return conn


def db_path(cache):
    return str(Path(cache).with_name("mimir.sqlite3"))


def prepare_archive_search(cache):
    """Resume any initial migration before remote collection, in committed batches."""
    path = db_path(cache)
    if not Path(path).exists():
        return
    with closing(open_db(path)) as conn:
        with conn:
            if not ensure_search_schema(conn):
                log.warning("SQLite FTS5 unavailable; search disabled")
                return
        if search_index_ready(conn):
            return
        log.info("Migrating durable search index")
        while not search_index_ready(conn):
            with conn:
                index_snapshot(conn, {})
        log.info("Durable search index ready")


def record_snapshot(cache, snapshot):
    """Import legacy history idempotently; keep long-term risk snapshots."""
    Path(db_path(cache)).parent.mkdir(parents=True, exist_ok=True)
    with closing(open_db(db_path(cache))) as conn, conn:
        # Look up existing keys in bounded batches; only serialise new history.
        entries = [entry for entry in snapshot.get("history", []) if entry.get("t")]
        for start in range(0, len(entries), 500):
            batch = entries[start:start + 500]
            keys = [entry["t"] for entry in batch]
            existing = {row[0] for row in conn.execute(
                f"SELECT timestamp FROM risk_snapshots WHERE timestamp IN ({','.join('?' for _ in keys)})",
                keys)}
            conn.executemany("INSERT OR IGNORE INTO risk_snapshots VALUES (?, ?, ?, ?, ?)",
                             [(entry["t"], entry.get("v"), entry.get("index"), entry.get("coverage"),
                               json.dumps(entry, ensure_ascii=False))
                              for entry in batch if entry["t"] not in existing])
        _archive_forecasts(conn, snapshot.get("forecasts") or [])
        # Search is an auxiliary rebuildable index. A malformed headline or a
        # runtime without FTS5 must not prevent durable history/forecasts.
        conn.execute("SAVEPOINT search_index")
        try:
            index_snapshot(conn, snapshot)
        except Exception:
            conn.execute("ROLLBACK TO search_index")
            log.exception("Falha ao indexar arquivo pesquisável")
        finally:
            conn.execute("RELEASE search_index")
        return calibration([json.loads(r[0]) for r in conn.execute("SELECT payload FROM forecast_archive")])


def _archive_forecasts(conn, forecasts):
    for f in forecasts:
        if not isinstance(f, dict) or not isinstance(f.get("id"), str) or not f["id"]:
            continue
        created = timestamp(f.get("created"))
        if created is None or not finite(f.get("prob")) or not finite(f.get("baseline")):
            continue
        if not (0 <= f["prob"] <= 1 and 0 <= f["baseline"] <= 1):
            continue
        row = conn.execute("SELECT payload FROM forecast_archive WHERE id=?", (f["id"],)).fetchone()
        if row is None:
            # First-seen issuance is immutable. Legacy cache records are imported.
            conn.execute("INSERT INTO forecast_archive VALUES (?, ?, ?)",
                         (f["id"], created.isoformat(), json.dumps(f, ensure_ascii=False, allow_nan=False)))
            continue
        saved = json.loads(row[0])
        if saved.get("outcome") is not None or saved.get("indeterminate"):
            continue
        # Fase 29: features/shadow fazem parte da emissão imutável; uma
        # reemissão com valores diferentes é conflito, não actualização.
        if any(saved.get(key) != f.get(key) for key in
               ("created", "resolve_at", "model_version", "formula_version", "prob", "baseline",
                "question", "horizon_days", "country", "watch_m6_from", "oil_from",
                "index_from", "war_from", "features", "shadow_probs", "shadow_version")):
            log.warning("Ignoring conflicting forecast issuance: %s", saved["id"])
            continue
        if f.get("outcome") in (0, 1) and not f.get("indeterminate"):
            result = f["outcome"]
            saved.update(outcome=result, brier=round((saved["prob"] - result) ** 2, 4),
                         brier_baseline=round((saved["baseline"] - result) ** 2, 4))
        elif f.get("indeterminate"):
            saved["indeterminate"] = True
        else:
            continue
        for key in ("resolved_at", "resolution_reason", "resolution_quality"):
            if key in f:
                saved[key] = f[key]
        conn.execute("UPDATE forecast_archive SET payload=? WHERE id=?",
                     (json.dumps(saved, ensure_ascii=False, allow_nan=False), saved["id"]))


def read_forecast_archive(cache, limit=500):
    """Recent immutable issuance records; do not create a DB on read."""
    path = db_path(cache)
    if not Path(path).exists():
        return []
    with closing(open_readonly(path)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='forecast_archive'").fetchone():
            return []
        rows = conn.execute("SELECT payload FROM forecast_archive ORDER BY created DESC,id DESC LIMIT ?",
                            (min(5000, max(1, limit)),)).fetchall()
    return [json.loads(row[0]) for row in reversed(rows)]


def read_history(cache, limit=500):
    path = db_path(cache)
    if not Path(path).exists():
        return []
    with closing(open_readonly(path)) as conn:
        rows = conn.execute("SELECT payload FROM risk_snapshots ORDER BY timestamp DESC LIMIT ?",
                            (min(5000, max(1, limit)),)).fetchall()
    return [json.loads(row[0]) for row in reversed(rows)]


def search_history(cache, query, limit=20, offset=0, kind="all"):
    """Search archived headlines and forecasts; see search.search_archive."""
    return search_archive(db_path(cache), query, limit=limit, offset=offset, kind=kind)
