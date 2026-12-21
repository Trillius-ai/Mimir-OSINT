import sqlite3
from contextlib import closing

import pytest

from osint_mundo import evidence_history as eh
from osint_mundo.evidence import archive_cycle

T = "2026-12-21T00:00:00Z"
U = "2026-12-21T00:30:00Z"
V = "2026-12-21T01:00:00Z"
A = {"title": "Preço sobe 2%", "url": "https://a.example/x", "collector": "rss"}
B = dict(A, title="Preço  sobe 2%", url="https://b.example/y")


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "mimir-evidence.sqlite3"
    for t, rows in [(T, [A, B]), (U, [A]), (V, [dict(A, title="Preço não sobe 2%")])]:
        archive_cycle(tmp_path / "cache.json", t, rows, "cache", 1700000000, {}, 43200)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=cycle")
    return path


def test_revisions_copies_and_cache(archive):
    before = archive.read_bytes()
    result = eh.history(archive, T, V)
    assert archive.read_bytes() == before
    assert len(result["articles"]) == 2 and result["sightings"] == 4
    assert sorted(map(len, result["articles"].values())) == [1, 2]
    first, second = result["candidates"].values()
    assert len(first["references"]) == 2 and len(second["references"]) == 1
    assert first["independent_origins"] is None and first["verification"] == "unverified"
    assert first["event_at"] is None and result["cycles"][1]["status"] == "stale"
    assert all(s["observed"] is None for versions in result["articles"].values()
               for v in versions.values() for s in v["sightings"])


def test_cutoff_and_delayed_ingestion(archive):
    with closing(sqlite3.connect(archive)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=? WHERE cycle LIKE '%00:30:00%'", (V,))
    result = eh.history(archive, T, "2026-12-21T01:30:00+01:00")
    assert len(result["cycles"]) == 1 and len(result["candidates"]) == 1
    assert result["sightings"] == 2
    assert eh.history(archive, U, U)["cycles"] == []
    assert eh.history(archive, V, V)["sightings"] == 1


@pytest.mark.parametrize("end", ["invalid", "2026-12-21", "2026-12-20T23:59:59Z", "2026-12-25T00:00:00Z"])
def test_invalid_window(archive, end):
    with pytest.raises(ValueError):
        eh.history(archive, T, end)


def test_no_truncation(archive, monkeypatch):
    monkeypatch.setattr(eh, "MAX_ROWS", 2)
    with pytest.raises(ValueError, match="sightings"):
        eh.history(archive, T, V)


def test_missing_and_corrupt(archive, tmp_path):
    missing = tmp_path / "missing.db"
    with pytest.raises(sqlite3.Error):
        eh.history(missing, T, V)
    assert not missing.exists()
    with closing(sqlite3.connect(archive)) as db, db:
        db.execute("UPDATE reports_v1 SET payload='{}'")
    with pytest.raises(ValueError, match="revision"):
        eh.history(archive, T, V)
