import json

import pytest

from osint_mundo import review_queue
from osint_mundo.evidence_candidates import candidates
from tests.test_phase14a import at
from tests.test_phase16b import save


def refresh(root, minute=120):
    review_queue.refresh_queue(root / "cache", at(minute))
    return json.loads((root / "mimir-review-queue.json").read_text())


def test_prioritize_before_cap_preserving_17a(tmp_path):
    path = save(tmp_path, 0, ("x", "Sanções afetam exportações"), ("y", "Missile launches"),
                ("z", "Inflação em Portugal"))
    save(tmp_path, 60, *((f"n{i}", f"Notícia local {i}") for i in range(25)))
    before = path.read_bytes()
    plain = candidates(path, at(0).isoformat(), at(120).isoformat())
    assert all("priority_reasons" not in p for p in plain["packets"])
    assert all(r["title"].startswith("Notícia") for r in plain["references"].values())
    result = refresh(tmp_path)
    packets = result["packets"]
    assert len(packets) == 20
    assert packets[0]["priority_reasons"] == ["economic", "geopolitical"]
    assert {p["priority_reasons"][0] for p in packets[1:3]} == {"economic", "geopolitical"}
    assert packets[3]["priority_reasons"] == ["recency"]
    assert not result["affects_risk"] and not result["factual_verification"]
    assert result == refresh(tmp_path) and before == path.read_bytes()
    assert (tmp_path / "mimir-review-queue.json").stat().st_mode & 0o077 == 0


def test_copies_revisions_cache_and_expiry(tmp_path):
    save(tmp_path, 0, ("x", "Oil embargo"), ("y", "Lusa: Trigo sobe em Portugal"))
    save(tmp_path, 10, ("x", "Atualização"), ("z", "Trigo sobe em Portugal"), ("a", "Trigo desce em Portugal"))
    save(tmp_path, 20, ("cached", "War and oil prices"), source="cache")
    result = refresh(tmp_path)
    assert len(result["packets"]) == 3
    assert result["packets"][0]["priority_reasons"] == ["disagreement"]
    titles = [result["references"][p["seed"]]["title"] for p in result["packets"]]
    assert "Atualização" in titles and "Oil embargo" not in titles
    assert not refresh(tmp_path, 1600)["packets"]


def test_atomic_replace_failure(tmp_path, monkeypatch):
    save(tmp_path, 0, ("x", "Inflação na Europa"))
    original = refresh(tmp_path)

    def fail(*args):
        raise OSError("disk")

    monkeypatch.setattr(review_queue.os, "replace", fail)
    with pytest.raises(OSError):
        refresh(tmp_path, 130)
    assert json.loads((tmp_path / "mimir-review-queue.json").read_text()) == original
    assert not list(tmp_path.glob(".review-*"))


def test_window_fallback(tmp_path, monkeypatch):
    save(tmp_path, 0, ("x", "Oil embargo"))

    def limited(path, start, *args, **kwargs):
        if start == at(-1320).isoformat():
            raise ValueError("too many revisions, narrow the window")
        return candidates(path, start, *args, **kwargs)

    monkeypatch.setattr(review_queue, "candidates", limited)
    assert refresh(tmp_path)["window_hours"] == 12


def test_return_to_previous_headline(tmp_path):
    save(tmp_path, 0, ("x", "Primeira versão"))
    save(tmp_path, 20, ("x", "Oil embargo"))
    save(tmp_path, 40, ("x", "Primeira versão"))
    result = refresh(tmp_path)
    packet, = result["packets"]
    assert result["references"][packet["seed"]]["title"] == "Primeira versão"
