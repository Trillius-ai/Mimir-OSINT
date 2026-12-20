"""Phase 5 durable archive search with SQLite FTS5."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from osint_mundo.search import SearchUnavailable, rebuild_search_index
from osint_mundo.storage import db_path, record_snapshot, search_history

NOW = "2026-12-19T18:00:00+00:00"


def headline(title="Ação humanitária em Lisboa", url="https://example.com/lisboa", **changes):
    return {"title": title, "url": url, "domain": "example.com",
            "publisher": "example.com", "country": "Portugal", "cat": "Humanitário",
            "published": NOW, "observed": NOW, "collector": "rss", **changes}


def forecast(**changes):
    return {"id": "sismo7-2026-12-19", "created": NOW,
            "resolve_at": "2026-12-26T18:00:00+00:00",
            "question": "Pelo menos um sismo M6+ no mundo nos próximos 7 dias?",
            "prob": .4, "baseline": .35, "outcome": None, **changes}


class ArchiveSearchTests(unittest.TestCase):
    def test_indexes_headlines_related_reports_and_forecasts_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            snapshot = {"updated": NOW, "forecasts": [forecast()], "news": [
                headline(related_reports=[headline(
                    "Ajuda humanitária chega a Lisboa", "https://example.org/ajuda",
                    domain="example.org", publisher="example.org",
                    relation="similar_title")])]}
            record_snapshot(cache, snapshot)
            record_snapshot(cache, snapshot)

            result = search_history(cache, "acao lisboa")
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["results"][0]["kind"], "headline")
            self.assertEqual(result["results"][0]["source"], "example.com")
            self.assertEqual(result["results"][0]["timestamp"], NOW)
            self.assertEqual(result["results"][0]["payload"]["verification"], "não verificada")
            self.assertEqual(search_history(cache, "ajuda", kind="headline")["count"], 1)
            forecasts = search_history(cache, "sismo", kind="forecast")
            self.assertEqual(forecasts["count"], 1)
            self.assertEqual(forecasts["results"][0]["url"], "/api/forecasts")

    def test_forecast_outcome_updates_search_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            record_snapshot(cache, {"forecasts": [forecast()]})
            self.assertEqual(search_history(cache, "aberto", kind="forecast")["count"], 1)
            record_snapshot(cache, {"forecasts": [forecast(outcome=1)]})
            self.assertEqual(search_history(cache, "aconteceu", kind="forecast")["count"], 1)
            self.assertEqual(search_history(cache, "aberto", kind="forecast")["count"], 0)

    def test_rebuild_restores_fts_without_losing_documents(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            record_snapshot(cache, {"news": [headline()], "forecasts": [forecast()]})
            with closing(sqlite3.connect(db_path(cache))) as conn, conn:
                conn.execute("DELETE FROM search_fts_v2")
                self.assertEqual(rebuild_search_index(conn), 2)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM search_documents").fetchone()[0], 2)
            self.assertEqual(search_history(cache, "Lisboa")["count"], 1)
            self.assertEqual(search_history(cache, "sismo")["count"], 1)

    def test_existing_forecast_archive_is_backfilled_on_next_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            record_snapshot(cache, {"forecasts": [forecast()]})
            with closing(sqlite3.connect(db_path(cache))) as conn, conn:
                conn.execute("DROP TABLE search_fts_v2")
                conn.execute("DROP TABLE search_documents")
                conn.execute("DROP TABLE search_index_progress")
            with self.assertRaises(SearchUnavailable):
                search_history(cache, "sismo", kind="forecast")
            record_snapshot(cache, {})
            self.assertEqual(search_history(cache, "sismo", kind="forecast")["count"], 1)

    def test_query_syntax_is_sanitised_and_bounds_are_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            record_snapshot(cache, {"news": [headline()]})
            self.assertEqual(search_history(cache, 'Lisboa" *')["count"], 1)
            self.assertEqual(search_history(cache, 'Lisboa OR humanitária')["count"], 0)
            self.assertEqual(search_history(cache, "Lisboa NOT humanitária")["count"], 0)
            for query in ("", "   ", "***", "x " * 101, " ".join(["termo"] * 13)):
                with self.assertRaises(ValueError):
                    search_history(cache, query)
            for kwargs in ({"limit": 0}, {"limit": 51}, {"offset": -1},
                           {"offset": 1001}, {"kind": "other"}):
                with self.assertRaises(ValueError):
                    search_history(cache, "Lisboa", **kwargs)

    def test_pagination_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            rows = [headline(f"Lisboa registo {i}", f"https://example.com/{i}",
                             published=f"2026-12-{10 + i:02d}T18:00:00+00:00")
                    for i in range(3)]
            record_snapshot(cache, {"news": rows})
            first = search_history(cache, "Lisboa", limit=2)
            second = search_history(cache, "Lisboa", limit=2, offset=2)
            self.assertEqual(first["count"], 3)
            self.assertEqual(len(first["results"]), 2)
            self.assertEqual(len(second["results"]), 1)
            self.assertFalse({r["id"] for r in first["results"]} &
                             {r["id"] for r in second["results"]})

    def test_missing_database_and_optional_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "missing" / "cache.json"
            self.assertEqual(search_history(cache, "Lisboa")["results"], [])
            record_snapshot(cache, {"updated": NOW, "news": [
                {"title": "Manchete sem ligação nem fonte"}]})
            result = search_history(cache, "manchete")
            self.assertEqual(result["count"], 1)
            self.assertIsNone(result["results"][0]["url"])
            self.assertEqual(result["results"][0]["timestamp"], NOW)


if __name__ == "__main__":
    unittest.main()
