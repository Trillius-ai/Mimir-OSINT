"""Atomic compatibility cache and durable, transactional risk history."""
import json
import logging
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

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
    return conn


def db_path(cache):
    return str(Path(cache).with_name("mimir.sqlite3"))


def record_snapshot(cache, snapshot):
    """Import legacy history idempotently; keep long-term risk snapshots."""
    with closing(open_db(db_path(cache))) as conn, conn:
        for entry in snapshot.get("history", []):
            if not entry.get("t"):
                continue
            conn.execute("INSERT OR IGNORE INTO risk_snapshots VALUES (?, ?, ?, ?, ?)",
                         (entry["t"], entry.get("v"), entry.get("index"),
                          entry.get("coverage"), json.dumps(entry, ensure_ascii=False)))


def read_history(cache, limit=500):
    path = db_path(cache)
    if not Path(path).exists():
        return []
    with closing(sqlite3.connect(path, timeout=5)) as conn:
        rows = conn.execute("SELECT payload FROM risk_snapshots ORDER BY timestamp DESC LIMIT ?",
                            (min(5000, max(1, limit)),)).fetchall()
    return [json.loads(row[0]) for row in reversed(rows)]
