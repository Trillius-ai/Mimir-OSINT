from datetime import datetime, timedelta, timezone

from osint_mundo.escalation import actor_target, extract_events, update_escalation

UTC = timezone.utc
US_CUBA = ("United States", "Cuba")
CUBA_US = ("Cuba", "United States")


def headline(title, day=29, domain="a.example"):
    return {"title": title, "url": f"https://{domain}/x{day}",
            "domain": domain,
            "published": datetime(2026, 12, day, 12, tzinfo=UTC).isoformat()}


def test_threat_direction_active_passive_nominal_en():
    assert actor_target("Trump threatens military action against Cuba",
                        "threat") == US_CUBA
    assert actor_target("Cuba threatens military action against United States",
                        "threat") == CUBA_US
    # O bug da fase 36: primeira mencao e o alvo, nao o actor.
    assert actor_target("Cuba threatened by Trump with military action",
                        "threat") == US_CUBA
    assert actor_target("United States threatened by Cuba", "threat") == CUBA_US
    assert actor_target("Trump warns Cuba against retaliation for U.S. strike",
                        "threat") == US_CUBA
    assert actor_target("Cuba warns Trump against attacking Cuba",
                        "threat") == CUBA_US
    assert actor_target("Cuba warned by Trump", "threat") == US_CUBA
    assert actor_target("Trump warned by Cuba", "threat") == CUBA_US
    assert actor_target("Threat by Trump against Cuba", "threat") == US_CUBA
    assert actor_target("Threat against Cuba from Trump", "threat") == US_CUBA
    assert actor_target("Warning from Cuba to United States", "threat") == CUBA_US
    assert actor_target("Cuba faces threat from Trump", "threat") == US_CUBA
    assert actor_target("US faces threat from Cuba", "threat") == CUBA_US
    # Quem denuncia nao e a fonte da ameaca.
    assert actor_target("Trump calls Cuba a direct threat to US",
                        "threat") == CUBA_US
    assert actor_target("Cuba calls Trump a direct threat to Cuba",
                        "threat") == US_CUBA


def test_threat_direction_pt():
    assert actor_target("Trump ameaça Cuba", "threat") == US_CUBA
    assert actor_target("Cuba ameaça os EUA", "threat") == CUBA_US
    assert actor_target("Cuba ameaçada por Trump", "threat") == US_CUBA
    assert actor_target("EUA ameaçados por Cuba", "threat") == CUBA_US
    assert actor_target("Ameaça dos EUA contra Cuba", "threat") == US_CUBA
    assert actor_target("Ameaça de Cuba contra os EUA", "threat") == CUBA_US
    assert actor_target("Trump avisa Cuba de resposta militar",
                        "threat") == US_CUBA
    assert actor_target("Cuba avisa Trump contra retaliação",
                        "threat") == CUBA_US
    assert actor_target("Rússia avisada por Zelensky",
                        "threat") == ("Ukraine", "Russia")
    assert actor_target("Ucrânia ameaçada por Putin",
                        "threat") == ("Russia", "Ukraine")


def test_leaders_map_to_states_both_directions():
    assert actor_target("Putin threatens Ukraine", "threat") == \
        ("Russia", "Ukraine")
    assert actor_target("Ukraine threatened by Putin", "threat") == \
        ("Russia", "Ukraine")
    assert actor_target("Zelensky warns Russia", "threat") == \
        ("Ukraine", "Russia")
    assert actor_target("Russia warned by Zelensky", "threat") == \
        ("Ukraine", "Russia")
    assert actor_target("Xi warns Taiwan against independence", "threat") == \
        ("China", "Taiwan")
    assert actor_target("Taiwan warned by Xi", "threat") == ("China", "Taiwan")
    assert actor_target("Netanyahu threatens Iran", "threat") == \
        ("Israel", "Iran")
    assert actor_target("Iran threatened by Netanyahu", "threat") == \
        ("Israel", "Iran")
    assert actor_target("Kim Jong Un threatens South Korea", "threat") == \
        ("North Korea", "South Korea")
    assert actor_target("Maduro warns United States", "threat") == \
        ("Venezuela", "United States")


