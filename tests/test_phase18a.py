import json
import sqlite3
import sys
from contextlib import closing

import pytest

from osint_mundo.impact_brief import brief, main
from tests.test_phase14a import add, at
from tests.test_phase16b import save

TITLE = "Trigo sobe em Espanha"


def fixture(root, other="Preço do trigo aumenta"):
    path, rev = add(root, 0, title=TITLE)
    add(root, 30, 103, 104, title=TITLE)
    save(root, 10, ("wire", other))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET news_status='present'")
        second = db.execute("SELECT revision FROM reports_v1 WHERE revision<>?", (rev,)).fetchone()[0]
    review = dict(claim=TITLE, reviewed_at=at(20).isoformat(), evidence=[
        dict(revision=r, independent=True, origin=o, stance="supports", basis="document")
        for r, o in [(rev, "x"), (second, "y")]])
    return path, rev, review


def run(path, rev, review=None, minute=30):
    return brief(path, at(0).isoformat(), at(minute).isoformat(), rev, "^IXIC", "^GSPC", review)


def test_market_cannot_confirm_claim(tmp_path):
    path, rev, review = fixture(tmp_path)
    before = path.read_bytes()
    result = run(path, rev)
    assert result["claim_confidence"] == "unassessed"
    assert result["market"]["windows"][0]["spread_pp"] == -1
    assert result["coverage"] == dict(observed=1, pending=3, unavailable=0)
    assert result["portugal"]["status"] == "hypothesis_only"
    assert result["portugal"]["routes"][0]["sector"] == "sector:food"
    assert not result["affects_risk"] and not result["causal_attribution"]
    assert run(path, rev, review)["claim_confidence"] == "corroborated_by_review"
    assert run(path, rev, review, 25)["coverage"]["observed"] == 0
    assert run(path, rev, minute=60)["coverage"]["unavailable"] == 1
    assert before == path.read_bytes()


def test_disagreement_and_copies(tmp_path):
    path, rev, review = fixture(tmp_path, "Trigo desce em Espanha")
    result = run(path, rev, review)
    assert result["claim_confidence"] == "limited"
    assert "discrepancy" in result["flags"]
    assert result["portugal"] == dict(status="withheld", routes=[])
    save(tmp_path, 40, ("other", "Lusa: " + TITLE))
    assert run(path, rev, minute=40)["claim_confidence"] == "unassessed"


def test_invalid_review(tmp_path):
    path, rev, review = fixture(tmp_path)
    with pytest.raises(ValueError):
        run(path, rev, review, 15)
    review["evidence"].pop(0)
    with pytest.raises(ValueError, match="cite"):
        run(path, rev, review)
    with pytest.raises(ValueError, match="outside"):
        run(path, "missing")


def test_cli(tmp_path, monkeypatch, capsys):
    path, rev, review = fixture(tmp_path)
    file = tmp_path / "review.json"
    file.write_text(json.dumps(review))
    monkeypatch.setattr(sys, "argv", ["brief", str(path), "--start", at(0).isoformat(),
                                     "--as-of", at(30).isoformat(), "--revision", rev, "--asset", "^IXIC",
                                     "--benchmark", "^GSPC", "--review", str(file)])
    main()
    assert json.loads(capsys.readouterr().out) == run(path, rev, review)


def test_repeated_wording_not_independent(tmp_path):
    path, rev, review = fixture(tmp_path, "Lusa: " + TITLE)
    assert run(path, rev, review)["claim_confidence"] == "limited"
