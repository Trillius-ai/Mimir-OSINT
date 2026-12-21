import json
import sqlite3
from contextlib import closing

import pytest

from osint_mundo.evidence import archive_cycle

T = "2026-12-21T00:00:00Z"
U = "2026-12-21T00:30:00Z"
ROW = {"title": "Lisboa", "url": "https://example.org/a", "published": "20261220T230000Z",
       "collector": "gdelt"}
META = {"regularMarketPrice": 110, "chartPreviousClose": 100, "regularMarketTime": 1797800000,
        "currency": "USD"}


def save(root, t=T, rows=None, quotes=None):
    return archive_cycle(root / "cache.json", t, [ROW] if rows is None else rows, "cache",
                         1700000000, quotes or {"^GSPC": (1797800100, META)}, 43200)


def read(root, sql):
    with closing(sqlite3.connect(root / "mimir-evidence.sqlite3")) as db, db:
        return db.execute(sql).fetchall()


def test_replay_versions_and_alternates(tmp_path):
    other = dict(ROW, url="https://other.example/a")
    rows = [dict(ROW, alternate_reports=[other], related_reports=[other])]
    assert save(tmp_path, rows=rows)
    save(tmp_path, "2026-12-21T01:00:00+01:00", rows)
    save(tmp_path, U, [dict(ROW, title="Correção")])
    assert read(tmp_path, "SELECT count(*), count(distinct article) FROM reports_v1") == [(3, 2)]
    assert read(tmp_path, "SELECT count(*) FROM sightings_v1") == [(3,)]
    assert read(tmp_path, "SELECT distinct news_status FROM cycles_v1") == [("stale",)]
    assert read(tmp_path, "SELECT distinct observed FROM sightings_v1") == [("2026-12-20T23:00:00+00:00",)]
    assert all(json.loads(p)["published"] is None for p, in read(tmp_path, "SELECT payload FROM reports_v1"))


def test_quotes_no_carry_forward(tmp_path):
    save(tmp_path)
    assert not save(tmp_path, U, [], {"^GSPC": None, "CL=F": (1797800100, {"regularMarketPrice": 0})})
    a, b, c = [json.loads(p) for p, in read(tmp_path, "SELECT payload FROM quotes_v1 ORDER BY cycle,symbol")]
    assert a["previous_close"] == 100 and a["price"] == 110 and a["quoted_at"] < a["received_at"]
    assert b["price"] == 0 and b["status"] == "unknown_time"
    assert c["price"] is None and c["status"] == "missing"
    assert read(tmp_path, "SELECT missing_quotes FROM cycles_v1 WHERE news_status='unavailable'") == [(1,)]


def test_reject_bad_links_and_prices(tmp_path):
    assert not save(tmp_path, rows=[dict(ROW, url="javascript:void(0)")],
                    quotes={"CL=F": (1797800100, {"regularMarketPrice": float("nan")})})
    assert read(tmp_path, "SELECT rejected FROM cycles_v1") == [(1,)]
    assert json.loads(read(tmp_path, "SELECT payload FROM quotes_v1")[0][0])["status"] == "invalid"


def test_atomic_rollback_and_retry(tmp_path):
    save(tmp_path)
    read(tmp_path, """CREATE TRIGGER fail BEFORE INSERT ON quotes_v1
        BEGIN SELECT RAISE(ABORT, 'fail'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        save(tmp_path, U, [dict(ROW, title="Correction")])
    assert read(tmp_path, "SELECT count(*) FROM reports_v1") == [(1,)]
    assert read(tmp_path, "SELECT count(*) FROM cycles_v1") == [(1,)]
    read(tmp_path, "DROP TRIGGER fail")
    assert save(tmp_path, U)
    assert read(tmp_path, "SELECT count(*) FROM cycles_v1") == [(2,)]
    assert not (tmp_path / "mimir.sqlite3").exists()
