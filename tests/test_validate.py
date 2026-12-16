"""Validação de precisão/atualidade e relatório de saúde."""
from datetime import timedelta

from osint_mundo.validate import COMPONENT_CAPS, health_report, parse_ts, validate_state


def _msgs(result, level=None):
    return [i["message"] for i in result["issues"] if level is None or i["level"] == level]


def test_estado_bom_sem_problemas(good_state, now):
    r = validate_state(good_state, now)
    assert r["ok"] is True
    assert r["issues"] == []


def test_tetos_somam_100():
    assert sum(COMPONENT_CAPS.values()) == 100


def test_coordenadas_e_magnitude_invalidas(good_state, now):
    good_state["quakes"][0].update(lat=123.0, lon=-999.0, mag=11.0)
    r = validate_state(good_state, now)
    assert r["ok"] is False
    assert len(_msgs(r, "erro")) >= 3


def test_precos_e_probabilidades(good_state, now):
    good_state["markets"][0]["close"] = -5
    good_state["polymarket"][0]["prob"] = 1.4
    good_state["forecasts"][0]["prob"] = 2
    r = validate_state(good_state, now)
    assert r["ok"] is False
    assert any("close" in m for m in _msgs(r, "erro"))


def test_componente_acima_do_teto_e_soma_errada(good_state, now):
    good_state["tension"]["parts"]["Espaço"] = 9.0  # teto 5
    good_state["tension"]["index"] = 10  # soma dos componentes ~57,5
    r = validate_state(good_state, now)
    assert r["ok"] is False
    assert any("Espaço" in m for m in _msgs(r))
    assert any("soma" in m for m in _msgs(r))


def test_indice_fora_de_intervalo(good_state, now):
    good_state["tension"]["index"] = 140
    assert validate_state(good_state, now)["ok"] is False


def test_frescura_recolha_velha_e_aviso_nao_erro(good_state, now):
    good_state["updated"] = (now - timedelta(hours=3)).isoformat()
    r = validate_state(good_state, now)
    assert r["ok"] is True  # velho degrada, mas não é erro estrutural
    assert any("velhos" in m for m in _msgs(r, "aviso"))


def test_timestamp_no_futuro_e_erro(good_state, now):
    good_state["updated"] = (now + timedelta(hours=2)).isoformat()
    r = validate_state(good_state, now)
    assert r["ok"] is False
    assert any("futuro" in m for m in _msgs(r, "erro"))


def test_dominio_lento_velho(good_state, now):
    good_state["market_history"]["fetched"] = (now - timedelta(hours=20)).timestamp()
    r = validate_state(good_state, now)
    assert any("market_history" == i["domain"] for i in r["issues"])


def test_coerencia_war24(good_state, now):
    good_state["tension"]["detail"]["war24_events"] = 500
    r = validate_state(good_state, now)
    assert any("war24_events" in m for m in _msgs(r, "aviso"))


def test_war_sem_ator_armado_e_root_errado(good_state, now):
    good_state["war_events"][0].update(armed=False, root="17")
    r = validate_state(good_state, now)
    assert r["ok"] is False
    assert any("root" in m for m in _msgs(r))


def test_oferta_anual_incoerente(good_state, now):
    good_state["electricity_offers"]["top"][0]["annual"] = 999.0
    r = validate_state(good_state, now)
    assert any("annual" in m for m in _msgs(r, "aviso"))


def test_tipos_errados_nao_rebentam(now):
    r = validate_state({"quakes": "não é lista", "tension": 42, "updated": None}, now)
    assert r["ok"] is False
    assert validate_state("lixo", now)["ok"] is False
    assert validate_state({}, now)["ok"] is True  # vazio: só avisos


def test_parse_ts_formatos(now):
    assert parse_ts(now.isoformat()) == now
    assert parse_ts(now.timestamp()) == now
    assert parse_ts(now.strftime("%Y%m%d%H%M%S")) == now
    assert parse_ts("não é data") is None
    assert parse_ts(None) is None


def test_health_ok(good_state, now):
    h = health_report(good_state, now)
    assert h["status"] == "ok"
    assert h["domains"]["updated"]["fresh"] is True
    assert h["domains"]["updated"]["age_seconds"] == 600
    assert h["source_errors"] == 0


def test_health_degradado_com_dados_velhos(good_state, now):
    good_state["updated"] = (now - timedelta(hours=5)).isoformat()
    good_state["errors"] = ["GDELT: 429"]
    h = health_report(good_state, now)
    assert h["status"] == "degradado"
    assert h["domains"]["updated"]["fresh"] is False
    assert h["source_errors"] == 1


def test_health_sem_recolha(now):
    h = health_report({"updated": None, "errors": []}, now)
    assert h["status"] == "degradado"
    assert h["domains"]["updated"]["age_seconds"] is None
