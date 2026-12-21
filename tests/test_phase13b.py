import json
import sqlite3
import sys
from contextlib import closing

import pytest

from osint_mundo.corroboration import assess, main
from osint_mundo.evidence import archive_cycle
from osint_mundo.evidence_history import history
from osint_mundo.triage import triage

START = "2026-12-21T00:00:00Z"
END = "2026-12-21T01:00:00Z"


def build(tmp_path, titles):
    path = tmp_path / "mimir-evidence.sqlite3"
    rows = [dict(title=t, url=f"https://site{i}.example/a") for i, t in enumerate(titles)]
    archive_cycle(tmp_path / "cache.json", START, rows, "cache", 1700000000, {}, 43200)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=cycle")
    return path


def compare(tmp_path, titles):
    snap = history(build(tmp_path, titles), START, END)
    index = assess(snap)["references"]
    return triage(snap, index)


@pytest.mark.parametrize("a,b,reason", [
    ("Preço do gás sobe 2%", "Preço do gás sobe 3%", "number"),
    ("Preço do gás sobe 2%", "Preço do gás desce 2%", "direction"),
    ("Empresa abre fábrica", "Empresa não abre fábrica", "negation"),
    ("Company is closing plant", "Company is not closing plant", "negation"),
    ("Oil price rises", "Oil price falls", "direction"),
    ("Variação anual do índice +2%", "Variação anual do índice -2%", "number"),
])
def test_one_change(tmp_path, a, b, reason):
    report = compare(tmp_path, [a, b])
    assert [d["reason"] for d in report["possible_disagreements"]] == [reason]
    assert report["status"] == "review_required" and not report["factual_verification"]
    assert report["independent_confirmation"] is None


@pytest.mark.parametrize("other", [
    "Preço do gás sobe 2 euros", "Preço do ouro sobe 3%", "Preço do gás desce 5%",
    "Preço do gás sobe 3%?", "Preço do gás pode subir 3%", "Preço do gás sobe 2%",
])
def test_abstain(tmp_path, other):
    assert compare(tmp_path, ["Preço do gás sobe 2%", other])["status"] == "inconclusive"


def test_primary_and_agency(tmp_path, monkeypatch, capsys):
    path = build(tmp_path, ["Preço do gás sobe 2%", "Lusa: Preço do gás sobe 2%",
                            "Preço do gás sobe 5% (Lusa)", "Outro tema sem relação"])
    before = path.read_bytes()
    refs = assess(history(path, START, END))["references"]
    ids = {r["host"]: key for key, r in refs.items()}
    a, b = ids["site0.example"], ids["site3.example"]
    monkeypatch.setattr(sys, "argv", ["cli", str(path), "--start", START, "--as-of", END,
                                      "--triage", "--primary", a, "--primary", b])
    main()
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "unreviewed"
    assert out["references"][a]["batch_states"] == ["stale"]
    report = out["triage"]
    assert report["unmatched_primary"] == [b]
    assert {s["kind"] for s in report["shared_signals"]} == {"agency", "wording"}
    assert any(v["designated_primary"] == [a]
               for v in report["possible_disagreements"][0]["alternatives"])
    assert before == path.read_bytes()


def test_primary_cutoff(tmp_path):
    path = build(tmp_path, ["Preço do gás sobe 2%"])
    rev = next(iter(assess(history(path, START, END))["references"]))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=?", (END,))
    snap = history(path, START, START)
    with pytest.raises(ValueError, match="unavailable"):
        triage(snap, assess(snap)["references"], [rev])
