import json
from datetime import datetime, timedelta, timezone

import pytest

from osint_mundo import dossier_ai as ai


def queue(root):
    item = dict(revision="b", shared_signals=[], kind="related")
    data = dict(as_of=datetime.now(timezone.utc).isoformat(),
                references={"a": {"title": "Preço sobe"}, "b": {"title": "Preço desce"}},
                packets=[dict(seed="b", candidates=[]), dict(seed="a", candidates=[item])])
    (root / "mimir-review-queue.json").write_text(json.dumps(data))
    return data


def answer():
    return dict(claim="Preço sobe", comparisons=[dict(id=1, stance="contradicts")], gaps=["scope"])


def test_refresh(tmp_path, monkeypatch):
    queue(tmp_path)
    calls = []

    def generate(base, model, titles):
        calls.append(titles)
        return answer() if len(titles) == 2 else dict(claim="", comparisons=[], gaps=[])

    monkeypatch.setattr(ai, "_generate", generate)
    cache = tmp_path / "cache"
    first = ai.refresh(cache, "base", "model", {})
    assert calls == [["Preço sobe", "Preço desce"]]
    result = next(iter(first.values()))
    assert result["comparisons"] == [dict(revision="b", stance="contradicts", independent=False)]
    second = ai.refresh(cache, "base", "model", first)
    ai.refresh(cache, "base", "model", second)
    assert len(calls) == 2
    path = tmp_path / "mimir-dossier-ai.json"
    assert path.stat().st_mode & 0o077 == 0
    data = json.loads(path.read_text())
    assert len(data["analyses"]) == 2 and not data["affects_risk"] and not data["factual_verification"]


@pytest.mark.parametrize("bad", [dict(claim="Preço sobe 20%"), dict(gaps=["invented"]),
                                 dict(comparisons=[]), dict(comparisons=[dict(id=True, stance="supports")]),
                                 dict(comparisons=[dict(id=2, stance="supports")]), dict(verified=True)])
def test_bad_output(tmp_path, bad):
    with pytest.raises(ValueError):
        ai._validate({**answer(), **bad}, queue(tmp_path)["packets"][1], "Preço sobe")


def test_shared(tmp_path):
    packet = queue(tmp_path)["packets"][1]
    packet["candidates"][0]["shared_signals"] = ["agency"]
    data = answer()
    data["comparisons"][0]["stance"] = "supports"
    assert ai._validate(data, packet, "Preço sobe")["comparisons"][0]["stance"] == "unclear"


def test_late_and_stale(tmp_path, monkeypatch):
    data = queue(tmp_path)

    def late(*args):
        data["as_of"] = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        (tmp_path / "mimir-review-queue.json").write_text(json.dumps(data))
        return answer()

    monkeypatch.setattr(ai, "_generate", late)
    assert not ai.refresh(tmp_path / "cache", "base", "model", {})
    assert not (tmp_path / "mimir-dossier-ai.json").exists()
    with pytest.raises(ValueError, match="stale"):
        ai.refresh(tmp_path / "cache", "base", "model", {})


def test_failure_moves_on(tmp_path, monkeypatch):
    queue(tmp_path)
    calls = []

    def fail(base, model, titles):
        calls.append(len(titles))
        raise TimeoutError()

    monkeypatch.setattr(ai, "_generate", fail)
    previous = {}
    for _ in range(2):
        previous = ai.refresh(tmp_path / "cache", "base", "model", previous)
    assert calls == [2, 1]
    assert not json.loads((tmp_path / "mimir-dossier-ai.json").read_text())["analyses"]


def test_transport(monkeypatch):
    from io import BytesIO

    class Fake:
        def open(self, request, timeout):
            assert request.full_url == "http://localhost:11434/api/generate"
            assert timeout == 120
            assert json.loads(json.loads(request.data)["prompt"]) == [{"id": 0, "title": "Preço sobe"}]
            return BytesIO(json.dumps(dict(done=True, response=json.dumps(answer()))).encode())

    monkeypatch.setattr(ai.urllib.request, "build_opener", lambda *args: Fake())
    assert ai._generate("http://localhost:11434", "model", ["Preço sobe"]) == answer()
    with pytest.raises(ValueError):
        ai._generate("http://user@localhost", "model", [])
