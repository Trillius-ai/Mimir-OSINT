"""Vistoria UI 2026-12-21: fusão de fontes, zeros discretos, /api leve."""
import json
import threading
import urllib.request
from pathlib import Path

from osint_mundo import server
from osint_mundo.state import state

PAGE = (Path(__file__).parent.parent / "osint_mundo/templates/index.html").read_text()


def test_p1_fusao_e_comparacao_de_fontes():
    for marker in ("fontes comparadas", "2 fontes concordam", "news-note",
                   "Previsão recolhida pelo servidor", "Câmbio de referência BCE",
                   "último fecho diário", "Alertas não sísmicos"):
        assert marker in PAGE


def test_p2_zeros_discretos_e_agrupamentos():
    for marker in ("queimas prescritas omitidas", "verde (sem impacto esperado)",
                   "restantes sinais dentro do normal", "Componentes do índice local",
                   "local-parts", "localspark", "Histórico do risco local",
                   "drawLocalSpark", "primeiro ponto no próximo ciclo",
                   "Sem casos confirmados nos últimos 90 dias"):
        assert marker in PAGE
    assert "eventos guardados" not in PAGE
    assert "1500 km de Lisboa" not in PAGE


def test_p3_leitura_e_escala():
    for marker in ("eventos/24 h", "média 7 d", "o limiar de disrupção relevante",
                   "amostra pequena, ler com cautela", "horizontes",
                   "sismo M5+ perto de Portugal"):
        assert marker in PAGE


def _get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return r.status, json.loads(r.read())


def test_api_leve_e_mapa_separado(good_state):
    good_state.update({"forecast_observations": [1], "series": [1],
                       "signal_series": [1], "mil_stats": {}})
    state.clear()
    state.update(good_state)
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        status, api = _get(port, "/api")
        assert status == 200
        for heavy in ("war_events", "mil", "ships", "ship_tracks",
                      "forecast_observations", "series", "signal_series"):
            assert heavy not in api
        assert "tension" in api and "news" in api
        status, mapa = _get(port, "/api/mapa")
        assert status == 200
        assert mapa["war_events"] and mapa["ships"]
        assert mapa["ship_tracks"]["123"][0] == [36.0, -6.0]
    finally:
        srv.shutdown()
    srv.server_close()
