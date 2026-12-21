import json
import sqlite3
import sys
from contextlib import closing

import pytest

from osint_mundo.association_history import main, replay
from osint_mundo.evidence import archive_cycle
from tests.test_phase14a import at


def add(root, minute, title, price=100, url=None, delay=0, source="rss"):
    t = at(minute)
    quotes = {s: (t.timestamp(), dict(regularMarketTime=t.timestamp(), regularMarketPrice=p, currency="USD"))
              for s, p in [("^IXIC", price), ("^GSPC", 100)]}
    archive_cycle(root / "cache", t.isoformat(), [dict(title=title, url=url or f"https://example.org/{minute}")],
                  source, t.timestamp(), quotes, 43200)
    path = root / "mimir-evidence.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=? WHERE cycle=?", (at(minute+delay).isoformat(), t.isoformat()))
    return path


def run(path, end, start=0):
    return replay(path, at(start).isoformat(), at(end).isoformat())


def test_overlap_duplicates_and_cutoff(tmp_path):
    path = add(tmp_path, 0, "Nasdaq Composite opens higher")
    add(tmp_path, 5, "Lusa: Nasdaq Composite opens higher")
    add(tmp_path, 10, "Nasdaq Composite second event")
    add(tmp_path, 30, "Other", 103)
    add(tmp_path, 40, "Other", 101)
    add(tmp_path, 50, "Nasdaq Composite third event", source="cache")
    before = path.read_bytes()
    result = run(path, 60)
    assert result["counts"]["duplicate"] == result["counts"]["ineligible"] == 1
    group = result["groups"][0]
    assert group["statuses"] == {"observed": 1, "overlap": 1}
    assert group["median_spread_pp"] == 3 and group["dominant_share"] is None
    assert run(path, 29)["groups"][0]["statuses"] == {"pending": 2}
    assert path.read_bytes() == before and not result["affects_risk"]


def test_recurrence_and_delay(tmp_path):
    path = add(tmp_path, 0, "WTI rises", url="https://example.org/a")
    add(tmp_path, 60, "WTI rises", url="https://example.org/a")
    add(tmp_path, 80, "Guerra na Ucrânia", delay=20)
    assert not run(path, 99, 30)["groups"]
    groups = run(path, 140, 30)["groups"]
    assert len(groups) == 8 and all(g["hypothesis"] for g in groups)
    assert groups[0]["statuses"] == {"no_baseline": 1}
    assert groups[0]["median_spread_pp"] is None


def test_minimum_and_flat_moves(tmp_path):
    for i in range(31):
        path = add(tmp_path, i*30, f"Nasdaq Composite update {i}", 100+min(i, 20))
    assert run(path, 870)["groups"][0]["dominant_share"] is None
    group = run(path, 900)["groups"][0]
    assert (group["above"], group["equal"], group["below"]) == (20, 10, 0)
    assert group["dominant_share"] == pytest.approx(2/3)
    assert group["statuses"] == {"observed": 30, "pending": 1}


def test_cli(tmp_path, monkeypatch, capsys):
    path = add(tmp_path, 0, "Trade war")
    monkeypatch.setattr(sys, "argv", ["replay", str(path), "--start", at(0).isoformat(),
                                     "--as-of", at(30).isoformat()])
    main()
    assert json.loads(capsys.readouterr().out) == run(path, 30)
    with pytest.raises(ValueError):
        run(path, -1)
