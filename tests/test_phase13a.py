import json
import sqlite3
import sys
from contextlib import closing

import pytest

from osint_mundo.corroboration import assess, main
from osint_mundo.evidence import archive_cycle
from osint_mundo.evidence_history import history

START = "2026-12-21T00:00:00Z"
END = "2026-12-21T01:00:00Z"


@pytest.fixture
def sample(tmp_path):
    titles = ["Reuters: Porto fechado", "Acesso suspenso (Reuters)", "Porto fechado",
              "Autoridade confirma encerramento", "Porto não está fechado"]
    rows = [{"title": t, "url": f"https://site{i}.example/report"} for i, t in enumerate(titles)]
    path = tmp_path / "mimir-evidence.sqlite3"
    archive_cycle(tmp_path / "cache.json", START, rows, "rss", None, {}, 43200)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE cycles_v1 SET ingested=cycle")
    snapshot = history(path, START, END)
    refs = assess(snapshot)["references"]
    ids = {int(row["host"][4]): rev for rev, row in refs.items()}
    return path, snapshot, ids


def review(ids, *indices):
    return {"claim": "Porto fechado", "reviewed_at": END,
            "evidence": [{"revision": ids[i], "stance": "opposes" if i == 4 else "supports",
                          "origin": f"origin-{i}", "independent": True, "basis": "fixture"}
                         for i in indices]}


def test_transitive_agency_and_wording(sample):
    _, snapshot, ids = sample
    initial = assess(snapshot)
    assert initial["status"] == "unreviewed"
    assert set(initial["possible_copies"][0]) == {ids[0], ids[2]}
    assert initial["references"][ids[1]]["agencies"] == ["reuters"]
    result = assess(snapshot, review(ids, 1, 2, 0))
    assert result["supporting_groups"] == 1 and result["status"] == "insufficient"


def test_contrary_evidence_blocks_corroboration(sample):
    _, snapshot, ids = sample
    result = assess(snapshot, review(ids, 0, 3))
    assert result["status"] == "corroborated_by_review" and not result["factual_verification"]
    assert result["unassessed_revisions"] == 3
    assert assess(snapshot, review(ids, 0, 3, 4))["status"] == "conflicting"
    assert assess(snapshot, review(ids, 4))["status"] == "challenged"


def test_common_or_unknown_origin(sample):
    _, snapshot, ids = sample
    data = review(ids, 0, 3)
    second = data["evidence"][1]
    second["origin"] = " ORIGIN-0 "
    assert assess(snapshot, data)["supporting_groups"] == 1
    second.update(origin=None, independent=False)
    assert assess(snapshot, data)["supporting_groups"] == 1
    second["independent"] = True
    with pytest.raises(ValueError):
        assess(snapshot, data)


@pytest.mark.parametrize("when", ["2026-12-20T23:59:59Z", "2026-12-21T01:00:01Z", "invalid"])
def test_temporal_guard(sample, when):
    _, snapshot, ids = sample
    with pytest.raises(ValueError):
        assess(snapshot, dict(review(ids, 0), reviewed_at=when))


def test_duplicate_and_unknown(sample):
    _, snapshot, ids = sample
    with pytest.raises(ValueError):
        assess(snapshot, review(ids, 0, 0))
    with pytest.raises(ValueError):
        assess(snapshot, review({0: "missing"}, 0))


def test_cli_readonly(sample, monkeypatch, capsys, tmp_path):
    path, _, ids = sample
    original = path.read_bytes()
    file = tmp_path / "review.json"
    file.write_text(json.dumps(review(ids, 0, 3)))
    monkeypatch.setattr(sys, "argv", ["cli", str(path), "--start", START,
                                      "--as-of", END, "--review", str(file)])
    main()
    assert json.loads(capsys.readouterr().out)["supporting_groups"] == 2
    assert path.read_bytes() == original
