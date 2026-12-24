"""Militares (fonte única, sem total diurno) e histórico instrumentado v3."""
import json
from datetime import datetime, timedelta, timezone

from osint_mundo import state as state_mod
from osint_mundo.forecast import update_forecasts
from osint_mundo.history import (
    FORMULA_VERSION,
    PART_KEYS,
    append_history,
    build_entry,
    slim_history,
)
from osint_mundo.military import (
    DISPLAY_LIMIT,
    hot_baseline,
    military_points,
    region_of,
    summarize_military,
)
from osint_mundo.signals import update_signals
from osint_mundo.validate import validate_state

NOW = datetime(2026, 12, 17, 19, 0, tzinfo=timezone.utc)


def _ac(n, lat, lon, start=0):
    return [{"hex": f"{start + i:06x}", "lat": lat, "lon": lon,
             "flight": "RCH1", "t": "C17"} for i in range(n)]


def test_contagens_sobre_lista_completa_nao_truncada():
    # 342 aeronaves como na auditoria: exibição 300, contagens 342.
    ac = _ac(320, 39.0, -98.0) + _ac(10, 50.0, 30.0, 1000) \
        + _ac(7, 25.0, 45.0, 2000) + _ac(5, 25.0, 120.0, 3000)
    out = summarize_military(ac, fetched=123.0)
    stats = out["mil_stats"]
    assert out["mil_count"] == 342
    assert len(out["mil"]) == DISPLAY_LIMIT == 300
    assert stats["total"] == 342
    assert sum(stats["regions"].values()) == 342
    assert stats["regions"] == {"Europa": 10, "Médio Oriente": 7,
                                "Ásia-Pacífico": 5, "Américas": 320, "Outros": 0}
    assert stats["hot"] == 22
    assert sum(stats["hot_boxes"].values()) == 22
    # Quentes primeiro na exibição: as 22 quentes estão todas nos 300.
    assert sum(1 for a in out["mil"] if a["lon"] > 0) == 22
    assert stats["fetched"] == 123.0


def test_mesmo_regime_independentemente_da_ordem_da_fonte():
    ac = _ac(320, 39.0, -98.0) + _ac(10, 50.0, 30.0, 1000)
    a = summarize_military(ac, fetched=1.0)
    b = summarize_military(list(reversed(ac)), fetched=1.0)
    assert a["mil_stats"] == b["mil_stats"]
    assert {x["hex"] for x in a["mil"]} == {x["hex"] for x in b["mil"]}


def test_regioes_particao_e_sobreposicao_hot():
    assert region_of(50, 30) == "Europa"
    assert region_of(25, 45) == "Médio Oriente"
    assert region_of(25, 120) == "Ásia-Pacífico"
    assert region_of(39, -98) == "Américas"
    # Sobreposição Médio Oriente/Europa de Leste conta uma só vez no hot.
    out = summarize_military(_ac(3, 38.0, 40.0))
    assert out["mil_stats"]["hot"] == 3
    assert out["mil_stats"]["hot_boxes"]["Médio Oriente"] == 3


def test_componente_sem_total_bruto_diurno():
    base = {"total": 100, "hot": 6,
            "regions": {"Médio Oriente": 0, "Ásia-Pacífico": 1},
            "hot_boxes": {}}
    noite = dict(base, total=700)  # total bruto muda, hot/regiões iguais
    pts_a, detail_a = military_points(base, ships_mil=6)
    pts_b, _ = military_points(noite, ships_mil=6)
    assert pts_a == pts_b  # mil_total/60 desapareceu
    assert detail_a["mil_total"] == 100  # total fica só como contexto
    # Valores da noite da auditoria (hot 6, ME+AP 1, 6 navios): ~1,6,
    # contra 7,7 da fórmula antiga (342/60 + 6/8 + 6*0,2).
    assert 1.4 < pts_a < 1.8


def test_componente_satura_e_escalada():
    crise = {"total": 900, "hot": 150,
             "regions": {"Médio Oriente": 50, "Ásia-Pacífico": 30},
             "hot_boxes": {}}
    pts, detail = military_points(crise, ships_mil=10,
                                  baseline_hot=[40, 42, 38, 41, 39, 40, 43, 37])
    assert 9.0 < pts <= 10.0
    assert detail["mil_esc_z"] is not None and detail["mil_esc_z"] > 2
    assert detail["mil_pts"]["escalation"] == 2.5  # teto da escalada
    # Sem linha de base suficiente a escalada é neutra (0), não inventada.
    pts2, detail2 = military_points(crise, ships_mil=0, baseline_hot=[40, 41])
    assert detail2["mil_esc_z"] is None
    assert detail2["mil_pts"]["escalation"] == 0.0
    assert pts2 < pts