def test_ambiguous_never_inverted_unlinked():
    # Sem relacao direccional explicita: unlinked, nunca primeira mencao.
    assert actor_target("Cuba condemns Trump threats", "threat") == (None, None)
    assert actor_target("Trump warns against attack by Cuba",
                        "threat") == (None, None)
    assert actor_target("US and Cuba exchange threats", "threat") == (None, None)
    assert actor_target("Trump threatens Cuba and Cuba threatens United States",
                        "threat") == (None, None)
    assert actor_target("Trump denies threatening Cuba", "threat") == (None, None)
    # "us" minusculo e pronome, nao Estados Unidos.
    assert actor_target("Cuba warns us", "threat") == (None, None)
    events, denominators = extract_events(
        [headline("Cuba condemns Trump threats"),
         headline("US warns Cuba of hurricane", domain="b.example"),
         headline("Cuba warns American people that their government is "
                  "dragging them into another war", domain="c.example")],
        datetime(2026, 12, 29, 13, tzinfo=UTC))
    assert events == []
    assert denominators["unlinked"] == 1  # so a ameaca sem direccao conta


def test_strike_and_movement_direction():
    assert actor_target("US attack on Cuba", "strike") == US_CUBA
    assert actor_target("Attack on Cuba by US", "strike") == US_CUBA
    assert actor_target("Cuba attacked by United States", "strike") == US_CUBA
    assert actor_target("United States attacked by Cuba", "strike") == CUBA_US
    assert actor_target("Ataque dos EUA a Cuba", "strike") == US_CUBA
    assert actor_target("Cuba atacada pelos EUA", "strike") == US_CUBA
    assert actor_target("Warehouses in Havana hit by US airstrikes",
                        "strike") == US_CUBA
    assert actor_target("US warship sails near Cuba", "naval") == US_CUBA
    assert actor_target("Cuban warship sails near United States",
                        "naval") == CUBA_US
    assert actor_target("Near Cuba, US warship sails", "naval") == US_CUBA
    assert actor_target("Navio de guerra dos EUA perto de Cuba",
                        "naval") == US_CUBA
    assert actor_target("Navio de guerra cubano perto dos EUA",
                        "naval") == CUBA_US
    assert actor_target("China deploys fighter jets near Taiwan",
                        "air") == ("China", "Taiwan")
    assert actor_target("Taiwan deploys fighter jets near China",
                        "air") == ("Taiwan", "China")


def test_threat_of_attack_is_threat_not_strike_outcome():
    events, _ = extract_events(
        [headline("US threatens airstrikes on Cuba"),
         headline("Threat of attack on Cuba by US grows", domain="b.example")],
        datetime(2026, 12, 29, 13, tzinfo=UTC))
    assert [e["kind"] for e in events] == ["threat", "threat"]
    assert {(e["actor"], e["target"]) for e in events} == {US_CUBA}


