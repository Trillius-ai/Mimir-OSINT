import json
import sys

import pytest

from osint_mundo.corroboration import assess
from osint_mundo.evidence import archive_cycle
from osint_mundo.evidence_candidates import candidates, main
from osint_mundo.evidence_history import history
from tests.test_phase14a import at
from tests.test_phase16b import A, B, save

START = at(0).isoformat()
END = at(120).isoformat()


def test_draft_is_unverified_and_reproducible(tmp_path):
    path = save(tmp_path, 0, ("x", "Lusa: " + A), ("y", "Lusa: " + B), ("z", A), ("q", "Unrelated"))
    before = path.read_bytes()
    result = candidates(path, START, END)
    rev = next(r for r, row in result["references"].items() if row["host"] == "x.example")
    packet, = candidates(path, START, END, rev)["packets"]
    change, copy = packet["candidates"]
    assert change["differences"] == ["direction"] and "agency" in change["shared_signals"]
    assert copy["kind"] == "possible_copy" and "wording" in copy["shared_signals"]
    review = assess(history(path, START, END), packet["review_draft"])
    assert review["status"] == "insufficient" and review["supporting_groups"] == 0
    assert not result["factual_verification"] and result["independent_confirmation"] is None
    assert result == candidates(path, START, END) and before == path.read_bytes()


def test_english_ecb_context_and_lookalike(tmp_path):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    rows = [dict(title="BCE anuncia taxas de juro", url="https://news.example/a")]
    rows.extend(dict(title="Interest rates in December", url=f"https://{host}/press", collector="rss")
                for host in ("www.ecb.europa.eu", "ecb.europa.eu.example"))
    archive_cycle(tmp_path / "cache", now.isoformat(), rows, "rss", now.timestamp(), {}, 43200)
    result = candidates(tmp_path / "mimir-evidence.sqlite3", now.isoformat(), (now + timedelta(minutes=1)).isoformat())
    packet = next(p for p in result["packets"] if result["references"][p["seed"]]["host"] == "news.example")
    match, = packet["candidates"]
    assert match["kind"] == "ecb_context" and match["topics"] == ["institution:ECB", "topic:rates"]
    assert result["references"][match["revision"]]["collector"] == "rss"


def test_cutoff_and_empty(tmp_path):
    path = save(tmp_path, 0, ("x", A))
    save(tmp_path, 10, ("y", B), delay=60)
    old = candidates(path, START, at(69).isoformat())
    assert old["packets"][0]["candidates"] == []
    later = candidates(path, START, END)
    future, = set(later["references"]) - set(old["references"])
    with pytest.raises(ValueError, match="unavailable"):
        candidates(path, START, at(69).isoformat(), future)
    assert candidates(path, at(30).isoformat(), END)["packets"] == []


def test_limits_cli(tmp_path, monkeypatch, capsys):
    path = save(tmp_path, 0, *((f"x{i}", A) for i in range(25)))
    monkeypatch.setattr(sys, "argv", ["candidates", str(path), "--start", START, "--as-of", END])
    main()
    result = json.loads(capsys.readouterr().out)
    assert len(result["packets"]) == 20 and result["searched"] == 25
    assert all(len(p["candidates"]) == 10 and p["omitted"] == 14 for p in result["packets"])


def test_lexical_and_country_only(tmp_path):
    path = save(tmp_path, 0, ("x", "Portugal Espanha transporte ferroviário interrompido"),
                ("y", "Transporte ferroviário interrompido hoje"), ("z", "Portugal Espanha futebol"))
    result = candidates(path, START, END)
    counts = {result["references"][p["seed"]]["host"]: len(p["candidates"]) for p in result["packets"]}
    assert counts == {"x.example": 1, "y.example": 1, "z.example": 0}
