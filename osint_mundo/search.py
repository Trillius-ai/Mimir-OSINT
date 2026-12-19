"""Local full-text search over Mimir's durable public-source archive.

The canonical records live in ``search_documents``. ``search_fts`` is a
rebuildable SQLite FTS5 index over those records; rebuilding it never deletes
the source archive. Headlines are archived as traceable references, not as
verified facts, and forecasts are indexed from the durable forecast archive.
"""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .news import report_reference, title_key

MAX_QUERY_CHARS = 200
MAX_QUERY_TERMS = 12
MAX_LIMIT = 50
MAX_OFFSET = 1000
KINDS = {"all", "headline", "forecast"}


class SearchUnavailable(RuntimeError):
    """Raised when SQLite FTS5 is unavailable in this runtime."""


def _text(value, limit):
    return " ".join(str(value or "").split())[:limit]


def _timestamp(value, fallback=None):
    raw = value or fallback
    if isinstance(raw, (int, float)):
        try:
            return datetime.fromtimestamp(raw, timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(raw, str) or not raw.strip():
        return None
    raw = raw.strip()
    try:
        if re.fullmatch(r"\d{8}T\d{6}Z", raw):
            parsed = datetime.strptime(raw, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        else:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            parsed = parsed.replace(tzinfo=parsed.tzinfo or timezone.utc)
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def ensure_search_schema(conn):
    """Create search tables when FTS5 exists; return whether search is usable."""
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS search_documents (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
            body TEXT NOT NULL, source TEXT NOT NULL, url TEXT,
            timestamp TEXT, payload TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS search_documents_kind_time "
                     "ON search_documents(kind, timestamp DESC)")
        conn.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
            doc_id UNINDEXED, kind UNINDEXED, title, body, source,
            tokenize='unicode61 remove_diacritics 2')""")
    except sqlite3.OperationalError:
        return False
    return True


def _upsert_document(conn, doc):
    values = (doc["id"], doc["kind"], doc["title"], doc["body"], doc["source"],
              doc.get("url"), doc.get("timestamp"),
              json.dumps(doc.get("payload") or {}, ensure_ascii=False, sort_keys=True))
    existing = conn.execute(
        "SELECT id,kind,title,body,source,url,timestamp,payload "
        "FROM search_documents WHERE id=?", (doc["id"],)).fetchone()
    if existing == values:
        # Repair a missing FTS row without treating the document as changed.
        if not conn.execute("SELECT 1 FROM search_fts WHERE doc_id=?", (doc["id"],)).fetchone():
            conn.execute("INSERT INTO search_fts(doc_id,kind,title,body,source) VALUES (?,?,?,?,?)",
                         (doc["id"], doc["kind"], doc["title"], doc["body"], doc["source"]))
        return False
    conn.execute("""INSERT INTO search_documents
                    (id,kind,title,body,source,url,timestamp,payload)
                    VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET
                      kind=excluded.kind, title=excluded.title, body=excluded.body,
                      source=excluded.source, url=excluded.url,
                      timestamp=excluded.timestamp, payload=excluded.payload""", values)
    conn.execute("DELETE FROM search_fts WHERE doc_id=?", (doc["id"],))
    conn.execute("INSERT INTO search_fts(doc_id,kind,title,body,source) VALUES (?,?,?,?,?)",
                 (doc["id"], doc["kind"], doc["title"], doc["body"], doc["source"]))
    return True


def _headline_document(row, fallback_timestamp=None):
    if not isinstance(row, dict):
        return None
    ref = report_reference(row)
    title = _text((ref or {}).get("title") or row.get("title"), 500)
    if not title:
        return None
    url = (ref or {}).get("url")
    source = _text(row.get("publisher") or (ref or {}).get("domain") or row.get("domain"), 200)
    timestamp = _timestamp((ref or {}).get("published") or (ref or {}).get("observed")
                           or row.get("published") or row.get("observed"), fallback_timestamp)
    identity = url or "|".join((title_key(title), source, timestamp or ""))
    doc_id = "headline:" + hashlib.sha256(identity.encode()).hexdigest()
    payload = {
        "title": title,
        "url": url,
        "domain": (ref or {}).get("domain") or source,
        "publisher": source,
        "country": _text(row.get("country"), 100),
        "category": _text(row.get("cat"), 100),
        "published": _timestamp((ref or {}).get("published") or row.get("published")),
        "observed": _timestamp((ref or {}).get("observed") or row.get("observed"), fallback_timestamp),
        "collector": _text((ref or {}).get("collector") or row.get("collector"), 100),
        "relation": _text(row.get("relation"), 100),
        "story_id": _text(row.get("story_id"), 100),
        "verification": "não verificada",
    }
    body_parts = [payload["category"], payload["country"], payload["collector"],
                  payload["relation"], payload["verification"]]
    return {"id": doc_id, "kind": "headline", "title": title,
            "body": " ".join(part for part in body_parts if part),
            "source": source, "url": url, "timestamp": timestamp, "payload": payload}


def _forecast_document(forecast):
    if not isinstance(forecast, dict) or not forecast.get("id"):
        return None
    question = _text(forecast.get("question"), 500)
    if not question:
        question = _text(forecast.get("id"), 500)
    if forecast.get("indeterminate"):
        status = "indeterminada indeterminate"
    elif forecast.get("outcome") == 1:
        status = "aconteceu outcome happened"
    elif forecast.get("outcome") == 0:
        status = "não aconteceu outcome did not happen"
    else:
        status = "em aberto open"
    body = " ".join(str(part) for part in (
        forecast.get("id"), status, forecast.get("resolution_reason"),
        f"probabilidade {forecast.get('prob')}" if forecast.get("prob") is not None else "",
        f"linha de base {forecast.get('baseline')}" if forecast.get("baseline") is not None else "",
    ) if part)
    payload = {key: forecast.get(key) for key in (
        "id", "question", "created", "resolve_at", "prob", "baseline", "outcome",
        "indeterminate", "resolved_at", "resolution_reason", "model_version",
        "formula_version", "brier", "brier_baseline") if key in forecast}
    return {"id": "forecast:" + str(forecast["id"]), "kind": "forecast",
            "title": question, "body": _text(body, 1000),
            "source": "Mimir forecast archive", "url": "/api/forecasts",
            "timestamp": _timestamp(forecast.get("created")), "payload": payload}


def index_headlines(conn, headlines, fallback_timestamp=None):
    """Archive primary, alternate and related headline references idempotently."""
    if not ensure_search_schema(conn):
        return 0
    changed = 0
    rows = []
    for row in headlines or []:
        if not isinstance(row, dict):
            continue
        rows.append(row)
        rows.extend((row.get("alternate_reports") or [])[:8])
        rows.extend((row.get("related_reports") or [])[:8])
    for row in rows[:1000]:
        doc = _headline_document(row, fallback_timestamp)
        if doc and _upsert_document(conn, doc):
            changed += 1
    return changed


def index_forecast_archive(conn):
    """Synchronise forecast documents from the durable forecast archive."""
    if not ensure_search_schema(conn):
        return 0
    if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='forecast_archive'").fetchone():
        return 0
    changed = 0
    for (payload,) in conn.execute("SELECT payload FROM forecast_archive"):
        try:
            forecast = json.loads(payload)
        except (TypeError, ValueError):
            continue
        doc = _forecast_document(forecast)
        if doc and _upsert_document(conn, doc):
            changed += 1
    return changed


def index_snapshot(conn, snapshot):
    """Index current headlines and all durable forecasts in one transaction."""
    if not ensure_search_schema(conn):
        return 0
    fallback = snapshot.get("updated") if isinstance(snapshot, dict) else None
    headlines = list((snapshot or {}).get("news") or [])
    intelligence = (snapshot or {}).get("intelligence") or {}
    headlines.extend(intelligence.get("headlines") or [])
    return index_headlines(conn, headlines, fallback) + index_forecast_archive(conn)


def rebuild_search_index(conn):
    """Rebuild only the FTS index from canonical documents and forecasts."""
    if not ensure_search_schema(conn):
        raise SearchUnavailable("SQLite FTS5 unavailable")
    index_forecast_archive(conn)
    conn.execute("DELETE FROM search_fts")
    conn.execute("""INSERT INTO search_fts(doc_id,kind,title,body,source)
                    SELECT id,kind,title,body,source FROM search_documents""")
    return conn.execute("SELECT COUNT(*) FROM search_documents").fetchone()[0]


def _fts_query(query):
    if not isinstance(query, str):
        raise ValueError("query must be text")
    query = " ".join(query.split())
    if not query:
        raise ValueError("query is required")
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError("query is too long")
    terms = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    if not terms:
        raise ValueError("query has no searchable terms")
    if len(terms) > MAX_QUERY_TERMS:
        raise ValueError("query has too many terms")
    # Quote every term: user input can never inject FTS operators or SQL.
    return query, " AND ".join(f'"{term}"' for term in terms)


def search_archive(db_path, query, limit=20, offset=0, kind="all"):
    """Search the durable archive with bounded, deterministic pagination."""
    query, fts_query = _fts_query(query)
    if kind not in KINDS:
        raise ValueError("invalid kind")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError("invalid limit")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= MAX_OFFSET:
        raise ValueError("invalid offset")
    result = {"query": query, "kind": kind, "count": 0, "limit": limit,
              "offset": offset, "results": []}
    if not Path(db_path).exists():
        return result
    with closing(sqlite3.connect(db_path, timeout=5)) as conn, conn:
        if not ensure_search_schema(conn):
            raise SearchUnavailable("SQLite FTS5 unavailable")
        # Existing deployments gain forecast search before the next collection.
        index_forecast_archive(conn)
        where_kind = "" if kind == "all" else " AND d.kind=?"
        params = [fts_query] + ([] if kind == "all" else [kind])
        result["count"] = conn.execute(
            "SELECT COUNT(*) FROM search_fts f JOIN search_documents d ON d.id=f.doc_id "
            "WHERE search_fts MATCH ?" + where_kind, params).fetchone()[0]
        rows = conn.execute(
            """SELECT d.id,d.kind,d.title,d.body,d.source,d.url,d.timestamp,d.payload,
                      snippet(search_fts,3,'','', '…', 18),
                      bm25(search_fts,0,0,4.0,1.0,2.0) AS rank
               FROM search_fts f JOIN search_documents d ON d.id=f.doc_id
               WHERE search_fts MATCH ?""" + where_kind + """
               ORDER BY rank ASC, d.timestamp DESC, d.id ASC
               LIMIT ? OFFSET ?""", [*params, limit, offset]).fetchall()
    for row in rows:
        try:
            payload = json.loads(row[7])
        except (TypeError, ValueError):
            payload = {}
        result["results"].append({
            "id": row[0], "kind": row[1], "title": row[2], "body": row[3],
            "source": row[4], "url": row[5], "timestamp": row[6],
            "snippet": row[8] or row[3][:240], "rank": row[9], "payload": payload,
        })
    return result