def _v1_state(now):
    """Estado como a fase 36 o deixou: ameaca invertida + strikes certos."""
    return {
        "news": [],
        "rss_quota": {"sufficient": True, "denominator": 100, "domains": 8},
        "escalation_events": [
            {"actor": "Cuba", "target": "United States", "kind": "threat",
             "kinds": ["threat"],
             "title": "Cuba threatened by Trump with military action",
             "ts": (now - timedelta(days=1)).isoformat(), "reports": 2,
             "last_seen": (now - timedelta(days=1)).isoformat(),
             "sources": [{"title": "x", "url": "https://a.example/threat",
                          "domain": "a.example"}],
             "domains": ["a.example"]},
            {"actor": "United States", "target": "Cuba", "kind": "strike",
             "kinds": ["strike"],
             "title": "United States airstrikes hit warehouses in Havana Cuba",
             "ts": (now - timedelta(days=1)).isoformat(), "reports": 1,
             "last_seen": (now - timedelta(days=1)).isoformat(),
             "sources": [{"title": "y", "url": "https://b.example/strike",
                          "domain": "b.example"}],
             "domains": ["b.example"]},
            {"actor": "Cuba", "target": "United States", "kind": "threat",
             "kinds": ["threat"], "title": "Cuba condemns Trump threats",
             "ts": (now - timedelta(days=1)).isoformat(), "reports": 1,
             "last_seen": (now - timedelta(days=1)).isoformat(),
             "sources": [], "domains": []},
        ],
        "escalation_ledger": [
            {"id": f"esc-cuba-united-states-{now.date().isoformat()}",
             "date": now.date().isoformat(), "created": now.isoformat(),
             "resolve_at": (now + timedelta(days=7)).isoformat(),
             "actor": "Cuba", "target": "United States",
             "status": "blocked", "reason": "insufficient_precursors_or_domains",
             "outcome": None, "indeterminate": False},
            {"id": f"esc-united-states-cuba-{now.date().isoformat()}",
             "date": now.date().isoformat(), "created": now.isoformat(),
             "resolve_at": (now + timedelta(days=7)).isoformat(),
             "actor": "United States", "target": "Cuba",
             "status": "blocked", "reason": "strike_already_observed",
             "outcome": None, "indeterminate": False},
        ],
    }


def test_migration_rebuilds_direction_without_duplicates():
    now = datetime(2026, 12, 29, 13, tzinfo=UTC)
    state = _v1_state(now)
    # A mesma manchete volta nas news: nao duplica evento nem relatos.
    state["news"] = [headline("Cuba threatened by Trump with military action",
                              day=28)]
    state["news"][0]["url"] = "https://a.example/threat"
    result = update_escalation(state, now)
    assert result["version"] == 2 and result["parser_version"] == 2
    assert result["alerts"] is False
    migration = result["migration"]
    assert migration["stored"] == 3
    assert migration["corrected"] == 1
    assert migration["dropped_unlinked"] == 1
    assert migration["ledger"]["removed_blocked"] == 1
    pairs = {(e["actor"], e["target"], e["kind"])
             for e in state["escalation_events"]}
    assert pairs == {("United States", "Cuba", "threat"),
                     ("United States", "Cuba", "strike")}
    threat = next(e for e in state["escalation_events"]
                  if e["kind"] == "threat")
    assert threat["reports"] == 2  # republicacao da mesma fonte nao infla
    assert threat["parser_version"] == 2
    # Uma so cadeia, no par certo; candidato bloqueado nao duplica.
    assert [(c["actor"], c["target"]) for c in result["chains"]] == [US_CUBA]
    assert result["blocked"] == 1
    assert len(state["escalation_ledger"]) == 1
    assert state["escalation_ledger"][0]["actor"] == "United States"
    # Segundo ciclo idempotente.
    result2 = update_escalation(state, now)
    assert result2["migration"]["corrected"] == 0
    assert len(state["escalation_events"]) == 2
    assert len(state["escalation_ledger"]) == 1


def test_migration_supersedes_issued_wrong_direction():
    now = datetime(2026, 12, 29, 13, tzinfo=UTC)
    state = _v1_state(now)
    state["escalation_ledger"][0]["status"] = "issued"
    state["escalation_ledger"][0]["prob"] = 0.2
    result = update_escalation(state, now)
    assert result["migration"]["ledger"]["superseded_issued"] == 1
    assert result["superseded"] == 1
    assert result["issued"] == 0  # nunca resolve contra o par errado
    row = next(r for r in state["escalation_ledger"]
               if r["status"] == "superseded")
    assert row["outcome"] is None and row["indeterminate"] is True
    assert row["reason"] == "direction_corrected_parser_v2"
