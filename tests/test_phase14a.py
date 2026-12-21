import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from osint_mundo.evidence import archive_cycle
from osint_mundo.market_events import main, study

START = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)


def at(minutes):
    return START + timedelta(minutes=minutes)


def add(root, minute, price=100, reference=100, offset=0, currency="USD", delay=0, title="Headline"):
    def quote(value, shift, unit):
        if value is None:
            return None
        return (at(minute).timestamp(), {"regularMarketTime": at(minute + shift).timestamp(),
                                        "regularMarketPrice": value, "currency": unit})
    cache = root / "cache.json"
    archive_cycle(cache, at(minute).isoformat(), [{"title": title, "url": "https://example.org/a"}],
                  "cache", None, {"^IXIC": quote(price, offset, currency),
                                  "^GSPC": quote(reference, 0, "USD")}, 43200)
    path = root / "mimir-evidence.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=? WHERE cycle=?",
                   (at(minute + delay).isoformat(), at(minute).isoformat()))
        rev = db.execute("SELECT revision FROM sightings_v1 WHERE cycle=?", (at(minute).isoformat(),)).fetchone()[0]
    return path, rev


def run(key, minute=60):
    return study(*key, "^IXIC", "^GSPC", at(minute).isoformat())


def test_aligned_returns_and_cutoff(tmp_path):
    key = add(tmp_path, 0)
    add(tmp_path, 30, 103, 104)
    add(tmp_path, 60, 98, 99)
    add(tmp_path, 360, 120, 110)
    add(tmp_path, 1440, 110, 108)
    before = key[0].read_bytes()
    result = run(key)
    assert result["event"]["first_available"] == at(0).isoformat()
    assert result["event"]["batch_status"] == "unknown"
    assert result["causal_attribution"] is False
    a, b, c, d = result["windows"]
    assert (a["asset_pct"], a["benchmark_pct"], a["spread_pp"]) == (3, 4, -1)
    assert b["asset_pct"] == -2
    assert c["status"] == d["status"] == "pending"
    assert [w["spread_pp"] for w in run(key, 1440)["windows"]] == [-1, -1, 10, 2]
    assert key[0].read_bytes() == before


@pytest.mark.parametrize("changes", [
    {"price": None}, {"price": 0}, {"price": -1}, {"offset": -6},
    {"offset": -30}, {"offset": 1}, {"delay": 1}, {"reference": None},
])
def test_unusable_endpoint(tmp_path, changes):
    key = add(tmp_path, 0)
    add(tmp_path, 30, **changes)
    for window in run(key)["windows"][:2]:
        assert window["status"] == "no_aligned_quotes" and "asset_pct" not in window


def test_currency_change(tmp_path):
    key = add(tmp_path, 0)
    add(tmp_path, 30, currency="EUR")
    assert run(key)["windows"][0]["status"] == "metadata_change"


def test_currency_mismatch(tmp_path):
    key = add(tmp_path, 0, currency="EUR")
    add(tmp_path, 30, currency="EUR")
    assert run(key)["windows"][0]["status"] == "currency_mismatch"


def test_baseline_and_revision(tmp_path):
    key = add(tmp_path, 0, offset=-50)
    other = add(tmp_path, 30, title="Revised headline", delay=5)
    assert run(key)["windows"][0]["status"] == "no_baseline"
    with pytest.raises(ValueError, match="unavailable"):
        run(other, 34)
    assert run(other)["event"]["first_available"] == at(35).isoformat()


def test_cli(tmp_path, capsys, monkeypatch):
    path, rev = add(tmp_path, 0)
    monkeypatch.setattr(sys, "argv", ["cli", str(path), "--revision", rev, "--asset", "^IXIC",
                                      "--benchmark", "^GSPC", "--as-of", "2026-12-21T13:00:00+01:00"])
    main()
    assert json.loads(capsys.readouterr().out)["as_of"] == at(0).isoformat()
    with pytest.raises(ValueError):
        study(path, rev, "X", "X", at(0).isoformat())
    with pytest.raises(ValueError):
        study(path, rev, "X", "Y", "2026-12-21")