def test_baseline_mesma_hora_so_regime_novo():
    series = []
    for d in range(1, 4):  # dias anteriores, mesma hora
        series.append({"t": (NOW - timedelta(days=d)).isoformat(),
                       "mil_hot": 40 + d, "mil_v": 2})
    series.append({"t": (NOW - timedelta(days=1, hours=6)).isoformat(),
                   "mil_hot": 5, "mil_v": 2})  # outra hora: fora
    series.append({"t": (NOW - timedelta(days=1)).isoformat(),
                   "mil_hot": 300, "mil_v": 1})  # regime truncado: fora
    series.append({"t": (NOW - timedelta(hours=1)).isoformat(),
                   "mil_hot": 6, "mil_v": 2})  # mesmo dia: fora
    series.append({"t": (NOW - timedelta(days=2)).isoformat(),
                   "mil_total": 300})  # entrada antiga sem mil_v: fora
    assert hot_baseline(series, NOW) == [41, 42, 43]


def test_sinais_regioes_completas_e_baseline_nova():
    st = state_mod.state
    saved = dict(st)
    try:
        st.clear()
        ac = _ac(320, 39.0, -98.0) + _ac(22, 50.0, 30.0, 1000)
        st.update(summarize_military(ac))
        st["ships"] = []
        # Histórico antigo truncado não pode criar anomalia de regime.
        st["signal_series"] = [
            {"t": (NOW - timedelta(hours=h)).isoformat(), "zones": {},
             "mil_regions": {"Europa": 5}, "mil_total": 300}
            for h in range(20, 0, -1)]
        _, regions, _ = update_signals(NOW, 50, [], [])
        assert regions["Américas"] == 320
        assert regions["Europa"] == 22
        entry = st["signal_series"][-1]
        assert entry["mil_total"] == 342
        assert entry["mil_hot"] == 22
        assert entry["mil_v"] == 2
        mil_signals = {s["name"]: s for s in st["signals"]
                       if s["name"].startswith("Aeronaves militares")}
        assert mil_signals["Aeronaves militares: Américas"]["value"] == 320
        assert mil_signals["Aeronaves militares: Europa"]["z"] is None
    finally:
        st.clear()
        st.update(saved)


def _parts():
    return {long: 1.0 for long in PART_KEYS.values()}


def test_historico_instrumentado_compacto_e_slim():
    parts = _parts()
    parts["Movimentos militares"] = 1.6
    inputs = {"war24": 524, "war_countries": 67, "war_esc": 1.19,
              "news_share30": 13.19, "mil_total": 342, "mil_hot": 6,
              "mil_regions": {"Europa": 17, "Médio Oriente": 0,
                              "Ásia-Pacífico": 1, "Américas": 323, "Outros": 1},
              "mil_esc_z": None, "vix": 20.49, "kp": 1.33}
    fresh = {short: 0 for short in PART_KEYS}
    fresh["news"] = 2896
    fresh["military"] = None
    entry = build_entry(NOW, 52, parts, inputs, fresh, ["military"])
    assert entry["v"] == FORMULA_VERSION == 5
    assert entry["parts"]["military"] == 1.6
    assert set(entry["parts"]) == set(PART_KEYS)
    assert entry["inputs"]["mil_total"] == 342
    assert entry["fresh_s"]["news"] == 2896
    assert entry["fresh_s"]["military"] is None
    assert entry["stale"] == ["military"]
    # Compacto: 500 entradas têm de ficar bem abaixo de 0,5 MB na cache.
    assert len(json.dumps(entry)) < 1000
    slim = slim_history([entry, {"t": "x", "index": 58, "v": 2}])
    assert "inputs" not in slim[0] and "fresh_s" not in slim[0]
    assert slim[0]["parts"]["military"] == 1.6
    assert slim[1] == {"t": "x", "index": 58, "v": 2}


def test_historico_teto_500():
    st = {"history": [{"t": str(i), "index": i, "v": 3} for i in range(600)]}
    append_history(st, {"t": "nova", "index": 1, "v": 3})
    assert len(st["history"]) == 500
    assert st["history"][-1]["t"] == "nova"


def test_percentil_so_com_base_atual_suficiente():
    st = state_mod.state
    saved = dict(st)
    try:
        st.clear()
        st["series"] = [{"t": (NOW - timedelta(hours=h)).isoformat(),
                         "index": 58, "v": 2, "conflict": 0,
                         "countries": {}, "m6": 0} for h in range(50, 0, -1)]
        st["tension"] = {"detail": {}}
        update_forecasts(NOW, index=52, news=[], quakes=[], war24=[])
        assert st["series"][-1]["v"] == FORMULA_VERSION
        assert st["tension_percentile"] is None  # 1 entrada da fórmula atual não é percentil
    finally:
        st.clear()
        st.update(saved)


def test_validacao_apanhada_regime_truncado(good_state, now):
    assert validate_state(good_state, now)["ok"] is True
    good_state["mil_stats"]["regions"]["Américas"] = 294
    good_state["mil_stats"]["total"] = 342
    good_state["mil_count"] = 342
    r = validate_state(good_state, now)
    assert r["ok"] is False
    assert any("regiões militares somam" in i["message"] for i in r["issues"])


def test_validacao_historico_incoerente(good_state, now):
    good_state["history"][-1]["index"] = 99
    r = validate_state(good_state, now)
    assert r["ok"] is False
    assert any(i["domain"] == "history" for i in r["issues"])
