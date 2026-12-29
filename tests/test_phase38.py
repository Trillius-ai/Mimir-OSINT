"""Fase 38: limpeza do residuo blocked orfao no ledger de escalada.

Residuo real de producao (2026-12-29): apos a fase 37, o ledger guardava
esc-cuba-united-states-2026-12-29 (blocked, threat, score 13.4, ja
carimbado parser_version=2) porque o evento invertido caiu para
dropped_unlinked em vez de corrigido. Sem eventos ligados do par, o
candidato nao tem cadeia que o sustente e sai; issued/resolved/
superseded ficam sempre para auditoria.
"""
from datetime import datetime, timedelta, timezone

from osint_mundo.escalation import PARSER_VERSION, update_escalation

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 14, tzinfo=UTC)


def _event(actor, target, kind, title):
    return {"actor": actor, "target": target, "kind": kind, "kinds": [kind],
            "title": title, "ts": (NOW - timedelta(days=1)).isoformat(),
            "reports": 1, "last_seen": (NOW - timedelta(days=1)).isoformat(),
            "sources": [{"title": title, "url": "https://b.example/s",
                         "domain": "b.example"}],
            "domains": ["b.example"], "parser_version": PARSER_VERSION}


def _candidate(actor, target, status, **extra):
    row = {"id": f"esc-{actor}-{target}-{NOW.date().isoformat()}"
                 .replace(" ", "-").lower(),
           "date": NOW.date().isoformat(), "created": NOW.isoformat(),
           "resolve_at": (NOW + timedelta(days=7)).isoformat(),
           "actor": actor, "target": target, "status": status,
           "reason": "insufficient_precursors_or_domains",
           "score": 13.4, "prob": None, "outcome": None,
           "indeterminate": False, "parser_version": PARSER_VERSION}
    row.update(extra)
    return row


def _residue_state():
    """Estado pos-fase37: so strikes EUA->Cuba; blocked Cuba->EUA orfao."""
    return {
        "news": [],
        "rss_quota": {"sufficient": True, "denominator": 113, "domains": 7},
        "escalation_events": [
            _event("United States", "Cuba", "strike",
                   "United States airstrikes hit warehouses in Havana Cuba")],
        "escalation_ledger": [
            _candidate("Cuba", "United States", "blocked"),
            _candidate("United States", "Cuba", "blocked",
                       reason="strike_already_observed", score=0.0),
        ],
    }


def test_orphan_blocked_residue_removed_idempotent():
    state = _residue_state()
    result = update_escalation(state, NOW)
    ledger_stats = result["migration"]["ledger"]
    assert ledger_stats["removed_blocked_unlinked"] == 1
    assert ledger_stats["removed_blocked"] == 0
    assert ledger_stats["removed_blocked_ids"] == [
        "esc-cuba-united-states-2026-12-29"]
    pairs = {(r["actor"], r["target"]) for r in state["escalation_ledger"]}
    assert pairs == {("United States", "Cuba")}
    assert result["blocked"] == 1
    assert result["alerts"] is False
    # Segundo ciclo: nada mais a remover, ledger estavel.
    result2 = update_escalation(state, NOW)
    assert result2["migration"]["ledger"]["removed_blocked_unlinked"] == 0
    assert result2["migration"]["ledger"]["removed_blocked_ids"] == []
    assert len(state["escalation_ledger"]) == 1


def test_blocked_with_linked_events_kept():
    state = _residue_state()
    state["escalation_ledger"] = [
        _candidate("United States", "Cuba", "blocked",
                   reason="strike_already_observed", score=0.0)]
    result = update_escalation(state, NOW)
    assert result["migration"]["ledger"]["removed_blocked_unlinked"] == 0
    assert len(state["escalation_ledger"]) == 1


def test_issued_resolved_superseded_orphans_preserved():
    state = _residue_state()
    state["escalation_ledger"] = [
        _candidate("Cuba", "United States", "issued", prob=0.2),
        _candidate("Russia", "Ukraine", "issued", prob=0.3, outcome=1,
                   resolution="strike_observed"),
        _candidate("Iran", "Israel", "superseded", indeterminate=True,
                   reason="direction_corrected_parser_v2"),
    ]
    result = update_escalation(state, NOW)
    assert result["migration"]["ledger"]["removed_blocked_unlinked"] == 0
    by_status = {(r["actor"], r["status"]) for r in state["escalation_ledger"]}
    assert ("Cuba", "issued") in by_status
    assert ("Russia", "issued") in by_status
    assert ("Iran", "superseded") in by_status
    resolved = next(r for r in state["escalation_ledger"]
                    if r["actor"] == "Russia")
    assert resolved["outcome"] == 1


def test_dropped_unlinked_event_orphans_blocked_same_cycle():
    # Evento ambiguo guardado cai para dropped_unlinked na reconstrucao;
    # o blocked do par sai no mesmo ciclo, sem esperar carimbo.
    state = _residue_state()
    state["escalation_events"].append(
        _event("Cuba", "United States", "threat",
               "Cuba condemns Trump threats"))
    state["escalation_ledger"][0].pop("parser_version")
    result = update_escalation(state, NOW)
    assert result["migration"]["dropped_unlinked"] == 1
    assert result["migration"]["ledger"]["removed_blocked_unlinked"] == 1
    pairs = {(r["actor"], r["target"]) for r in state["escalation_ledger"]}
    assert pairs == {("United States", "Cuba")}
    result2 = update_escalation(state, NOW)
    assert result2["migration"]["ledger"]["removed_blocked_unlinked"] == 0
    assert len(state["escalation_ledger"]) == 1
