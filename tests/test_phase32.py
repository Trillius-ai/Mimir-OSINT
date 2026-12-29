from datetime import datetime, timezone

from osint_mundo.ai_quality import budget_verdict
from osint_mundo.forecast_eval import calibration
from osint_mundo.opportunities import resolve, summary, update_opportunities

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)


def state(**kw):
    base = {"tension": {"index": 60, "parts": {"ciberseguranca": 5},
                        "detail": {"markets_drawdown": -9}},
            "rss_quota": {"share": 25, "sufficient": True, "denominator": 100, "domains": 8},
            "local_risk": {"parts": {}}, "quality": {"coverage": 96}}
    base.update(kw)
    return base


def test_opportunities_issued_blocked_no_execution():
    s = state()
    result = update_opportunities(s, NOW)
    assert result["mode"] == "shadow" and result["execution"] is False
    assert result["alerts"] is False and result["personalised"] is False
    assert result["issued"] > 0 and result["blocked"] > 0  # europa sem sinal
    assert all(r["prob"] == 0.5 and not r["calibrated"] for r in s["opportunity_ledger"])
    # Idempotente no mesmo dia: ledger append-only sem duplicar.
    n = len(s["opportunity_ledger"])
    update_opportunities(s, NOW)
    assert len(s["opportunity_ledger"]) == n


def test_opportunities_absence_blocks_never_zero():
    s = state(rss_quota={"share": None, "sufficient": False})
    update_opportunities(s, NOW)
    energia = [r for r in s["opportunity_ledger"] if r["template"] == "energia_choque"]
    assert energia and all(r["status"] == "blocked" for r in energia)
    assert all(r["catalyst"]["value"] is None for r in energia)


def test_opportunities_resolve_net_costs_and_abstain():
    s = state()
    update_opportunities(s, NOW)
    row = next(r for r in s["opportunity_ledger"] if r["status"] == "issued")
    resolve(s["opportunity_ledger"],
            {row["id"]: {"proxy_pct": 2.0, "baseline_pct": 1.0}}, NOW)
    assert row["outcome"] == 1
    assert row["excess_net_pct"] == round(1.0 - 0.35, 4)
    result = summary(s["opportunity_ledger"])
    assert result["verdict"] == "abstain" and result["validated"] is False
    assert result["remaining_to_descriptive"]["windows"] == 29


def test_ai_budget_abstains_without_reviews():
    result = budget_verdict({"history": {"cycles": 3}, "synthesis": {},
                             "dossiers": {}})
    assert result["verdict"] == "abstain" and result["validated"] is False
    assert result["cost_policy"]["extra_ollama_calls"] == 0
    assert result["cost_policy"]["raise_budget_automatically"] is False


def test_precision_clock_present():
    result = calibration([], NOW)
    assert result["evaluation_version"] == 9
    assert result["validated"] is False
