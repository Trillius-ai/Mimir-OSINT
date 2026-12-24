import json
from datetime import datetime, timedelta, timezone

from osint_mundo import ai_metrics_history, dossier_ai
from osint_mundo.quality import apply_quality, gdelt_weight_factor
from osint_mundo.review_suggestions import suggestions
from tests.test_phase23 import LEFT, RIGHT, setup_ai

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def _report(as_of, created, domains, with_ai):
    return {"dossiers": {"as_of": as_of, "dossiers": 20, "with_ai": with_ai,
                         "candidates": 56, "candidate_coverage": with_ai / 20,
                         "unclear": 1},
            "synthesis": {"status": "experimental", "created": created,
                          "headlines": 15, "claims": 4, "domains": domains,
                          "largest_domain_share": 0.1333, "claim_coverage": 0.6667,
                          "overall_coverage": 0.8}}


def test_ai_metrics_history_dedupes_and_trends(tmp_path):
    cache = tmp_path / "cache.json"
    first = _report("2026-12-24T10:00:00+00:00", "2026-12-24T10:00:00+00:00", 7, 0)
    second = _report("2026-12-24T10:30:00+00:00", "2026-12-24T10:30:00+00:00", 8, 3)
    assert ai_metrics_history.record(cache, first, NOW)
    assert not ai_metrics_history.record(cache, first, NOW + timedelta(minutes=5))
    assert ai_metrics_history.record(cache, second, NOW + timedelta(minutes=30))
    summary = ai_metrics_history.summary(cache)
    assert summary["cycles"] == 2
    assert summary["synthesis"]["domains"] == {
        "latest": 8, "previous": 7, "mean": 7.5, "samples": 2}
    assert summary["dossiers"]["with_ai"]["latest"] == 3
    raw = (tmp_path / ai_metrics_history.HISTORY_NAME).read_text()
    assert "Manchete" not in raw and "http" not in raw


def test_ai_metrics_history_prunes_old_rows(tmp_path):
    cache = tmp_path / "cache.json"
    old = _report("2026-08-01T10:00:00+00:00", "2026-08-01T10:00:00+00:00", 5, 0)
    new = _report("2026-12-24T10:00:00+00:00", "2026-12-24T10:00:00+00:00", 8, 3)
    ai_metrics_history.record(cache, old, NOW - timedelta(days=120))
    ai_metrics_history.record(cache, new, NOW)
    assert ai_metrics_history.summary(cache)["cycles"] == 1


def test_suggestions_survive_queue_move_but_not_revision_change(tmp_path, monkeypatch):
    queue, assistant, _, _ = setup_ai(tmp_path, monkeypatch, LEFT, RIGHT)
    path = tmp_path / "mimir-dossier-ai.json"
    data = json.loads(path.read_text())
    # Queue moved on: different whole-queue identity, same exact evidence.
    data["as_of"] = "2026-12-24T09:00:00+00:00"
    data["queue_sha256"] = "moved"
    assistant["queue_sha256"] = "moved-too"
    path.write_text(json.dumps(data))
    assert suggestions(tmp_path, assistant, queue)
    # A changed candidate revision expires that analysis.
    data["analyses"][0]["comparisons"][0]["revision"] = "other"
    path.write_text(json.dumps(data))
    assert not suggestions(tmp_path, assistant, queue)


def test_refresh_preserves_disk_analysis_after_restart(tmp_path, monkeypatch):
    _, _, _, calls = setup_ai(tmp_path, monkeypatch, LEFT, RIGHT)
    assert len(calls) == 1
    before = json.loads((tmp_path / "mimir-dossier-ai.json").read_text())
    seed = before["analyses"][0]["seed"]
    # Restart: in-memory previous is empty. The disk analysis still
    # matches its packet and is kept; only the other dossier is analysed.
    current = dossier_ai.refresh(tmp_path / "cache", "base", "model", {})
    assert len(calls) == 2
    kept = [row for row in current.values() if row]
    assert seed in {row["seed"] for row in kept} and len(kept) == 2


def test_gdelt_weight_factor_schedule():
    assert gdelt_weight_factor(None) == 1.0
    assert gdelt_weight_factor(72 * 3600) == 1.0
    assert gdelt_weight_factor(72 * 3600 + 1) == 0.5
    assert gdelt_weight_factor(7 * 24 * 3600) == 0.5
    assert gdelt_weight_factor(7 * 24 * 3600 + 1) == 0.25


def test_degraded_component_not_carried_at_full_weight():
    name = "Manchetes de conflito (30 dias)"
    previous = {"v": 5, "parts": {name: 5.0}}
    used, quality = apply_quality({name: 4.0}, ["news"], previous,
                                  degraded={"news": 0.5})
    assert used[name] == 2.0
    assert quality["degraded"] == {"news": 0.5}
    assert quality["carried"] == [] and quality["unavailable"] == []
    assert quality["coverage"] == 97.5  # half of the 5-point cap
    assert quality["provisional"] and quality["stale"] == ["news"]
