"""Regression tests for incremental, read-only archive search."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from osint_mundo.search import SearchUnavailable, open_readonly, rebuild_search_index
from osint_mundo.storage import db_path, prepare_archive_search, record_snapshot, search_history
from tests.test_phase5 import forecast, headline


class IncrementalSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "cache.json"
        self.path = db_path(self.cache)

    def test_read_only_and_no_indexer_on_get(self):
        record_snapshot(self.cache, {"news": [headline()], "forecasts": [forecast()]})
        with closing(open_readonly(self.path)) as conn:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM search_documents")
        with patch("osint_mundo.search.index_forecast_archive", side_effect=AssertionError):
            self.assertEqual(search_history(self.cache, "sismo")["count"], 1)
        # A writer transaction must not block or expose uncommitted canonical data.
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            writer.execute("DELETE FROM search_documents")
            self.assertEqual(search_history(self.cache, "Lisboa")["count"], 1)
            writer.rollback()

    def test_legacy_migration_bounded_and_resumable(self):
        # Create actual v1 tables without v2 metadata.
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""CREATE TABLE search_documents (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
                body TEXT NOT NULL, source TEXT NOT NULL, url TEXT,
                timestamp TEXT, payload TEXT NOT NULL)""")
            conn.execute("CREATE VIRTUAL TABLE search_fts USING fts5(doc_id UNINDEXED, title)")
            conn.executemany("INSERT INTO search_documents VALUES (?,?,?,?,?,?,?,?)",
                             [(str(i), "headline", "Lisboa", "", "source", None, None, "{}")
                              for i in range(5)])
            conn.execute("INSERT INTO search_fts VALUES ('0','Lisboa')")
            conn.execute("CREATE TABLE forecast_archive (id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL)")
            conn.executemany("INSERT INTO forecast_archive VALUES (?,?,?)",
                             [(str(i), "2026-12-19", json.dumps(forecast(id=str(i)))) for i in range(5)])
        with self.assertRaises(SearchUnavailable):
            search_history(self.cache, "Lisboa")
        with patch("osint_mundo.search.INDEX_BATCH", 2):
            record_snapshot(self.cache, {})
            with self.assertRaises(SearchUnavailable):
                search_history(self.cache, "Lisboa")
            # Write behind the migration cursor; the queue must still catch it.
            record_snapshot(self.cache, {"forecasts": [forecast(id="0", outcome=1)]})
            prepare_archive_search(self.cache)
        self.assertEqual(search_history(self.cache, "Lisboa")["count"], 5)
        self.assertEqual(search_history(self.cache, "sismo")["count"], 5)
        self.assertEqual(search_history(self.cache, "aconteceu", kind="forecast")["count"], 1)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM search_fts").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM forecast_archive").fetchone()[0], 5)

    def test_pending_change_survives_failed_index_transaction(self):
        record_snapshot(self.cache, {"forecasts": [forecast()]})
        with patch("osint_mundo.search._index_document", side_effect=RuntimeError("test")):
            with self.assertLogs("osint_mundo.storage", level="ERROR"):
                record_snapshot(self.cache, {"forecasts": [forecast(outcome=1)]})
        with self.assertRaises(SearchUnavailable):
            search_history(self.cache, "sismo")
        # No forecast in current cache; persistent queue retries the archived record.
        record_snapshot(self.cache, {})
        self.assertEqual(search_history(self.cache, "aconteceu")["count"], 1)
        self.assertEqual(search_history(self.cache, "aberto")["count"], 0)

    def test_unchanged_forecast_archive_is_not_reprocessed(self):
        snapshot = {"forecasts": [forecast()]}
        record_snapshot(self.cache, snapshot)
        with patch("osint_mundo.search._index_forecast") as index:
            record_snapshot(self.cache, snapshot)
        index.assert_not_called()
        self.assertEqual(search_history(self.cache, "sismo")["count"], 1)

    def test_vacuum_update_and_rebuild_never_duplicate_documents(self):
        record_snapshot(self.cache, {"news": [headline()], "forecasts": [forecast()]})
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("VACUUM")
        record_snapshot(self.cache, {"news": [headline("Lisboa reconstrução")], "forecasts": [forecast(outcome=1)]})
        self.assertEqual(search_history(self.cache, "reconstrução")["count"], 1)
        self.assertEqual(search_history(self.cache, "humanitária")["count"], 0)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("DELETE FROM search_fts_v2")
            self.assertEqual(rebuild_search_index(conn), 2)
        self.assertEqual(search_history(self.cache, "Lisboa")["count"], 1)


if __name__ == "__main__":
    unittest.main()
