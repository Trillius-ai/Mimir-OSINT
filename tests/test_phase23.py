import json
from datetime import datetime, timedelta, timezone

import pytest

from osint_mundo import dossier_ai, review_cli, review_suggestions
from osint_mundo.review_assistant import refresh_assistant
from osint_mundo.review_queue import refresh_queue
from osint_mundo.review_suggestions import suggestions
from tests.test_phase14a import at
from tests.test_phase16b import A, B, save
from tests.test_phase22 import build

LEFT = "Reabertura do terminal marítimo após vistoria"
RIGHT = "Obras no terminal marítimo atrasam embarques"


class Clock(datetime):
    @classmethod
    def now(cls, tz=timezone.utc):
        return at(31)


def setup_ai(root, monkeypatch, *titles):
    monkeypatch.setattr(dossier_ai, "datetime", Clock)
    monkeypatch.setattr(review_suggestions, "datetime", Clock)
    queue, reliability, _ = build(root, *((str(i), t) for i, t in enumerate(titles)))
    assistant = refresh_assistant(root / "cache", queue, reliability)
    calls = []

    def generate(base, model, headlines):
        calls.append(headlines)
        return dict(claim=headlines[0], gaps=["scope"],
                    comparisons=[dict(id=i, stance="contradicts") for i in range(1, len(headlines))])

    monkeypatch.setattr(dossier_ai, "_generate", generate)
    previous = dossier_ai.refresh(root / "cache", "base", "model", {})
    assert len(calls) == 1
    return queue, assistant, previous, calls


def test_discovery_and_private_cli(tmp_path, monkeypatch, capsys):
    queue, assistant, previous, calls = setup_ai(tmp_path, monkeypatch, LEFT, RIGHT)
    assert set(calls[0]) == {LEFT, RIGHT}
    lead, = queue["packets"][0]["candidates"]
    assert lead["kind"] == "archive_lead" and lead["terms"] == ["marítimo", "terminal"]
    assert not queue["packets"][0]["review_draft"]["evidence"][1]["independent"]
    proposals = suggestions(tmp_path, assistant, queue)
    seed, = proposals
    assert proposals[seed]["stances"] == ["contradicts"]
    assert "independent_source" in proposals[seed]["gaps"]
    before = (tmp_path / "mimir-assistant.json").read_bytes()
    review_cli.run(tmp_path)
    monkeypatch.setattr("builtins.input", lambda _: "")
    review_cli.run(tmp_path, seed)
    output = capsys.readouterr().out
    assert "possível divergência" in output and "Fonte 1 possível contradição" in output
    assert "Pista do arquivo" in output
    assert not (tmp_path / "mimir-reviews.json").exists()
    assert before == (tmp_path / "mimir-assistant.json").read_bytes()
    dossier_ai.refresh(tmp_path / "cache", "base", "model", previous)
    assert len(calls) == 2


def test_no_shared_agency_or_cached_lead(tmp_path):
    save(tmp_path, 0, ("x", "Lusa: " + LEFT), ("y", "Lusa: " + RIGHT))
    save(tmp_path, 1, ("cached", "Greve no terminal marítimo"), source="cache")
    queue = refresh_queue(tmp_path / "cache", at(30))
    assert len(queue["packets"]) == 2
    assert not any(p["candidates"] for p in queue["packets"])


@pytest.mark.parametrize("bad", ["old", "future", "revision", "partial", "tampered", "independent",
                                 "malformed", "missing", "duplicate", "queue"])
def test_ignore_unusable(tmp_path, monkeypatch, bad):
    queue, assistant, _, _ = setup_ai(tmp_path, monkeypatch, A, B)
    path = tmp_path / "mimir-dossier-ai.json"
    data = json.loads(path.read_text())
    row, = data["analyses"]
    if bad == "old":
        row["analysed_at"] = at(-400).isoformat()
    elif bad == "future":
        row["analysed_at"] = at(32).isoformat()
    elif bad == "revision":
        row["comparisons"][0]["revision"] = "unknown"
    elif bad == "partial":
        row["claim"] = "Petróleo"
    elif bad == "tampered":
        data["affects_risk"] = True
    elif bad == "independent":
        row["comparisons"][0]["independent"] = True
    elif bad == "duplicate":
        data["analyses"].append(row)
    elif bad == "cutoff":
        data["as_of"] = at(29).isoformat()
    elif bad == "queue":
        queue["references"][row["seed"]]["title"] += "!"
    elif bad == "assistant":
        assistant["queue_sha256"] = "other"
    path.write_text("{" if bad == "malformed" else json.dumps(data))
    if bad == "missing":
        path.unlink()
    assert not suggestions(tmp_path, assistant, queue)


def test_no_vote_from_disagreement_or_transitive_copy(tmp_path, monkeypatch):
    queue, assistant, _, _ = setup_ai(tmp_path, monkeypatch, "Lusa: " + A, A, "Lusa: " + B)
    path = tmp_path / "mimir-dossier-ai.json"
    data = json.loads(path.read_text())
    for comparison in data["analyses"][0]["comparisons"]:
        comparison["stance"] = "supports"
    path.write_text(json.dumps(data))
    proposal, = suggestions(tmp_path, assistant, queue).values()
    assert set(proposal["stances"]) == {"unclear"}


def test_expire_in_memory(tmp_path, monkeypatch):
    _, _, previous, calls = setup_ai(tmp_path, monkeypatch, A)
    for row in previous.values():
        row["analysed_at"] = (at(31) - timedelta(hours=7)).isoformat()
    (tmp_path / "mimir-dossier-ai.json").unlink()
    dossier_ai.refresh(tmp_path / "cache", "base", "model", previous)
    assert len(calls) == 2
