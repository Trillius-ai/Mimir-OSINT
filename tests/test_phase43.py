from datetime import datetime, timedelta, timezone
from pathlib import Path

from osint_mundo.escalation import build_chains
from osint_mundo.forecast import _lifecycle_summary, forecast_lifecycle_status

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 17, tzinfo=UTC)


def _forecast(fid, resolve_days, outcome=None, indeterminate=False):
    return {"id": fid, "created": NOW.isoformat(),
            "resolve_at": (NOW + timedelta(days=resolve_days)).isoformat(),
            "outcome": outcome, "indeterminate": indeterminate,
            "prob": 0.4, "baseline": 0.3}


def test_lifecycle_active_only_future_open():
    assert forecast_lifecycle_status(_forecast("guerra7-a", 3), NOW) == "active"
    assert forecast_lifecycle_status(_forecast("guerra7-b", -1), NOW) == \
        "expired_pending_resolution"
    assert forecast_lifecycle_status(_forecast("guerra7-c", -8, 0), NOW) == \
        "resolved_no"
    assert forecast_lifecycle_status(_forecast("guerra7-d", -8, 1), NOW) == \
        "resolved_yes"
    assert forecast_lifecycle_status(
        _forecast("guerra7-e", -8, None, True), NOW) == "indeterminate"


def test_lifecycle_summary_archive_preserved_replacement_due():
    rows = [_forecast("guerra7-old", -8, 0),
            _forecast("sismo7-live", 3),
            _forecast("petroleo7-expired", -1)]
    summary = _lifecycle_summary(rows, NOW)
    assert summary["active_n"] == 1 and summary["archive_n"] == 2
    assert summary["resolved_no_n"] == 1
    assert summary["expired_pending_n"] == 1
    assert summary["active_topics"] == ["sismo7"]
    assert summary["replacement_due_topics"] == ["guerra7", "petroleo7"]
    assert summary["archive_preserved"] is True
    # Outcomes falsos não são apagados: linha continua no registo.
    assert rows[0]["outcome"] == 0
    assert rows[0]["lifecycle_status"] == "resolved_no"


def test_strikes_grouped_by_day_and_kind():
    events = []
    titles = ["F-35 bombs Havana warehouses overnight",
              "Naval shipyard destroyed in precision operation",
              "Drone facility hit, one injured, officials confirm"]
    for title, domain in zip(titles, ["a.example", "b.example", "c.example"]):
        events.append({
            "actor": "United States", "target": "Cuba", "kind": "strike",
            "kinds": ["strike"], "title": title,
            "ts": "2026-12-28T12:00:00+00:00", "reports": 2,
            "domains": [domain], "sources": []})
    events.append({
        "actor": "United States", "target": "Cuba", "kind": "threat",
        "kinds": ["threat"], "title": "Trump threatens Cuba",
        "ts": "2026-12-27T12:00:00+00:00", "reports": 1,
        "domains": ["d.example"], "sources": []})
    chain = build_chains(events, NOW)[0]
    grouped = {(g["date"], g["kind"]): g for g in chain["sequence_grouped"]}
    strike = grouped[("2026-12-28", "strike")]
    assert strike["events_n"] == 3 and strike["reports_n"] == 6
    assert strike["domains_n"] == 3
    assert len(chain["sequence"]) == 4  # raw auditável preservado
    assert chain["outcome_strike"] is True


def test_template_active_archive_and_grouped_sequence():
    html = (Path(__file__).parents[1] / "osint_mundo" / "templates"
            / "index.html").read_text()
    assert 'id="forecast-active-title"' in html
    assert 'id="forecast-archive-list"' in html
    assert "fcStatus(f)==='active'" in html
    assert "sequence_grouped" in html
