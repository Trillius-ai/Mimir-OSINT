"""Histórico do risco local: série canónica Lisboa, lacuna nunca zero."""
from datetime import datetime, timezone

from osint_mundo.history import slim_history
from osint_mundo.local_risk import LOCAL_PART_MAX, local_risk

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)
PARTS = {"Conflitos ativos (War Map)": 21.6, "Mercados em queda": 3.9,
         "Bens essenciais": 2.0, "Cibersegurança": 4.5}


def _state():
    return {
        "quakes": [], "alerts": [], "ipma": [],
        "marine": {"wave_height": 1.86},
        "air_quality": {"european_aqi": 30},
        "electricity": {"pt_avg": 120}, "food": {"change_pct": 0.1},
        "space_weather": {"kp": 2}, "war_events": [],
        "socioeconomic": {
            "prc_hicp_minr": {"rows": [{"period": "2026-11", "value": 3.4}]},
            "prc_hpi_q": {"rows": [{"period": "2026-Q2", "value": 16.5}]},
            "une_rt_m": {"rows": [{"period": "2026-10", "value": 5.7}]},
            "migr_imm1ctz": {"rows": [{"period": "2024", "value": 394904,
                                        "previous_value": 300000}]},
            "demo_pjan": {"rows": [{"period": "2024", "value": 10600000}]},
        },
    }


def test_pesos_somam_100():
    assert sum(LOCAL_PART_MAX.values()) == 100


def test_indice_completo_fecha_com_componentes():
    r = local_risk(_state(), PARTS, now=NOW, fetched_ok={"quakes", "alerts"})
    assert r["denom"] == 100 and r["ref"] == "Lisboa" and r["v"] == 1
    assert abs(r["index"] - sum(r["parts"].values())) <= 1
    # habitação +16,5% domina o socioeconómico, como na UI
    assert r["parts"]["housing"] == 4.0
    assert 10 <= r["index"] <= 20


def test_sem_dados_e_lacuna_nunca_zero():
    r = local_risk({}, {}, now=NOW, fetched_ok=set())
    assert r["index"] is None and r["denom"] == 0
    assert all(v is None for v in r["parts"].values())


def test_parcial_renormaliza_denominador():
    state = _state()
    del state["socioeconomic"]
    r = local_risk(state, {}, now=NOW, fetched_ok={"quakes", "alerts"})
    assert r["denom"] == 70  # emergência 70; socio+externo fora
    assert r["parts"]["cost"] is None and r["parts"]["external"] is None
    assert r["index"] is not None


def test_slim_history_expoe_local_e_lacuna():
    hist = [{"t": "a", "index": 40, "v": 5,
             "local": {"index": 14, "denom": 100, "v": 1}},
            {"t": "b", "index": 41, "v": 5,
             "local": {"index": None, "denom": 0, "v": 1}},
            {"t": "c", "index": 42, "v": 5}]
    slim = slim_history(hist)
    assert slim[0]["local"]["index"] == 14
    assert slim[1]["local"]["index"] is None
    assert "local" not in slim[2]
