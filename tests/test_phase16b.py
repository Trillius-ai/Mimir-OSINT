import sqlite3
from contextlib import closing

import pytest

from osint_mundo import narratives
from osint_mundo.evidence import archive_cycle
from tests.test_phase14a import at

A = "Petróleo sobe em Portugal"
B = "Petróleo desce em Portugal"


def save(root, minute, *items, source="rss", delay=0):
    rows = [dict(title=title, url=f"https://{host}.example/a") for host, title in items]
    cycle = at(minute).isoformat()
    archive_cycle(root / "cache", cycle, rows, source, at(minute).timestamp(), {}, 43200)
    path = root / "mimir-evidence.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=? WHERE cycle=?", (at(minute + delay).isoformat(), cycle))
    return path


def read(path, end=3000):
    return narratives.narratives(path, at(0).isoformat(), at(end).isoformat())


def test_title_return_cutoff_and_cache(tmp_path):
    path = save(tmp_path, 0, ("x", A))
    save(tmp_path, 10, ("x", B), source="cache")
    save(tmp_path, 20, ("x", B))
    save(tmp_path, 30, ("x", A), delay=10)
    before = path.read_bytes()
    assert not read(path, 15)["timelines"]
    assert len(next(iter(read(path, 39)["timelines"].values()))) == 2
    result = read(path)
    steps, = result["timelines"].values()
    assert [s["kind"] for s in steps] == ["baseline", "changed", "return"]
    assert steps[-1]["first_seen"] == at(40).isoformat()
    assert not result["possible_republications"]
    assert result["possible_disagreements"][0]["reason"] == "direction"
    assert result == read(path) and before == path.read_bytes()


def test_reuse_distinct_articles(tmp_path):
    path = save(tmp_path, 0, ("x", "Lusa: " + A))
    save(tmp_path, 1439, ("y", A))
    save(tmp_path, 1440, ("z", A))
    result = read(path)
    group, = result["possible_republications"]
    assert [e["delayed_reuse_candidate"] for e in group["articles"]] == [False, False, True]
    assert not result["factual_verification"] and result["independent_confirmation"] is None
    assert all(r in result["references"] for e in group["articles"] for r in e["revisions"])


def test_tied_versions_break_sequence(tmp_path):
    path = save(tmp_path, 0, ("x", A), ("x", B))
    save(tmp_path, 60, ("x", B))
    steps, = read(path)["timelines"].values()
    assert [s["kind"] for s in steps] == ["ambiguous", "baseline"]


def test_questions_and_limit(tmp_path, monkeypatch):
    path = save(tmp_path, 0, ("x", A + "?"), ("y", B + "?"))
    assert not read(path)["possible_disagreements"]
    monkeypatch.setattr(narratives, "MAX_REVISIONS", 1)
    with pytest.raises(ValueError, match="too many revisions"):
        read(path)
