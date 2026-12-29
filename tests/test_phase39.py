"""Fase 39: cotacao de fontes em sombra, sem exclusao automatica."""
from datetime import datetime, timezone

from osint_mundo.source_rating import (
    REGISTRY,
    rate_sources,
    shrunk_accuracy,
    update_source_rating,
    wilson_interval,
)

NOW = datetime(2026, 12, 29, 15, tzinfo=timezone.utc)


def _news():
    return [
        {"domain": "bbc.com", "cat": "Conflito", "duplicate_title_count": 2},
        {"domain": "bbc.com", "cat": "Conflito", "duplicate_title_count": 0},
        {"domain": "rtp.pt", "cat": "Portugal", "duplicate_title_count": 0},
        {"domain": "desconhecida.example", "cat": "Conflito",
         "duplicate_title_count": 0},
    ]


def test_registry_covers_current_rss_domains():
    for domain in ("aljazeera.com", "news.un.org", "bbc.com",
                   "theguardian.com", "elpais.com", "rtp.pt",
                   "jornaldenegocios.pt", "ecb.europa.eu",
                   "federalreserve.gov", "who.int", "ec.europa.eu"):
        meta = REGISTRY[domain]
        assert meta["owner"] and meta["kind"] and meta["topics"]
        assert meta["language"] and meta["affiliation"] and meta["cluster"]


def test_no_adjudications_means_insufficient_never_zero():
    result = rate_sources(_news(), {}, None, NOW.timestamp())
    bbc = next(s for s in result["sources"] if s["domain"] == "bbc.com")
    assert bbc["state"] == "insuficiente"
    assert bbc["accuracy_raw"] is None
    assert bbc["accuracy_shrunk"] is None
    assert bbc["wilson95"] is None
    assert bbc["excluded"] is False and bbc["weight_reduced"] is False
    assert result["denominators"]["headlines_n"] == 3
    assert result["denominators"]["unregistered_headlines_n"] == 1
    assert result["automatic_exclusion"] is False
    assert result["affects_index"] is False
    assert result["affects_alerts"] is False


def test_shrinkage_and_wilson_with_adjudications():
    adj = {"bbc.com": {"accurate": 18, "inaccurate": 2, "unresolved": 1,
                       "documented_corrections": 1}}
    result = rate_sources(_news(), {}, adj, NOW.timestamp())
    bbc = next(s for s in result["sources"] if s["domain"] == "bbc.com")
    assert bbc["accuracy_raw"] == 0.9
    assert bbc["accuracy_shrunk"] == shrunk_accuracy(18, 20) < 0.9
    low, high = bbc["wilson95"]
    assert 0 < low < 0.9 < high <= 1
    assert bbc["adjudicated"]["corrected_fraction"] == 0.5
    assert bbc["state"] in ("normal", "observacao")
    assert result["denominators"]["adjudicated_sources_n"] == 1


def test_wilson_none_without_sample():
    assert wilson_interval(0, 0) is None
    assert shrunk_accuracy(0, 0) is None


def test_stale_and_error_flagged_but_not_excluded():
    status = {"bbc.com": {"last_ok": NOW.timestamp() - 12 * 3600,
                          "last_result": "error",
                          "last_error": "invalid_response"}}
    result = rate_sources(_news(), status, None, NOW.timestamp())
    bbc = next(s for s in result["sources"] if s["domain"] == "bbc.com")
    assert bbc["freshness"]["stale"] is True
    assert "stale" in bbc["flags"] and "erro_operacional" in bbc["flags"]
    assert bbc["excluded"] is False


def test_update_publishes_shadow_only():
    state = {"news": _news(), "rss_status": {}, "tension": {"index": 46}}
    result = update_source_rating(state, NOW)
    assert state["source_rating"] is result
    assert state["tension"] == {"index": 46}
    assert result["shadow"] is True and result["evidence_preserved"] is True
