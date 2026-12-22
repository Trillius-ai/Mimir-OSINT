import json

import pytest

from osint_mundo import ai_quality, intelligence
from tests.test_phase14a import at
from tests.test_phase23 import LEFT, RIGHT, Clock, setup_ai


def synthesis(root):
    cache = root / "cache.json"
    items = [{"id": i, "title": f"Manchete privada {i}"} for i in range(1, 4)]
    data = dict(status="experimental", created=at(30).isoformat(), headlines=items,
                evidence_key=intelligence.evidence_key(items),
                claims=[dict(text="Alegação privada", refs=[1])],
                uncertainties=[dict(text="Incerto", refs=[1, 2])])
    cache.write_text(json.dumps({"intelligence": data}))
    return cache


def test_private_aggregate(tmp_path, monkeypatch, capsys):
    setup_ai(tmp_path, monkeypatch, LEFT, RIGHT)
    cache = synthesis(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    monkeypatch.setattr("sys.argv", ["audit", str(cache)])
    ai_quality.main()
    raw = capsys.readouterr().out
    assert "privada" not in raw and "terminal" not in raw and "http" not in raw
    report = json.loads(raw)
    assert not report["affects_risk"] and not report["factual_verification"]
    assert report["synthesis"]["claim_coverage"] == 0.3333
    assert report["synthesis"]["overall_coverage"] == 0.6667
    assert report["synthesis"]["unsupported_rate"] is None
    assert report["dossiers"]["candidate_coverage"] == 0.5
    assert report["dossiers"]["contradicts"]["disputed_rate"] is None
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}


@pytest.mark.parametrize("decision,rate", [("s", 0), ("n", 1), ("", None)])
def test_interactive(tmp_path, monkeypatch, decision, rate):
    monkeypatch.setattr("builtins.input", lambda _: decision)
    result = ai_quality.report(synthesis(tmp_path), True)
    assert result["synthesis"]["unsupported_rate"] == rate
    assert result["dossiers"]["status"] == "unavailable"


@pytest.mark.parametrize("prediction,label,same,rate", [
    ("contradicts", "supports", True, 1), ("contradicts", "opposes", True, 0),
    ("supports", "opposes", True, 1), ("supports", "supports", True, 0),
    ("contradicts", "unclear", True, None), ("contradicts", "supports", False, None)])
def test_same_claim_only(tmp_path, monkeypatch, prediction, label, same, rate):
    monkeypatch.setattr(ai_quality, "datetime", Clock)
    queue, _, _, _ = setup_ai(tmp_path, monkeypatch, LEFT, RIGHT)
    path = tmp_path / "mimir-dossier-ai.json"
    data = json.loads(path.read_text())
    row, = data["analyses"]
    seed = row["seed"]
    candidate, = row["comparisons"]
    candidate["stance"] = prediction
    path.write_text(json.dumps(data))
    review = dict(claim=queue["references"][seed]["title"] if same else "Outra alegação",
                  reviewed_at=at(31).isoformat(),
                  evidence=[dict(revision=seed, stance="supports", basis="documento"),
                            dict(revision=candidate["revision"], stance=label, basis="fonte")])
    (tmp_path / "mimir-reviews.json").write_text(json.dumps({seed: review}))
    report = ai_quality.dossier_metrics(tmp_path)
    assert report[prediction]["disputed_rate"] == rate
    assert report[prediction]["unassessed"] == int(rate is None)


def test_inconsistent_cache(tmp_path):
    cache = synthesis(tmp_path)
    data = json.loads(cache.read_text())
    data["intelligence"]["headlines"][0]["title"] = "Alterada"
    cache.write_text(json.dumps(data))
    assert ai_quality.report(cache)["synthesis"] == {"status": "inconsistent"}
    cache.write_text("{")
    assert ai_quality.report(cache)["synthesis"] == {"status": "unavailable"}
