import json
import sqlite3
import sys
from contextlib import closing

import pytest

from osint_mundo.reputation import main, reputation
from tests.test_phase14a import at
from tests.test_phase16b import save


@pytest.fixture
def sample(tmp_path):
    path = save(tmp_path, 0, ("x", "Original"), delay=5)
    save(tmp_path, 60, ("x", "Correction"), ("y", "Copy"))
    with closing(sqlite3.connect(path)) as db:
        ids = {json.loads(payload)["title"]: rev for rev, payload in db.execute(
            "SELECT revision,payload FROM reports_v1")}
    review = dict(claim="Fact A", revision=ids["Original"], reviewed_at=at(10).isoformat(),
                  outcome="inaccurate", basis="Compared with official release",
                  evidence_url="https://authority.example/release")
    return path, review, ids


def test_correction_retains_error_and_cutoff(sample):
    path, review, ids = sample
    before = path.read_bytes()
    update = dict(review, claim=" fact  A ", correction=ids["Correction"], reviewed_at=at(70).isoformat())
    reviews = [update, review]
    assert reputation(path, reviews, at(9).isoformat())["sources"] == {}
    early = reputation(path, reviews, at(69).isoformat())["sources"]["x.example"]
    assert early["corrected_fraction"] == 0
    current = reputation(path, reviews, at(70).isoformat())["sources"]["x.example"]
    assert current["corrected_fraction"] == 1 and current["accuracy"] == 0
    assert current["resolved"] == 1 and current["cases"][0]["correction"] == ids["Correction"]
    assert before == path.read_bytes()


def test_denominators_and_reassessment(sample):
    path, review, _ = sample
    rows = [review, dict(review, claim="B", outcome="accurate"), dict(review, claim="C", outcome="unresolved")]
    result = reputation(path, rows, at(100).isoformat())
    assert result["sources"]["x.example"]["accuracy"] == 0.5
    assert not result["affects_risk"]
    rows.append(dict(review, outcome="unresolved", reviewed_at=at(20).isoformat()))
    source = reputation(path, rows, at(100).isoformat())["sources"]["x.example"]
    assert source["accuracy"] == 1 and source["unresolved"] == 2 and source["corrected_fraction"] is None
    assert reputation(path, rows[-1:], at(100).isoformat())["sources"]["x.example"]["accuracy"] is None


@pytest.mark.parametrize("change", [
    {"basis": ""}, {"revision": "0"*64}, {"reviewed_at": at(4).isoformat()},
    {"ideology": "left"}, {"evidence_url": "file:///test"}, {"outcome": "popular"},
])
def test_bad_input(sample, change):
    path, review, _ = sample
    with pytest.raises(ValueError):
        reputation(path, [dict(review, **change)], at(100).isoformat())


def test_bad_corrections_and_ties(sample):
    path, review, ids = sample
    for changes in (dict(correction=ids["Copy"], reviewed_at=at(90).isoformat()),
                    dict(correction=ids["Correction"]), dict(correction=ids["Original"]),
                    dict(outcome="accurate", correction=ids["Correction"], reviewed_at=at(90).isoformat())):
        with pytest.raises(ValueError, match="invalid correction"):
            reputation(path, [dict(review, **changes)], at(100).isoformat())
    with pytest.raises(ValueError, match="simultaneous"):
        reputation(path, [review, review], at(100).isoformat())


def test_cli(sample, tmp_path, monkeypatch, capsys):
    path, review, _ = sample
    file = tmp_path / "reviews.json"
    file.write_text(json.dumps([review]))
    monkeypatch.setattr(sys, "argv", ["reputation", str(path), "--reviews", str(file), "--as-of", at(11).isoformat()])
    main()
    assert json.loads(capsys.readouterr().out)["reviews_used"] == 1
