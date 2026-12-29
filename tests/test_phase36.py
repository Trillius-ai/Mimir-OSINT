from datetime import datetime, timedelta, timezone

from osint_mundo.escalation import (
    actor_target,
    backtest,
    classify,
    dedupe_events,
    extract_events,
    update_escalation,
)

UTC = timezone.utc


def headline(title, day, domain):
    return {"title": title, "url": f"https://{domain}/x{day}",
            "domain": domain,
            "published": datetime(2026, 12, day, 12, tzinfo=UTC).isoformat()}


CUBA = [
    headline("Trump threatens military action against Cuba", 11, "a.example"),
    headline("US Southern Command holds amphibious training exercises near Cuba",
             22, "b.example"),
    headline("American warship sails near Cuba northern coast", 24, "c.example"),
    headline("US hospital ship departs toward Cuba", 25, "d.example"),
    headline("United States moves aerial refueling tankers for Cuba operation",
             26, "e.example"),
    headline("US search and rescue aircraft deploy near Cuba", 26, "f.example"),
    headline("United States increases reconnaissance flights around Cuba",
             26, "g.example"),
    headline("United States airstrikes hit military warehouses in Havana Cuba",
             28, "h.example"),
]


def test_classification_specificity_and_actor_target():
    assert classify("US aerial refueling tankers deploy near Cuba")[0] == "tanker"
    assert classify("US hospital ship sails toward Cuba")[0] == "medical"
    assert classify("US search and rescue aircraft near Cuba")[0] == "sar"
    assert actor_target("Trump threatens military action against Cuba") == \
        ("United States", "Cuba")
    assert actor_target("Tankers move to Florida") == (None, None)


def test_cuba_backtest_score_before_strike_without_future_leakage():
    as_of = datetime(2026, 12, 27, 12, tzinfo=UTC)
    result = backtest(CUBA, as_of)
    chain = result["chains"][0]
    assert (chain["actor"], chain["target"]) == ("United States", "Cuba")
    assert chain["outcome_strike"] is False  # strike futuro fora do score
    assert chain["backtest_outcome"] == 1
    assert chain["backtest_strike_ts"].startswith("2026-12-28")
    assert {"threat", "exercise", "naval", "medical", "tanker", "sar",
            "recon"} <= set(chain["kinds"])
    assert chain["score"] > 50
    assert chain["baseline"] < chain["prob_7d_shadow"] <= 0.50
    assert chain["calibrated"] is False and chain["verdict"] == "abstain"
    assert result["denominators"]["linked"] == 8
    # So a ameaca inicial pontua muito menos que a cadeia completa.
    early = backtest(CUBA, datetime(2026, 12, 12, 12, tzinfo=UTC))
    assert early["chains"][0]["score"] < chain["score"]


def test_near_duplicates_merge_sources_not_score_events():
    rows = [
        headline("US warship sails near Cuba northern coast", 24, "a.example"),
        headline("US warship sails near Cuba northern coast today", 24, "b.example"),
    ]
    events, denominators = extract_events(rows, datetime(2026, 12, 25, tzinfo=UTC))
    merged = dedupe_events(events)
    assert denominators["linked"] == 2
    assert len(merged) == 1
    assert merged[0]["reports"] == 2
    assert merged[0]["domains"] == ["a.example", "b.example"]


def test_update_shadow_ledger_idempotent_no_alerts():
    now = datetime(2026, 12, 27, 12, tzinfo=UTC)
    state = {"news": CUBA[:-1],
             "rss_quota": {"sufficient": True, "denominator": 100, "domains": 8}}
    result = update_escalation(state, now)
    assert result["alerts"] is False and result["validated"] is False
    assert result["issued"] == 1 and result["resolved"] == 0
    row = state["escalation_ledger"][0]
    assert row["status"] == "issued" and row["prob"] is not None
    update_escalation(state, now)
    assert len(state["escalation_ledger"]) == 1


def test_strike_resolves_and_absence_needs_coverage():
    now = datetime(2026, 12, 27, 12, tzinfo=UTC)
    state = {"news": CUBA[:-1],
             "rss_quota": {"sufficient": True, "denominator": 100, "domains": 8}}
    update_escalation(state, now)
    state["news"] = CUBA[-1:]
    update_escalation(state, now + timedelta(days=1))
    assert state["escalation_ledger"][0]["outcome"] == 1

    # Sem strike e sem cobertura: indeterminado, nunca zero.
    state = {"news": CUBA[:-1], "rss_quota": {"sufficient": False}}
    update_escalation(state, now)
    state["news"] = []
    update_escalation(state, now + timedelta(days=8))
    row = state["escalation_ledger"][0]
    assert row["outcome"] is None and row["indeterminate"] is True

    # Sem strike mas com cobertura declarada suficiente: resolve 0.
    state = {"news": CUBA[:-1],
             "rss_quota": {"sufficient": True, "denominator": 100, "domains": 8}}
    update_escalation(state, now)
    state["news"] = [headline(f"Local weather report {i}", 28, "w.example")
                      for i in range(25)]
    update_escalation(state, now + timedelta(days=8))
    assert state["escalation_ledger"][0]["outcome"] == 0
