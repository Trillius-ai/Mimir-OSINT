import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone

import pytest

from osint_mundo import market_coverage as mc
from osint_mundo.forecast_eval import timestamp
from tests.test_phase14a import add, at

PAIR = ("^IXIC", "^GSPC")


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(mc, "_now", lambda: datetime(2026, 12, 31, tzinfo=timezone.utc))


@pytest.mark.parametrize("instant,expected", [
    ("2026-07-06T13:30Z", "regular"), ("2026-12-21T13:30Z", "outside"),
    ("2026-12-21T14:30Z", "regular"), ("2026-12-24T17:59Z", "regular"),
    ("2026-12-24T18:00Z", "outside"), ("2026-12-25T15:00Z", "holiday"),
    ("2026-12-26T15:00Z", "weekend"), ("2027-11-26T18:00Z", "outside"),
    ("2027-03-26T15:00Z", "holiday"), ("2028-01-03T15:00Z", "unknown"),
])
def test_calendar(instant, expected):
    assert mc.session(timestamp(instant)) == expected


def report(path, provider=None):
    return mc.coverage(path, at(150).isoformat(), at(210).isoformat(), PAIR, provider=provider)


def csv_file(tmp_path, price="100", extra=""):
    path = tmp_path / "input.csv"
    path.write_text(",".join(mc.FIELDS) + "\n" + f"^IXIC,{at(180).isoformat()},{price},USD,points,fixture\n" + extra)
    return path


def test_recovery_isolated_and_atomic(tmp_path):
    path, _ = add(tmp_path, 150)
    add(tmp_path, 180, price=None)
    before = path.read_bytes()
    assert report(path)["live_pct"] == 50
    assert mc.recover(path, csv_file(tmp_path))["added"] == 1
    assert mc.recover(path, csv_file(tmp_path))["duplicates"] == 1
    result = report(path, "fixture")
    assert result["counts"]["recoverable"] == 1
    assert result["live_pct"] == 50 and result["gaps"][0]["reason"] == "missing_^IXIC"
    assert report(path)["gaps"][0]["historical_pair"] is False
    with pytest.raises(ValueError, match="conflicting"):
        mc.recover(path, csv_file(tmp_path, "105"))
    assert path.read_bytes() == before


def test_bad_row_rolls_back(tmp_path):
    path, _ = add(tmp_path, 150)
    mc.recover(path, csv_file(tmp_path))
    extra = f"^IXIC,{at(185).isoformat()},90,USD,points,fixture\n^IXIC,{at(190).isoformat()},NaN,USD,points,x\n"
    with pytest.raises(ValueError):
        mc.recover(path, csv_file(tmp_path, extra=extra))
    with closing(sqlite3.connect(mc.sidecar(path))) as db:
        assert db.execute("SELECT count(*) FROM recovered_v1").fetchone()[0] == 1


def test_skew_late_and_cutoff(tmp_path):
    path, _ = add(tmp_path, 160, offset=-6)
    add(tmp_path, 190, offset=-40)
    add(tmp_path, 195, delay=20)
    r = report(path)
    assert r["counts"] == {"skew": 1, "missing_^IXIC": 1}
    assert r["excluded_quotes"] == {"late": 1, "unavailable": 2}


def test_closed_or_unknown_not_zero(tmp_path):
    path, _ = add(tmp_path, 0)
    assert mc.coverage(path, at(0).isoformat(), at(60).isoformat(), PAIR)["live_pct"] is None
    with pytest.raises(ValueError):
        mc.coverage(path, at(0).isoformat(), at(60).isoformat(), ("CL=F", "GC=F"))


def test_five_minute_cli(tmp_path, monkeypatch, capsys):
    path, _ = add(tmp_path, 150)
    monkeypatch.setattr(sys, "argv", ["cli", str(path), "report", "--start", at(150).isoformat(),
                                      "--end", at(160).isoformat(), "--minutes", "5"])
    mc.main()
    assert json.loads(capsys.readouterr().out)["live_pct"] == 50


def test_minimal_container(monkeypatch):
    def missing(_):
        raise mc.ZoneInfoNotFoundError("missing")

    monkeypatch.setattr(mc, "ZoneInfo", missing)
    assert mc.session(timestamp("2026-03-06T13:30Z")) == "outside"
    assert mc.session(timestamp("2026-03-09T13:30Z")) == "regular"
    assert mc.session(timestamp("2027-11-05T13:30Z")) == "regular"
    assert mc.session(timestamp("2027-11-08T13:30Z")) == "outside"
    assert mc.session(timestamp("2028-01-03T15:00Z")) == "unknown"
