import json
import sqlite3
import sys
from contextlib import closing

import pytest

from osint_mundo.evidence import archive_cycle
from osint_mundo.knowledge_graph import graph, main
from tests.test_phase14a import add, at

T = at(0).isoformat()
U = at(60).isoformat()


def build(tmp_path, titles, source="rss"):
    rows = [dict(title=t, url=f"https://host{i}.example/a") for i, t in enumerate(titles)]
    archive_cycle(tmp_path / "cache.json", T, rows, source, at(0).timestamp(), {}, 43200)
    path = tmp_path / "mimir-evidence.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=cycle")
    return path


def test_traceability_and_copies(tmp_path):
    path = build(tmp_path, ["Lusa: Trigo sobe em Espanha", "Trigo sobe em Espanha"])
    before = path.read_bytes()
    result = graph(path, T, U)
    assert result == graph(path, T, U) and before == path.read_bytes()
    nodes = result["nodes"]
    route, = result["portugal_hypotheses"]
    assert route["sector"] == "sector:food" and len(route["revisions"]) == 2
    assert "country:ES" in nodes and "agency:lusa" in nodes
    assert not result["causal_attribution"] and not result["factual_verification"]
    for edge in result["edges"]:
        assert edge["source"] in nodes and edge["target"] in nodes
        assert "revision:" + edge["revision"] in nodes
        if edge["target"] == "country:PT":
            assert edge["relation"] == "possible_exposure"


def test_contested(tmp_path):
    path = build(tmp_path, ["Galp aumenta preço 2%", "Galp aumenta preço 3%"])
    result = graph(path, T, U)
    assert not result["portugal_hypotheses"]
    assert sum(e["relation"] == "possible_disagreement" for e in result["edges"]) == 2


@pytest.mark.parametrize("title", ["EDP não fecha central", "Natural gas may rise", "Galp fecha refinaria?"])
def test_uncertainty(tmp_path, title):
    result = graph(build(tmp_path, [title]), T, U)
    assert not result["portugal_hypotheses"]
    assert any("negation_or_uncertainty" in e.get("flags", []) for e in result["edges"])


def test_boundaries_and_cache(tmp_path):
    result = graph(build(tmp_path, ["Renewal of Galpão", "Gás natural sobe"], "cache"), T, U)
    assert "company:GALP" not in result["nodes"] and "company:REN" not in result["nodes"]
    assert "resource:gas" in result["nodes"] and not result["portugal_hypotheses"]


def test_company_resource_and_country(tmp_path):
    result = graph(build(tmp_path, ["EDP compra gás natural em Portugal"]), T, U)
    assert {p["trigger"] for p in result["portugal_hypotheses"]} == {"company:EDP", "resource:gas"}
    assert any(e["relation"] == "mentions" and e["target"] == "country:PT" for e in result["edges"])


def test_cutoff_and_windows(tmp_path):
    path, rev = add(tmp_path, 0, title="Oil")
    _, later = add(tmp_path, 60, 105, 101, delay=1, title="Revision")
    result = graph(path, T, U, (rev, "^IXIC", "^GSPC"))
    assert "revision:" + later not in result["nodes"]
    assert {n["window"]["status"] for n in result["nodes"].values()
            if n["kind"] == "market_window"} == {"no_aligned_quotes", "pending"}
    with pytest.raises(ValueError):
        graph(path, T, U, (later, "^IXIC", "^GSPC"))


def test_observed_market_cli(tmp_path, monkeypatch, capsys):
    path, rev = add(tmp_path, 0)
    add(tmp_path, 60, 105, 101)
    monkeypatch.setattr(sys, "argv", ["cli", str(path), "--start", T, "--as-of", U,
                                      "--market", rev, "^IXIC", "^GSPC"])
    main()
    out = json.loads(capsys.readouterr().out)
    assert [n["window"]["spread_pp"] for n in out["nodes"].values()
            if n.get("window", {}).get("status") == "observed"] == [4]
